"""HTTP client for the Prefect 3 server REST API."""

from __future__ import annotations

from typing import Any

import httpx
from django.conf import settings

from .catalogue import ServiceStatus


class PrefectError(Exception):
    """Raised when a Prefect API request fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class PrefectClient:
    """Thin httpx client for listing deployments, inspecting runs, and triggering flows."""

    def __init__(
        self,
        api_url: str | None = None,
        *,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.api_url = (api_url if api_url is not None else settings.PREFECT_API_URL).rstrip("/")
        self.timeout = timeout
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.api_url)

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.api_url or "http://unconfigured.invalid",
            headers={"Accept": "application/json"},
            timeout=self.timeout,
            transport=self._transport,
        )

    def _request(self, method: str, path: str, *, json_body: Any = None) -> Any:
        if not self.configured and self._transport is None:
            raise PrefectError("PREFECT_API_URL is not configured.")
        try:
            with self._client() as client:
                resp = client.request(method, path, json=json_body)
        except httpx.HTTPError as exc:
            raise PrefectError(f"Could not reach Prefect API: {exc}") from exc
        if resp.status_code >= 400:
            raise PrefectError(
                f"Prefect API returned HTTP {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code,
            )
        return resp.json()

    def health(self) -> ServiceStatus:
        if not self.configured and self._transport is None:
            return ServiceStatus("unconfigured", "PREFECT_API_URL not set")
        try:
            with self._client() as client:
                resp = client.get("/health")
            if resp.status_code == 200:
                return ServiceStatus("ok", self.api_url)
            return ServiceStatus("error", f"HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            return ServiceStatus("error", str(exc))

    def list_deployments(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return self._request("POST", "/deployments/filter", json_body={"limit": limit})

    def get_deployment_by_name(self, name: str) -> dict[str, Any] | None:
        items = self._request(
            "POST",
            "/deployments/filter",
            json_body={"deployments": {"name": {"any_": [name]}}, "limit": 5},
        )
        return items[0] if items else None

    def list_flow_runs(
        self,
        *,
        limit: int = 25,
        deployment_ids: list[str] | None = None,
        state_types: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        body: dict[str, Any] = {"limit": limit, "sort": "START_TIME_DESC"}
        if deployment_ids:
            body["deployments"] = {"id": {"any_": deployment_ids}}
        if state_types:
            body["flow_runs"] = {"state": {"type": {"any_": state_types}}}
        return self._request("POST", "/flow_runs/filter", json_body=body)

    def list_active_flow_runs(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return self.list_flow_runs(
            limit=limit,
            state_types=["SCHEDULED", "PENDING", "RUNNING"],
        )

    def create_flow_run(
        self,
        deployment_id: str,
        *,
        parameters: dict[str, Any] | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"parameters": parameters or {}}
        if name:
            body["name"] = name
        return self._request(
            "POST", f"/deployments/{deployment_id}/create_flow_run", json_body=body
        )

    def list_work_pools(self) -> list[dict[str, Any]]:
        return self._request("POST", "/work_pools/filter", json_body={})


def default_prefect_client(**kwargs: Any) -> PrefectClient:
    return PrefectClient(**kwargs)
