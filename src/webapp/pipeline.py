"""Pipeline status pips, batch grouping, next-flow suggestions, and flow specs."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StagePip:
    stage: str
    label: str
    state: str  # "complete" | "draft" | "active" | "none"
    tooltip: str


@dataclass(frozen=True)
class BatchSummary:
    batch_key: str
    kind: str  # "roi_state" | "mask_state" | "canonical_publication"
    kind_label: str
    producer_kind: str
    producer_id: str
    status: str  # "verified" | "draft" | "published" | "mixed"
    item_count: int
    recorded_at: str
    model_name: str | None
    model_sha256: str | None
    inference_parameter_hash: str | None
    prefect_flow_run_id: str | None
    rows: list[dict[str, Any]]


@dataclass(frozen=True)
class NextFlowHint:
    deployment_name: str
    button_label: str
    reason: str
    available: bool = True


@dataclass(frozen=True)
class FlowLaunchSpec:
    deployment_name: str
    title: str
    description: str
    model_task: str | None  # "detector" | "segmenter" | None
    work_pool: str
    default_params: dict[str, Any]
    implemented: bool = True


FLOW_SPECS: dict[str, FlowLaunchSpec] = {
    "detect-rois": FlowLaunchSpec(
        deployment_name="detect-rois",
        title="Detect ROIs (SATI)",
        description="Run tiled SATI object detection on this fullframe.",
        model_task="detector",
        work_pool="gpu-sati",
        default_params={
            "auto_verify": False,
            "batch_size": 16,
            "device": "",
            "render_annotated": True,
        },
    ),
    "segment-rois": FlowLaunchSpec(
        deployment_name="segment-rois",
        title="Segment ROIs (SAM2Plus)",
        description="Run SAM2Plus mask segmentation on this fullframe's current ROIs.",
        model_task="segmenter",
        work_pool="gpu-sam2plus",
        default_params={
            "auto_verify": False,
            "sam2_config": "",
            "device": "",
            "render_annotated": True,
        },
    ),
    "render-fullframe-annotated": FlowLaunchSpec(
        deployment_name="render-fullframe-annotated",
        title="Render Annotated Fullframe",
        description="Regenerate fullframe_annotated JPEG from the current catalogue state.",
        model_task=None,
        work_pool="cpu",
        default_params={},
    ),
    "import-catalogue-rois": FlowLaunchSpec(
        deployment_name="import-catalogue-rois",
        title="Import Catalogue ROIs",
        description="Import validated ROIs from an interim rois.csv file.",
        model_task=None,
        work_pool="cpu",
        default_params={"rois_csv": ""},
    ),
}

# Active flow deployment name -> stage key affected.
_DEPLOYMENT_TO_STAGE: dict[str, str] = {
    "ingest-inbox": "ingest",
    "ingest-fullframe": "ingest",
    "detect-rois": "roi",
    "import-catalogue-rois": "roi",
    "segment-rois": "mask",
    "publish-canonical": "canonical",
}

KIND_LABELS: dict[str, str] = {
    "roi_state": "ROI Detection",
    "mask_state": "Mask Segmentation",
    "canonical_publication": "Canonical Publication",
}


def index_active_runs_by_ffid(
    active_runs: list[dict[str, Any]], deployments_by_id: dict[str, str]
) -> dict[str, dict[str, dict[str, Any]]]:
    """Map `ffid -> stage -> run dict` for currently active Prefect flow runs."""
    result: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for run in active_runs:
        params = run.get("parameters") or {}
        ffid = params.get("ffid") or (params.get("request") or {}).get("ffid")
        if not ffid:
            continue
        dep_name = deployments_by_id.get(run.get("deployment_id") or "", "")
        stage = _DEPLOYMENT_TO_STAGE.get(dep_name)
        if stage:
            result[ffid][stage] = {
                "id": run.get("id", ""),
                "name": run.get("name", ""),
                "deployment": dep_name,
                "state_name": (run.get("state") or {}).get("name") or run.get("state_type", ""),
            }
    return result


def build_stage_pips(
    summary: dict[str, Any], active_stages: dict[str, dict[str, Any]] | None = None
) -> list[StagePip]:
    """Build the 4 hoverable pipeline-stage pips for one fullframe summary."""
    active = active_stages or {}
    pips: list[StagePip] = []

    # 1. Ingest
    if "ingest" in active:
        run = active["ingest"]
        pips.append(
            StagePip(
                "ingest",
                "Ingest",
                "active",
                f"Ingest running: {run['name']} ({run['state_name']})",
            )
        )
    else:
        hm = "with heightmap" if summary.get("has_heightmap") else "no heightmap"
        pips.append(
            StagePip(
                "ingest",
                "Ingest",
                "complete",
                f"Registered fullframe ({summary.get('instrument_id', '?')}, {hm})",
            )
        )

    # 2. ROI detection / validation
    drafts = int(summary.get("roi_draft_count", 0))
    validated = int(summary.get("roi_validated_count", 0))
    if "roi" in active:
        run = active["roi"]
        pips.append(
            StagePip(
                "roi",
                "ROIs",
                "active",
                f"ROI flow active: {run['deployment']} ({run['name']})",
            )
        )
    elif drafts > 0:
        pips.append(
            StagePip(
                "roi",
                "ROIs",
                "draft",
                f"ROIs (DRAFT): {drafts} draft(s), {validated} validated ROI(s)",
            )
        )
    elif validated > 0:
        pips.append(
            StagePip("roi", "ROIs", "complete", f"ROIs complete: {validated} validated ROI(s)")
        )
    else:
        pips.append(StagePip("roi", "ROIs", "none", "ROIs: not run yet"))

    # 3. Mask segmentation
    m_inf = int(summary.get("mask_inferred_count", 0))
    m_ver = int(summary.get("mask_verified_count", 0))
    if "mask" in active:
        run = active["mask"]
        pips.append(
            StagePip(
                "mask", "Masks", "active", f"Mask flow active: {run['deployment']} ({run['name']})"
            )
        )
    elif m_inf > 0:
        pips.append(
            StagePip(
                "mask",
                "Masks",
                "draft",
                f"Masks (DRAFT): {m_inf} inferred, {m_ver} verified",
            )
        )
    elif m_ver > 0:
        pips.append(
            StagePip("mask", "Masks", "complete", f"Masks complete: {m_ver} verified mask(s)")
        )
    else:
        pips.append(StagePip("mask", "Masks", "none", "Masks: not run yet"))

    # 4. Canonical publication
    canon = int(summary.get("canonical_count", 0))
    if "canonical" in active:
        run = active["canonical"]
        pips.append(
            StagePip(
                "canonical",
                "Canonical",
                "active",
                f"Canonical publish active: {run['name']}",
            )
        )
    elif canon > 0:
        pips.append(
            StagePip(
                "canonical",
                "Canonical",
                "complete",
                f"Canonical published: {canon} ROI(s)",
            )
        )
    else:
        pips.append(StagePip("canonical", "Canonical", "none", "Canonical products: not published"))

    return pips


INACTIVE_ROI_ACTIONS = frozenset({"deleted", "retired"})


def _winning_row(rows: list[dict[str, Any]], mark_field: str) -> dict[str, Any] | None:
    """Mirror `ichthyolith_db.dedup.current_of`: human outranks inference, highest mark wins."""
    if not rows:
        return None
    human = [r for r in rows if r.get("producer_kind") == "human"]
    pool = human or rows
    return max(
        pool,
        key=lambda r: (
            int(r.get(mark_field) or 0),
            str(r.get("recorded_at") or ""),
            str(r.get("revision_id") or ""),
        ),
    )


def resolve_current_rois(roi_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve currently active `roi_state` rows (excluding deleted/retired winners)."""
    by_entity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in roi_rows:
        by_entity[row["entity_id"]].append(row)
    active: list[dict[str, Any]] = []
    for group in by_entity.values():
        winner = _winning_row(group, "roi_mark")
        if winner is not None and winner.get("action") not in INACTIVE_ROI_ACTIONS:
            active.append(winner)
    return active


