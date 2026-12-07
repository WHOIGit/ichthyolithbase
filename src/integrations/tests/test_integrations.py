import httpx
import pytest

from integrations.catalogue import CatalogueClient, CatalogueError
from integrations.prefect import PrefectClient


def test_catalogue_client_health_and_list_fullframes():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/ichthyolith/fullframes":
            assert request.headers["Authorization"] == "Bearer secret-token"
            return httpx.Response(200, json=[{"ffid": "105__ODP-886__C_7H_5W_65-68cm__N2of3_Z200"}])
        return httpx.Response(404, json={"detail": "not found"})

    client = CatalogueClient(
        base_url="http://ichthyolith-db.local",
        token="secret-token",
        transport=httpx.MockTransport(handler),
    )
    assert client.health().state == "ok"
    fullframes = client.list_fullframes(site="ODP-886")
    assert len(fullframes) == 1
    assert fullframes[0]["ffid"].startswith("105__ODP-886")


def test_catalogue_client_error_raises():
    client = CatalogueClient(
        base_url="http://ichthyolith-db.local",
        token="bad",
        transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"detail": "nope"})),
    )
    with pytest.raises(CatalogueError) as exc:
        client.list_fullframes()
    assert exc.value.status_code == 401


def test_prefect_client_deployments_and_create_run():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/health":
            return httpx.Response(200, json=True)
        if request.url.path == "/api/deployments/filter":
            return httpx.Response(200, json=[{"id": "dep-1", "name": "detect-rois"}])
        if request.url.path == "/api/deployments/dep-1/create_flow_run":
            return httpx.Response(201, json={"id": "run-1", "name": "gentle-shark"})
        return httpx.Response(404)

    client = PrefectClient(
        api_url="http://prefect.local/api",
        transport=httpx.MockTransport(handler),
    )
    assert client.health().state == "ok"
    assert client.list_deployments()[0]["name"] == "detect-rois"
    run = client.create_flow_run("dep-1", parameters={"ffid": "test"})
    assert run["id"] == "run-1"
