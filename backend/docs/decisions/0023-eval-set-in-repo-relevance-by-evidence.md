# 0023. Keep the eval set in the repo, mark relevance by evidence text, run against a separate database

- Status: Accepted (2026-12-13, with spec 018)
- Date: 2026-12-13
- Related: spec 018 AC-1–AC-8, AC-15; constitution rules 3, 4, 7; ADR 0001

## Context

Spec 018 needs questions whose correct passages are known, so retrieval can be scored. Chunk ids
and chunk boundaries change whenever the chunker, the corpus or the database changes, so a label
like "chunk 4812" is valid for one index only. The eval must also run the real search SQL without
touching the app's data.

## Decision

- **In the repo.** The corpus (openly licensed chapters, with an `ATTRIBUTION.md`) and the question
  set live under `tests/eval/`. Questions are JSON Lines, one object per line:
  `id`, `question`, `document` (corpus file name), `evidence` (a verbatim quote of 1–3 sentences
  from that file), `reference_answer`, `answerable` (bool), `reviewed` (bool), `source`
  (`drafted` or `written`).
- **Relevance by evidence text.** After indexing, a chunk is relevant to a question when it belongs
  to the question's document and its text, normalised (lower case, whitespace collapsed, PDF
  hyphenation removed), contains the normalised evidence. A question whose evidence matches no
  chunk is a dataset error: `check` lists it and the runner leaves it out of the scores and counts
  it in the report. Labels therefore survive re-chunking; a chunker change that splits the evidence
  shows up as unmatched questions, not as silently wrong scores.
- **Separate database.** Evals run against a database whose name ends in `_eval` on the same
  ParadeDB server, migrated to head. The runner refuses any other database name. One eval teacher,
  one class and one upload batch own the corpus, so searches go through `search_scope_for` and the
  same filtered SQL as the app (rule 4).
- **Same code paths.** Indexing uses `IngestionService` (moderation off for the trusted corpus; the
  content check has its own eval), search uses `HybridRetriever`, answers use `ChatService.answer`.
  The eval adds no second implementation of anything it measures.

## Consequences

- Scores are comparable across chunker and embedding changes, which is what rule 3 asks.
- The corpus adds a few MB to the repo; PDFs over 2 MB each are converted to Markdown instead.
- Evidence must be quoted exactly; `check` catches typos before a run.
- A rerun on an unchanged corpus re-embeds nothing (embedding cache, ADR 0001).

## Alternatives considered

- **Label chunk ids.** Simplest to score, but invalid after any re-chunk or re-index.
- **Label whole documents.** Survives re-chunking, but with 3–5 documents nearly every search "hits"
  the right document; it can't tell good ranking from bad.
- **Judge relevance with an LLM per retrieved chunk.** No labels needed, but costs a call per chunk
  per run, varies run to run, and makes the retrieval eval depend on a model.
- **Run in the app database under a hidden user.** Less setup, but risks mixing eval rows with real
  data and showing up in admin pages.
