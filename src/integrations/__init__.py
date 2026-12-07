"""Thin, testable clients for upstream ichthyoflow stack services."""

from .catalogue import CatalogueClient, CatalogueError, default_catalogue_client
from .prefect import PrefectClient, PrefectError, default_prefect_client
from .storage import StorageClient, StorageError, default_storage_client

__all__ = [
    "CatalogueClient",
    "CatalogueError",
    "PrefectClient",
    "PrefectError",
    "StorageClient",
    "StorageError",
    "default_catalogue_client",
    "default_prefect_client",
    "default_storage_client",
]
