# 0015. Don't call the model when there is nothing to answer from

- Status: Accepted (2026-12-07, requested by the owner: "it doesn't have to answer the question")
- Date: 2026-12-07
- Related: spec 003 AC-8 and AC-8a, spec 013, `app/chat/service.py`, `app/chat/prompt.py`

## Context

The system prompt tells Claude to answer only from the `<sources>` it is given and to say when
they don't contain the answer (constitution rule 5). With no uploaded documents the question
was still sent, with an empty `<sources>` block, and Claude answered from general knowledge.
A rule that depends on the model obeying its prompt is not a guarantee.

## Decision

Decide in code, before any model call:

| Situation | What happens |
| --- | --- |
| The user has no document with status `indexed` | No embedding, no retrieval, no Claude call. Fixed reply: upload notes (or: they are still processing) |
| Retrieval returns no passages | No Claude call. Fixed reply: nothing found in your documents |
| Passages found | Normal grounded answer |

Fixed replies stream like answers (`sources: []`, one `delta`), are saved in the chat, write no
chat `llm_usage` row, and end with `done: {usage: null, reason}` where `reason` is
`no_documents`, `processing` or `nothing_found`, so the UI can offer the next step (upload,
ask again).

## Alternatives considered

- **Stronger prompt wording only:** cheaper to write, still probabilistic. Rejected.
- **A relevance threshold on vector scores:** would also catch unrelated questions when
  documents exist (vector search always returns the k nearest chunks), but the right cut-off
  for `text-embedding-3-small` must be measured on an eval set first. Deferred.
- **Refusing at the API (4xx):** the UI would show an error instead of a helpful reply. Rejected.

## Consequences

- No tokens are spent on questions that can't be grounded; the reply is instant.
- An unrelated question while documents exist still reaches Claude with the nearest passages;
  the prompt (and the output guardrails of ADR 0016, once merged) cover that case.
