# 0002. BM25 + separate full-precision HNSW index on `chunks`

- Status: Accepted (2026-12-04)
- Date: 2026-12-04
- Related: `app/db/models/chunk.py`, `specs/002-document-upload/plan.md` (index section)

## Context

Hybrid retrieval runs a keyword (BM25) query and a vector query over `chunks`, then merges
them with RRF. The expected maximum is about 1 million chunks with 1024-dimension embeddings.
Queries always filter on `is_current` and `access_level` (constitution rule 4).

The priority for this index is **search accuracy and result quality**, ahead of memory and
build time.

## Decision

Two custom indexes on `chunks`, both created with `op.execute(...)` in the migration and
excluded from autogenerate in `migrations/env.py`:

```sql
-- Keyword search (pg_search). Filter columns are indexed so filtering happens inside the scan.
CREATE INDEX chunks_search_idx ON chunks USING bm25 (
  id,
  (title::pdb.unicode_words('stemmer=english')),
  (heading_path::pdb.unicode_words('stemmer=english')),
  (content::pdb.unicode_words('stemmer=english')),
  (doc_type::pdb.literal),
  (access_level::pdb.literal),
  is_current,
  document_id
);  -- key: the first column; `key_field` is a no-op since pg_search 0.26

-- Vector search (pgvector), full precision, high-recall graph settings.
CREATE INDEX chunks_embedding_hnsw_idx
  ON chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 32, ef_construction = 200);
```

Check the BM25 syntax against the installed pg_search version
(`SELECT extname, extversion FROM pg_extension;`) before writing the migration.

The migration creates both indexes on the empty table, inside its normal transaction. The
`CONCURRENTLY` and memory settings below apply only to a **rebuild on a loaded table**, run by
hand or by a script, not in a migration (Alembic wraps migrations in a transaction, and
`CREATE INDEX CONCURRENTLY` cannot run inside one):

```sql
SET maintenance_work_mem = '10GB';
SET max_parallel_maintenance_workers = 4;
CREATE INDEX CONCURRENTLY chunks_embedding_hnsw_idx_new
  ON chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 32, ef_construction = 200);
-- then drop the old index and rename the new one
```

Query-time settings for the vector branch, set with `SET LOCAL` in the retrieval transaction:

```sql
SET LOCAL hnsw.ef_search = 200;
SET LOCAL hnsw.iterative_scan = strict_order;  -- pgvector >= 0.8
```

Vector queries use the plain column: `ORDER BY embedding <=> :qvec`.

## Why

- **Full precision (`vector`, not `halfvec`)**: the graph is built and searched with the same
  float32 values that are stored, so index distances equal exact distances. The recall gain over
  `halfvec` is small, but this is the most accurate option and has no query pitfall: the query
  doesn't have to repeat a cast expression to use the index.
- **`m = 32`** (default 16): more links per node, so the graph has fewer dead ends and higher
  recall, especially for 1024-dimension vectors.
- **`ef_construction = 200`** (default 64): a better-quality graph. It affects build time only,
  not query time.
- **`ef_search = 200`** (default 40): a larger candidate list per query. Recall is close to
  exact search, for a few extra milliseconds. It must be at least the branch's `LIMIT` (50).
- **`iterative_scan = strict_order`**: with a selective `access_level` filter, the index keeps
  scanning until it has k matching rows, and returns them in exact distance order.
  `relaxed_order` is faster but can return rows slightly out of order, which changes RRF ranks.
- **Separate from the BM25 index**: works on any pg_search version, and every setting above is
  a documented, tunable pgvector parameter.
- **No other new indexes**: `UNIQUE (document_id, chunk_index)` already covers lookups by
  `document_id` and the cascade delete. `content_hash` lookups go to `embedding_cache`
  ([ADR 0001](0001-embedding-cache-table.md)).

## Consequences

- **Index size about 8 GB at 1M rows** (an estimate; check it with
  `pg_relation_size('chunks_embedding_hnsw_idx')`). Each 4 KB float32 vector fills most of an
  8 KB page, so the index takes roughly one page per row. This is about three times the
  `halfvec` option.
- Query latency depends on this index staying in memory (`shared_buffers` + page cache). The
  ParadeDB container needs about 12–16 GB of RAM at 1M chunks.
- Builds take about 3× longer than with default settings. Rebuilds of a loaded table need
  `maintenance_work_mem` large enough to hold the graph (~10 GB), or they slow down sharply.
- Incremental inserts into a large graph are slower than with `m = 16`; for bulk loads, drop the
  index, load, and rebuild.
- Tune with data: measure recall@k on the eval set (constitution rule 3) against an exact
  search (`SET LOCAL enable_indexscan = off`). If recall is already about 99% with lower
  settings, reduce `ef_search` first, then `m`.
- If memory becomes the limit, switch to the `halfvec` expression index (approach C in
  [`vector-index-approaches.md`](../vector-index-approaches.md)) and record that in a new ADR.

## Alternatives considered

Full comparison, with how each works and its benefits and drawbacks:
[`../vector-index-approaches.md`](../vector-index-approaches.md).

- **Vector inside the ParadeDB index** (approach A): one index, but version-dependent, less
  tunable, and its recall is unbenchmarked. Revisit only if a benchmark on the eval set shows
  equal or better recall.
- **HNSW on `halfvec`** (approach C): about a third of the memory and near-identical recall,
  but slightly less precise and queries must repeat the cast expression. This is the fallback
  if memory is short.
- **IVFFlat**: lower recall, and its clusters drift as data grows. Rejected.
- **No vector index (exact scan)**: 100% recall, but scans all 1M rows per query (seconds).
  Rejected for queries; used as the reference when measuring recall.
