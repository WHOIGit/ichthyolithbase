"""HTTP client for the ichthyolith-db catalogue service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from django.conf import settings


class CatalogueError(Exception):
    """Raised when an ichthyolith-db request fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class ServiceStatus:
    state: str  # "ok" | "unconfigured" | "error"
    detail: str = ""


class CatalogueClient:
    """Thin httpx wrapper around the ichthyolith-db `/ichthyolith` REST API."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = (base_url if base_url is not None else settings.ICHTHYOLITH_DB_URL).rstrip(
            "/"
        )
        self.token = token if token is not None else settings.ICHTHYOLITH_DB_TOKEN
        self.timeout = timeout
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def _client(self) -> httpx.Client:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return httpx.Client(
            base_url=self.base_url or "http://unconfigured.invalid",
            headers=headers,
            timeout=self.timeout,
            transport=self._transport,
        )

    def _get_json(
        self, path: str, *, params: dict[str, Any] | None = None, allow_404: bool = False
    ) -> Any:
        if not self.configured and self._transport is None:
            raise CatalogueError("ICHTHYOLITH_DB_URL is not configured.")
        clean_params = {k: v for k, v in (params or {}).items() if v is not None} or None
        try:
            with self._client() as client:
                resp = client.get(path, params=clean_params)
        except httpx.HTTPError as exc:
            raise CatalogueError(f"Could not reach ichthyolith-db: {exc}") from exc
        if allow_404 and resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise CatalogueError(
                f"ichthyolith-db returned HTTP {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code,
            )
        return resp.json()

    def health(self) -> ServiceStatus:
        if not self.configured and self._transport is None:
            return ServiceStatus("unconfigured", "ICHTHYOLITH_DB_URL not set")
        try:
            with self._client() as client:
                resp = client.get("/healthz")
            if resp.status_code == 200:
                return ServiceStatus("ok", self.base_url)
            return ServiceStatus("error", f"HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            return ServiceStatus("error", str(exc))

    def list_slide_sections(
        self, *, site: str | None = None, core_hole: str | None = None
    ) -> list[dict[str, Any]]:
        return self._get_json(
            "/ichthyolith/slide-sections", params={"site": site, "core_hole": core_hole}
        )

    def list_fullframes(
        self,
        *,
        ssid: str | None = None,
        site: str | None = None,
        core_hole: str | None = None,
    ) -> list[dict[str, Any]]:
        return self._get_json(
            "/ichthyolith/fullframes",
            params={"ssid": ssid, "site": site, "core_hole": core_hole},
        )

    def get_fullframe(self, ffid: str) -> dict[str, Any] | None:
        return self._get_json(f"/ichthyolith/fullframes/{ffid}", allow_404=True)

    def current_roi_states(
        self, ffid: str, *, include_inactive: bool = False
    ) -> list[dict[str, Any]]:
        return self._get_json(
            "/ichthyolith/roi-states/current",
            params={"ffid": ffid, "include_inactive": include_inactive},
        )

    def roi_states(self, entity_id: str) -> list[dict[str, Any]]:
        return self._get_json(f"/ichthyolith/roi-states/{entity_id}")

    def mask_states(
        self, entity_id: str, *, objid: str | None = None, current_only: bool = False
    ) -> list[dict[str, Any]]:
        return self._get_json(
            f"/ichthyolith/mask-states/{entity_id}",
            params={"objid": objid, "current_only": current_only},
        )

    def canonical_publications(
        self, entity_id: str, *, current_only: bool = False
    ) -> list[dict[str, Any]]:
        return self._get_json(
            f"/ichthyolith/canonical-publications/{entity_id}",
            params={"current_only": current_only},
        )

    def provenance(
        self, entity_id: str, *, kind: str | None = None, data_hash: str | None = None
    ) -> list[dict[str, Any]]:
        return self._get_json(
            f"/ichthyolith/provenance/{entity_id}",
            params={"kind": kind, "data_hash": data_hash},
        )

    def list_models(
        self, *, task: str | None = None, include_retired: bool = False
    ) -> list[dict[str, Any]]:
        return self._get_json(
            "/ichthyolith/models",
            params={"task": task, "include_retired": include_retired},
        )


def default_catalogue_client(**kwargs: Any) -> CatalogueClient:
    return CatalogueClient(**kwargs)
