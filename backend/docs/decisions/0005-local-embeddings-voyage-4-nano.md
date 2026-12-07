# 0005. Embed locally with voyage-4-nano

- Status: Superseded by [ADR 0013](0013-embed-via-voyage-api.md) (2026-12-07)
- Date: 2026-12-04
- Related: `app/llm/embeddings.py` (`LocalEmbedder`), `app/config.py`, spec 002 (open
  question "Embedding provider and dimension")

## Context

Spec 002 defaulted to the hosted Voyage API (`voyage-3.5`), which needs an API key and is paid
per token. `voyage-4-nano` is Voyage's open-weight model (Apache 2.0, ~0.3B parameters,
~700 MB). Voyage's docs list it only as an open-weight model, not on the hosted API.

## Decision

Run `voyageai/voyage-4-nano` inside the backend process with sentence-transformers on CPU
(`EMBEDDING_PROVIDER=local`, the default):

- **1024 dimensions** via Matryoshka truncation, then re-normalised: matches the `vector(1024)`
  columns, so no migration.
- **Prompts:** `encode_query` / `encode_document` add the model's own query and document
  instructions.
- **Pinned revision** `587d8d6dcaec029a9779c2098d6af020e4a07c01`: the model runs Python code
  from its repo (`trust_remote_code`), so an upload to the repo can't change what runs here.
- **float32 on CPU:** measured ~0.84 s per 400-token chunk, against ~3.5 s for the model's
  default bfloat16. A short question embeds in ~0.15–0.2 s.
- **CPU-only PyTorch** from the PyTorch CPU index (no CUDA libraries); backend image ~1.5 GB.
- Loaded in the background at startup; the model is cached in the `hf_models` volume.
- Encoding runs in a worker thread in batches of 8, so a question waits for at most one small
  batch of an upload.

The hosted API stays available (`EMBEDDING_PROVIDER=voyage`, default model `voyage-4-lite`).
The Voyage 4 models share one embedding space, per Voyage's docs.

## Consequences

- No API key and no per-token cost for embeddings; documents never leave the server for
  embedding.
- Ingestion is CPU-bound: a 50-page PDF (~100–150 chunks) takes about 1.5–2 minutes on the
  test machine, which misses spec 002's 60 s target. A GPU, or the hosted API, fixes this.
- The backend uses ~1.5–2 GB more RAM, and a code reload (`uvicorn --reload`) reloads the model.
- Switching to a different model means re-embedding everything: vectors from different models
  are not comparable. `embedding_model` is part of the cache key, so old vectors are never
  reused by mistake.
