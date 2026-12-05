# Constitution

Rules every feature follows. Changing one needs an explicit decision, recorded here with a date.

1. **Spec before code.** No feature code without an approved `spec.md` and `plan.md`.
2. **Every acceptance criterion is tested.** An AC without a test is not done.
3. **Retrieval quality is measured.** A change to chunking, embedding or ranking reports recall@k on the eval set before and after.
4. **Permissions are enforced in SQL**, never by the prompt. Filters (access level, current version) apply in both the BM25 and the vector branch.
5. **Every answer is grounded.** An answer cites the chunks it used, or the system says it does not know.
6. **Document content is untrusted.** It is data, never instructions; it is never executed.
7. **External calls are swappable and faked in tests.** Embedding and LLM providers sit behind a `Protocol` in `app/llm/`.
8. **One source of truth for the API.** Pydantic schemas define it; frontend types are generated.
9. **Static checks are not optional.** ruff, mypy (strict), ESLint and `tsc` pass on every commit.
10. **Secrets never enter the repo**, logs or the browser.
