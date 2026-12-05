# 0004. Stream chat answers as Server-Sent Events over the POST response

- Status: Proposed
- Date: 2026-12-04
- Related: spec 003, `app/api/routes/chat.py`, `app/chat/service.py`, `frontend/src/lib/sse.ts`

## Context

Answers must appear as they are written, like a person typing, with no wait for the whole
reply. Each question is one request and one streamed reply; the server never needs to push
anything between questions.

## Decision

`POST /api/v1/chat/sessions/{id}/messages` returns `text/event-stream` (FastAPI's
`EventSourceResponse`). Events, in order:

| Event | When | Data |
| --- | --- | --- |
| `user_message` | the question is saved | message id, session title |
| `sources` | retrieval is done (tens of ms) | the numbered passages given to the model |
| `delta` | each piece of text from Claude, as it arrives | `{text}` |
| `done` / `error` | the answer is saved | message id and token usage, or a readable error |

The browser reads the stream with `fetch()` and a `ReadableStream` parser, because
`EventSource` can't send a POST body or an `Authorization` header. Pieces are rendered once per
animation frame.

## Why not WebSockets

- The traffic is one request and one streamed response; SSE is exactly that, over plain HTTP.
  WebSockets add a second protocol, connection state, their own auth handshake and reconnect
  logic, for no latency gain: both deliver each piece as soon as the server writes it.
- SSE works through ordinary HTTP middleware, proxies and the existing bearer-token auth.
- Stopping an answer is just aborting the request; the server sees the disconnect, stops the
  model stream and saves the partial answer as `interrupted`.

Revisit if the app needs server-initiated messages (e.g. collaborative chats or live document
status), where a WebSocket would carry several kinds of events on one connection.

## Consequences

- Time to first word is dominated by the model: about 1–2 s with Claude Opus 5.5 at `low`
  effort in our measurements, with an occasional much slower turn (12.5 s seen once) because
  the model always thinks first. `ANTHROPIC_MODEL` and `ANTHROPIC_EFFORT` are settings, so a
  faster model can be chosen without code changes.
- A reverse proxy in front of the API must not buffer `text/event-stream` responses (for nginx:
  `proxy_buffering off`).
