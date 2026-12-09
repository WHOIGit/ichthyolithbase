import pytest

from conftest import SAMPLE_FFID, SAMPLE_MODEL_SHA, SAMPLE_ROIID
from webapp.models import LabelStudioProject


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/browse/",
        "/rois/",
        "/ffids/",
        "/ffids/table/",
        f"/ffids/{SAMPLE_FFID}/",
        f"/ffids/{SAMPLE_FFID}/?view=grouped",
        f"/ffids/{SAMPLE_FFID}/batches/roi_state/sati-001/",
        f"/objects/{SAMPLE_ROIID}/",
        "/flows/",
        "/models/",
        "/labelstudio/",
        "/login/",
    ],
)
def test_pages_render_ok(client, path):
    resp = client.get(path)
    assert resp.status_code == 200


@pytest.mark.django_db
def test_me_requires_login(client):
    resp = client.get("/me/")
    assert resp.status_code == 302
    assert resp["Location"].startswith("/login/")


@pytest.mark.django_db
def test_inbox_adopt_prefills_then_submits_directly(client, fake_upstream):
    raw_key = "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.tif"
    hm_key = "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.csv"

    initial_objects = dict(fake_upstream.storage_objects)
    get_resp = client.get(
        "/inbox/adopt/",
        {"raw_image_key": raw_key, "raw_heightmap_key": hm_key},
    )
    assert get_resp.status_code == 200
    assert "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200" in get_resp.text

    assert fake_upstream.storage_objects == initial_objects
    assert not fake_upstream.prefect_runs_created

    post_resp = client.post(
        "/inbox/adopt/",
        {
            "raw_image_key": raw_key,
            "raw_heightmap_key": hm_key,
            "ffid": "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200",
            "site": "ODP-886",
            "ssid": "106__ODP-886__C_7H_5W_68-70cm__N1of1",
            "zoom": "Z200",
            "instrument_id": "whoi_keyence",
        },
    )
    assert post_resp.status_code == 200
    assert "Ingest launched" in post_resp.text

    assert fake_upstream.storage_objects == initial_objects
    assert len(fake_upstream.prefect_runs_created) == 1
    submitted = fake_upstream.prefect_runs_created[0][1]["parameters"]["request"]
    assert submitted["ffid"] == "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200"
    assert submitted["instrument_id"] == "whoi_keyence"
    assert submitted["raw_image_key"] == raw_key
    assert submitted["raw_heightmap_key"] == hm_key


@pytest.mark.django_db
def test_flow_launch_modal_populates_models_and_launches(client, fake_upstream):
    resp = client.get("/flows/launch/detect-rois/", {"ffid": SAMPLE_FFID})
    assert resp.status_code == 200
    assert "yolo26s.pt" in resp.text

    post_resp = client.post(
        "/flows/launch/detect-rois/",
        {
            "ffid": SAMPLE_FFID,
            "model_sha256": SAMPLE_MODEL_SHA,
            "batch_size": "8",
            "device": "",
            "render_annotated": "on",
        },
    )
    assert post_resp.status_code == 200
    assert "silver-shark" in post_resp.text
    assert len(fake_upstream.prefect_runs_created) == 1
    params = fake_upstream.prefect_runs_created[0][1]["parameters"]
    assert params["ffid"] == SAMPLE_FFID
    assert params["model_ref"] == {"name": "yolo26s.pt", "sha256": SAMPLE_MODEL_SHA}
    assert params["batch_size"] == 8
    assert "device" not in params


@pytest.mark.django_db
def test_provenance_modal_renders_envelope(client):
    resp = client.get(f"/provenance/envelope/{SAMPLE_ROIID}/", {"kind": "roi_state"})
    assert resp.status_code == 200
    assert "&quot;roi_class&quot;: &quot;tooth&quot;" in resp.text


