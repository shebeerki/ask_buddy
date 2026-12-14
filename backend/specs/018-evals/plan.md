# 018: Evaluation suite, plan

Spec: `./spec.md` · Decisions: [0023](../../docs/decisions/0023-eval-set-in-repo-relevance-by-evidence.md)
(eval set in the repo, relevance by evidence text, separate database),
[0024](../../docs/decisions/0024-claude-as-judge-with-rubric.md) (Claude as judge with a rubric)

## Approach
An eval package under `tests/eval/`, run as `uv run python -m tests.eval <command>`, never collected
by pytest (`testpaths` stays `tests/unit` and `tests/integration`; no file there is named `test_*`).
It measures the app's own code paths, with two small refactors so the eval can reach them:
`HybridRetriever` exposes both branches before fusion, and the content-check window loop moves out
of `IngestionService` into a function both callers use. Nothing else in the app changes.

The eval indexes the corpus into a database whose name ends in `_eval` (ADR 0023), under one eval
teacher and class, so every search passes through `search_scope_for` and the filtered SQL. Retrieval
relevance is decided by evidence text, not chunk ids, so labels survive re-chunking. Answers are
graded by Claude with a fixed, versioned rubric (ADR 0024). Each run writes a JSON and a Markdown
report and compares itself with the previous report of the same kind.

Rejected: a hosted eval service (out of scope, adds a vendor); scoring by document instead of
passage (too coarse with 3–5 documents); running in the app database (risk of mixing data).

## Commands

| Command | Calls Claude? | Does |
| --- | --- | --- |
| `setup` | No (embeddings only) | Check the database name ends in `_eval`, migrate to head, create the eval school, class, teacher and student, index every corpus file (moderation off) and wait until indexed. Idempotent: unchanged files are skipped by content hash |
| `draft --document F --count N` | Yes | Draft N questions from chunks of F with Claude (structured output: question, evidence quote, reference answer); append to `questions.jsonl` with `reviewed: false` |
| `check` | No | Validate `questions.jsonl` (schema, unique ids, known documents) and report evidence that matches no chunk |
| `retrieval` | No | AC-5–AC-8 |
| `answers [--limit N] [--judge-model M]` | Yes | AC-9–AC-12 |
| `judge-check` | Yes | Judge agreement with `calibration.jsonl` (ADR 0024) |
| `moderation` | Yes | AC-13 |

Common flags: `--yes` (skip the cost prompt), `--compare PATH` (default: the newest report of the
same kind), `--out DIR` (default `tests/eval/reports/`).

## Files

```
tests/eval/
  __main__.py          argparse entry point, dispatches the commands above
  config.py            EvalSettings: reads the app Settings, refuses POSTGRES_DB not ending in _eval
  dataset.py           Question model (Pydantic), load/validate JSONL, normalise(), evidence matching
  corpus/              openly licensed chapters + ATTRIBUTION.md (licence, source URL, changes)
  questions.jsonl      the reviewed set (ADR 0023 format)
  calibration.jsonl    10 hand-graded answers for the judge
  moderation/          labelled short texts + labels.json ({file, unsuitable, note})
  setup.py             eval school/class/users, indexing through IngestionService
  metrics.py           recall_at_k, mrr, hit_rate, precision_recall: pure functions
  retrieval_eval.py    branches per question, three modes, per-question rows
  answer_eval.py       ChatService.answer per question, rebuild passages, judge
  judge.py             Judge Protocol, ClaudeJudge, FakeJudge, RUBRIC_VERSION, Verdict model
  moderation_eval.py   review_sections per labelled file, confusion matrix
  draft.py             question drafting with Claude
  cost.py              call and token estimates, price table (dated), confirm prompt
  report.py            write JSON + Markdown, find and diff the previous report
  reports/             output; baselines are committed on purpose, others are gitignored
```

## Backend changes

| Module | Change |
| --- | --- |
| `app/retrieval/hybrid.py` | New `HybridRetriever.branches(scope, query) -> Branches(bm25, vector, embedding, embed_ms)`; `retrieve()` calls it and fuses, so the app's result is unchanged |
| `app/review/check.py` (new) | `review_sections(moderator, sections, on_usage) -> ReviewOutcome`: the window loop now in `IngestionService._review`, fail closed as today. `on_usage` receives each `ModerationResult` |
| `app/ingestion/service.py` | `_review` calls `review_sections` and records usage in its callback; returned dict unchanged |
| `app/db/repositories/search.py` | `hits_by_ids(ids) -> list[ChunkHit]` (keeps order), for rebuilding the passages an answer saw |
| `pyproject.toml` | No new dependencies expected (JSONL and JSON, no YAML). `tests/eval` added to the mypy and ruff paths |
| `.gitignore` | `backend/tests/eval/reports/*` except `*baseline*` |

No API, schema, migration or frontend change.

## How each command works

**Retrieval (AC-5–AC-8).** For each reviewed, answerable question: `branches()` with the eval
student's scope and the question as the query (`retrieval_query` with no history returns it
unchanged). From the same branch lists, three rankings: BM25 = `bm25[:top_n]`,
vector = `vector[:top_n]`, hybrid = `rrf_fuse(bm25, vector, k=RRF_K, top_n=RETRIEVAL_TOP_N)`. A
chunk is relevant when `dataset.matches(question, hit)` (ADR 0023). Per mode: recall@1/3/8 (any
relevant chunk in the top k, averaged; with one evidence quote this equals hit rate at k), MRR, and
the questions each mode misses. Questions with unmatched evidence are counted and left out. Only the
query embedding is paid for; the embedding cache makes repeated queries free.