def resolve_current_masks(
    mask_rows: list[dict[str, Any]], active_entity_ids: set[str]
) -> list[dict[str, Any]]:
    """Resolve current `mask_state` rows per `(entity_id, objid)` for active ROIs only."""
    by_pair: dict[tuple[str, str | None], list[dict[str, Any]]] = defaultdict(list)
    for row in mask_rows:
        if row["entity_id"] in active_entity_ids:
            by_pair[(row["entity_id"], row.get("objid"))].append(row)
    out: list[dict[str, Any]] = []
    for group in by_pair.values():
        winner = _winning_row(group, "roi_mask_mark")
        if winner is not None:
            out.append(winner)
    return out


def resolve_current_publications(
    pub_rows: list[dict[str, Any]], active_entity_ids: set[str]
) -> list[dict[str, Any]]:
    """Resolve current `canonical_publication` rows per active entity."""
    by_entity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in pub_rows:
        if row["entity_id"] in active_entity_ids:
            by_entity[row["entity_id"]].append(row)
    out: list[dict[str, Any]] = []
    for group in by_entity.values():
        winner = _winning_row(group, "publication_mark")
        if winner is not None:
            out.append(winner)
    return out


def suggest_next_flow(
    current_rois: list[dict[str, Any]],
    current_masks: list[dict[str, Any]],
    current_pubs: list[dict[str, Any]],
    active_stages: dict[str, dict[str, Any]] | None = None,
) -> NextFlowHint | None:
    """Suggest the next logical flow from current active state (not deactivated history)."""
    active = active_stages or {}
    if active:
        return None
    if not current_rois:
        return NextFlowHint(
            deployment_name="detect-rois",
            button_label="Start ROI Detection (SATI)",
            reason="No active ROI detections recorded for this fullframe.",
        )
    if not current_masks:
        return NextFlowHint(
            deployment_name="segment-rois",
            button_label="Start Mask Segmentation (SAM2Plus)",
            reason="Active ROIs are present, but mask segmentation has not run yet.",
        )
    if not current_pubs:
        has_validated = any(r.get("roiid") is not None for r in current_rois)
        if has_validated:
            return NextFlowHint(
                deployment_name="publish-canonical",
                button_label="Publish Canonical ROIs (coming soon)",
                reason="Validated ROIs are ready for canonical publication.",
                available=False,
            )
    return None


