# 014: Topics, with chats that search only the topic's documents, plan

Spec: `./spec.md` · Decisions: [0017](../../docs/decisions/0017-cursor-pagination.md) (cursors),
[0018](../../docs/decisions/0018-topic-scope-as-document-list.md) (topic scope in SQL), 0003, 0015

## Approach
A topic is a row with a `source_mode` (`all` or `picked`) and, for `picked`, a join table of
document ids. Every chat session points at one topic. At question time `ChatService` resolves the
topic to a scope: `None` (all of the owner's documents, today's SQL unchanged) or a list of document
ids, which both retrieval branches filter on with `c.document_id = ANY(:doc_ids)` next to the
existing `owner_id` / `is_current` filters (ADR 0018).

Rejected: a "smart" topic stored as a query and re-evaluated per question (out of scope, and its
results would shift under the user); filtering fused results in Python (breaks rule 4 and returns
too few passages when the topic is small).

"Suggest from description" reuses `HybridRetriever` over all ready documents with the topic's
name + description as the query and a larger candidate pool, then groups passages by document.

Listing endpoints move from `limit`/`offset` to keyset pagination with signed, opaque cursors
(ADR 0017). `total` stays where the UI shows a count.

## API
All under `/api/v1`, all owner-scoped (404 for another user's ids).

Shared page shape: `{ "items": [...], "next_cursor": str | null, "total"?: int }`.
Query: `limit` (1–100, default 20), `cursor` (from the previous page). A cursor for another
user, another list or another filter → 400 `"Invalid cursor."`.

| Method and path | Body / query | Response |
| --- | --- | --- |
| `GET /topics` | `limit`, `cursor` | Page of `TopicOut` (General first, then by name), with `total` |
| `POST /topics` | `{name, description?, source_mode?, document_ids?}` | 201 `TopicOut`; 409 duplicate name |
| `GET /topics/{id}` | | `TopicOut` |
| `PATCH /topics/{id}` | `{name?, description?, source_mode?}` | `TopicOut`; 409 duplicate name; 422 changing General's mode |
| `DELETE /topics/{id}` | | 204; deletes its chats; 409 for General |
| `GET /topics/{id}/documents` | `limit`, `cursor`, `q?` | Page of `DocumentOut` in scope (`all` → all the user's documents), with `total` |
| `PUT /topics/{id}/documents` | `{document_ids: [...]}` (≤ 500) | `TopicOut`; sets mode to `picked`; unknown ids → 422 |
| `POST /topics/{id}/documents` | `{document_ids: [...]}` | `TopicOut`; adds (idempotent) |
| `DELETE /topics/{id}/documents/{document_id}` | | 204 |
| `POST /topics/suggest-documents` | `{name, description}` | `{items: [{document: DocumentOut, score, reason}]}` (≤ 20) |
| `GET /documents` | `limit`, `cursor`, `q?`, `topic_id?` | Page of `DocumentOut`, with `total`; with `topic_id`, each item has `in_topic: bool` (for the picker) |
| `POST /documents` | `?topic_id=` (optional) | As today; also adds the new (or, on 409, the existing) document to that `picked` topic |
| `GET /chat/sessions` | `limit`, `cursor`, `topic_id?` | Page of `ChatSessionOut` (now with `topic_id`), no `total` |
| `POST /chat/sessions` | `{title?, topic_id?}` | 201; no `topic_id` → General |
| `GET /chat/sessions/{id}` | | `ChatSessionDetail`: latest 30 messages oldest-first, plus `messages_cursor` |
| `GET /chat/sessions/{id}/messages` | `limit`, `cursor` | Page of older messages, oldest-first within the page |

`TopicOut`: `id, name, description, source_mode, is_default, document_count, ready_document_count,
chat_count, created_at, updated_at`.

SSE `done.reason` gains `topic_empty` (a `picked` topic with no documents, AC-7).

## Data model
Migration `0002_topics_and_scoped_chats`:

- `topics`: `id uuid pk default uuidv7()`, `user_id fk users ON DELETE CASCADE`, `name text`,
  `description text default ''`, `source_mode text default 'all'` (check `IN ('all','picked')`),
  `is_default bool default false`, `created_at`, `updated_at`.
  - unique index `(user_id, lower(name))` (AC-1)
  - partial unique index `(user_id) WHERE is_default` (one General per user)
- `topic_documents`: `topic_id fk topics ON DELETE CASCADE`, `document_id fk documents ON DELETE
  CASCADE`, `added_at`; pk `(topic_id, document_id)`; index `(document_id)` for the cascade. The
  cascade gives AC-9 (deleting a document removes it from every topic) with no code.
- `chat_sessions.topic_id fk topics ON DELETE CASCADE` (AC-2), index
  `(user_id, topic_id, updated_at DESC, id DESC)`.
- Data step: insert a General topic for every user, set `topic_id` on every existing chat, then
  `SET NOT NULL`. Downgrade drops the column and tables.
- Keyset indexes: `documents (owner_id, created_at DESC, id DESC)` replaces
  `ix_documents_owner_id_created_at`; `chat_sessions (user_id, updated_at DESC, id DESC)` replaces
  `ix_chat_sessions_user_id_updated_at`. Messages already have `(session_id, id)`.

New users get General lazily: `TopicRepository.default_topic(user_id)` does
`INSERT … ON CONFLICT DO NOTHING` then selects, so signup and Google sign-in don't change.

## Backend changes
| Module | Change |
| --- | --- |
| `app/db/models/topic.py` (new) | `Topic`, `TopicDocument`, `SourceMode` |
| `app/db/models/chat.py` | `ChatSession.topic_id`, relationship; new index |
| `app/db/models/document.py` | Keyset index |
| `app/db/repositories/topics.py` (new) | CRUD, `default_topic`, `scope(user_id, topic_id) -> Scope`, set/add/remove documents (owner-checked: ids not owned by the user are rejected), counts, keyset listing |
| `app/db/repositories/pagination.py` (new) | `keyset(stmt, columns, after)` helper building the `(a, b) < (:a, :b)` condition |
| `app/api/pagination.py` (new) | `Page[T]` schema; `encode_cursor` / `decode_cursor`: base64url JSON `{u, l, k}` (user, list + filter, key values) with an HMAC-SHA256 tag keyed from `JWT_SECRET` (separate derived key) |
| `app/db/repositories/documents.py` | `list_page(owner, after, limit, q, doc_ids)`; `status_counts(owner, doc_ids=None)`; `ILIKE` with `%`/`_` escaped |
| `app/db/repositories/chat.py` | `list_sessions_page(user, topic_id, after, limit)`; `messages_page(session, before_id, limit)`; `create_session(…, topic_id)`; `count_by_topic` |
| `app/db/repositories/search.py` | Filtered variants of `_BM25_SQL` / `_VECTOR_SQL` with `AND c.document_id = ANY(:doc_ids)`; unfiltered SQL stays for `all` |
| `app/retrieval/hybrid.py` | `retrieve(owner_id, query, doc_ids=None, candidates=None)` |
| `app/topics/service.py` (new) | `suggest_documents(user_id, name, description)`: retrieve with `k=50`, keep `indexed` docs, group by document (sum of RRF), top 20, reason = best passage's heading path or title; records `embed_query` usage (no session) |
| `app/chat/service.py` | Load the chat's scope; status counts within scope; `picked` with 0 documents → `TOPIC_EMPTY_REPLY`, reason `topic_empty`; pass `doc_ids` to retrieval; log `topic_id`, `scope_size` |
| `app/chat/prompt.py` | `TOPIC_EMPTY_REPLY` |
| `app/api/schemas/topics.py` (new), `chat.py`, `documents.py` | Schemas above |
| `app/api/routes/topics.py` (new) | Routes above; registered in `app/main.py` |
| `app/api/routes/documents.py`, `chat.py` | Cursor params, `q`, `topic_id`; messages endpoint |
| `app/config.py` | `TOPIC_MAX_DOCUMENTS = 500`, `SUGGEST_CANDIDATES = 50`, `SUGGEST_MAX_DOCUMENTS = 20` |

## Frontend changes
Kept minimal; spec 015 builds the final layout on top.

| File | Change |
| --- | --- |
| `src/lib/types.ts` | `Topic`, `Page<T>`, `SourceMode`, `DocumentSuggestion`; `topic_id` on sessions; `in_topic` on documents |
| `src/lib/topics.ts` (new) | Query hooks: `useTopics`, `useTopic`, `useTopicDocuments` (infinite), mutations |
| `src/lib/useInfiniteList.ts` (new) | `useInfiniteQuery` + `IntersectionObserver` sentinel, shared by every list |
| `src/components/TopicDialog.tsx` (new) | Create / edit: name, description, mode (All / Pick), "Suggest from description" with reasons, searchable paged picker with checkboxes; delete with chat count |
| `src/pages/AppLayout.tsx` | Topic switcher above the chat list; chat list filtered by topic, infinite; current topic in the URL (`/chat/:sessionId?` + `?topic=`) |
| `src/pages/ChatPage.tsx` | New chat in the current topic; scope line ("Searching 3 documents in Biology"); `topic_empty` reply offers "Add documents"; older messages load on scroll-up, keeping the scroll position; uploads pass `topic_id` |
| `src/pages/DocumentsPage.tsx` | Cursor pages with infinite scroll; search box (debounced `q`) |

## Testing
Integration tests run against real Postgres with `FakeEmbedder` and a fake chat model.

| AC | Test |
| --- | --- |
| AC-1 | `tests/integration/test_topics.py::test_crud`, `::test_name_unique_case_insensitive`, `::test_other_users_topic_404` |
| AC-2 | `test_topics.py::test_delete_removes_chats_keeps_documents`; `TopicOut.chat_count` asserted |
| AC-3 | `test_topics.py::test_general_created_lazily_and_undeletable`; migration test `test_migration_0002.py` (old chats land in General) |
| AC-4 | `test_topics.py::test_all_mode_includes_later_uploads`, `::test_picked_mode_lists_exactly` |
| AC-5 | `tests/unit/test_topic_suggestions.py` (grouping, ranking, reason, failed docs excluded); `test_topics.py::test_suggest_does_not_save` |
| AC-6 | `tests/integration/test_scoped_retrieval.py`: two documents sharing a term, topic picks one, both branches return only it; `EXPLAIN` shows the filter inside the BM25 custom scan |
| AC-7 | `test_scoped_retrieval.py::test_empty_topic_fixed_reply` (no model or embedding call; `reason=topic_empty`) |
| AC-8 | `test_scoped_retrieval.py::test_change_applies_next_question_old_sources_kept` |
| AC-9 | `test_topics.py::test_document_delete_removes_from_topics`, `::test_upload_with_topic_id_adds` (and on 409) |
| AC-10 | `tests/unit/test_cursor.py` (round trip, tamper, wrong user / list → error); `tests/integration/test_pagination.py`: walk every list with `limit=2` while inserting rows, assert no repeats or gaps |
| AC-11 | Manual (no Vitest yet; constitution gap 2): checklist in tasks T9 |
| AC-12 | `test_pagination.py::test_documents_q_filters_and_pages`, `%` and `_` treated literally |
| NFR p95 | `tests/eval/` timing script once the eval set exists (003 T11); until then `EXPLAIN ANALYZE` numbers recorded in the PR |

## Risks
- **pg_search may not push `document_id = ANY(:ids)` into the BM25 scan.** Then it filters after a
  top-k cut and a small topic gets too few passages. Mitigation: T4 checks `EXPLAIN` first; if it
  isn't pushed down, use pg_search's `pdb.term_set` on `document_id` (or `IN (…)` with expanded
  params), whichever the plan shows inside the custom scan. Recorded in ADR 0018.
- **HNSW with a selective filter returns fewer than k rows.** `hnsw.iterative_scan` is already on;
  for a small scope the planner should use an exact scan through the `(document_id, chunk_index)`
  index. T4 checks both a 1-document and a 300-document scope.
- **Chats move in the list while paging** (they are ordered by last activity). Keyset prevents
  repeats from inserts; a chat touched during paging can jump to the top, so the client dedupes
  by id. Noted in ADR 0017.
- **Breaking the list API.** `offset` goes away; the frontend changes in the same task as each
  endpoint, so no release has a mismatch.
- **Suggestion cost.** One embedding call per click; the button is disabled while running and
  usage is recorded like any query.
