# Architecture: storage and retrieval

How documents, chunks and embeddings are stored in Postgres (ParadeDB image, `paradedb/paradedb:pg18`)
and how they are indexed for hybrid search. Sized for up to about **1 million chunks**.

Decisions behind this design are in [`decisions/`](decisions/README.md). The indexing options
that were compared are in [`vector-index-approaches.md`](vector-index-approaches.md).

## Tables

| Table | Model | Role | Read pattern |
| --- | --- | --- | --- |
| `users` | `app/db/models/user.py` | Uploaders | By id |
| `documents` | `app/db/models/document.py` | One row per uploaded file, with processing status | By id, by `content_hash` (dedup), newest first |
| `chunks` | `app/db/models/chunk.py` | The searchable units: text, filter columns, embedding | BM25 top-k and vector top-k, filtered by `is_current` and `access_level` |
| `embedding_cache` | `app/db/models/embedding_cache.py` | Vectors already paid for, keyed by `(embedding_model, sha256(text))` | Exact key lookup only |
| `chat_sessions` | `app/db/models/chat.py` | A user's conversations | By user, most recently active first |
| `chat_messages` | `app/db/models/chat.py` | Questions and answers, with the sources shown | By session, in order |
| `llm_usage` | `app/db/models/usage.py` | Tokens per model call (answers and embeddings) | By user, totals |

`users` sign in by password or Google. `documents` and `chunks` carry `owner_id`, and every
search filters on it in both branches ([ADR 0003](decisions/0003-per-user-documents.md)).

`EMBEDDING_DIM = 1024` (`app/db/models/base.py`) sets the size of both `vector` columns.
Changing it needs a migration and re-embedding.

## Ingestion flow

```
upload ─▶ documents (status=pending)
            │
            ▼
        parse ─▶ chunk ─▶ for each chunk text:
                            hash = sha256(embedding input)
                            look up (model, hash) in embedding_cache
                              hit  ─▶ reuse vector, bump last_used_at
                              miss ─▶ batch to the embedding provider, insert into cache
            │
            ▼
        replace_chunks(document_id)   -- delete old chunks + insert new ones, one transaction
            │
            ▼
        documents.status = indexed
```

`replace_chunks` deletes a document's chunks on every reprocess. The cache is what keeps
reprocessing, retries and duplicate text across documents from calling the provider again
(see [ADR 0001](decisions/0001-embedding-cache-table.md)).

## Indexes

### `chunks`

| Index | Type | Covers | Notes |
| --- | --- | --- | --- |
| `pk_chunks` | B-tree | `id` | Also the BM25 key (first column of `chunks_search_idx`) |
| `uq_chunks_document_id_chunk_index` | B-tree (unique) | `(document_id, chunk_index)` | Also serves lookups by `document_id` and the `ON DELETE CASCADE` from `documents` |
| `chunks_search_idx` | BM25 (pg_search) | `title`, `heading_path`, `content` (English stemming); `doc_type`, `access_level` (literal); `is_current`, `document_id`, `owner_id` | Filter columns are in the index so filters run inside the BM25 scan |
| `chunks_embedding_hnsw_idx` | HNSW (pgvector) | `embedding vector_cosine_ops` (full precision), `m=32`, `ef_construction=200` | Separate from the BM25 index, tuned for recall; see [ADR 0002](decisions/0002-chunk-search-indexes.md) |

No index on `chunks.content_hash`: hash lookups go to `embedding_cache`.

Both custom indexes are created with `op.execute(...)` in the migration and excluded from
autogenerate through `include_object` in `migrations/env.py`.

### `embedding_cache`

Only the composite primary key `(embedding_model, content_hash)`. No HNSW, no BM25: the table
is never searched by similarity or keywords. Add a B-tree on `last_used_at` only if a frequent
pruning job needs it.

## Hybrid query

1. BM25 branch: `content @@@ :query` with the filters, ranked by `pdb.score(id)`, top k (e.g. 50).
2. Vector branch: same filters, `ORDER BY embedding <=> :qvec`, top k.
3. Merge with Reciprocal Rank Fusion: `score = Σ 1 / (60 + rank)`; return the top n.

Settings for the vector branch, with `SET LOCAL` in the retrieval transaction:

```sql
SET LOCAL hnsw.ef_search = 200;                -- default 40; must be >= the branch LIMIT
SET LOCAL hnsw.iterative_scan = strict_order;  -- pgvector >= 0.8; filtered queries still return k rows, in exact order
```

Filters (`owner_id`, `is_current`) apply in **both** branches (constitution rule 4). The answer is
streamed to the browser over SSE ([ADR 0004](decisions/0004-chat-streaming-sse.md)).

## Capacity at 1M chunks (estimates)

| Item | Size |
| --- | --- |
| `chunks.embedding` heap (float4 × 1024) | ~4 GB |
| HNSW index on `vector(1024)`, `m=32` | ~8 GB (each 4 KB vector fills most of an 8 KB page); a `halfvec` index would be ~2.5–3 GB |
| `embedding_cache.embedding` (float4) | ~4 GB, ~2 GB if stored as `halfvec` |
| BM25 index | Depends on text volume; usually smaller than the vectors |

Operational notes:

- For bulk loads, drop the HNSW index, load, then rebuild it; set `maintenance_work_mem` high
  enough to hold the graph (~10 GB) and `max_parallel_maintenance_workers` (e.g. 4). Use
  `CREATE INDEX CONCURRENTLY` on a live table, outside a migration.
- For good latency, `shared_buffers` plus OS page cache should hold the HNSW index: plan for
  12–16 GB of RAM for the ParadeDB container at 1M chunks. `docker-compose.yml` sets no memory
  limit yet.
- Measure recall@k against an exact scan on the eval set before lowering `ef_search` or `m`.
- Prune `embedding_cache` by `last_used_at` (e.g. unused for 90 days) to bound its size.
