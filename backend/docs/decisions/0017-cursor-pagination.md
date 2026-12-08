# 0017. Paginate lists with signed keyset cursors

- Status: Accepted (2026-12-08, chosen by the owner in chat when approving spec 014)
- Date: 2026-12-08
- Related: spec 014 AC-10–AC-12, `app/api/pagination.py`

## Context

Documents and chats were paged with `limit` / `offset`. While a student uploads files or starts
chats, rows are inserted at the top of these lists, so the next offset page repeats items, and a
deletion makes one go missing. Infinite scroll makes this visible. Offsets also get slower as
they grow, though at current sizes that is minor.

## Decision

Every list endpoint takes `limit` and an opaque `cursor`, and returns `next_cursor` (`null` on
the last page). The server pages by key (`WHERE (created_at, id) < (:c, :i)`) on an index that
matches the sort order, with `id` as the tiebreak.

A cursor is base64url JSON `{u: user id, l: list name and filters, k: last key}` plus an
HMAC-SHA256 tag. The key is derived from `JWT_SECRET`. A cursor that fails the check, or belongs
to another user, list or filter, gets 400. The client never builds or reads cursors.

`total` stays on lists that show a count (documents, topics, a topic's documents).

## Consequences

- Inserts between page loads cause no repeats or gaps. Chats are ordered by last activity, so a
  chat active during paging can move to the top; the client dedupes by id.
- No "jump to page 7". The UI scrolls instead of using numbered pages.
- `offset` is removed: a breaking API change, made in the same tasks as the frontend changes.

## Alternatives considered

- **Keep offsets.** Simplest, but has the repeat/gap problem above.
- **Unsigned cursors.** Fine for privacy (every query still filters on the owner), but a
  hand-edited cursor would cause confusing errors instead of a clean 400.
