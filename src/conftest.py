"""Shared test setup: no test ever calls live ichthyolith-db, Prefect, or S3."""

import httpx
import pytest

import api.api as api_module
import integrations
from integrations.catalogue import CatalogueClient, ServiceStatus
from integrations.prefect import PrefectClient
from integrations.storage import StorageClient


class FakeUpstream:
    """In-memory stub transports for ichthyolith-db, Prefect, and S3."""

    def __init__(self):
        self.catalogue_responses: dict[str, tuple[int, object]] = {
            "/healthz": (200, {"status": "ok"}),
        }
        self.prefect_responses: dict[str, tuple[int, object]] = {
            "/health": (200, True),
        }
        self.storage_status = ServiceStatus("ok", "paleofishes @ http://fake-s3:9000")
        self.storage_keys: list[dict] = []

    def _make_transport(self, responses: dict[str, tuple[int, object]]) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            status_code, payload = responses.get(request.url.path, (404, {"detail": "not found"}))
            return httpx.Response(status_code, json=payload)

        return httpx.MockTransport(handler)

    def catalogue_client(self, **kwargs) -> CatalogueClient:
        return CatalogueClient(
            base_url="http://ichthyolith-db.test",
            token="test-token",
            transport=self._make_transport(self.catalogue_responses),
            **kwargs,
        )

    def prefect_client(self, **kwargs) -> PrefectClient:
        return PrefectClient(
            api_url="http://prefect.test/api",
            transport=self._make_transport(self.prefect_responses),
            **kwargs,
        )

    def storage_client(self, **kwargs) -> StorageClient:
        upstream = self

        class FakeStorageClient(StorageClient):
            def health(self) -> ServiceStatus:
                return upstream.storage_status

            def list_keys(self, prefix: str, *, max_keys: int = 200) -> list[dict]:
                return [k for k in upstream.storage_keys if k["key"].startswith(prefix)][:max_keys]

        return FakeStorageClient(endpoint_url="http://fake-s3:9000", bucket="paleofishes", **kwargs)


@pytest.fixture(autouse=True)
def fake_upstream(monkeypatch):
    upstream = FakeUpstream()
    monkeypatch.setattr(integrations, "default_catalogue_client", upstream.catalogue_client)
    monkeypatch.setattr(integrations, "default_prefect_client", upstream.prefect_client)
    monkeypatch.setattr(integrations, "default_storage_client", upstream.storage_client)
    monkeypatch.setattr(api_module, "default_catalogue_client", upstream.catalogue_client)
    monkeypatch.setattr(api_module, "default_prefect_client", upstream.prefect_client)
    monkeypatch.setattr(api_module, "default_storage_client", upstream.storage_client)
    return upstream
