# 0024. Grade answers with Claude as judge, one call per answer, fixed rubric and structured output

- Status: Accepted (2026-12-13, with spec 018)
- Date: 2026-12-13
- Related: spec 018 AC-9–AC-12, AC-14; constitution rules 5, 6, 7; ADR 0021

## Context

Spec 018 grades answers for faithfulness to the passages, correct citations, and agreement with a
reference answer. These need reading comprehension, so code alone can't grade them. A judge's
output must be machine-readable and stable enough to compare runs.

## Decision

- A `Judge` Protocol with `ClaudeJudge` (real) and `FakeJudge` (tests), in `tests/eval/judge.py`
  (eval-only code, but the same Protocol-and-fake pattern as `app/llm/`, rule 7).
- One call per answer. The input is the question, the numbered passages exactly as the app sent
  them, the answer, and the reference answer, each wrapped in its own tag and marked as data
  (rule 6). The rubric is in the system prompt and versioned (`RUBRIC_VERSION`, written to reports).
- Output through structured outputs (`messages.parse` with a Pydantic model):
  `faithful` (bool) and `unsupported_claims` (list of quotes);
  `citations_ok` (bool) and `bad_citations` (list of `[n]` with a reason);
  `correctness` (1–5) and `reason`;
  `declined` (bool: the answer says the materials don't cover it).
- Unanswerable questions are graded in code first: the app's fixed no-answer reply is a pass with
  no judge call. Otherwise the judge's `declined` decides (a decline passes, anything else fails).
- Model: `ANTHROPIC_MODEL` at effort `medium`, overridable with `--judge-model`. The SDK retries
  transport errors; a missing or invalid verdict is retried once, then reported as "not graded".
- The rubric gets a small calibration set of 10 hand-graded answers (good, unfaithful, bad
  citation, wrong) in `tests/eval/calibration.jsonl`; `run judge-check` reports agreement with it.

## Consequences

- One judge call per answerable question: about 100 extra calls per full answer run.
- The judge is the same model family as the answerer and may be lenient to it. The report states
  the judge model and rubric version; the calibration set shows how far to trust it.
- Changing the rubric makes old and new answer reports not comparable; the version makes that visible.

## Alternatives considered

- **Several judge calls per answer (one per criterion).** Easier prompts, 3× the cost.
- **Embedding similarity to the reference answer.** Cheap and stable, but says nothing about
  faithfulness or citations.
- **A different provider as judge.** Less self-preference, but adds a second provider and key for
  eval only. Can be added later behind the same Protocol.
- **A hosted eval service.** Out of scope (spec 018).
