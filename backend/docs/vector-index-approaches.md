# Indexing approaches for hybrid search on `chunks`

Options considered for indexing `chunks` (up to ~1M rows, `vector(1024)`) for hybrid
BM25 + vector retrieval. The chosen option and its reasoning are in
[ADR 0002](decisions/0002-chunk-search-indexes.md); the overall design is in
[architecture.md](architecture.md).

The approaches differ in **where the vector index lives** and **how precisely vectors are
stored**. All of them share the same BM25 index for keyword search.

## Shared by every approach: BM25 keyword search

A pg_search (ParadeDB) BM25 index on the text fields (`title`, `heading_path`, `content`)
plus the filter columns (`doc_type`, `access_level`, `is_current`, `document_id`). It answers
"chunks containing *refund policy*, ranked by BM25 score". Because the filter columns are in
the index, filters like `access_level = 'all' AND is_current` run during the index scan,
not afterwards.

---

## Approach A: one ParadeDB index for both BM25 and the vector

This was the approach in the first draft of `specs/002-document-upload/plan.md`.

```sql
CREATE INDEX chunks_search_idx ON chunks USING paradedb (
  id, (title::...), (heading_path::...), (content::...),
  (doc_type::pdb.literal), (access_level::pdb.literal),
  is_current, document_id,
  embedding vector_cosine_ops
);
```

**How it works:** pg_search stores the vectors in its own index structure next to the text
index, so one index answers both keyword and similarity queries. The plan says this needs
pg_search 0.27+. The implementation details are unverified; check the docs for the installed
version.

**Benefits**
- One index to create, maintain and exclude from autogenerate.
- Filters and both kinds of search can potentially run in one engine.

**Drawbacks**
- **Depends on the installed version:** missing on older pg_search, which is why the plan
  needs a fallback.
- **Less tuning control:** pgvector's knobs (`m`, `ef_construction`, `hnsw.ef_search`,
  `hnsw.iterative_scan`) may not apply or may behave differently.
- **Fewer references:** most benchmarks and troubleshooting advice assume pgvector HNSW.
- Changing a vector setting also rebuilds the whole text index, and the reverse.

**Best when:** the installed pg_search supports it and a benchmark on your data shows equal
or better recall and latency.

---

## Approach B: separate BM25 index plus pgvector HNSW at full precision (chosen)

This is the approach chosen in ADR 0002, with high-recall settings (`m = 32`,
`ef_construction = 200`, `ef_search = 200`).

```sql
CREATE INDEX chunks_search_idx ON chunks USING bm25 (id, ...text and filter fields...);
CREATE INDEX chunks_embedding_hnsw_idx ON chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 32, ef_construction = 200);
```

**How HNSW works:** it builds a layered graph where each vector links to about `m` near
neighbours. A search enters at the sparse top layer, moves greedily towards the query, then
descends layer by layer, keeping a candidate list of size `ef_search`. Results are
approximate: very fast, with typically 95–99% recall when tuned.

**Benefits**
- Works on any pg_search version: the two extensions are independent.
- Standard pgvector tuning, widely documented.
- The two indexes can be rebuilt and tuned separately.
- Simple queries: `ORDER BY embedding <=> :q`.

**Drawbacks**
- **Memory:** each 4 KB vector fills most of an 8 KB index page, so the index is about 8 GB at
  1M rows. It should stay in RAM for fast queries, and a rebuild needs about that much
  `maintenance_work_mem`.
- Two indexes to manage.

**Best when:** search accuracy matters more than memory, which is this project's priority.

---

## Approach C: separate BM25 index plus pgvector HNSW on `halfvec` (fallback)

The fallback if the memory for approach B is not available.

```sql
CREATE INDEX chunks_embedding_hnsw_idx
  ON chunks USING hnsw ((embedding::halfvec(1024)) halfvec_cosine_ops)
  WITH (m = 16, ef_construction = 64);
```

**How it works:** the same as B, but the index stores 16-bit floats. The column stays
`vector(1024)` at full precision; only the index copy is smaller. It is an **expression
index** on `embedding::halfvec(1024)`.

