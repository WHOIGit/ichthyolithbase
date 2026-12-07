"""S3 / RustFS storage helper for canonical imagery, inbox staging, and models."""

from __future__ import annotations

import hashlib
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

from .catalogue import ServiceStatus


class StorageError(Exception):
    """Raised when an S3 storage operation fails."""


class StorageClient:
    """Thin wrapper over boto3 for reading imagery, scanning inbox/models, and writing configs."""

    def __init__(
        self,
        endpoint_url: str | None = None,
        bucket: str | None = None,
        *,
        s3_client: Any = None,
    ):
        self.endpoint_url = (
            endpoint_url if endpoint_url is not None else settings.ICHTHYOFLOW_S3_ENDPOINT
        )
        self.bucket = bucket if bucket is not None else settings.ICHTHYOFLOW_S3_BUCKET
        self._s3_client = s3_client

    @property
    def configured(self) -> bool:
        return bool(self.bucket and (self.endpoint_url or settings.AWS_ACCESS_KEY_ID))

    def _client(self):
        if self._s3_client is not None:
            return self._s3_client
        addressing = "path" if settings.ICHTHYOFLOW_S3_PATH_STYLE else "auto"
        return boto3.client(
            "s3",
            endpoint_url=self.endpoint_url or None,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
            region_name=settings.AWS_REGION or "us-east-1",
            config=Config(
                s3={"addressing_style": addressing},
                connect_timeout=3,
                read_timeout=10,
                retries={"max_attempts": 1},
            ),
        )

    def health(self) -> ServiceStatus:
        if not self.configured and self._s3_client is None:
            return ServiceStatus("unconfigured", "S3 endpoint/bucket not set")
        try:
            self._client().head_bucket(Bucket=self.bucket)
            label = f"{self.bucket} @ {self.endpoint_url}" if self.endpoint_url else self.bucket
            return ServiceStatus("ok", label)
        except (ClientError, BotoCoreError) as exc:
            return ServiceStatus("error", str(exc))

    def list_keys(self, prefix: str, *, max_keys: int = 500) -> list[dict[str, Any]]:
        try:
            resp = self._client().list_objects_v2(
                Bucket=self.bucket, Prefix=prefix, MaxKeys=max_keys
            )
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(f"Could not list s3://{self.bucket}/{prefix}: {exc}") from exc
        return [
            {
                "key": item["Key"],
                "size": item.get("Size", 0),
                "last_modified": item.get("LastModified"),
            }
            for item in resp.get("Contents", [])
        ]

    def get_object_bytes(self, key: str) -> tuple[bytes, str]:
        """Return (bytes, content_type) for an S3 object."""
        try:
            resp = self._client().get_object(Bucket=self.bucket, Key=key)
            body = resp["Body"].read()
            content_type = resp.get("ContentType", "application/octet-stream")
            return body, content_type
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(f"Could not read s3://{self.bucket}/{key}: {exc}") from exc

    def put_bytes(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> None:
        try:
            self._client().put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(f"Could not write s3://{self.bucket}/{key}: {exc}") from exc

    def compute_sha256(self, key: str) -> tuple[str, int]:
        """Stream an S3 object and return (sha256_hex, size_bytes)."""
        try:
            resp = self._client().get_object(Bucket=self.bucket, Key=key)
            body = resp["Body"]
            hasher = hashlib.sha256()
            total = 0
            while True:
                chunk = body.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
                total += len(chunk)
            return hasher.hexdigest(), total
        except (ClientError, BotoCoreError) as exc:
            raise StorageError(f"Could not hash s3://{self.bucket}/{key}: {exc}") from exc


def default_storage_client(**kwargs: Any) -> StorageClient:
    return StorageClient(**kwargs)
