# 007: Prompt caching for chat history, tasks

Rules: one task at a time; each ends with its tests passing and the static checks green. Tick with `- [x]`.

- [x] T1 Settings and validator; `history_window_start` (AC-2)
- [x] T2 `build_messages` breakpoint; `PROMPT_CACHE_ENABLED` (AC-1, 4)
    - `tests/unit/test_prompt_caching.py` incl. the 25-question prefix simulation (AC-3)
- [x] T3 Repository window query; service uses it (AC-2)
    - `test_chat_history_window_is_trimmed_in_batches`
- [x] T4 Usage totals and `done` event carry cache writes; usage panel and answer footer (AC-5)
- [ ] T5 By hand with the real API: two questions, second shows cached tokens (AC-6)
- [ ] T6 Review and accept ADR 0011; set this spec to Done
