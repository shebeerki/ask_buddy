# 011: Output guardrails for chat answers, tasks

- [x] T1 `app/guardrails/output/answer.py`: citations, uncited, prompt leak, secrets (AC-2–5)
    - `tests/unit/test_output_guardrails.py`
- [x] T2 ChatService: check after streaming, store the checked answer, `guardrail` event before `done`, log flags (AC-1, 6)
    - `tests/integration/test_output_guardrails_api.py`
- [x] T3 UI: replace content and show the notice on `guardrail` (AC-6)
- [ ] T4 By hand: ask something the documents don't cover and see the notice
