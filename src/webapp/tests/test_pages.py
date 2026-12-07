import pytest
import yaml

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
def test_inbox_adopt_writes_yaml_and_launches_ingest(client, fake_upstream):
    raw_key = "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.tif"
    hm_key = "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.csv"

    get_resp = client.get(
        "/inbox/adopt/",
        {"raw_image_key": raw_key, "raw_heightmap_key": hm_key},
    )
    assert get_resp.status_code == 200
    assert "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200" in get_resp.text

    post_resp = client.post(
        "/inbox/adopt/",
        {
            "raw_image_key": raw_key,
            "raw_heightmap_key": hm_key,
            "rel_stem": "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200",
            "ffid": "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200",
            "site": "ODP-886",
            "ssid": "106__ODP-886__C_7H_5W_68-70cm__N1of1",
            "zoom": "Z200",
            "instrument_id": "whoi_keyence",
        },
    )
    assert post_resp.status_code == 200
    assert "Ingest launched" in post_resp.text

    cfg_key = "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.ingest-config.yaml"
    assert cfg_key in fake_upstream.storage_objects
    parsed = yaml.safe_load(fake_upstream.storage_objects[cfg_key].decode())
    assert parsed["instrument_id"] == "whoi_keyence"
    assert parsed["raw_heightmap_key"] == hm_key
    assert len(fake_upstream.prefect_runs_created) == 1
    assert fake_upstream.prefect_runs_created[0][1]["parameters"] == {"config_key": cfg_key}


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
            "score_threshold": "0.3",
            "render_annotated": "on",
        },
    )
    assert post_resp.status_code == 200
    assert "silver-shark" in post_resp.text
    assert len(fake_upstream.prefect_runs_created) == 1
    params = fake_upstream.prefect_runs_created[0][1]["parameters"]
    assert params["ffid"] == SAMPLE_FFID
    assert params["model_name"] == "yolo26s.pt"
    assert params["score_threshold"] == 0.3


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


@pytest.mark.django_db(transaction=True)
def test_home_and_ffid_list_without_csp_or_console_errors(site):
    page = site.open("/")
    page.locator(".status-tile").first.wait_for()
    assert page.locator(".status-tile .badge", has_text="ok").count() == 3

    site.open("/ffids/")
    assert page.locator("text=106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.tif").is_visible()
    assert page.locator("#ffid-table-container .stage-pip").count() == 4

    # Clicking Adopt loads the HTMX wizard into the Bootstrap modal with zero CSP errors.
    page.locator("button", has_text="Adopt…").click()
    page.locator("#adopt-ffid").wait_for(state="visible")
    assert page.locator("#adopt-ffid").input_value() == "106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200"

    assert site.console.errors == []
    assert site.console.failed == []
