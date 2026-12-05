# 0001. Keep embeddings in a separate cache table

- Status: Accepted (2026-12-04)
- Date: 2026-12-03
- Related: `app/db/models/embedding_cache.py`, `app/db/models/chunk.py`, spec 002

## Context

`chunks` stores an embedding per chunk for vector search. `replace_chunks` deletes and
re-inserts a document's chunks every time it is processed. Without somewhere else to keep
vectors, each of these calls the embedding provider again for text already embedded:

- re-chunking or re-indexing after a chunker change
- retrying a failed or interrupted ingestion (AC-18 startup recovery)
- the same text appearing in several documents (boilerplate, repeated sections)

## Decision

Keep an `embedding_cache` table keyed by `(embedding_model, content_hash)`, where
`content_hash` is the sha256 of the exact text sent to the provider. Before embedding a batch,
look up every hash; send only the misses; insert the new vectors; bump `last_used_at` on hits.

The two tables have different jobs:

| | `chunks` | `embedding_cache` |
| --- | --- | --- |
| Job | Data that is searched | Avoids paying twice for the same text |
| Key | `id`; `(document_id, chunk_index)` | `(embedding_model, content_hash)` |
| Read | Top-k by BM25 or vector similarity | Exact key lookup |
| Lifetime | Replaced on each reprocess | Survives reprocessing and spans documents |

Indexing: the primary key's B-tree is all the cache needs. It gets **no HNSW and no BM25
index**, because it is never searched by similarity or keywords; those indexes would only slow
writes and use disk.

## Consequences

- Each vector is stored twice: about 4 GB extra at 1M rows (float4 × 1024).
- Mitigations, if size matters: store the cache as `halfvec(1024)` (half the size, negligible
  quality loss), and prune rows with old `last_used_at`. Add a B-tree on `last_used_at` only
  if pruning runs often.
- Including `embedding_model` in the key means switching models never returns a stale vector.

## Alternatives considered

- **Look up existing vectors in `chunks` by `content_hash`.** Saves the duplicate storage and
  needs an index on `chunks(embedding_model, content_hash)`, but the vectors are gone after
  `replace_chunks` deletes them, so reprocessing still pays again. Rejected.
- **No cache.** Simplest, but every reprocess and retry costs provider calls and time. Rejected.
