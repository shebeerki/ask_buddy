# 0018. A topic's scope is an explicit document list, filtered inside both search branches

- Status: Proposed
- Date: 2026-12-08
- Related: spec 014 AC-4–AC-9, constitution rule 4, ADR 0002, ADR 0003

## Context

A chat must search only its topic's documents. The owner chose (spec 014, 2026-12-08) to have
topics use either all documents or a list the user confirms. Suggestions from the description
are applied once; they are not a rule that keeps running.

## Decision

- `topics.source_mode` is `all` or `picked`. A `picked` topic stores its documents in
  `topic_documents (topic_id, document_id)`. Foreign keys cascade, so a deleted document leaves
  every topic.
- At question time the service resolves the scope to `None` (`all`) or a list of document ids,
  read with an owner filter. `all` runs today's SQL unchanged.
- `picked` adds `AND c.document_id = ANY(:doc_ids)` to both the BM25 and the vector query, next
  to `owner_id` and `is_current`. `document_id` is already a field of the BM25 index
  (`chunks_search_idx`), so pg_search can apply the filter inside its scan.
- If `EXPLAIN` shows pg_search does not push `= ANY` down, use the form that it does push down
  (`pdb.term_set`, or `IN` with expanded parameters). The rule is the filter's place (inside both
  scans), not its syntax.

## Consequences

- A small topic still gets its full top-k passages, because the filter runs before ranking.
- Answers can be reproduced: the scope is exactly what was saved at question time. Earlier
  answers keep their citations when the topic changes later.
- A topic holds at most 500 documents. The id list is a single bind parameter.

## Alternatives considered

- **Filter fused results in Python.** Breaks rule 4. A topic of 2 documents out of 200 would
  often get no passages at all.
- **Join `topic_documents` inside the search SQL.** Same result, but pg_search is less likely to
  push a join down than a literal list, and the owner check would have to be repeated in the join.
- **Store the description as a live query (a "smart" topic).** The scope would change as uploads
  arrive, without the user seeing it. Out of scope for spec 014.
