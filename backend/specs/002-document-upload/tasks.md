# 002: Document upload and listing, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

Ticked in a review on 2026-12-05 against the code and tests; most of the code was built together
with spec 003. A task stays open while any test it names is missing.

- [ ] T0 Tooling: `make check` runs ruff, mypy (strict), ESLint and `tsc`; a pre-commit hook runs it (constitution rule 9)
    - Done: ruff and mypy config in `pyproject.toml`; `tsc -b` in `frontend/package.json`
    - Open: Makefile, ESLint config, pre-commit hook
- [x] T1 Settings and migration (ACs: groundwork for all)
    - `app/config.py`; migration `0001_users_documents_chunks_chat_usage` with both search indexes (ADR 0002)
- [x] T2 SQLAlchemy models, `DocumentRepository` and `EmbeddingCacheRepository`
- [ ] T3 `Embedder` protocol, `FakeEmbedder`, `LocalEmbedder`, `VoyageEmbedder` with batching, timeout, 3 retries (AC-16)
    - Done: protocol and all three embedders; `tests/unit/test_local_embedder.py`
    - Open: unit test for `VoyageEmbedder` retries with a fake HTTP layer (fails twice then succeeds; fails three times)
- [x] T4 Validation and parsers (AC-6, AC-7): `tests/unit/test_chunker_parsers.py`
- [x] T5 Chunker with `page_number` for PDFs: `tests/unit/test_chunker_parsers.py`
- [ ] T6 `IngestionService.process` (AC-2, AC-7, AC-15)
    - Done: status flow, cached embeddings (`test_reprocessing_uses_the_embedding_cache`)
    - Open: integration test where embedding fails: status `failed`, readable `error`, no chunks
    - Open: integration test where a PDF has no text: status `failed`, error "No text found"
- [ ] T7 Routes: POST, GET list, GET one (AC-1, 5, 6, 7, 13, 17)
    - Done: `test_upload_index_search_and_isolation`, `test_upload_rejections`
    - Open: AC-13 paging test (`limit` default 20, max 100, `offset`, `total`)
- [ ] T8 Index checks (AC-3, AC-4) and startup recovery (AC-18)
    - Done: BM25 and vector hits in `test_upload_index_search_and_isolation`
    - Open: `EXPLAIN` shows `chunks_embedding_hnsw_idx` for the vector query
    - Open: integration test: a document left `processing` is reset and processed on startup
- [ ] T9 Generated frontend types (constitution rule 8)
    - Generate `frontend/src/lib/types.ts` from the OpenAPI schema (`make api-types`) instead of writing it by hand
- [x] T10 Documents data hooks (AC-12): superseded by spec 004 (pushed, not polled)
- [ ] T11 Upload form and documents list (AC-8, 9, 10, 11, 14, 15)
    - Done: built in `frontend/src/pages/DocumentsPage.tsx`
    - Open: set up Vitest + Testing Library; one test per AC
- [ ] T12 By hand: upload a `.md`, `.txt` and `.pdf`, a duplicate, a 25 MB file and a `.exe`; confirm every AC
- [ ] T13 Review and accept ADR 0005 (it changes the 60 s processing target: amend the target or keep the hosted API as the default); set this spec to Done
