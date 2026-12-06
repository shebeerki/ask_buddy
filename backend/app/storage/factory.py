"""The storage backend chosen by settings (STORAGE_BACKEND)."""

from functools import cache

from app.config import settings
from app.storage.base import FileStorage
from app.storage.local import LocalStorage
from app.storage.s3 import S3Storage


@cache
def get_storage() -> FileStorage:
    if settings.STORAGE_BACKEND == "s3":
        import boto3  # only needed in production

        assert settings.S3_BUCKET  # checked by Settings  # noqa: S101
        client = boto3.client("s3", region_name=settings.AWS_REGION)
        return S3Storage(client, settings.S3_BUCKET, settings.S3_PREFIX)
    return LocalStorage(settings.UPLOAD_DIR)