@pytest.mark.django_db
def test_models_register_from_s3_and_labelstudio_crud(client, fake_upstream):
    resp = client.post(
        "/models/register/",
        {"s3_key": "models/sam2.1_hiera_large.pt", "task": "segmenter", "framework": "sam2"},
    )
    assert resp.status_code == 302
    assert any(path == "/ichthyolith/models" for path, _ in fake_upstream.catalogue_posts)

    ls_resp = client.post(
        "/labelstudio/",
        {
            "name": "ROI Review",
            "project_id": "42",
            "base_url": "http://127.0.0.1:8081",
            "flow_kind": "roi_review",
            "is_default": "on",
        },
    )
    assert ls_resp.status_code == 302
    assert LabelStudioProject.objects.filter(project_id=42, is_default=True).exists()

    # A duplicate (base_url, project_id) fails atomically without clearing the existing default.
    dup_resp = client.post(
        "/labelstudio/",
        {
            "name": "ROI Review Dup",
            "project_id": "42",
            "base_url": "http://127.0.0.1:8081",
            "flow_kind": "roi_review",
            "is_default": "on",
        },
    )
    assert dup_resp.status_code == 200
    assert "Could not save project" in dup_resp.text
    assert LabelStudioProject.objects.filter(project_id=42, is_default=True).exists()


@pytest.mark.django_db
def test_ffid_detail_uses_current_state_for_next_flow_and_keeps_history(client, fake_upstream):
    # Append a newer human deletion mark that deactivates the only ROI on SAMPLE_FFID.
    _, existing = fake_upstream.catalogue_get["/ichthyolith/index/roi_state"]
    deleted_row = {
        **existing[0],
        "revision_id": "rev-delete-00001",
        "batch_id": "cleanup-001",
        "action": "deleted",
        "roi_mark": 1,
        "recorded_at": "2026-12-03T10:00:00Z",
        "x1": None,
        "y1": None,
        "x2": None,
        "y2": None,
    }
    fake_upstream.catalogue_get["/ichthyolith/index/roi_state"] = (200, [*existing, deleted_row])

    resp = client.get(f"/ffids/{SAMPLE_FFID}/")
    assert resp.status_code == 200
    # Recommendation reflects current active state (0 ROIs -> detect-rois, not segment-rois).
    assert "Start ROI Detection (SATI)" in resp.text
    assert "Start Mask Segmentation (SAM2Plus)" not in resp.text
    assert "0 ROI(s)" in resp.text
    # Historical batches remain visible in the timeline.
    assert "sati-001" in resp.text
    assert "cleanup-001" in resp.text


@pytest.mark.django_db
def test_static_files_served_by_whitenoise_in_prod(settings, tmp_path):
    from django.core.management import call_command
    from django.test import Client

    settings.DEBUG = False
    settings.STATIC_ROOT = tmp_path / "staticfiles"
    call_command("collectstatic", "--noinput", verbosity=0)

    # Use a fresh WSGI Client so WhiteNoiseMiddleware indexes the collected STATIC_ROOT.
    resp = Client().get("/static/app/main.js")
    assert resp.status_code == 200
    assert b"initHtmx" in b"".join(resp.streaming_content)


@pytest.mark.django_db(transaction=True)
def test_home_and_ffid_list_without_csp_or_console_errors(site, fake_upstream):
    page = site.open("/")
    page.locator(".status-tile").first.wait_for()
    assert page.locator(".status-tile .badge", has_text="ok").count() == 3

    site.open("/ffids/")
    assert page.locator("text=106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.tif").is_visible()
    assert page.locator("#ffid-table-container .stage-pip").count() == 4

    # Clicking Adopt loads the HTMX wizard into the Bootstrap modal with zero CSP errors.
    page.locator("button", has_text="Adopt…").click()
    page.locator("#adopt-ffid").wait_for(state="visible")
    ffid_field = page.locator("#adopt-ffid")
    suggested = "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200"
    assert ffid_field.input_value() == suggested
    ffid_field.fill("unsaved edit")
    page.get_by_role("button", name="Cancel").click()
    ffid_field.wait_for(state="hidden")
    page.get_by_role("button", name="Adopt…").click()
    ffid_field.wait_for(state="visible")
    assert ffid_field.input_value() == suggested
    assert not fake_upstream.prefect_runs_created

    assert site.console.errors == []
    assert site.console.failed == []
