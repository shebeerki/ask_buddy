# 0021. Review uploads with a model before indexing; hold flagged files, fail closed

- Status: Accepted (2026-12-11, with spec 016)
- Date: 2026-12-11
- Related: spec 016 AC-19–AC-25; ADR 0015; constitution rules 4, 6, 7

## Context

Students are children. Anything uploaded (by a teacher or a student) must be kept out of search
until it is known to be suitable. Keyword lists miss context ("violence" in a history chapter is
fine); a model judges context but can fail or be wrong.

## Decision

- Ingestion becomes parse → chunk → **review** → embed → store. Review sends the parsed text to a
  `Moderator` (Protocol in `app/llm/moderation.py`; Claude in production, a fake in tests) in
  windows of `MODERATION_WINDOW_CHARS`, at most `MODERATION_MAX_WINDOWS` windows spread evenly over
  the file. The model returns fixed JSON (`flagged`, `categories`, `reason`) through structured
  outputs; the document text is wrapped and marked as data (rule 6).
- A flagged file is set to `pending_verification` and **no chunks are stored**. Nothing to filter
  means nothing can leak, whatever the search SQL does.
- If review fails (API error, refusal, timeout) the file is held the same way with
  "Automatic check unavailable" (fail closed).
- An admin's approval sets `review_decision='approved'` and re-queues the file; ingestion then skips
  review. A rejection sets `status='rejected'`. Replacing the file clears the decision.
- Admins are notified per flagged file through their notification streams (ADR 0006).

## Consequences

- One extra model call per window per upload, recorded in `llm_usage` as `moderation`. With
  defaults, a 300-page textbook costs at most 20 calls.
- Sampling a very long file can miss a short passage between windows. Teachers' materials are
  trusted more than this, and admins can reject any resource later from the resources page.
- A false positive costs an admin a review, not a lost upload.

## Alternatives considered

- **Index first, hide until reviewed.** Faster to "ready", but relies on every search filter being
  right, and embeds content that may be rejected.
- **Keyword/regex list only** (ADR 0016 style). Cheap and deterministic, but can't tell a biology
  chapter from explicit content.
- **Fail open when the reviewer is down.** Uploads never wait, but unsuitable content could reach
  students during an outage.
