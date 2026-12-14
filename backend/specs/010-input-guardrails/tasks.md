# 010: Input guardrails for chat questions, tasks

- [x] T1 `app/guardrails/secrets.py`; `app/guardrails/input/`: clean, length, redact, injection rules (AC-1–4)
    - `tests/unit/test_input_guardrails.py`
- [x] T2 Per-user rate limiter in Redis, fail open (AC-5)
    - `tests/integration/test_input_guardrails_api.py`
- [x] T3 Route dependency: guards run before streaming; `user_message` carries the stored text and flags; UI note (AC-3, 6)
- [ ] T4 By hand: paste a fake key, see it redacted; send 11 questions in a minute, see the 429 message
