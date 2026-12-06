"""Files on the local disk under UPLOAD_DIR (development, and `upload_storage = "local"`)."""

import asyncio
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from app.storage.base import CHUNK_BYTES, StorageLocationError, StoredFileNotFoundError, check_name


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, location: str) -> Path:
        path = Path(location)
        if not path.is_absolute() or not path.resolve().is_relative_to(self.root):
            raise StorageLocationError(f"not a location under {self.root}: {location!r}")
        return path

    async def put(self, source: Path, name: str) -> str:
        dest = self.root / check_name(name)
        await asyncio.to_thread(self.root.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.move, source, dest)
        return str(dest)

    async def exists(self, location: str) -> bool:
        return await asyncio.to_thread(self._path(location).is_file)

    async def stream(self, location: str) -> AsyncIterator[bytes]:
        path = self._path(location)
        try:
            handle = await asyncio.to_thread(path.open, "rb")
        except FileNotFoundError:
            raise StoredFileNotFoundError(location) from None
        try:
            while chunk := await asyncio.to_thread(handle.read, CHUNK_BYTES):
                yield chunk
        finally:
            await asyncio.to_thread(handle.close)

    @asynccontextmanager
    async def local_copy(self, location: str) -> AsyncIterator[Path]:
        path = self._path(location)
        if not await asyncio.to_thread(path.is_file):
            raise StoredFileNotFoundError(location)
        yield path  # already local: no copy to clean up

    async def delete(self, location: str) -> None:
        await asyncio.to_thread(self._path(location).unlink, missing_ok=True)
