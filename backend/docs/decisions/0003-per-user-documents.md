# 0003. Documents belong to one user; every search filters on the owner

- Status: Proposed
- Date: 2026-12-04
- Related: spec 003, `app/db/models/document.py`, `app/db/models/chunk.py`,
  `app/db/repositories/search.py`. Extends [ADR 0002](0002-chunk-search-indexes.md).

## Context

Spec 003 adds sign-in. Each user uploads their own files and must only ever search, list or
see those files (constitution rule 4: permissions are enforced in SQL, in both the BM25 and
the vector branch).

## Decision

- `documents.owner_id` (NOT NULL, `ON DELETE CASCADE`). The duplicate check is per user:
  `UNIQUE (owner_id, content_hash)`, so two users can upload the same file.
- `chunks.owner_id` is copied from the document, like `doc_type` and `access_level`, so search
  never needs a join to filter.
- `owner_id` is added to the BM25 index (`chunks_search_idx`), so the owner filter runs inside
  the BM25 scan.
- A B-tree `ix_chunks_owner_id`. In the vector branch, HNSW finds near neighbours first and
  filters after; `hnsw.iterative_scan = strict_order` keeps it scanning until k of the user's
  rows are found. For a user with few chunks among many, the planner can instead read that
  user's rows through the B-tree and rank them exactly, which is both faster and exact.
- Every repository read takes the owner id; routes never query by document id alone.

## Consequences

- Isolation is structural: a query without the owner filter is a bug visible in review, and the
  integration tests check that another user sees nothing (`tests/integration/test_api_flow.py`).
- Deleting a user deletes their documents, chunks and chats. Token usage rows are kept with the
  user set to NULL, so spend stays auditable.
- At very large scale with a few very large users, partitioning `chunks` by owner (or a partial
  HNSW index per large tenant) would be the next step. Not needed at ~1M chunks.

## Alternatives considered

- **Filter only after retrieval, in Python.** Simple, but violates rule 4 and can return fewer
  than k results for a user. Rejected.
- **A schema or table per user.** Strong isolation, but migrations and indexes multiply with
  users. Rejected for this size.
