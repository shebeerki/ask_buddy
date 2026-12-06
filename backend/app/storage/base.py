"""The storage interface every backend implements (ADR 0009).

A stored file is identified by its *location*, the string kept in `documents.storage_path`:
an absolute path for local storage, `s3://<bucket>/<key>` for S3. A backend refuses a location
that isn't its own, so a row can never make it read outside its root or bucket.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Protocol

CHUNK_BYTES = 1024 * 1024  # read and stream 1 MB at a time


class StorageLocationError(ValueError):
    """The location doesn't belong to this storage backend."""


class StoredFileNotFoundError(FileNotFoundError):
    """Nothing is stored at the location."""


class FileStorage(Protocol):
    async def put(self, source: Path, name: str) -> str:
        """Move the local file `source` into storage as `name`; return its location.
        `source` no longer exists afterwards."""
        ...

    async def exists(self, location: str) -> bool: ...

    def stream(self, location: str) -> AsyncIterator[bytes]:
        """The file's bytes, in chunks. Raises StoredFileNotFoundError if it is missing."""
        ...

    def local_copy(self, location: str) -> AbstractAsyncContextManager[Path]:
        """A local file with the content, for parsers; removed on exit if it was a copy.
        The path keeps the stored file's extension."""
        ...

    async def delete(self, location: str) -> None:
        """Remove the file. Missing files are not an error."""
        ...


def check_name(name: str) -> str:
    """Stored names are generated (document id + extension), never a user's path."""
    if not name or name != Path(name).name or name.startswith("."):
        raise ValueError(f"invalid stored file name: {name!r}")
    return name
