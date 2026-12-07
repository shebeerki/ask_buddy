# 0013. Embed with Voyage's API (voyage-4) instead of local voyage-4-nano

- Status: Superseded by [ADR 0014](0014-embed-with-openai.md) (2026-12-07)
- Date: 2026-12-07
- Supersedes: [ADR 0005](0005-local-embeddings-voyage-4-nano.md)
- Related: `app/llm/embeddings.py` (`VoyageEmbedder`), `app/config.py`, spec 008 (Railway)

## Context

ADR 0005 ran voyage-4-nano inside the backend: no key, but 2–3 GB of RAM while embedding, a
~700 MB model download, about 0.8 s per 400-token passage on CPU, and memory pressure that
once crashed the host. On Railway that RAM doesn't fit the Trial plan (1 GB per service) and
costs ~$20–30 a month on Hobby.

Voyage's docs (checked 2026-12-07):
- API models voyage-4-large, voyage-4, voyage-4-lite: 1024 dimensions by default
  (256/512/1024/2048), 32,000-token context, `input_type` query/document.
- "All embeddings created with the 4 series are compatible with each other."
- Prices per million tokens: voyage-4-large $0.12, voyage-4 $0.06, voyage-4-lite $0.02.
  "The first 200 million tokens … are free for every account."
- Basic rate limits for voyage-4: 2,000 requests and 8M tokens per minute.

## Decision

- `EMBEDDING_PROVIDER=voyage` by default, `EMBEDDING_MODEL=voyage-4`, 1024 dimensions
  (unchanged schema, `vector(1024)`).
- voyage-4 rather than -lite: better retrieval quality for a small price difference, and the
  free 200M tokens cover thousands of documents either way. `voyage-4-lite` is one setting away.
- The local provider stays available (`EMBEDDING_PROVIDER=local`) for offline use.

## Consequences

- The backend needs `VOYAGE_API_KEY`; it refuses to start without one when the provider is
  `voyage`. Document text and questions are sent to Voyage.
- Backend RAM drops to about 0.4 GB; no model download; embedding a passage is one API call.
- **No re-indexing:** passages embedded by voyage-4-nano stay searchable with voyage-4 queries,
  because the 4 series shares compatible embeddings (Voyage's statement above). New and
  replaced files are embedded with voyage-4. `chunks.embedding_model` records which model
  produced each vector; the cache is keyed by model, so nano entries simply stop being hit.
- Moving outside the 4 series later (or changing the dimension) does need a re-index.
- torch and sentence-transformers remain dependencies while the local provider exists; the
  backend image stays ~1.4 GB. Making them optional would shrink it.
