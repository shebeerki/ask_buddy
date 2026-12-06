# 007: Prompt caching for chat history, plan

Spec: `./spec.md` · Decision: [ADR 0011](../../docs/decisions/0011-prompt-caching-chat-history.md)

## Approach
The prompt is `[system] [earlier messages…] [sources + new question]`. Only the earlier
messages repeat between turns; the last message is new every time, and the next turn stores the
question without its sources, so it never repeats either. So the breakpoint goes on the **last
earlier message** (an explicit block-level `cache_control`), not on the last block.
Automatic caching (top-level `cache_control`) is rejected: it would mark the sources block,
paying the 1.25× write price every turn with no reads.

Each turn adds two messages, well inside the API's 20-block lookback, so the next request finds
the previous write.

The window start is a pure function of how many messages the session has:

```
over  = total − MAX
start = 0                         if over ≤ 0
start = ceil(over / STEP) × STEP  otherwise, STEP = MAX − KEEP
```

With MAX = 40 and KEEP = 20, the window holds 22–40 messages and its start moves every 20
messages (10 questions). Failed messages are excluded before counting, as before.

## Settings
| Setting | Default | Replaces |
| --- | --- | --- |
| `CHAT_HISTORY_MAX_MESSAGES` | 40 | `CHAT_HISTORY_MESSAGES` (20) |
| `CHAT_HISTORY_KEEP_MESSAGES` | 20 | — |
| `PROMPT_CACHE_ENABLED` | true | — |

Validated: `0 < KEEP < MAX`, and `MAX − KEEP` is even, so a trimmed window starts on a question.

## Changes
| Module | Change |
| --- | --- |
| `app/config.py` | The three settings and their validator |
| `app/chat/prompt.py` | `history_window_start()`; `build_messages(..., cache=...)` marks the last earlier message |
| `app/db/repositories/chat.py` | `count_context_messages()`, `context_messages(offset)` |
| `app/chat/service.py` | Loads the window; passes `cache`; reports cache writes in the `done` event |
| `app/db/repositories/usage.py`, `app/api/schemas/chat.py` | Totals include `cache_creation_input_tokens` |
| `frontend/src/lib/types.ts` | `cache_creation_input_tokens` on usage types |
| `frontend/src/pages/AppLayout.tsx` | Usage panel: total input, cached share, reads and writes |
| `frontend/src/pages/ChatPage.tsx` | Answer footer: cached tokens of the turn |

No migration: `llm_usage` already has both cache columns.

## Testing
| AC | Test |
| --- | --- |
| 1, 4 | `tests/unit/test_prompt_caching.py`: breakpoint placement, none without history, none when disabled |
| 2 | same file: `history_window_start` table; start moves only on multiples of STEP |
| 3 | same file: simulated 25-question session, each request's prefix up to its breakpoint is a prefix of the next request, except on trim turns |
| 2 (integration) | `tests/integration/test_api_flow.py::test_chat_history_window_is_trimmed_in_batches` |
| 5 | `test_api_flow.py::test_chat_streams_saves_history_and_usage` (usage totals carry both cache fields) |
| 6 | Manual, with the real API |

## Risks
| Risk | Mitigation |
| --- | --- |
| A future prompt change puts per-request data (time, user name) before the breakpoint | AC-3 test fails; ADR 0011 says the prefix must stay static |
| A proxy or platform rejects `cache_control` | `PROMPT_CACHE_ENABLED=false` |
| Fewer earlier messages right after a trim (22 instead of 40) | Accepted; retrieval runs fresh every turn |
