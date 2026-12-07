# 0009. Store uploaded files behind a storage interface: local disk or S3

- Status: Proposed, set aside on 2026-12-06 (the owner chose Railway, [ADR 0012](0012-host-on-railway.md); spec 006 paused)
- Date: 2026-12-05
- Related: spec 006, `app/storage/`, `app/documents/service.py`, `app/ingestion/service.py`,
  `app/api/routes/documents.py`. Changes how specs 002 and 005 store files, not what they do.

## Context

Uploads were written to `UPLOAD_DIR` and `documents.storage_path` held the absolute path. On
AWS a local disk ties files to one instance and one volume; S3 is durable, cheap and survives
instance replacement. Development must keep working with no AWS account.

## Decision

- **A `FileStorage` protocol** in `app/storage/` with two implementations, chosen by
  `STORAGE_BACKEND`: `LocalStorage` (default) and `S3Storage`. Operations: `put` (move a
  checked local file into storage, return its location), `exists`, `stream` (for viewing),
  `local_copy` (a local file to parse, as a context manager), `delete`.
- **`documents.storage_path` holds a location**, not necessarily a path: an absolute path for
  local storage (as before, so existing rows keep working with no migration), or
  `s3://<bucket>/<key>` for S3. Each backend refuses a location that isn't its own.
- **Uploads are still received into a local temporary file** first: hashing, the size cut-off
  and the content check (spec 002) run on it, then `put` stores it. A rejected file never
  reaches S3.
- **Viewing streams through the API**, not a presigned URL: the owner check, `nosniff` and
  `Content-Type` (spec 005 AC-2, AC-3) stay in one place, and the frontend already fetches the
  file with its token.
- **Parsing downloads to a temporary file** for S3, deleted after parsing.
- **Removing a file is best effort.** A failed delete is logged and leaves an orphan object;
  the database is the source of truth.
- `boto3` runs in a worker thread (`asyncio.to_thread`); credentials come from the instance
  role, never from settings.

## Consequences

- Moving existing local files to S3 is a manual copy plus an `UPDATE` of `storage_path`; not
  needed today (no production data yet).
- Each processing run and each view of an S3 file costs one GET; files are at most 20 MB.
- Tests run the S3 backend against a mocked S3 (`moto`), with no network.

## Alternatives considered

- **Mount S3 as a file system (Mountpoint, s3fs).** No code change, but partial writes,
  renames and errors behave unlike a disk, and the instance would need FUSE.
- **Presigned URLs for viewing.** Saves backend bandwidth, but moves the type and `nosniff`
  guarantees to S3 object metadata and needs a second request flow in the frontend.
- **Keep files on the EBS data volume in production.** Simplest, but files then share the fate
  and size limit of one volume, and backups are snapshots rather than S3's durability.
