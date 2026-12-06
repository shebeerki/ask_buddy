"""Where uploaded files are kept: local disk or S3 (spec 006, ADR 0009)."""

from app.storage.base import FileStorage, StorageLocationError, StoredFileNotFoundError
from app.storage.factory import get_storage
from app.storage.local import LocalStorage
from app.storage.s3 import S3Storage

__all__ = [
    "FileStorage",
    "LocalStorage",
    "S3Storage",
    "StorageLocationError",
    "StoredFileNotFoundError",
    "get_storage",
]
