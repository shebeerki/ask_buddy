# 018: Evaluation suite for retrieval, answers, "I don't know" and the content check

Status: In progress (approved 2026-12-13, defaults accepted in chat) · Owner: Shebeer · Date: 2026-12-13 ·
Requested in chat on 2026-12-13 ("add a spec for evals here in the project") · Decisions:
[0023](../../docs/decisions/0023-eval-set-in-repo-relevance-by-evidence.md),
[0024](../../docs/decisions/0024-claude-as-judge-with-rubric.md)

## Problem
Constitution rule 3 says a change to chunking, embedding or ranking reports recall@k on an eval set
before and after, but there is no eval set (`tests/eval/` is empty; spec 003 lists it as open). Today
nobody can say whether hybrid search beats BM25 or vector search alone, whether answers stay within
their sources and cite them correctly, whether the app says "I don't know" when the materials don't
cover a question, or how often the content check (ADR 0021) flags a suitable file or misses an
unsuitable one. Tests with fake models prove the plumbing, not the quality.

## User stories
- **US-1** As the developer, I want a fixed set of questions with known answering passages, so that I
  can measure retrieval and compare a change against the last run.
- **US-2** As the developer, I want to see hybrid search next to BM25-only and vector-only on the same
  questions, so that I know what the fusion is worth.
- **US-3** As the developer, I want answers graded for faithfulness to their sources, correct
  citations and correctness, so that I can change the prompt or model without guessing.
- **US-4** As the developer, I want questions the materials can't answer, so that I can check the app
  declines instead of making something up.
- **US-5** As an admin, I want the content check measured on labelled files, so that I know how often
  it holds a good file or lets a bad one through.

## Acceptance criteria
Dataset
- **AC-1** (US-1) The eval set lives in the repo under `tests/eval/`: a small corpus of learning
  materials (licensed for this use) and a questions file. Each question records the document and the
  passage text that answer it, so it stays valid when chunk ids change.
- **AC-2** (US-1) Questions can be drafted by a script that asks Claude for questions from chunks of
  the corpus. A drafted question enters the set only after a person marks it reviewed; the runner
  skips unreviewed ones.
- **AC-3** (US-4) The set includes questions the corpus does not answer, marked as such.
- **AC-4** (US-5) A separate labelled set of files for the content check, each marked suitable or
  unsuitable, including hard suitable cases (e.g. a war in a history chapter, reproduction in a
  biology chapter).

Retrieval eval (US-1, US-2)
- **AC-5** One command indexes the corpus into a separate eval database and runs every reviewed
  question through the real search SQL, with the same permission filters as the app.
- **AC-6** It reports recall@k (k = 1, 3, 8), MRR and hit rate at the top-n given to the model, for
  three modes: BM25 only, vector only and hybrid (RRF), with the app's current settings.
- **AC-7** Each run writes a report (JSON plus a Markdown table) with the date, git commit, embedding
  model, settings and per-question results, and prints the change from a chosen earlier report.
- **AC-8** The retrieval eval calls no chat model; its only paid calls are embeddings, and the
  embedding cache (ADR 0001) makes a rerun of an unchanged corpus nearly free.

Answer eval (US-3, US-4)
- **AC-9** Answers are produced by the app's own answering path (same prompt, model and settings).
- **AC-10** Claude grades each answer as a judge against a written rubric, with structured output:
  faithful to the given passages (yes/no with the unsupported claim quoted), citations point at
  passages that support the cited sentence, and agreement with the reference answer (1–5).
- **AC-11** For unanswerable questions, a fixed no-answer reply or an answer that declines counts as
  a pass; any answer that asserts facts counts as a fail.
- **AC-12** The report gives the pass rate per criterion and lists the failing questions with the
  judge's reason.

Content-check eval (US-5)
- **AC-13** The labelled files go through the real moderation step (ADR 0021). The report gives
  precision and recall for "unsuitable", the false-positive and false-negative files, and how many
  failed to check (which the app holds, fail closed).

Cost and safety
- **AC-14** Before any run that calls Claude, the runner prints the number of calls and an estimated
  cost and asks to continue (a flag skips the prompt for unattended runs). The report records tokens
  used, taken from the API's usage figures.
- **AC-15** Evals never run as part of `pytest` or CI by default, and never touch the app's database
  or users. A small unit test checks the metric code (recall, MRR, precision) with hand-made data.

## Scope
In scope:
- The eval set, a question-drafting script, the runner, three evals, reports.
Out of scope (not built in this spec):
- Changing chunking, embeddings, ranking, the prompt or the model. This spec only measures them;
  improvements are later specs that quote these numbers.
- A dashboard, or tracking results in a hosted eval service.
- Running evals in CI on every commit.
- Grading by users in the app (thumbs up or down).

## Non-functional requirements
- A retrieval run over 100 questions finishes in under 2 minutes on a laptop, once the corpus is indexed.
- Judge calls use structured outputs and retry once on failure; a question that still fails is
  reported as "not graded", never as a pass.
- Same inputs give the same retrieval numbers run to run. Answer and judge numbers may vary; the
  report says so.
- Reports contain no secrets and no student data (the corpus is eval material only).

## Open questions
All answered 2026-12-13: the owner accepted every default below.
- [x] Which materials make up the corpus? Default: 3–5 openly licensed chapters (e.g. OpenStax
  science and maths), 50–100 questions, plus about 10 unanswerable ones.
- [x] Judge model? Default: the app's `ANTHROPIC_MODEL`. A judge from the same model family may
  favour its own answers; accept this for now and note it in the report.
- [x] Where do unsuitable test files for the content check come from, safely? Default: short
  made-up texts written for the test, kept mild, no real harmful material.
- [x] Pass thresholds that would fail a change? Default: none in this spec; record a baseline first,
  set thresholds in a later spec.