def batch_key_for_row(kind: str, row: dict[str, Any]) -> str:
    """Derive a stable batch key: prefer `batch_id`, then `prefect_flow_run_id`, then producer."""
    if row.get("batch_id"):
        return str(row["batch_id"])
    if row.get("prefect_flow_run_id"):
        return f"run:{row['prefect_flow_run_id']}"
    ts = str(row.get("recorded_at") or "")[:19]
    return f"{kind}:{row.get('producer_id', 'unknown')}:{ts}"


def _batch_status(kind: str, rows: list[dict[str, Any]]) -> str:
    if kind == "canonical_publication":
        return "published"
    if kind == "roi_state":
        has_draft = any(r.get("roiid") is None for r in rows)
        has_human = any(r.get("producer_kind") == "human" for r in rows)
        if has_human and not has_draft:
            return "verified"
        if has_draft:
            return "draft"
        return "verified"
    if kind == "mask_state":
        statuses = {r.get("review_status") for r in rows}
        if statuses == {"verified"}:
            return "verified"
        if statuses == {"inferred"}:
            return "draft"
        return "mixed"
    return "draft"


def group_rows_into_batches(
    rows_by_kind: dict[str, list[dict[str, Any]]],
) -> list[BatchSummary]:
    """Group index rows across kinds into FFID-level batches, sorted newest first."""
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kind, rows in rows_by_kind.items():
        for row in rows:
            key = batch_key_for_row(kind, row)
            buckets[(kind, key)].append(row)

    batches: list[BatchSummary] = []
    for (kind, key), items in buckets.items():
        items_sorted = sorted(
            items,
            key=lambda r: (str(r.get("entity_id") or ""), str(r.get("revision_id") or "")),
        )
        newest = max(items_sorted, key=lambda r: str(r.get("recorded_at") or ""))
        batches.append(
            BatchSummary(
                batch_key=key,
                kind=kind,
                kind_label=KIND_LABELS.get(kind, kind),
                producer_kind=str(newest.get("producer_kind") or ""),
                producer_id=str(newest.get("producer_id") or ""),
                status=_batch_status(kind, items_sorted),
                item_count=len(items_sorted),
                recorded_at=str(newest.get("recorded_at") or ""),
                model_name=newest.get("model_name"),
                model_sha256=newest.get("model_sha256"),
                inference_parameter_hash=newest.get("inference_parameter_hash"),
                prefect_flow_run_id=newest.get("prefect_flow_run_id"),
                rows=items_sorted,
            )
        )

    batches.sort(key=lambda b: (b.recorded_at, b.kind, b.batch_key), reverse=True)
    return batches
