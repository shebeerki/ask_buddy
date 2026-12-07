# Design decisions

One file per decision: `NNNN-short-name.md`. A decision is never edited after it is accepted;
a later one supersedes it.

Status values: `Proposed` → `Accepted` → `Superseded by NNNN`

A plan names the decisions it depends on, and the decisions name their spec. A `Proposed`
decision is accepted before the code that depends on it is written (see
[`specs/README.md`](../../specs/README.md)). Decisions 0003–0007 were written alongside or
after their code and are still `Proposed`: accepting them is a task in their spec.

| # | Decision | Status | Date | Spec |
| --- | --- | --- | --- | --- |
| 0001 | [Keep embeddings in a separate cache table](0001-embedding-cache-table.md) | Accepted | 2026-12-03 | 002 |
| 0002 | [BM25 + separate full-precision HNSW index on `chunks`](0002-chunk-search-indexes.md) | Accepted | 2026-12-04 | 002 |
| 0003 | [Documents belong to one user; every search filters on the owner](0003-per-user-documents.md) | Proposed | 2026-12-04 | 003 |
| 0004 | [Stream chat answers as Server-Sent Events](0004-chat-streaming-sse.md) | Proposed | 2026-12-04 | 003 |
| 0005 | [Embed locally with voyage-4-nano](0005-local-embeddings-voyage-4-nano.md) | Superseded by 0013 → 0014 | 2026-12-04 | 002 |
| 0006 | [Push notifications over a WebSocket, stored in Redis](0006-notifications-websocket-redis.md) | Proposed | 2026-12-04 | 004 |
| 0007 | [Replace in place, keep the embedding cache, supersede stale runs](0007-keep-embedding-cache-on-replace-and-delete.md) | Proposed | 2026-12-05 | 005 |
| 0011 | [Cache chat history with one breakpoint and batch-trimmed history](0011-prompt-caching-chat-history.md) | Proposed | 2026-12-06 | 007 |
| 0012 | [Host on Railway: four Dockerfile services, one public origin](0012-host-on-railway.md) | Proposed | 2026-12-06 | 008 |
| 0013 | [Embed with Voyage's API (voyage-4) instead of local voyage-4-nano](0013-embed-via-voyage-api.md) | Superseded by 0014 | 2026-12-07 | 002, 008 |
| 0014 | [Embed with OpenAI text-embedding-3-small; remove Voyage](0014-embed-with-openai.md) | Proposed | 2026-12-07 | 002, 008 |