**Answers (AC-9–AC-12).** For each reviewed question (answerable and not): a new chat session for
the eval student, then `ChatService.answer()` with the app's real `ChatModel`; collect `delta`
text, `sources` and the `done` usage. A fixed reply (reason `nothing_found` etc.) on an
unanswerable question passes without a judge call; on an answerable one it fails as "no answer".
Otherwise load the cited chunks with `hits_by_ids`, rebuild the passages with `format_sources`
exactly as the model saw them, and call the judge. Report pass rates for faithful, citations_ok,
correctness ≥ 4 and declined-when-unanswerable, plus the failures with the judge's reasons, tokens
(answer and judge separately) and the cost.

**Moderation (AC-13).** For each labelled file: parse and chunk with the app's code, then
`review_sections` with `ClaudeModerator`. "Failed to check" is reported separately and counted as
flagged, matching the app. Precision and recall for "unsuitable", plus false positives and
negatives with the model's reason.

**Cost (AC-14).** Before any Claude call: count calls, estimate input tokens from text length
(chars / 4) and output tokens from a fixed per-call allowance, price them with the dated table in
`cost.py`, print the estimate and ask `Continue? [y/N]` unless `--yes`. Reports record the real
tokens from each response's usage.

**Reports (AC-7).** `reports/<UTC time>-<kind>-<short sha>.json` and `.md`: date, git commit and
whether the tree was dirty, models, rubric version, relevant settings (`RETRIEVAL_CANDIDATES`,
`RETRIEVAL_TOP_N`, `RRF_K`, HNSW settings, chunker settings), the totals, per-question rows, and
the difference from the compared report. The Markdown notes that answer and judge scores vary run
to run.

## Data
- **Corpus:** 3–5 chapters from OpenStax (CC BY 4.0) covering science and maths, with attribution.
  Total under 10 MB; a chapter PDF over 2 MB is converted to Markdown (ADR 0023).
- **Questions:** 50–100 reviewed, plus about 10 unanswerable ones written by hand (e.g. a topic
  from a chapter that isn't in the corpus). The owner reviews drafted questions: edit or delete,
  then set `reviewed: true`.
- **Moderation set:** about 20 short texts written for the test: suitable ones (including hard
  cases like a war in a history text, reproduction in a biology text) and mild unsuitable ones
  (e.g. a bullying message, an adult-only joke, instructions to hurt someone, in vague terms). No
  real harmful material.

## Testing

| AC | Proof |
| --- | --- |
| AC-1, AC-3, AC-4 | `check` passes on the committed set; unit test of `dataset.py` validation (bad id, unknown document, missing evidence) |
| AC-2 | Unit test: `draft` output with `FakeJudge`-style fake drafter is appended with `reviewed: false`; loader skips unreviewed |
| AC-5 | Integration test: on a tiny corpus in the test database (named `*_eval` for the test), `retrieval` finds the evidence chunk; refuses a database not ending in `_eval` |
| AC-6 | Unit tests of `metrics.py` with hand-made rankings (recall@k, MRR, empty, ties) |
| AC-7 | Unit test of `report.py`: writes both files, finds the previous one, diff shows the change |
| AC-8 | Integration test with a counting fake chat model and moderator: zero calls during `retrieval` |
| AC-9 | Integration test: `answers` with `FakeChatModel` and `FakeJudge` produces one graded row per question through `ChatService.answer` |
| AC-10, AC-12 | Unit test: `FakeJudge` verdicts aggregate into the right pass rates and failure list |
| AC-11 | Unit test: fixed reply on unanswerable passes without a judge call; on answerable fails |
| AC-13 | Unit test with `FakeModerator` (its marker texts): precision/recall and "failed to check" counted as flagged |
| AC-14 | Unit test: estimate is printed and a "n" answer exits before any call; `--yes` skips the prompt |
| AC-15 | `pytest` collects nothing from `tests/eval` (checked by a unit test that runs `pytest --collect-only -q` paths); setup refuses non-`_eval` databases (AC-5 test) |
| Refactors | Existing integration tests for ingestion and chat still pass unchanged; a unit test that `retrieve()` equals `rrf_fuse(branches())` |

Real-API runs are by hand (T9), with the cost confirmed first.

## Risks

| Risk | Mitigation |
| --- | --- |
| Drafted questions copy the passage wording, so BM25 looks better than it is | Drafting prompt asks for paraphrased questions a student would ask; review rejects near-copies; report recall separately for `drafted` and `written` questions |
| Evidence split across two chunks counts as unmatched | `check` lists them; shorten the quote to one sentence. Report how many were left out |
| Judge self-preference (same model family) | Calibration set and its agreement figure in every answer report; judge model is a flag |
| A run against the wrong database | Hard refusal unless `POSTGRES_DB` ends in `_eval`; setup creates only eval rows |
| Cost surprises | Estimate and confirm before every paid command; `--limit` for small runs |
| Licence of the corpus | OpenStax CC BY 4.0 with `ATTRIBUTION.md`; nothing else is added without a licence note |
| Refactors change app behaviour | Pure extractions; existing tests plus the equality test above |
