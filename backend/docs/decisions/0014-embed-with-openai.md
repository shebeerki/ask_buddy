# 0014. Embed with OpenAI text-embedding-3-small; remove Voyage

- Status: Accepted (2026-12-07; chosen by the owner: "use text-embedding-3-small")
- Date: 2026-12-07
- Supersedes: [ADR 0013](0013-embed-via-voyage-api.md) (and, through it, [ADR 0005](0005-local-embeddings-voyage-4-nano.md))
- Related: `app/llm/embeddings.py` (`OpenAIEmbedder`), `app/ingestion/service.py`
  (`recover_and_reindex`), `app/db/repositories/search.py`, specs 002 and 008

## Context

On Railway, Voyage's API rejected document uploads with HTTP 429 (rate limit) on an account
without a payment method, and the local voyage-4-nano model needs 2–3 GB of RAM, more than the
Trial plan allows. The owner chose OpenAI's `text-embedding-3-small` and asked to drop Voyage.

`text-embedding-3-small`: 1536 dimensions by default, shortened by the API's `dimensions`
parameter; up to 8,191 tokens per input and 2,048 inputs per request; billed per token (about
$0.02 per million tokens; check OpenAI's pricing page). It has no query/document input type.

## Decision

- One embedding provider, `OpenAIEmbedder` (plain HTTPS with httpx, no SDK), model
  `text-embedding-3-small`, requested with `dimensions=1024`: the schema (`vector(1024)` in
  `chunks` and `embedding_cache`, the HNSW index) stays as it is.
- Remove `VoyageEmbedder`, `LocalEmbedder` (voyage-4-nano) and the torch and
  sentence-transformers dependencies. `fake` stays for tests.
- Rate limits keep the backoff from ADR 0013: `Retry-After` or 10 s, 20 s, 40 s within a budget
  (60 s for uploads, 3 s for questions); OpenAI's own error message becomes the failure reason.
- **Switching models re-indexes automatically.** Vectors from different models are not
  comparable, so:
  - vector search only considers chunks whose `embedding_model` is the current model;
  - at startup, indexed documents that still have chunks from another model go back to
    `pending` and are processed again (BM25 keeps finding them meanwhile; the old chunks are
    replaced in one transaction when the new ones are ready).

## Alternatives considered

- 1536 dimensions (the model's default): slightly better quality, but a migration of both
  vector columns and the HNSW index. 1024 keeps the schema and almost all of the quality.
- An open-source model in the backend (bge, mxbai, nomic via ONNX): no per-token cost, but RAM
  on Railway and slower CPU embedding. Not chosen now.

## Consequences

- The backend needs `OPENAI_API_KEY`; it refuses to start without one. Document text and
  questions are sent to OpenAI.
- The backend image drops PyTorch (well over 1 GB smaller) and needs far less RAM; no model
  download at startup.
- Existing documents are re-embedded once after the switch (a small one-off token cost).
- `embedding_cache` entries of earlier models are no longer hit; `prune(older_than)` can
  remove them.
