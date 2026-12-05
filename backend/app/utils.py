import hashlib
from pathlib import Path

from fastapi import UploadFile

CHUNK = 1024 * 1024  # read 1 MB at a time


class MaxFileSIzeError(Exception):
    # File size exceeds the maximum allowed size
    pass


async def save_and_hash(upload: UploadFile, dest: Path, max_bytes: int) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    with dest.open("wb") as f:
        while chunk := await upload.read(CHUNK):
            size += len(chunk)
            if size > max_bytes:
                raise MaxFileSIzeError(
                    f"File too large, uploaded_size: {size}, max_size: {max_bytes} "
                )
            h.update(chunk)
            f.write(chunk)
    return h.hexdigest(), size
