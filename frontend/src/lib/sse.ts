// Reads the chat answer stream: Server-Sent Events over a POST response (backend ADR 0004).
// EventSource can't send a POST body or an Authorization header, so this parses the stream
// from fetch() directly and hands each event over as soon as it arrives.

import { API_URL, ApiError, authHeaders, detailOf } from "./api";
import type { Source, Topic, TurnUsage } from "./types";

export type ChatStreamEvent =
  | {
      event: "user_message";
      // content: the question as stored after the input guardrails (spec 010); guardrails: what they did.
      data: { id: number; session_id: string; title: string; content?: string; guardrails?: string[] };
    }
  | { event: "sources"; data: { sources: Source[] } }
  | { event: "delta"; data: { text: string } }
  // Output guardrails (spec 011): the checked answer (when it changed) and what was flagged.
  | { event: "guardrail"; data: { content: string | null; flags: string[]; notice: string | null } }
  // usage is null when the reply didn't come from the model (no documents or no passages found).
  | {
      event: "done";
      data: {
        message_id: number | null;
        usage: TurnUsage | null;
        // set on fixed replies: why there was no answer (spec 013 offers the next step)
        reason?: "no_documents" | "processing" | "nothing_found" | "topic_empty";
      };
    }
  | { event: "error"; data: { detail: string; message_id?: number | null } };

export async function streamChat(
  sessionId: string,
  content: string,
  topic: Topic,
  onEvent: (event: ChatStreamEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_URL}/api/v1/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ content, topic }),
    signal,
  });
  if (!response.ok || !response.body) {
    const body: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, detailOf(body, "The assistant couldn't answer."), body);
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    // Events are separated by a blank line; keep any incomplete tail for the next read.
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const parsed = parseBlock(block);
      if (parsed) onEvent(parsed);
    }
  }
  const last = parseBlock(buffer);
  if (last) onEvent(last);
}

function parseBlock(block: string): ChatStreamEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  if (data.length === 0) return null;
  try {
    return { event, data: JSON.parse(data.join("\n")) } as ChatStreamEvent;
  } catch {
    return null;
  }
}
