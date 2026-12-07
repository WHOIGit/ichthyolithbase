"""Shared test setup: no test ever calls live ichthyolith-db, Prefect, or S3."""

import hashlib
import json

import httpx
import pytest

import api.api as api_module
import integrations
from integrations.catalogue import CatalogueClient, ServiceStatus
from integrations.prefect import PrefectClient
from integrations.storage import StorageClient

SAMPLE_FFID = "105__ODP-886__C_7H_5W_65-68cm__N2of3_Z200"
SAMPLE_SSID = "105__ODP-886__C_7H_5W_65-68cm__N2of3"
SAMPLE_ROIID = f"{SAMPLE_FFID}__roi00001"
SAMPLE_OBJID = f"{SAMPLE_SSID}__obj00001"
SAMPLE_MODEL_SHA = "a" * 64


class FakeUpstream:
    """In-memory stub transports for ichthyolith-db, Prefect, and S3."""

    def __init__(self):
        self.catalogue_get: dict[str, tuple[int, object]] = {
            "/healthz": (200, {"status": "ok"}),
            "/ichthyolith/instruments": (
                200,
                [{"instrument_id": "whoi_keyence", "institute": "WHOI", "microscope_model": "VHX"}],
            ),
            "/ichthyolith/fullframes/summary": (
                200,
                [
                    {
                        "ffid": SAMPLE_FFID,
                        "ssid": SAMPLE_SSID,
                        "site": "ODP-886",
                        "sample": "C_7H_5W_65-68cm",
                        "zoom": "Z200",
                        "instrument_id": "whoi_keyence",
                        "width": 12000,
                        "height": 9000,
                        "has_heightmap": True,
                        "acquired_at": "2026-12-01T12:00:00Z",
                        "registered_at": "2026-12-01T12:05:00Z",
                        "roi_draft_count": 2,
                        "roi_validated_count": 1,
                        "roi_human_count": 1,
                        "mask_inferred_count": 0,
                        "mask_verified_count": 0,
                        "canonical_count": 0,
                    }
                ],
            ),
            f"/ichthyolith/fullframes/{SAMPLE_FFID}": (
                200,
                {
                    "ffid": SAMPLE_FFID,
                    "ssid": SAMPLE_SSID,
                    "site": "ODP-886",
                    "sample": "C_7H_5W_65-68cm",
                    "zoom": "Z200",
                    "focus_area": None,
                    "instrument_id": "whoi_keyence",
                    "imaging_configuration_id": None,
                    "acquired_at": "2026-12-01T12:00:00Z",
                    "pixel_size_um": 1.25,
                    "width": 12000,
                    "height": 9000,
                    "slide_id": "NP073",
                    "ff_original_file": f"{SAMPLE_FFID}.tif",
                    "ff_key": f"fullframe_fullres/ODP-886/{SAMPLE_FFID}.png",
                    "heightmap_key": f"fullframe_heightmaps/ODP-886/{SAMPLE_FFID}.heightmap.npz",
                    "registered_at": "2026-12-01T12:05:00Z",
                },
            ),
            "/ichthyolith/index/roi_state": (
                200,
                [
                    {
                        "site": "ODP-886",
                        "ssid": SAMPLE_SSID,
                        "ffid": SAMPLE_FFID,
                        "entity_id": SAMPLE_ROIID,
                        "roiid": SAMPLE_ROIID,
                        "objid": SAMPLE_OBJID,
                        "revision_id": "sati-001-det-00001",
                        "batch_id": "sati-001",
                        "action": "created",
                        "producer_kind": "human",
                        "producer_id": "alice",
                        "recorded_at": "2026-12-02T10:00:00Z",
                        "model_name": None,
                        "model_sha256": None,
                        "inference_parameter_hash": None,
                        "prefect_flow_run_id": None,
                        "data_hash": "1" * 64,
                        "roi_mark": 0,
                        "roi_class": "tooth",
                        "x1": 100,
                        "y1": 200,
                        "x2": 300,
                        "y2": 400,
                        "confidence": None,
                    }
                ],
            ),
            "/ichthyolith/index/mask_state": (200, []),
            "/ichthyolith/index/canonical_publication": (200, []),
            f"/ichthyolith/provenance/{SAMPLE_ROIID}": (
                200,
                [
                    {
                        "kind": "roi_state",
                        "source": "alice",
                        "timestamp": "2026-12-02T10:00:00Z",
                        "data_hash": "1" * 64,
                        "data": {"action": "created", "roi_class": "tooth"},
                    }
                ],
            ),
            "/ichthyolith/models": (
                200,
                [
                    {
                        "id": 1,
                        "name": "yolo26s.pt",
                        "sha256": SAMPLE_MODEL_SHA,
                        "size_bytes": 1024,
                        "s3_key": "models/yolo26s.pt",
                        "task": "detector",
                        "framework": "ultralytics",
                        "registered_at": "2026-12-01T00:00:00Z",
                        "retired": False,
                    }
                ],
            ),
        }
        self.catalogue_posts: list[tuple[str, object]] = []
        self.prefect_runs_created: list[tuple[str, object]] = []
        self.storage_status = ServiceStatus("ok", "paleofishes @ http://fake-s3:9000")
        self.storage_objects: dict[str, bytes] = {
            "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.tif": b"fake-tif",
            "ichthyoflow_inbox/106__ODP-886__C_7H_5W_68-70cm__N1of1_Z200.csv": b"0.1,0.2\n",
            "models/yolo26s.pt": b"weights-registered",
            "models/sam2.1_hiera_large.pt": b"weights-new",
        }
        self.deployments = [
            {
                "id": "dep-ingest",
                "name": "ingest-inbox",
                "work_pool_name": "cpu",
                "description": "Ingest one inbox config.",
            },
            {
                "id": "dep-detect",
                "name": "detect-rois",
                "work_pool_name": "gpu-sati",
                "description": "Run SATI detection.",
            },
            {
                "id": "dep-segment",
                "name": "segment-rois",
                "work_pool_name": "gpu-sam2plus",
                "description": "Run SAM2Plus segmentation.",
            },
        ]
        self.active_runs: list[dict] = []

    def _catalogue_transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST":
                body = json.loads(request.content.decode()) if request.content else {}
                self.catalogue_posts.append((request.url.path, body))
                if request.url.path == "/ichthyolith/models":
                    return httpx.Response(200, json={"id": 2, "retired": False, **body})
                if request.url.path.endswith("/retire"):
                    return httpx.Response(200, json={"name": "yolo26s.pt", "retired": True})
                return httpx.Response(200, json=body)
            status_code, payload = self.catalogue_get.get(
                request.url.path, (404, {"detail": "not found"})
            )
            return httpx.Response(status_code, json=payload)

        return httpx.MockTransport(handler)

    def _prefect_transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path.removeprefix("/api")
            if path == "/health":
                return httpx.Response(200, json=True)
            if path == "/deployments/filter":
                body = json.loads(request.content.decode()) if request.content else {}
                names = ((body.get("deployments") or {}).get("name") or {}).get("any_")
                items = (
                    [d for d in self.deployments if d["name"] in names]
                    if names
                    else self.deployments
                )
                return httpx.Response(200, json=items)
            if path == "/flow_runs/filter":
                return httpx.Response(200, json=self.active_runs)
            if path.endswith("/create_flow_run"):
                body = json.loads(request.content.decode()) if request.content else {}
                self.prefect_runs_created.append((path, body))
                return httpx.Response(
                    201,
                    json={
                        "id": "run-created-1",
                        "name": "silver-shark",
                        "parameters": body.get("parameters", {}),
                    },
                )
            return httpx.Response(404, json={"detail": "not found"})

        return httpx.MockTransport(handler)

    def catalogue_client(self, **kwargs) -> CatalogueClient:
        return CatalogueClient(
            base_url="http://ichthyolith-db.test",
            token="test-token",
            transport=self._catalogue_transport(),
            **kwargs,
        )

    def prefect_client(self, **kwargs) -> PrefectClient:
        return PrefectClient(
            api_url="http://prefect.test/api",
            transport=self._prefect_transport(),
            **kwargs,
        )

    def storage_client(self, **kwargs) -> StorageClient:
        upstream = self

        class FakeStorageClient(StorageClient):
            def health(self) -> ServiceStatus:
                return upstream.storage_status

            def list_keys(self, prefix: str, *, max_keys: int = 500) -> list[dict]:
                return [
                    {"key": k, "size": len(v), "last_modified": None}
                    for k, v in sorted(upstream.storage_objects.items())
                    if k.startswith(prefix)
                ][:max_keys]

            def get_object_bytes(self, key: str) -> tuple[bytes, str]:
                if key not in upstream.storage_objects:
                    from integrations.storage import StorageError

                    raise StorageError(f"missing {key}")
                return upstream.storage_objects[key], "application/octet-stream"

            def put_bytes(self, key: str, data: bytes, *, content_type: str = "") -> None:
                upstream.storage_objects[key] = data

            def compute_sha256(self, key: str) -> tuple[str, int]:
                data = upstream.storage_objects[key]
                return hashlib.sha256(data).hexdigest(), len(data)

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
