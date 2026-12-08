# 014: Topics, with chats that search only the topic's documents, tasks

Rules: one task at a time, each ends with its tests passing and the static checks green (ruff,
mypy, `tsc`). Tick with `- [x]`.

- [ ] T0 Accept ADR 0018 (ADR 0017 is accepted: the owner chose cursors in chat on 2026-12-08)
- [ ] T1 Cursor helpers (ACs: AC-10)
    - `app/api/pagination.py` (`Page[T]`, `encode_cursor`, `decode_cursor`), `app/db/repositories/pagination.py` (keyset condition)
    - Tests: `tests/unit/test_cursor.py`
- [ ] T2 Data model and migration 0002 (ACs: AC-1, AC-3, AC-4, AC-9)
    - `Topic`, `TopicDocument`, `ChatSession.topic_id`, keyset indexes; data step to General
    - Tests: `tests/integration/test_migration_0002.py` (upgrade with existing chats, downgrade)
- [ ] T3 Topics API: CRUD, General, documents of a topic (ACs: AC-1, AC-2, AC-3, AC-4, AC-8, AC-9)
    - `TopicRepository`, `app/api/schemas/topics.py`, `app/api/routes/topics.py`; `POST /documents?topic_id=`
    - Tests: `tests/integration/test_topics.py`
- [ ] T4 Scoped retrieval and chat (ACs: AC-6, AC-7, AC-8)
    - Check `EXPLAIN` for `= ANY` pushdown first (plan, Risks); filtered SQL in `search.py`; `doc_ids` through `HybridRetriever` and `ChatService`; `TOPIC_EMPTY_REPLY`
    - Tests: `tests/integration/test_scoped_retrieval.py`; existing `test_no_documents.py` still passes
- [ ] T5 Suggest documents from the description (ACs: AC-5)
    - `app/topics/service.py`, `POST /topics/suggest-documents`
    - Tests: `tests/unit/test_topic_suggestions.py`, `test_topics.py::test_suggest_does_not_save`
- [ ] T6 Cursor pagination on documents, chats and messages; `q` search (ACs: AC-10, AC-12)
    - Routes, repositories, schemas; update `test_api_flow.py` for the new page shape
    - Tests: `tests/integration/test_pagination.py`
- [ ] T7 Frontend: types, hooks, infinite lists (ACs: AC-11, AC-12)
    - `types.ts`, `topics.ts`, `useInfiniteList.ts`; Library infinite scroll + search; chat list infinite; older messages on scroll-up
- [ ] T8 Frontend: topic switcher and topic dialog (ACs: AC-1–AC-5, AC-7–AC-9)
    - `TopicDialog.tsx`, switcher in `AppLayout.tsx`, scope line and `topic_empty` action in `ChatPage.tsx`, uploads pass `topic_id`
- [ ] T9 Check every AC by hand with the real backend, then set the spec to Done
    - Two topics on different subjects: answers cite only their topic; suggestion picks the right files
    - 60+ chats and 60+ documents: lists load in pages while scrolling; a 100-message chat keeps its scroll position when older messages load
    - Delete a document that is in a topic; delete a topic with chats
