"""Both storage backends behave the same (spec 006 AC-6, AC-8; ADR 0009). S3 runs on moto."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from app.storage import (
    FileStorage,
    LocalStorage,
    S3Storage,
    StorageLocationError,
    StoredFileNotFoundError,
)

CONTENT = b"# Refunds\n\nRefunds are paid within 30 days.\n" * 50_000  # ~2 MB: several chunks
BUCKET = "test-uploads"


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "incoming.md"
    path.write_bytes(CONTENT)
    return path


@pytest.fixture
def local(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "uploads")


@pytest.fixture
def s3() -> Iterator[S3Storage]:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield S3Storage(client, BUCKET, "uploads/")


@pytest.fixture(params=["local", "s3"])
def storage(request: pytest.FixtureRequest) -> FileStorage:
    fixture: FileStorage = request.getfixturevalue(request.param)
    return fixture


async def collect(chunks: AsyncIterator[bytes]) -> bytes:
    return b"".join([c async for c in chunks])


async def test_put_moves_the_file_and_everything_reads_it_back(
    storage: FileStorage, source: Path
) -> None:
    location = await storage.put(source, "doc-1.md")
    assert not source.exists()  # noqa: ASYNC240  # moved, not copied (tmp file, test only)
    assert await storage.exists(location)
    assert await collect(storage.stream(location)) == CONTENT
    async with storage.local_copy(location) as path:
        assert path.suffix == ".md"  # parsers choose by extension
        assert path.read_bytes() == CONTENT


async def test_delete_removes_the_file_and_is_idempotent(
    storage: FileStorage, source: Path
) -> None:
    location = await storage.put(source, "doc-1.md")
    await storage.delete(location)
    assert not await storage.exists(location)
    await storage.delete(location)  # already gone: no error
    with pytest.raises(StoredFileNotFoundError):
        await collect(storage.stream(location))
    with pytest.raises(StoredFileNotFoundError):
        async with storage.local_copy(location):
            pass


async def test_names_cannot_escape_the_storage(storage: FileStorage, source: Path) -> None:
    for name in ("../evil.md", "a/b.md", ".hidden", ""):
        with pytest.raises(ValueError, match="invalid stored file name"):
            await storage.put(source, name)


async def test_local_refuses_locations_outside_its_root(
    local: LocalStorage, tmp_path: Path
) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("no")
    for location in (str(outside), "relative.md", f"{local.root}/../secret.txt", "s3://b/k"):
        with pytest.raises(StorageLocationError):
            await local.exists(location)


async def test_local_reads_documents_stored_before_storage_backends(local: LocalStorage) -> None:
    # Rows written before spec 006 hold an absolute path under UPLOAD_DIR (AC-8).
    local.root.mkdir(parents=True)
    old = local.root / "0193-legacy.txt"
    old.write_bytes(b"legacy")
    assert await local.exists(str(old))
    assert await collect(local.stream(str(old))) == b"legacy"


async def test_s3_location_names_bucket_and_prefix(s3: S3Storage, source: Path) -> None:
    location = await s3.put(source, "doc-1.md")
    assert location == f"s3://{BUCKET}/uploads/doc-1.md"
    for foreign in (
        "s3://other-bucket/uploads/doc-1.md",
        f"s3://{BUCKET}/elsewhere/doc-1.md",
        f"s3://{BUCKET}/uploads/../elsewhere/doc-1.md",
        "/data/uploads/doc-1.md",
    ):
        with pytest.raises(StorageLocationError):
            await s3.exists(foreign)


async def test_s3_temporary_copy_is_removed(s3: S3Storage, source: Path) -> None:
    location = await s3.put(source, "doc-1.md")
    async with s3.local_copy(location) as path:
        assert path.exists()
    assert not path.exists()
