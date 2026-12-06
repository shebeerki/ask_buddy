# 0011. Cache chat history with one explicit breakpoint and batch-trimmed history

- Status: Proposed
- Date: 2026-12-06
- Related: spec 007, `app/chat/prompt.py`, `app/chat/service.py`

## Context

Each chat request is `[system] [earlier messages] [sources + question]`. The sources and the
question are new every turn (about 3,200 tokens) and are not repeated later: history stores
the question without its sources. The system prompt is about 220 tokens, under Opus 5.5's
512-token caching minimum. History grows by two messages a turn and was a 20-message sliding
window, whose start moves every turn once it is full. Prices (Opus 5.5): input $4/MTok,
5-minute cache write $5/MTok, cache read $0.20/MTok.

## Decision

- One explicit `cache_control` breakpoint on the **last earlier message**. Nothing after it is
  cached.
- History is trimmed **in batches**: grow to 40 messages, then drop to the newest 20+, so the
  prefix stays identical for 10 questions at a time.
- 5-minute TTL.

## Alternatives considered

- **Automatic caching** (top-level `cache_control`): marks the last block, which is the
  sources block. It never repeats, so every turn pays a 1.25× write and never reads. Rejected.
- **Breakpoint with the old sliding window**: the start changes every turn after the 10th
  question, so every turn is a 1.25× write of the whole history; costlier than no caching.
  Rejected.
- **No trimming**: always hits, but the prompt grows without bound and old turns distract.
  Rejected.
- **1-hour TTL**: 2× write price; worth it only if users pause more than 5 minutes between
  questions and come back within the hour. Not now.

## Consequences

- Simulated 20-question chat (input only): $0.448 today → $0.298 (−33%). The uncached sources
  dominate, so savings top out around a third. Long chats also start answering sooner.
- One turn in ten re-writes the trimmed history (about +$0.008).
- Anything per-request (a timestamp, the user's name) must never be put before the breakpoint,
  or every request misses. The AC-3 test guards this.
