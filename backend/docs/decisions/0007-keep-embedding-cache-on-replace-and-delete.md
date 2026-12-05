# 0007. Replace in place, keep the embedding cache, and supersede stale processing runs

- Status: Proposed
- Date: 2026-12-05
- Related: spec 005, `app/documents/service.py`, `app/ingestion/service.py`,
  `app/db/repositories/documents.py`. Builds on [ADR 0001](0001-embedding-cache-table.md).

## Context

Spec 005 lets a user replace a document with a new version or delete it. Three questions
follow: what happens to the document's identity on replace, what happens to vectors already
paid for, and what happens to a processing run that is still working on the old content.
Processing runs as a FastAPI background task, which another request cannot cancel.

## Decision

- **Replace updates the row in place.** Same id; new filename, hash, size and storage path;
  status `pending`. The row is locked (`SELECT … FOR UPDATE`) for the swap, its chunks are
  deleted in the same transaction, and the old file is removed only after the commit.
- **`embedding_cache` is never touched by replace or delete.** It has no link to documents
  (ADR 0001), so a replaced file re-embeds only passages whose text changed, and a deleted file
  uploaded again costs no embedding call.
- **Stale runs supersede themselves.** Before storing chunks, and before marking a document
  `failed`, a run locks the row and compares `content_hash` with the one it started from. If the
  row is gone or the hash changed, it stops as *superseded*: it stores nothing, reports nothing
  and keeps the vectors it already cached.

## Consequences

- A document's id is stable for its whole life, across versions.
- Vectors of deleted documents stay in `embedding_cache` until a prune job removes them
  (`prune(older_than)` exists; no job runs it yet). For a user, this means deleted text still
  exists in the database as vectors, though not as text or in search.
- No version history: the old file and its chunks are gone after a replace.
- Replace and delete wait for each other, and for a run that is storing chunks, on the row lock.

## Alternatives considered

- **Replace = delete + new upload.** Simpler, but a new id breaks open tabs and links to the
  old id, and the document moves in the list.
- **Delete cache rows with the document.** Frees space at once, but loses the main benefit of
  ADR 0001 for edits, and the cache would need a link to documents it was designed without.
- **Cancel the running task.** Not possible with background tasks, and a hash check is needed
  anyway for runs restarted after a crash (spec 002 AC-18).