**Benefits**
- **About half the memory:** ~2.5–3 GB instead of ~5–6 GB, so more of the index stays cached
  and builds are faster.
- **Negligible recall loss:** embedding models carry no meaningful information below float16.
- Everything from B: works on any pg_search version, standard tuning, separate rebuilds.
- No change to the model or stored data. To switch back to B, rebuild the index.

**Drawbacks**
- **Queries must use exactly the same expression:**
  ```sql
  ORDER BY embedding::halfvec(1024) <=> :q::halfvec(1024)
  ```
  Writing `ORDER BY embedding <=> :q` silently skips the index and scans all 1M rows. Keep
  the query in a single repository function so the expression is written once.
- Slightly more complex SQL than B.

**Best when:** around 1M vectors on a modest container, which matches this project.

---

## Approach D: IVFFlat instead of HNSW (rejected)

```sql
CREATE INDEX ... USING ivfflat (embedding vector_cosine_ops) WITH (lists = 1000);
```

**How it works:** k-means splits the vectors into `lists` clusters. A query compares itself
with the cluster centres, then scans only the nearest `probes` clusters.

**Benefits**
- Faster to build and smaller than HNSW.

**Drawbacks**
- Lower recall than HNSW at the same speed.
- Clusters are computed at build time; as chunks keep being added they drift and the index
  needs rebuilding.
- Must be built after data is loaded, not on an empty table.

**Best when:** the data is static and build time or memory is the main constraint. That
doesn't fit a growing 1M-row table.

---

## For later: binary quantization plus re-ranking

Index `binary_quantize(embedding)` with HNSW (1 bit per dimension, ~32× smaller). Fetch about
200 candidates from it, then re-rank them with exact float distance from the full column.

**Benefits:** a very small index; scales to tens of millions of vectors.
**Drawbacks:** two-stage queries and more code.
**When to revisit:** above ~10M vectors. At 1M it adds complexity for little gain.

---

## How a hybrid query uses the indexes (A, B and C)

```
query text ──▶ BM25 branch:   WHERE content @@@ :q AND filters   ORDER BY score     LIMIT 50
query vec  ──▶ vector branch: WHERE filters                      ORDER BY distance  LIMIT 50
                    │
                    ▼
        Reciprocal Rank Fusion: score(chunk) = Σ 1 / (60 + rank in each list)
                    ▼
                 top n chunks
```

**Filtering in the vector branch:** HNSW finds the nearest `ef_search` candidates first and
applies filters afterwards. If `access_level` excludes 90% of rows, 40 candidates can shrink
to 4 results. With pgvector 0.8+, `SET hnsw.iterative_scan = relaxed_order` keeps the index
searching until enough matching rows are found (`strict_order` keeps exact distance order).
This setting is known to apply to B and C;
whether it applies to A is unverified.

---

## Comparison

| | A: ParadeDB combined | B: HNSW float4 | C: HNSW halfvec | D: IVFFlat |
| --- | --- | --- | --- | --- |
| Index size at 1M | Unknown (benchmark) | ~8 GB | **~2.5–3 GB** | ~4 GB |
| Recall | Unknown | **Highest** | High (≈ B) | Lower; degrades as data grows |
| Version requirement | pg_search 0.27+ | Any | pgvector 0.7+ (halfvec) | Any |
| Tuning control | Limited / unverified | Full | Full | Moderate |
| Query complexity | Simple | Simple | Must match the expression | Simple |
| Number of indexes | 1 | 2 | 2 | 2 |

Sizes are estimates for 1M × 1024 dimensions.

## Recommendation

Use **B** with high-recall settings now (ADR 0002); use **C** if memory runs short. To evaluate **A**:

1. Check versions: `SELECT extname, extversion FROM pg_extension;`
2. Build A and B on a copy of the data.
3. Compare recall@k on the eval set (constitution rule 3) and p50/p95 query latency with
   realistic filters.
4. Record the result as a new ADR that confirms 0002 or supersedes it.
