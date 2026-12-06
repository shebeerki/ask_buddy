"""Files in an S3 bucket under a prefix (production, `upload_storage = "s3"`).

boto3 is synchronous, so every call runs in a worker thread. Credentials come from the
environment or the instance role, never from settings. The bucket encrypts objects by default
and blocks public access (infra/terraform/s3.tf).
"""

import asyncio
import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from app.storage.base import CHUNK_BYTES, StorageLocationError, StoredFileNotFoundError, check_name

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

_MISSING = {"404", "NoSuchKey", "NotFound"}


def _is_missing(exc: ClientError) -> bool:
    return str(exc.response.get("Error", {}).get("Code")) in _MISSING


class S3Storage:
    def __init__(self, client: "S3Client", bucket: str, prefix: str = ""):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""

    def _key(self, location: str) -> str:
        scheme = f"s3://{self.bucket}/"
        if not location.startswith(scheme):
            raise StorageLocationError(f"not a location in s3://{self.bucket}: {location!r}")
        key = location[len(scheme) :]
        if not key.startswith(self.prefix) or ".." in PurePosixPath(key).parts:
            raise StorageLocationError(f"not a location under {self.prefix!r}: {location!r}")
        return key

    async def put(self, source: Path, name: str) -> str:
        key = self.prefix + check_name(name)
        await asyncio.to_thread(self.client.upload_file, str(source), self.bucket, key)
        await asyncio.to_thread(source.unlink, missing_ok=True)
        return f"s3://{self.bucket}/{key}"

    async def exists(self, location: str) -> bool:
        key = self._key(location)
        try:
            await asyncio.to_thread(self.client.head_object, Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if _is_missing(exc):
                return False
            raise
        return True

    async def stream(self, location: str) -> AsyncIterator[bytes]:
        key = self._key(location)
        try:
            response = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if _is_missing(exc):
                raise StoredFileNotFoundError(location) from None
            raise
        body = response["Body"]
        try:
            while chunk := await asyncio.to_thread(body.read, CHUNK_BYTES):
                yield chunk
        finally:
            body.close()

    @asynccontextmanager
    async def local_copy(self, location: str) -> AsyncIterator[Path]:
        key = self._key(location)
        fd, name = tempfile.mkstemp(suffix=PurePosixPath(key).suffix, prefix="s3-")
        os.close(fd)
        path = Path(name)
        try:
            try:
                await asyncio.to_thread(self.client.download_file, self.bucket, key, name)
            except ClientError as exc:
                if _is_missing(exc):
                    raise StoredFileNotFoundError(location) from None
                raise
            yield path
        finally:
            await asyncio.to_thread(path.unlink, missing_ok=True)

    async def delete(self, location: str) -> None:
        key = self._key(location)
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)
