# Design decisions

One file per decision: `NNNN-short-name.md`. A decision is never edited after it is accepted;
a later one supersedes it.

Status values: `Proposed` → `Accepted` → `Superseded by NNNN`

A plan names the decisions it depends on, and the decisions name their spec. A `Proposed`
decision is accepted before the code that depends on it is written (see
[`specs/README.md`](../../specs/README.md)). Decisions 0003–0007 and 0012 were written alongside
or after their code; 0012, 0014 and 0015 record choices the owner made in conversation and are
`Accepted`. The rest stay `Proposed` until reviewed: accepting them is a task in their spec.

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
| 0008 | [Run each environment on one EC2 instance with Docker Compose, managed by Terraform](0008-single-ec2-docker-compose.md) | Proposed, set aside (Railway chosen) | 2026-12-05 | 006 |
| 0009 | [Store uploaded files behind a storage interface: local disk or S3](0009-file-storage-local-or-s3.md) | Proposed, set aside | 2026-12-05 | 006 |
| 0010 | [Write log files to a dedicated EBS volume in production, stdout only in development](0010-log-files-on-ebs.md) | Proposed, set aside | 2026-12-05 | 006 |
| 0012 | [Host on Railway: four Dockerfile services, one public origin](0012-host-on-railway.md) | Accepted | 2026-12-06 | 008 |
| 0013 | [Embed with Voyage's API (voyage-4) instead of local voyage-4-nano](0013-embed-via-voyage-api.md) | Superseded by 0014 | 2026-12-07 | 002, 008 |
| 0014 | [Embed with OpenAI text-embedding-3-small; remove Voyage](0014-embed-with-openai.md) | Accepted | 2026-12-07 | 002, 008 |
| 0015 | [Don't call the model when there is nothing to answer from](0015-no-model-call-without-passages.md) | Accepted | 2026-12-07 | 003, 013 |
| 0017 | [Paginate lists with signed keyset cursors](0017-cursor-pagination.md) | Accepted | 2026-12-08 | 014 |
| 0018 | [A topic's scope is an explicit document list, filtered inside both search branches](0018-topic-scope-as-document-list.md) | Proposed | 2026-12-08 | 014 |
| 0019 | [Three roles on the user row, with an approval chain](0019-roles-and-approval-chain.md) | Accepted | 2026-12-11 | 016 |
| 0020 | [Class materials are searched through a class id on every chunk](0020-class-materials-in-search-sql.md) | Accepted | 2026-12-11 | 016 |
| 0021 | [Review uploads with a model before indexing; hold flagged files, fail closed](0021-content-review-before-indexing.md) | Accepted | 2026-12-11 | 016 |
| 0022 | [Subject lives on the upload; a picked topic becomes a document list in the search SQL](0022-subject-on-batch-scope-as-document-list.md) | Accepted | 2026-12-12 | 017 |
| 0023 | [Keep the eval set in the repo, mark relevance by evidence text, run against a separate database](0023-eval-set-in-repo-relevance-by-evidence.md) | Accepted | 2026-12-13 | 018 |
| 0024 | [Grade answers with Claude as judge, one call per answer, fixed rubric and structured output](0024-claude-as-judge-with-rubric.md) | Accepted | 2026-12-13 | 018 |
| 0025 | [A file with the same content as a ready file of the class copies its chunks](0025-copy-chunks-from-same-content.md) | Accepted | 2026-12-14 | 019 |
| 0016 | [Guardrails as deterministic checks around the model](0016-deterministic-guardrails.md) | Proposed (merged into main 2026-12-14; accept after the check by hand) | 2026-12-07 | 010, 011 |
