"""Web app pages for ichthyolithbase.

Pages are server-rendered Django templates using Bootstrap 5, vendored HTMX for
partials/modals/polling, and Alpine.js (CSP build) where local client state is
needed.

Navigation separates two workspaces:
- Canonical browsing (`browse_fullframes`, `browse_rois`): clean scientific views.
- Pipeline & management (`ffid_list`, `ffid_detail`, `batch_detail`, `object_detail`,
  `flows`, `models_page`, `labelstudio_projects`): inbox adoption, status pips,
  Prefect flow launches, provenance inspection, models, and Label Studio projects.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

import integrations
from accounts.roles import Forbidden
from integrations import CatalogueError, PrefectError, StorageError
from integrations.inbox import (
    CONFIG_FILENAME_SUFFIX,
    dump_ingest_config_yaml,
    pair_inbox_objects,
    parse_ffid_guess,
)

from .models import LabelStudioProject
from .pipeline import (
    FLOW_SPECS,
    KIND_LABELS,
    build_stage_pips,
    group_rows_into_batches,
    index_active_runs_by_ffid,
    resolve_current_masks,
    resolve_current_publications,
    resolve_current_rois,
    suggest_next_flow,
)
from .roles import user_info


def forbidden(request, exc: Forbidden):
    return render(request, "webapp/forbidden.html", {"reason": str(exc)}, status=403)


def _base_context(request, *, nav_section: str, workspace: str) -> dict[str, Any]:
    return {
        "nav_section": nav_section,
        "workspace": workspace,
        "user_info": user_info(request.user),
        "prefect_ui_url": settings.PREFECT_UI_URL.rstrip("/") if settings.PREFECT_UI_URL else "",
    }


def _active_runs_by_ffid() -> tuple[dict[str, dict[str, dict[str, Any]]], str | None]:
    """Fetch active Prefect flow runs indexed by FFID; returns (map, warning_or_none)."""
    prefect = integrations.default_prefect_client()
    try:
        deployments = prefect.list_deployments()
        active_runs = prefect.list_active_flow_runs()
    except PrefectError as exc:
        return {}, str(exc)
    dep_map = {d["id"]: d.get("name", "") for d in deployments if "id" in d}
    return index_active_runs_by_ffid(active_runs, dep_map), None


def _load_ffid_rows(site: str | None, query: str) -> dict[str, Any]:
    """Fetch fullframe summaries + active Prefect runs for the FFID table."""
    catalogue = integrations.default_catalogue_client()
    errors: list[str] = []
    summaries: list[dict[str, Any]] = []
    try:
        summaries = catalogue.list_fullframe_summaries(site=site or None)
    except CatalogueError as exc:
        errors.append(str(exc))

    active_by_ffid, prefect_err = _active_runs_by_ffid()
    if prefect_err:
        errors.append(prefect_err)

    sites = sorted({s["site"] for s in summaries if s.get("site")})
    q = query.strip().lower()
    rows = []
    for s in summaries:
        if q and q not in s["ffid"].lower() and q not in s.get("sample", "").lower():
            continue
        pips = build_stage_pips(s, active_by_ffid.get(s["ffid"]))
        rows.append({"summary": s, "pips": pips, "active": active_by_ffid.get(s["ffid"], {})})

    return {
        "ffid_rows": rows,
        "sites": sites,
        "selected_site": site or "",
        "query": query,
        "errors": errors,
    }


# --- Overview & Canonical Browsing -------------------------------------------


def home(request):
    context = _base_context(request, nav_section="home", workspace="overview")
    context["page"] = {
        "user": context["user_info"],
        "prefect_ui_url": context["prefect_ui_url"],
    }
    return render(request, "webapp/home.html", context)


def browse_fullframes(request):
    context = _base_context(request, nav_section="browse_fullframes", workspace="canonical")
    site = request.GET.get("site", "").strip()
    query = request.GET.get("q", "").strip()
    table_data = _load_ffid_rows(site or None, query)
    context.update(table_data)
    return render(request, "webapp/browse_fullframes.html", context)


def browse_rois(request):
    context = _base_context(request, nav_section="browse_rois", workspace="canonical")
    context.update(
        {
            "heading": "Canonical ROIs",
            "lead": (
                "Clean scientific gallery of published canonical ROI chips, masks, "
                "masked cutouts, and heightmaps — separated from drafts and pipeline state."
            ),
            "planned": [
                "Browse and filter canonical ROIs by site, sample, class label, and status.",
                "Compare chip, mask, masked cutout, and heightmap side by side.",
                "Jump to object provenance only when you need to inspect lineage or past marks.",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


# --- FFID Management List & Inbox Adoption Wizard ----------------------------


def ffid_list(request):
    context = _base_context(request, nav_section="ffid_list", workspace="pipeline")
    site = request.GET.get("site", "").strip()
    query = request.GET.get("q", "").strip()

    inbox_candidates = []
    inbox_error = None
    storage = integrations.default_storage_client()
    try:
        objects = storage.list_keys(settings.ICHTHYOFLOW_S3_INBOX_PREFIX)
        inbox_candidates = pair_inbox_objects(objects, settings.ICHTHYOFLOW_S3_INBOX_PREFIX)
    except StorageError as exc:
        inbox_error = str(exc)

    context.update(_load_ffid_rows(site or None, query))
    context["inbox_candidates"] = inbox_candidates
    context["inbox_error"] = inbox_error
    context["inbox_prefix"] = settings.ICHTHYOFLOW_S3_INBOX_PREFIX
    return render(request, "webapp/ffid_list.html", context)


def ffid_table_partial(request):
    """HTMX partial refreshing registered FFIDs and their live stage pips."""
    site = request.GET.get("site", "").strip()
    query = request.GET.get("q", "").strip()
    data = _load_ffid_rows(site or None, query)
    return render(request, "webapp/_ffid_table.html", data)


def inbox_adopt_modal(request):
    """GET: prefilled adoption wizard modal. POST: write YAML config & launch ingest-inbox."""
    raw_image_key = (
        request.GET.get("raw_image_key") or request.POST.get("raw_image_key") or ""
    ).strip()
    raw_heightmap_key = (
        request.GET.get("raw_heightmap_key") or request.POST.get("raw_heightmap_key") or ""
    ).strip()
    rel_stem = (request.GET.get("rel_stem") or request.POST.get("rel_stem") or "").strip()

    if not raw_image_key:
        return HttpResponse(
            "<div class='modal-body text-danger'>Missing raw_image_key.</div>", status=400
        )

    catalogue = integrations.default_catalogue_client()
    instruments: list[dict[str, Any]] = []
    instruments_error = None
    try:
        instruments = catalogue.list_instruments()
    except CatalogueError as exc:
        instruments_error = str(exc)

    filename = PurePosixPath(raw_image_key).name
    stem = PurePosixPath(raw_image_key).stem
    guess = parse_ffid_guess(stem)

    inbox_prefix = settings.ICHTHYOFLOW_S3_INBOX_PREFIX
    if inbox_prefix and not inbox_prefix.endswith("/"):
        inbox_prefix = f"{inbox_prefix}/"
    config_key = f"{inbox_prefix}{rel_stem or stem}{CONFIG_FILENAME_SUFFIX}"

    if request.method == "POST":
        ffid = request.POST.get("ffid", "").strip()
        instrument_id = request.POST.get("instrument_id", "").strip()
        site = request.POST.get("site", "").strip() or None
        ssid = request.POST.get("ssid", "").strip() or None
        zoom = request.POST.get("zoom", "").strip() or None
        fa_raw = request.POST.get("focus_area", "").strip()
        px_raw = request.POST.get("pixel_size_um", "").strip()
        slide_id = request.POST.get("slide_id", "").strip() or None
        notes = request.POST.get("notes", "").strip() or None

        form_errors: list[str] = []
        if not ffid:
            form_errors.append("FFID is required.")
        if not instrument_id:
            form_errors.append("Instrument is required.")

        focus_area: int | None = None
        if fa_raw:
            try:
                focus_area = int(fa_raw)
            except ValueError:
                form_errors.append("Focus area must be a positive integer.")

        pixel_size_um: float | None = None
        if px_raw:
            try:
                pixel_size_um = float(px_raw)
            except ValueError:
                form_errors.append("Pixel size (µm) must be a number.")

        if not form_errors:
            yaml_bytes = dump_ingest_config_yaml(
                raw_image_key=raw_image_key,
                raw_heightmap_key=raw_heightmap_key or None,
                ffid=ffid,
                site=site,
                ssid=ssid,
                zoom=zoom,
                focus_area=focus_area,
                instrument_id=instrument_id,
                pixel_size_um=pixel_size_um,
                slide_id=slide_id,
                ff_original_file=filename,
                notes=notes,
            )
            try:
                storage = integrations.default_storage_client()
                storage.put_bytes(config_key, yaml_bytes, content_type="application/yaml")

                prefect = integrations.default_prefect_client()
                deployment = prefect.get_deployment_by_name("ingest-inbox")
                if deployment is None:
                    form_errors.append(
                        "Wrote ingest config to S3, but Prefect deployment "
                        "'ingest-inbox' was not found."
                    )
                else:
                    run = prefect.create_flow_run(
                        deployment["id"], parameters={"config_key": config_key}
                    )
                    return render(
                        request,
                        "webapp/_modal_launched.html",
                        {
                            "title": f"Ingest launched for {ffid}",
                            "deployment_name": "ingest-inbox",
                            "run": run,
                            "detail": f"Wrote {config_key} and queued ingest-inbox.",
                            "prefect_ui_url": settings.PREFECT_UI_URL.rstrip("/")
                            if settings.PREFECT_UI_URL
                            else "",
                        },
                    )
            except (StorageError, PrefectError) as exc:
                form_errors.append(str(exc))

        return render(
            request,
            "webapp/_inbox_adopt_modal.html",
            {
                "raw_image_key": raw_image_key,
                "raw_heightmap_key": raw_heightmap_key,
                "rel_stem": rel_stem,
                "config_key": config_key,
                "filename": filename,
                "instruments": instruments,
                "instruments_error": instruments_error,
                "form_errors": form_errors,
                "values": {
                    "ffid": ffid,
                    "site": site or "",
                    "ssid": ssid or "",
                    "zoom": zoom or "",
                    "focus_area": fa_raw,
                    "instrument_id": instrument_id,
                    "pixel_size_um": px_raw,
                    "slide_id": slide_id or "",
                    "notes": notes or "",
                },
            },
        )

    default_instrument = instruments[0]["instrument_id"] if len(instruments) == 1 else ""
    return render(
        request,
        "webapp/_inbox_adopt_modal.html",
        {
            "raw_image_key": raw_image_key,
            "raw_heightmap_key": raw_heightmap_key,
            "rel_stem": rel_stem,
            "config_key": config_key,
            "filename": filename,
            "guess": guess,
            "instruments": instruments,
            "instruments_error": instruments_error,
            "form_errors": [],
            "values": {
                "ffid": guess.ffid or "",
                "site": guess.site or "",
                "ssid": guess.ssid or "",
                "zoom": guess.zoom or "",
                "focus_area": str(guess.focus_area) if guess.focus_area is not None else "",
                "instrument_id": default_instrument,
                "pixel_size_um": "",
                "slide_id": "",
                "notes": "",
            },
        },
    )


# --- FFID Detail, Batch Detail & Object/ROI Detail ---------------------------


def ffid_detail(request, ffid: str):
    context = _base_context(request, nav_section="ffid_list", workspace="pipeline")
    view_mode = request.GET.get("view", "chrono")
    if view_mode not in {"chrono", "grouped"}:
        view_mode = "chrono"

    catalogue = integrations.default_catalogue_client()
    errors: list[str] = []
    ff = None
    roi_rows: list[dict[str, Any]] = []
    mask_rows: list[dict[str, Any]] = []
    pub_rows: list[dict[str, Any]] = []

    try:
        ff = catalogue.get_fullframe(ffid)
    except CatalogueError as exc:
        errors.append(str(exc))

    if ff is None and not errors:
        raise Http404(f"Fullframe {ffid!r} not found in ichthyolith-db.")

    if ff is not None:
        for kind, target in (
            ("roi_state", roi_rows),
            ("mask_state", mask_rows),
            ("canonical_publication", pub_rows),
        ):
            try:
                target.extend(catalogue.index_rows(kind, ffid=ffid))
            except CatalogueError as exc:
                errors.append(f"{kind}: {exc}")

    active_by_ffid, prefect_err = _active_runs_by_ffid()
    if prefect_err:
        errors.append(prefect_err)
    active_stages = active_by_ffid.get(ffid, {})

    batches = group_rows_into_batches(
        {
            "roi_state": roi_rows,
            "mask_state": mask_rows,
            "canonical_publication": pub_rows,
        }
    )
    batches_by_kind: list[tuple[str, str, list[Any]]] = []
    grouped_map: dict[str, list[Any]] = defaultdict(list)
    for b in batches:
        grouped_map[b.kind].append(b)
    for kind in ("roi_state", "mask_state", "canonical_publication"):
        if grouped_map[kind]:
            batches_by_kind.append((kind, KIND_LABELS[kind], grouped_map[kind]))

    annotated_key = None
    if ff is not None:
        root_prefix = settings.ICHTHYOFLOW_S3_ROOT_PREFIX.rstrip("/")
        annotated_key = f"{root_prefix}/fullframe_annotated/{ff['site']}/{ff['ffid']}.annotated.jpg"

    # Use current active state for recommendations and entity counts, while
    # keeping full history (`roi_rows`, `mask_rows`, `pub_rows`) for the timeline.
    current_rois = resolve_current_rois(roi_rows)
    active_entity_ids = {r["entity_id"] for r in current_rois}
    current_masks = resolve_current_masks(mask_rows, active_entity_ids)
    current_pubs = resolve_current_publications(pub_rows, active_entity_ids)

    context.update(
        {
            "ffid": ffid,
            "ff": ff,
            "errors": errors,
            "view_mode": view_mode,
            "batches": batches,
            "batches_by_kind": batches_by_kind,
            "next_flow": suggest_next_flow(
                current_rois, current_masks, current_pubs, active_stages
            ),
            "active_stages": active_stages,
            "launchable_flows": [
                FLOW_SPECS["detect-rois"],
                FLOW_SPECS["segment-rois"],
                FLOW_SPECS["render-fullframe-annotated"],
            ],
            "annotated_key": annotated_key,
            "roi_count": len(current_rois),
            "mask_count": len({r["entity_id"] for r in current_masks}),
            "pub_count": len(current_pubs),
        }
    )
    return render(request, "webapp/ffid_detail.html", context)


def batch_detail(request, ffid: str, kind: str, batch_key: str):
    if kind not in KIND_LABELS:
        raise Http404(f"Unknown record kind {kind!r}.")
    context = _base_context(request, nav_section="ffid_list", workspace="pipeline")
    catalogue = integrations.default_catalogue_client()
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    try:
        rows = catalogue.index_rows(kind, ffid=ffid)
    except CatalogueError as exc:
        errors.append(str(exc))

    batches = group_rows_into_batches({kind: rows})
    batch = next((b for b in batches if b.batch_key == batch_key), None)
    if batch is None and not errors:
        raise Http404(f"Batch {batch_key!r} not found on {ffid}.")

    context.update(
        {
            "ffid": ffid,
            "kind": kind,
            "kind_label": KIND_LABELS[kind],
            "batch": batch,
            "errors": errors,
        }
    )
    return render(request, "webapp/batch_detail.html", context)


def object_detail(request, entity_id: str):
    context = _base_context(request, nav_section="ffid_list", workspace="pipeline")
    catalogue = integrations.default_catalogue_client()
    errors: list[str] = []
    timeline: list[dict[str, Any]] = []
    ffid: str | None = None
    objid: str | None = None

    for kind in ("roi_state", "mask_state", "canonical_publication"):
        try:
            rows = catalogue.index_rows(kind, entity_id=entity_id)
        except CatalogueError as exc:
            errors.append(f"{kind}: {exc}")
            continue
        for r in rows:
            ffid = ffid or r.get("ffid")
            objid = objid or r.get("objid")
            timeline.append(
                {
                    "kind": kind,
                    "kind_label": KIND_LABELS[kind],
                    "recorded_at": r.get("recorded_at", ""),
                    "revision_id": r.get("revision_id", ""),
                    "batch_id": r.get("batch_id"),
                    "producer_kind": r.get("producer_kind", ""),
                    "producer_id": r.get("producer_id", ""),
                    "data_hash": r.get("data_hash", ""),
                    "mark": r.get("roi_mark")
                    if kind == "roi_state"
                    else r.get("roi_mask_mark")
                    if kind == "mask_state"
                    else r.get("publication_mark"),
                    "summary": _event_summary(kind, r),
                    "row": r,
                }
            )

    timeline.sort(
        key=lambda e: (str(e["recorded_at"]), e["kind"], str(e["revision_id"])),
        reverse=True,
    )
    context.update(
        {
            "entity_id": entity_id,
            "ffid": ffid,
            "objid": objid,
            "timeline": timeline,
            "errors": errors,
        }
    )
    return render(request, "webapp/object_detail.html", context)


def _event_summary(kind: str, row: dict[str, Any]) -> str:
    if kind == "roi_state":
        action = row.get("action") or "state"
        cls = row.get("roi_class") or ""
        conf = row.get("confidence")
        conf_str = f" (conf {conf:.2f})" if isinstance(conf, (int, float)) else ""
        return f"{action} · {cls}{conf_str}"
    if kind == "mask_state":
        status = row.get("review_status") or "inferred"
        sha = str(row.get("mask_sha256") or "")[:8]
        return f"{status} · mask {sha}"
    if kind == "canonical_publication":
        mode = row.get("margin_mode") or ""
        margin = row.get("margin")
        return f"published · {mode} ({margin})"
    return ""


def provenance_envelope_modal(request, entity_id: str):
    """HTMX modal partial showing the full Improv provenance envelope."""
    kind = request.GET.get("kind") or None
    data_hash = request.GET.get("data_hash") or None
    catalogue = integrations.default_catalogue_client()
    envelopes = []
    error = None
    try:
        envelopes = catalogue.provenance(entity_id, kind=kind, data_hash=data_hash)
    except CatalogueError as exc:
        error = str(exc)

    formatted = [
        {
            "kind": env.get("kind"),
            "source": env.get("source"),
            "timestamp": env.get("timestamp"),
            "data_hash": env.get("data_hash"),
            "pretty_json": json.dumps(env, indent=2, sort_keys=True),
        }
        for env in envelopes
    ]
    return render(
        request,
        "webapp/_provenance_modal.html",
        {
            "entity_id": entity_id,
            "kind": kind,
            "envelopes": formatted,
            "error": error,
        },
    )


# --- Prefect Flows & Flow Launcher Modal -------------------------------------


def flows(request):
    context = _base_context(request, nav_section="flows", workspace="pipeline")
    prefect = integrations.default_prefect_client()
    deployments: list[dict[str, Any]] = []
    recent_runs: list[dict[str, Any]] = []
    error = None
    try:
        deployments = prefect.list_deployments()
        recent_runs = prefect.list_flow_runs(limit=25)
    except PrefectError as exc:
        error = str(exc)

    dep_names = {d["id"]: d.get("name", "") for d in deployments if "id" in d}
    for r in recent_runs:
        r["deployment_name"] = dep_names.get(r.get("deployment_id") or "", "—")
        r["state_name"] = (r.get("state") or {}).get("name") or r.get("state_type", "Unknown")

    context.update(
        {
            "deployments": [d for d in deployments if d.get("name") != "prepare-inbox-ingest"],
            "recent_runs": recent_runs,
            "error": error,
        }
    )
    return render(request, "webapp/flows.html", context)


def flow_launch_modal(request, deployment_name: str):
    """GET: prefilled flow launch modal with locked target key & model dropdown. POST: launch."""
    spec = FLOW_SPECS.get(deployment_name)
    if spec is None:
        return HttpResponse(
            f"<div class='modal-body text-danger'>Unknown launchable flow: {deployment_name}</div>",
            status=404,
        )

    ffid = (request.GET.get("ffid") or request.POST.get("ffid") or "").strip()
    catalogue = integrations.default_catalogue_client()
    models: list[dict[str, Any]] = []
    models_error = None
    if spec.model_task:
        try:
            models = catalogue.list_models(task=spec.model_task, include_retired=False)
        except CatalogueError as exc:
            models_error = str(exc)

    if request.method == "POST":
        form_errors: list[str] = []
        if not ffid:
            form_errors.append("FFID is required.")

        params: dict[str, Any] = {"ffid": ffid}
        if spec.model_task:
            model_sha = request.POST.get("model_sha256", "").strip()
            if not model_sha:
                form_errors.append(f"Please select a registered {spec.model_task} model.")
            else:
                matched = next((m for m in models if m.get("sha256") == model_sha), None)
                if matched is None:
                    form_errors.append("Selected model was not found in ichthyolith-db.")
                else:
                    params["model_ref"] = {
                        "name": matched["name"],
                        "sha256": matched["sha256"],
                    }

        for key, default_val in spec.default_params.items():
            if isinstance(default_val, bool):
                params[key] = request.POST.get(key) in {"on", "true", "1"}
            elif isinstance(default_val, int):
                raw = request.POST.get(key, str(default_val)).strip()
                try:
                    params[key] = int(raw)
                except ValueError:
                    form_errors.append(f"{key} must be an integer.")
            elif isinstance(default_val, float):
                raw = request.POST.get(key, str(default_val)).strip()
                try:
                    params[key] = float(raw)
                except ValueError:
                    form_errors.append(f"{key} must be a number.")
            else:
                raw = request.POST.get(key, str(default_val)).strip()
                # Omit blank optional string fields (e.g. device, sam2_config) so Prefect uses None.
                if raw:
                    params[key] = raw

        if not form_errors:
            try:
                prefect = integrations.default_prefect_client()
                deployment = prefect.get_deployment_by_name(deployment_name)
                if deployment is None:
                    form_errors.append(
                        f"Prefect deployment '{deployment_name}' is not registered yet."
                    )
                else:
                    run = prefect.create_flow_run(deployment["id"], parameters=params)
                    return render(
                        request,
                        "webapp/_modal_launched.html",
                        {
                            "title": f"Launched {spec.title}",
                            "deployment_name": deployment_name,
                            "run": run,
                            "detail": f"Target FFID: {ffid}",
                            "prefect_ui_url": settings.PREFECT_UI_URL.rstrip("/")
                            if settings.PREFECT_UI_URL
                            else "",
                        },
                    )
            except PrefectError as exc:
                form_errors.append(str(exc))

        return render(
            request,
            "webapp/_flow_launch_modal.html",
            {
                "spec": spec,
                "ffid": ffid,
                "models": models,
                "models_error": models_error,
                "param_fields": _build_param_fields(spec.default_params, request.POST),
                "selected_model": request.POST.get("model_sha256", ""),
                "form_errors": form_errors,
            },
        )

    return render(
        request,
        "webapp/_flow_launch_modal.html",
        {
            "spec": spec,
            "ffid": ffid,
            "models": models,
            "models_error": models_error,
            "param_fields": _build_param_fields(spec.default_params),
            "selected_model": models[0]["sha256"] if models else "",
            "form_errors": [],
        },
    )


def _build_param_fields(defaults: dict[str, Any], posted: Any = None) -> list[dict[str, Any]]:
    fields = []
    for name, default_val in defaults.items():
        if isinstance(default_val, bool):
            val = (posted.get(name) in {"on", "true", "1"}) if posted is not None else default_val
            fields.append({"name": name, "type": "bool", "value": val})
        elif isinstance(default_val, (int, float)):
            val = posted.get(name, default_val) if posted is not None else default_val
            fields.append({"name": name, "type": "number", "value": val})
        else:
            val = posted.get(name, default_val) if posted is not None else default_val
            fields.append({"name": name, "type": "text", "value": val})
    return fields


# --- Supporting Pages: Models & Label Studio Projects ------------------------


def models_page(request):
    context = _base_context(request, nav_section="models_page", workspace="pipeline")
    include_retired = request.GET.get("retired") == "1"
    task_filter = request.GET.get("task", "").strip()

    catalogue = integrations.default_catalogue_client()
    storage = integrations.default_storage_client()

    registered: list[dict[str, Any]] = []
    unregistered_s3: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        registered = catalogue.list_models(
            task=task_filter or None, include_retired=include_retired
        )
        all_registered_keys = {
            m["s3_key"] for m in catalogue.list_models(include_retired=True) if m.get("s3_key")
        }
    except CatalogueError as exc:
        errors.append(str(exc))
        all_registered_keys = set()

    try:
        s3_models = storage.list_keys(settings.ICHTHYOFLOW_S3_MODELS_PREFIX)
        for obj in s3_models:
            key = obj["key"]
            if key.endswith("/") or key in all_registered_keys:
                continue
            unregistered_s3.append(
                {
                    "s3_key": key,
                    "name": PurePosixPath(key).name,
                    "size": obj["size"],
                }
            )
    except StorageError as exc:
        errors.append(str(exc))

    context.update(
        {
            "registered": registered,
            "unregistered_s3": unregistered_s3,
            "include_retired": include_retired,
            "task_filter": task_filter,
            "model_tasks": [
                ("detector", "Detector (SATI)"),
                ("segmenter", "Segmenter (SAM2Plus)"),
                ("tooth_classifier", "Tooth classifier"),
                ("denticle_classifier", "Denticle classifier"),
            ],
            "models_prefix": settings.ICHTHYOFLOW_S3_MODELS_PREFIX,
            "errors": errors,
        }
    )
    return render(request, "webapp/models.html", context)


@require_POST
def register_model_action(request):
    s3_key = request.POST.get("s3_key", "").strip()
    task = request.POST.get("task", "").strip()
    framework = request.POST.get("framework", "").strip() or "pytorch"
    notes = request.POST.get("notes", "").strip() or None
    if not s3_key or not task:
        messages.error(request, "Both s3_key and task are required to register a model.")
        return redirect("models_page")
    try:
        sha256, size_bytes = integrations.default_storage_client().compute_sha256(s3_key)
        payload = {
            "name": PurePosixPath(s3_key).name,
            "sha256": sha256,
            "size_bytes": size_bytes,
            "s3_key": s3_key,
            "task": task,
            "framework": framework,
            "notes": notes,
        }
        integrations.default_catalogue_client().register_model(payload)
        messages.success(request, f"Registered model {payload['name']} ({sha256[:10]}…).")
    except (StorageError, CatalogueError) as exc:
        messages.error(request, f"Failed to register model: {exc}")
    return redirect("models_page")


@require_POST
def retire_model_action(request, sha256: str):
    try:
        rec = integrations.default_catalogue_client().retire_model(sha256)
        messages.success(request, f"Retired model {rec.get('name', sha256[:10])}.")
    except CatalogueError as exc:
        messages.error(request, f"Failed to retire model: {exc}")
    return redirect("models_page")


def labelstudio_projects(request):
    context = _base_context(request, nav_section="labelstudio_projects", workspace="pipeline")
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        project_id_raw = request.POST.get("project_id", "").strip()
        base_url = request.POST.get("base_url", "").strip()
        flow_kind = request.POST.get("flow_kind", "").strip()
        is_default = request.POST.get("is_default") in {"on", "true", "1"}
        notes = request.POST.get("notes", "").strip()
        if not name or not project_id_raw or not base_url or not flow_kind:
            messages.error(request, "Name, project ID, base URL, and flow kind are required.")
        else:
            try:
                project_id = int(project_id_raw)
                if is_default:
                    LabelStudioProject.objects.filter(flow_kind=flow_kind).update(is_default=False)
                LabelStudioProject.objects.create(
                    name=name,
                    project_id=project_id,
                    base_url=base_url,
                    flow_kind=flow_kind,
                    is_default=is_default,
                    notes=notes,
                )
                messages.success(request, f"Added Label Studio project {name} (#{project_id}).")
                return redirect("labelstudio_projects")
            except Exception as exc:
                messages.error(request, f"Could not save project: {exc}")

    context.update(
        {
            "projects": LabelStudioProject.objects.all(),
            "flow_kinds": LabelStudioProject.FlowKind.choices,
        }
    )
    return render(request, "webapp/labelstudio.html", context)


@require_POST
def labelstudio_project_delete(request, pk: int):
    proj = get_object_or_404(LabelStudioProject, pk=pk)
    proj.delete()
    messages.success(request, f"Removed Label Studio project {proj.name}.")
    return redirect("labelstudio_projects")


# --- Same-origin S3 Media Proxy ----------------------------------------------


def s3_media_proxy(request, s3_key: str):
    """Stream imagery under `ICHTHYOFLOW_S3_ROOT_PREFIX` over same-origin HTTP."""
    root = settings.ICHTHYOFLOW_S3_ROOT_PREFIX.rstrip("/") + "/"
    if not s3_key.startswith(root) or ".." in s3_key.split("/"):
        return HttpResponse("Forbidden key", status=403)
    try:
        body, content_type = integrations.default_storage_client().get_object_bytes(s3_key)
    except StorageError:
        raise Http404("Image not found") from None
    resp = HttpResponse(body, content_type=content_type)
    resp["Cache-Control"] = "private, max-age=60"
    return resp


@login_required
def me(request):
    context = _base_context(request, nav_section="me", workspace="account")
    return render(request, "webapp/me.html", context)
