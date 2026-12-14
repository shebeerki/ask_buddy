# 018: Evaluation suite, tasks

Rules: one task at a time, each ends with its tests passing and the static checks green (ruff, mypy
strict, `tsc` untouched). Tick with `- [x]`. Paid runs only in T9, after the cost is confirmed.

- [x] T0 Accept ADRs 0023 and 0024 (owner review)
    - Set both to `Accepted`, update `docs/decisions/README.md`

- [x] T1 Refactors the eval needs (no behaviour change)
    - `HybridRetriever.branches()`; `retrieve()` uses it
    - `app/review/check.py::review_sections`; `IngestionService._review` uses it
    - `SearchRepository.hits_by_ids`
    - Tests: `retrieve()` equals `rrf_fuse(branches())`; existing ingestion, review and chat tests
      pass unchanged

- [ ] T2 Eval package skeleton, settings guard, dataset and metrics (AC-1, AC-3, AC-6, AC-15)
    - `tests/eval/__main__.py`, `config.py` (refuse non-`_eval` database), `dataset.py`
      (Question model, JSONL load, `normalise`, `matches`), `metrics.py`
    - mypy and ruff cover `tests/eval`; `.gitignore` for reports
    - Unit tests: metrics, dataset validation, normalise/matches (case, whitespace, hyphenation),
      pytest collects nothing from `tests/eval`

- [ ] T3 Corpus and `setup` (AC-1, AC-5)
    - Pick 3–5 OpenStax chapters (CC BY 4.0), add `corpus/` and `ATTRIBUTION.md`
    - `setup.py`: migrate, eval school/class/teacher/student, index through `IngestionService`
      with moderation off, skip unchanged files
    - Integration test: tiny corpus in a `*_eval` test database is indexed and searchable by the
      eval student; a non-`_eval` name is refused

- [ ] T4 Reports and cost guard (AC-7, AC-14)
    - `report.py` (JSON + Markdown, previous report, diff), `cost.py` (estimate, dated prices,
      confirm, `--yes`)
    - Unit tests for both

- [ ] T5 Retrieval eval (AC-5–AC-8)
    - `retrieval_eval.py` and the `retrieval` and `check` commands
    - Integration tests: evidence chunk found in all three modes on the tiny corpus; zero chat or
      moderation calls

- [ ] T6 Question drafting and the reviewed set (AC-2, AC-3)
    - `draft.py` (structured output, paraphrased questions, `reviewed: false`)
    - Unit test with a fake drafter
    - By hand: draft, review and write 50–100 questions plus ~10 unanswerable; `check` is clean.
      Costs a few Claude calls: confirm the estimate first

- [ ] T7 Judge and answer eval (AC-9–AC-12)
    - `judge.py` (Protocol, `ClaudeJudge`, `FakeJudge`, rubric, `RUBRIC_VERSION`), `answer_eval.py`,
      `answers` and `judge-check` commands, `calibration.jsonl` (10 hand-graded answers)
    - Unit tests: aggregation, unanswerable rules; integration test with `FakeChatModel` and
      `FakeJudge` through `ChatService.answer`

- [ ] T8 Content-check eval (AC-4, AC-13)
    - `moderation/` texts and `labels.json`, `moderation_eval.py`, `moderation` command
    - Unit test with `FakeModerator`

- [ ] T9 Baselines, by hand with real keys (all ACs)
    - `setup`, `retrieval` (embeddings only), then after confirming each estimate: `judge-check`,
      `answers`, `moderation`
    - Commit the three reports as `*baseline*`; add the numbers to `docs/architecture.md`
      ("Measured quality") and the spec 003 open item
    - Mark spec 018 `Done`
