import pytest


@pytest.mark.django_db
def test_health_endpoint(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.django_db
def test_status_endpoint(client):
    resp = client.get("/api/v1/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["catalogue"]["state"] == "ok"
    assert body["prefect"]["state"] == "ok"
    assert body["storage"]["state"] == "ok"
