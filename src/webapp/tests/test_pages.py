import pytest


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    ["/", "/browse/", "/rois/", "/provenance/", "/flows/", "/ops/", "/login/"],
)
def test_pages_render_ok(client, path):
    resp = client.get(path)
    assert resp.status_code == 200


@pytest.mark.django_db
def test_me_requires_login(client):
    resp = client.get("/me/")
    assert resp.status_code == 302
    assert resp["Location"].startswith("/login/")


@pytest.mark.django_db(transaction=True)
def test_home_loads_status_without_csp_or_console_errors(site):
    page = site.open("/")
    page.locator(".status-tile").first.wait_for()
    assert page.locator(".status-tile .badge", has_text="ok").count() == 3
    assert site.console.errors == []
    assert site.console.failed == []
