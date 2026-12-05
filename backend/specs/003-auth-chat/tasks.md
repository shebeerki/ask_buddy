# 003: Accounts, per-user documents and streaming chat, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

Backfilled: T1–T8 were built before this list was written. Tests for each are named in
[plan.md](plan.md#testing).

- [x] T1 Models and migration `0001` (users, documents, chunks, embedding_cache, chat, usage) (ACs: groundwork)
- [x] T2 Auth: signup, login, JWT, `/me`, Google OAuth code flow (AC-1, 2, 3)
    - `test_auth_flow`; token and state-token unit tests in `tests/unit/test_retrieval_prompt_security.py`
- [x] T3 Per-user documents and ingestion (AC-4, 5)
    - `test_upload_index_search_and_isolation`
- [x] T4 Hybrid retrieval: BM25 + HNSW filtered by owner in SQL, RRF (AC-6)
    - `test_upload_index_search_and_isolation`; RRF unit tests
- [x] T5 Chat service: history, prompt, Claude streaming, usage logging; SSE route (AC-7, 8, 9, 10, 11, 12)
    - `test_chat_streams_saves_history_and_usage`; prompt unit tests
- [x] T6 Frontend: landing and auth, chat with streaming and history, documents page, usage panel (AC-1, 7, 8, 9, 11)
- [x] T7 Docker: backend image runs migrations on start; uploads volume; frontend image
- [x] T8 Static checks: ruff and mypy --strict clean
- [ ] T9 By hand: Google sign-in with real credentials (AC-2)
- [ ] T10 By hand: stop an answer mid-stream, delete a chat with confirmation, check cited sources show (AC-7, 8, 11)
- [ ] T11 Retrieval eval set and recall@k baseline in `tests/eval/` (constitution rule 3), before any change to chunking, embedding or ranking
- [ ] T12 Review and accept ADRs 0003 and 0004; set this spec to Done
