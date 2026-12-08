# 014: Topics, with chats that search only the topic's documents

Status: Approved · Owner: Shebeer · Date: 2026-12-08 · Approved in chat on 2026-12-08 with the
defaults below · Plan: [plan.md](plan.md) · Tasks: [tasks.md](tasks.md) · Requested in chat
("user will be given option to create topics and also option for selecting the documents based
on the topic description and all documents or user picked docs. also the document list, chat
history and other listing apis should have pagination.")

## Problem
Every question searches every document the user owns. A student revising two subjects gets
passages from the wrong subject cited, and has no way to keep a subject's chats together. The
chat history is one flat list of up to 100 chats, and a long chat loads all its messages at once.

## User stories
- **US-1** As a student, I want to create a topic (name and description) for each subject, so my
  chats for that subject stay together.
- **US-2** As a student, I want to choose which documents a topic searches: all of them, the ones
  that match the topic's description, or the ones I tick, so answers cite only that subject.
- **US-3** As a student, I want to change a topic's documents later, for example after uploading
  a new chapter.
- **US-4** As a student with many documents, chats or topics, I want every list to load in pages,
  so the app stays fast.

## Acceptance criteria
Topics
- **AC-1** (US-1) A user can create, rename, edit the description of, and delete a topic. Name:
  1–80 characters, unique per user (case-insensitive). Description: up to 1,000 characters.
  Another user's topic returns 404.
- **AC-2** (US-1) Deleting a topic deletes its chats, after a confirmation that says how many
  chats will go. Its documents are kept.
- **AC-3** (US-1) Every new chat belongs to exactly one topic. Chats that exist before this spec,
  and chats started without choosing a topic, go to a "General" topic that every user has. It
  uses all documents and cannot be deleted.

Documents of a topic (source scope)
- **AC-4** (US-2) A topic has a source mode:
  - `all`: every document of the user, including ones uploaded later;
  - `picked`: exactly the documents in its list.
- **AC-5** (US-2) "Suggest from description" ranks the user's ready documents against the topic's
  name and description with the same hybrid search used for answers, and returns the matching
  documents with a short reason (the best-matching passage title or heading). The user reviews the
  suggestion and saves it as a `picked` list; nothing is saved without that confirmation.
- **AC-6** (US-2) A question in a chat searches only its topic's documents. The document filter
  runs inside the SQL of both the BM25 and the vector branch (constitution rule 4); it is never a
  step after the search.
- **AC-7** (US-2) If a `picked` topic has no ready documents, the fixed "nothing to answer from"
  reply (ADR 0015) says the topic has no documents and offers to add some. The model is not called.
- **AC-8** (US-3) Documents can be added to or removed from a topic at any time. The change applies
  to the next question; earlier answers and their citations stay as they were.
- **AC-9** (US-3) Deleting a document removes it from every topic. A document uploaded from inside
  a `picked` topic's chat is added to that topic.

Pagination
- **AC-10** (US-4) Every list endpoint is paginated with `limit` (1–100, default 20) and a cursor
  (`next_cursor`, `null` on the last page): documents, topics, a topic's documents, chats (all or
  per topic), and a chat's messages (newest page first). Items do not repeat or go missing when
  rows are added between page loads.
- **AC-11** (US-4) The UI loads more as the user scrolls: the chat list, the topic's sources list,
  the Library, and older messages when scrolling up in a long chat (keeping the reading position).
- **AC-12** (US-4) Search in the Library and in the document picker filters by file name on the
  server (case-insensitive contains), with the same pagination.

## Scope
In scope:
- Topics API, data model and migration (including moving existing chats to "General").
- Document filter in hybrid retrieval and in `ChatService`.
- Cursor pagination for the listing endpoints above, and infinite scroll in the UI.
- Minimal UI to create a topic, pick its documents and switch topics. The full three-pane
  workspace look is spec 015.

Out of scope (not built in this spec):
- Topic rules that keep matching new uploads automatically (a "smart" topic). `all` covers "every
  document"; anything else is an explicit list.
- Sharing topics between users; a document's own folders or tags.
- Learning goals, quizzes, flashcards (the screenshots show them; each would be its own spec).

## Non-functional requirements
- Retrieval with a topic filter of up to 500 documents is not slower than today's unfiltered
  search by more than 20% at p95 (measured on the eval set once it exists; constitution rule 3
  applies because the filter changes ranking candidates).
- A topic's `picked` list holds at most 500 documents.
- Cursors are opaque to the client and tamper-safe: a cursor from one user or list is rejected by
  another (400).
- Logs carry `topic_id` and the number of documents in scope, never names or descriptions.

## Resolved questions (defaults approved 2026-12-08)
- [x] Is "based on the topic description" a one-time suggestion the user confirms (AC-5), or should
  the topic keep adding matching documents as they are uploaded? Default: one-time suggestion, with
  a "Suggest again" button. A live rule would be a later spec.
- [x] Should a chat be able to narrow further than its topic (tick a few of the topic's documents for
  one question)? Default: no; change the topic's documents instead.
- [x] Offset pagination (today's `limit`/`offset` + `total`) or cursors? Default: cursors (AC-10),
  because offsets skip or repeat items while new chats and uploads arrive. The response keeps
  `total` for lists where the UI shows a count (documents, topics).
- [x] Can a chat move to another topic? Default: no; start a new chat in the other topic.
