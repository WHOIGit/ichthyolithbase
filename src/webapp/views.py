"""Web app pages for ichthyolithbase.

Pages are server-rendered Django templates using Bootstrap 5 and small Alpine.js
(CSP build) components that talk to `/api/v1` with the Django session.

Navigation intentionally separates two workspaces:
- Canonical browsing (`browse_fullframes`, `browse_rois`): published, scientific views.
- Pipeline & provenance (`provenance`, `flows`, `ops`): append-only history,
  drafts/marks, Prefect flow management, inbox staging, and ML models.
"""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from accounts.roles import Forbidden

from .roles import user_info


def forbidden(request, exc: Forbidden):
    return render(request, "webapp/forbidden.html", {"reason": str(exc)}, status=403)


def _base_context(request, *, nav_section: str, workspace: str) -> dict:
    return {
        "nav_section": nav_section,
        "workspace": workspace,
        "user_info": user_info(request.user),
        "prefect_ui_url": settings.PREFECT_UI_URL,
    }


def home(request):
    context = _base_context(request, nav_section="home", workspace="overview")
    context["page"] = {
        "user": context["user_info"],
        "prefect_ui_url": settings.PREFECT_UI_URL,
    }
    return render(request, "webapp/home.html", context)


def browse_fullframes(request):
    context = _base_context(request, nav_section="browse_fullframes", workspace="canonical")
    context.update(
        {
            "heading": "Sites & Fullframes",
            "lead": (
                "Canonical view of registered slide sections and microscope fullframes "
                "from ichthyolith-db, paired with fullframe imagery from S3."
            ),
            "planned": [
                "Filter slide sections and fullframes by site, core/hole, and zoom.",
                "Inspect annotated fullframe previews with validated ROI overlays.",
                "Drill into canonical ROI products for any fullframe or physical fossil (objid).",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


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
                "Browse and filter canonical ROIs by site, sample, class label, and publication status.",
                "Compare chip, mask, masked cutout, and heightmap side by side.",
                "Jump to full provenance only when you need to inspect lineage or past marks.",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


def provenance(request):
    context = _base_context(request, nav_section="provenance", workspace="pipeline")
    context.update(
        {
            "heading": "Provenance Explorer",
            "lead": (
                "Inspect append-only roi_state, mask_state, and canonical_publication "
                "marks, drafts, object links, and full Improv provenance envelopes."
            ),
            "planned": [
                "Trace an entity's complete mark history (inference vs human review).",
                "Inspect draft ROIs alongside validated ROIs and mask geometry hashes.",
                "View raw provenance envelopes and compare revisions over time.",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


def flows(request):
    context = _base_context(request, nav_section="flows", workspace="pipeline")
    context.update(
        {
            "heading": "Prefect Flows",
            "lead": (
                "Start and monitor ichthyoflow Prefect deployments across CPU and GPU "
                "work pools without leaving ichthyolithbase."
            ),
            "planned": [
                "List registered deployments (prepare-inbox-ingest, ingest-inbox, detect-rois, segment-rois, etc.).",
                "Launch flow runs with validated forms for common parameters (ffid, model, inbox config).",
                "Monitor recent and running flow runs, with direct deep-links to the Prefect UI.",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


def ops(request):
    context = _base_context(request, nav_section="ops", workspace="pipeline")
    context.update(
        {
            "heading": "Inbox & Models",
            "lead": (
                "Stage raw fullframes in ichthyoflow_inbox/ and inspect ML models "
                "registered in ichthyolith-db."
            ),
            "planned": [
                "Inspect pending files and generated .ingest-config.yaml files in ichthyoflow_inbox/.",
                "Review active and retired detector/segmenter/classifier models and their SHA-256 hashes.",
                "Trigger prepare-inbox-ingest or ingest-inbox runs directly from pending inbox items.",
            ],
        }
    )
    return render(request, "webapp/section_placeholder.html", context)


@login_required
def me(request):
    context = _base_context(request, nav_section="me", workspace="account")
    return render(request, "webapp/me.html", context)
