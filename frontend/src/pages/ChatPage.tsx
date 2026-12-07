import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, BookOpen, ExternalLink, FileText, Lightbulb, ShieldAlert, Sparkles, Square, Upload } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import Markdown from "react-markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import remarkGfm from "remark-gfm";
import { DocumentViewer, type CitedPassage, type ViewerDoc } from "../components/DocumentViewer";
import { Alert, Spinner } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { streamChat } from "../lib/sse";
import {
  totalInput,
  type ChatSession,
  type ChatSessionDetail,
  type ChatSessionList,
  type DocumentList,
  type Source,
  type TurnUsage,
} from "../lib/types";
import { SESSIONS_KEY } from "./AppLayout";

interface UiMessage {
  key: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  streaming?: boolean;
  status?: "complete" | "interrupted" | "failed";
  usage?: TurnUsage;
  error?: string;
  notice?: string; // e.g. output guardrails flagged the answer (spec 011)
}

const SUGGESTIONS = [
  "Summarise the key ideas in my notes",
  "Quiz me on the main concepts",
  "Explain the hardest topic simply",
];

const SUGGESTION_TONES = ["bg-brand-soft text-brand-ink", "bg-peach-soft text-peach-ink", "bg-lavender-soft text-lavender-ink"];

let keySeq = 0;
const newKey = () => `m${++keySeq}`;

export default function ChatPage() {
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [streaming, setStreaming] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const justCreatedRef = useRef<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  const docs = useQuery({
    queryKey: ["documents", "count"],
    queryFn: () => api<DocumentList>("/api/v1/documents?limit=1"),
  });

  // Load a session's history when its id changes, except the one this page just created
  // (its messages are already on screen and streaming).
  useEffect(() => {
    if (sessionId && justCreatedRef.current === sessionId) {
      justCreatedRef.current = null; // keep the stream that is filling this new chat
      return;
    }
    abortRef.current?.abort(); // switching chats stops any answer in progress
    setLoadError(null);
    if (!sessionId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    setLoadingHistory(true);
    setMessages([]);
    queryClient
      .fetchQuery({
        queryKey: ["chat-session", sessionId],
        queryFn: () => api<ChatSessionDetail>(`/api/v1/chat/sessions/${sessionId}`),
        staleTime: 0,
      })
      .then((detail) => {
        if (cancelled) return;
        setMessages(
          detail.messages.map((m) => ({
            key: `db${m.id}`,
            role: m.role,
            content: m.content,
            sources: m.sources,
            status: m.status,
          })),
        );
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) navigate("/chat", { replace: true });
        else setLoadError(err instanceof Error ? err.message : "Couldn't load this chat.");
      })
      .finally(() => !cancelled && setLoadingHistory(false));
    return () => {
      cancelled = true;
    };
  }, [sessionId, navigate, queryClient]);

  useEffect(() => () => abortRef.current?.abort(), []);

  // Follow the answer as it grows, unless the user scrolled up to read.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const updateAssistant = useCallback((key: string, patch: (m: UiMessage) => Partial<UiMessage>) => {
    setMessages((prev) => prev.map((m) => (m.key === key ? { ...m, ...patch(m) } : m)));
  }, []);

  async function send(text: string) {
    const question = text.trim();
    if (!question || streaming) return;
    stickToBottom.current = true;
    const userKey = newKey();
    const assistantKey = newKey();
    setMessages((prev) => [
      ...prev,
      { key: userKey, role: "user", content: question, sources: [] },
      { key: assistantKey, role: "assistant", content: "", sources: [], streaming: true },
    ]);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    // Text arrives in small pieces; render them once per frame for smooth output.
    let pending = "";
    let frame = 0;
    const flush = () => {
      frame = 0;
      if (!pending) return;
      const piece = pending;
      pending = "";
      updateAssistant(assistantKey, (m) => ({ content: m.content + piece }));
    };

    try {
      let id = sessionId;
      if (!id) {
        const created = await api<ChatSession>("/api/v1/chat/sessions", { method: "POST", body: "{}" });
        id = created.id;
        justCreatedRef.current = id;
        navigate(`/chat/${id}`);
      }
      await streamChat(
        id,
        question,
        (ev) => {
          switch (ev.event) {
            case "user_message":
              queryClient.setQueryData<ChatSessionList>(SESSIONS_KEY, (old) => {
                const items = old?.items.filter((s) => s.id !== ev.data.session_id) ?? [];
                const now = new Date().toISOString();
                const existing = old?.items.find((s) => s.id === ev.data.session_id);
                const updated = { ...(existing ?? { id: ev.data.session_id, created_at: now }), title: ev.data.title, updated_at: now };
                return { items: [updated, ...items], total: items.length + 1 };
              });
              break;
            case "sources":
              updateAssistant(assistantKey, () => ({ sources: ev.data.sources }));
              break;
            case "delta":
              pending += ev.data.text;
              if (!frame) frame = requestAnimationFrame(flush);
              break;
            case "guardrail": {
              // Streamed text is replaced by the checked answer, which is also what's stored.
              cancelAnimationFrame(frame);
              flush();
              const { content, notice } = ev.data;
              updateAssistant(assistantKey, () => ({
                ...(content !== null ? { content } : {}),
                ...(notice ? { notice } : {}),
              }));
              break;
            }
            case "done":
              cancelAnimationFrame(frame);
              flush();
              updateAssistant(assistantKey, () => ({ streaming: false, status: "complete", usage: ev.data.usage }));
              break;
            case "error":
              cancelAnimationFrame(frame);
              flush();
              updateAssistant(assistantKey, () => ({ streaming: false, status: "failed", error: ev.data.detail }));
              break;
          }
        },
        controller.signal,
      );
    } catch (err) {
      cancelAnimationFrame(frame);
      flush();
      if (controller.signal.aborted) {
        updateAssistant(assistantKey, () => ({ streaming: false, status: "interrupted" }));
      } else {
        const detail = err instanceof Error ? err.message : "The assistant couldn't answer.";
        updateAssistant(assistantKey, () => ({ streaming: false, status: "failed", error: detail }));
      }
    } finally {
      updateAssistant(assistantKey, (m) => (m.streaming ? { streaming: false } : {}));
      setStreaming(false);
      abortRef.current = null;
      void queryClient.invalidateQueries({ queryKey: ["usage"] });
    }
  }

  const noDocuments = docs.data?.total === 0;
  const empty = messages.length === 0 && !loadingHistory;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
        className="scrollbar-thin flex-1 overflow-y-auto"
      >
        <div className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
          {loadingHistory && (
            <div className="flex justify-center py-20">
              <Spinner className="size-6 text-ink-3" />
            </div>
          )}
          {loadError && <Alert>{loadError}</Alert>}
          {empty && !loadError && <EmptyState noDocuments={noDocuments} onPick={send} />}
          <div className="space-y-7">
            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.key} className="flex animate-rise justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-peach-soft px-4 py-2.5 text-[15px] whitespace-pre-wrap text-ink">
                    {m.content}
                  </div>
                </div>
              ) : (
                <AssistantMessage key={m.key} message={m} />
              ),
            )}
          </div>
        </div>
      </div>

      <Composer
        streaming={streaming}
        onSend={send}
        onStop={() => abortRef.current?.abort()}
        placeholder={noDocuments ? "Upload your notes first, then ask about them…" : "Ask anything about your notes…"}
      />
    </div>
  );
}

function EmptyState({ noDocuments, onPick }: { noDocuments: boolean; onPick: (q: string) => void }) {
  return (
    <div className="flex flex-col items-center pt-10 text-center sm:pt-20">
      <div className="relative">
        <div className="absolute inset-0 -z-10 scale-150 rounded-full bg-peach-soft blur-2xl" />
        <div className="grid size-16 place-items-center rounded-3xl bg-brand-soft text-brand-ink shadow-soft">
          <Sparkles className="size-7" />
        </div>
      </div>
      <h1 className="mt-6 font-display text-3xl font-semibold tracking-tight">What are we learning today?</h1>
      <p className="mt-2 max-w-md text-ink-2">
        Answers come from your own notes and documents, with sources you can check.
      </p>
      {noDocuments ? (
        <Link
          to="/documents"
          className="mt-8 inline-flex items-center gap-2 rounded-xl bg-brand px-5 py-3 text-sm font-semibold text-on-brand shadow-soft transition hover:bg-brand-hover hover:shadow-lift"
        >
          <Upload className="size-4" /> Upload your first notes
        </Link>
      ) : (
        <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-3">
          {SUGGESTIONS.map((s, i) => (
            <button
              key={s}
              onClick={() => onPick(s)}
              className="group rounded-2xl border border-line bg-surface p-4 text-left text-sm text-ink shadow-soft transition hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-lift"
            >
              <span className={`mb-2 grid size-7 place-items-center rounded-lg ${SUGGESTION_TONES[i % SUGGESTION_TONES.length]}`}>
                <Lightbulb className="size-3.5" aria-hidden />
              </span>
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Turns citation markers like [2] into links the Markdown renderer shows as chips. */
function linkCitations(text: string): string {
  return text.replace(/\[(\d{1,2})\](?!\()/g, "[$1](#cite-$1)");
}

function AssistantMessage({ message }: { message: UiMessage }) {
  const [highlight, setHighlight] = useState<number | null>(null);
  const waiting = message.streaming && !message.content;

  return (
    <div className="flex animate-rise gap-3.5">
      <div className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-xl bg-brand text-on-brand shadow-soft">
        <Sparkles className="size-4" />
      </div>
      <div className="min-w-0 flex-1">
        {waiting && (
          <div className="flex h-8 items-center gap-2 text-sm text-ink-2">
            <span className="flex gap-1">
              {[0, 150, 300].map((d) => (
                <span key={d} className="size-1.5 animate-bounce rounded-full bg-brand" style={{ animationDelay: `${d}ms` }} />
              ))}
            </span>
            {message.sources.length > 0 ? `Reading ${message.sources.length} passages…` : "Searching your documents…"}
          </div>
        )}
        {message.content && (
          <div className="prose prose-study max-w-none text-[15px] leading-7 prose-headings:font-display prose-headings:font-semibold prose-code:rounded prose-code:bg-surface-2 prose-code:px-1 prose-code:py-0.5 prose-code:font-medium prose-code:before:content-none prose-code:after:content-none prose-pre:ring-1 prose-pre:ring-line">
            <Markdown
              remarkPlugins={[remarkGfm]}
              components={{
                a: ({ href, children }) => {
                  const n = href?.startsWith("#cite-") ? Number(href.slice(6)) : null;
                  if (n !== null && message.sources.some((s) => s.n === n)) {
                    return (
                      <button
                        type="button"
                        onClick={() => setHighlight(n)}
                        className="mx-0.5 inline-flex h-5 min-w-5 -translate-y-0.5 items-center justify-center rounded-md bg-brand-soft px-1.5 align-middle text-[11px] font-bold text-brand-ink no-underline ring-1 ring-brand/20 transition hover:bg-brand hover:text-on-brand"
                        title={message.sources.find((s) => s.n === n)?.filename}
                      >
                        {n}
                      </button>
                    );
                  }
                  return (
                    <a href={href} target="_blank" rel="noreferrer noopener">
                      {children}
                    </a>
                  );
                },
              }}
            >
              {linkCitations(message.content)}
            </Markdown>
            {message.streaming && <span className="ml-0.5 inline-block h-4 w-2 animate-blink rounded-sm bg-brand align-middle" />}
          </div>
        )}
        {message.notice && !message.streaming && (
          <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-warn-soft px-2.5 py-1.5 text-xs text-warn-ink">
            <ShieldAlert className="mt-px size-3.5 shrink-0" aria-hidden />
            {message.notice}
          </p>
        )}
        {message.status === "interrupted" && !message.streaming && (
          <p className="mt-2 text-xs text-ink-3">Stopped.</p>
        )}
        {message.error && (
          <div className="mt-2">
            <Alert>{message.error}</Alert>
          </div>
        )}
        {!message.streaming && message.sources.length > 0 && message.content && (
          <Sources sources={message.sources} highlight={highlight} />
        )}
        {message.usage && (
          <p className="mt-2 text-[11px] text-ink-3">
            {message.usage.time_to_first_token_ms !== null && `First word in ${(message.usage.time_to_first_token_ms / 1000).toFixed(1)}s · `}
            {totalInput(message.usage).toLocaleString()} in
            {message.usage.cache_read_input_tokens > 0 && ` (${message.usage.cache_read_input_tokens.toLocaleString()} cached)`} /{" "}
            {message.usage.output_tokens.toLocaleString()} out tokens
          </p>
        )}
      </div>
    </div>
  );
}

function Sources({ sources, highlight }: { sources: Source[]; highlight: number | null }) {
  const [open, setOpen] = useState(false);
  const [viewing, setViewing] = useState<Source | null>(null);
  const shown = open || highlight !== null ? sources : sources.slice(0, 3);
  // Stable objects: the viewer fetches the file again whenever `doc` changes.
  const doc = useMemo<ViewerDoc | null>(
    () => (viewing ? { id: viewing.document_id, filename: viewing.filename, title: viewing.title } : null),
    [viewing],
  );
  const cited = useMemo<CitedPassage | null>(
    () => (viewing ? { n: viewing.n, page: viewing.page, text: viewing.snippet } : null),
    [viewing],
  );
  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink-2">
        <BookOpen className="size-3.5" /> Sources
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {shown.map((s) => (
          <div
            key={s.chunk_id}
            className={`rounded-xl border p-3 text-xs transition ${
              highlight === s.n ? "border-brand/50 bg-brand-soft shadow-soft" : "border-line bg-surface"
            }`}
          >
            <div className="flex items-center gap-2 text-ink">
              <span className="grid size-4.5 shrink-0 place-items-center rounded-md bg-brand-soft text-[10px] font-bold text-brand-ink">{s.n}</span>
              <FileText className="size-3.5 shrink-0 text-ink-3" />
              <span className="truncate font-medium">{s.filename}</span>
              {s.page !== null && <span className="shrink-0 text-ink-3">p. {s.page}</span>}
            </div>
            {s.heading_path && <div className="mt-1 truncate text-ink-3">{s.heading_path}</div>}
            <p className="mt-1.5 line-clamp-3 text-ink-2">{s.snippet}</p>
            <button
              type="button"
              onClick={() => setViewing(s)}
              className="mt-2 inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 font-medium text-brand-ink hover:bg-brand-soft"
              aria-label={`Open ${s.filename}${s.page !== null ? ` at page ${s.page}` : ""}`}
            >
              <ExternalLink className="size-3.5" aria-hidden />
              {s.page !== null ? `Open at page ${s.page}` : "Open in document"}
            </button>
          </div>
        ))}
      </div>
      <DocumentViewer doc={doc} cited={cited} onClose={() => setViewing(null)} />
      {sources.length > 3 && highlight === null && (
        <button onClick={() => setOpen((v) => !v)} className="mt-2 text-xs font-medium text-brand-ink hover:underline">
          {open ? "Show fewer" : `Show all ${sources.length} sources`}
        </button>
      )}
    </div>
  );
}

function Composer({
  streaming,
  onSend,
  onStop,
  placeholder,
}: {
  streaming: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
  placeholder: string;
}) {
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  function submit() {
    if (!text.trim() || streaming) return;
    onSend(text);
    setText("");
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <div className="bg-gradient-to-t from-canvas via-canvas to-transparent px-4 pt-2 pb-5 sm:px-6">
      <div className="mx-auto max-w-3xl">
        <div className="flex items-end gap-2 rounded-3xl border border-line bg-surface p-2 shadow-lift transition focus-within:border-brand/50 focus-within:ring-4 focus-within:ring-brand/10">
          <textarea
            ref={ref}
            rows={1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={placeholder}
            aria-label="Message"
            className="scrollbar-thin max-h-[200px] flex-1 resize-none bg-transparent px-2.5 py-2 text-[15px] text-ink placeholder:text-ink-3 focus:outline-none focus-visible:outline-none"
          />
          {streaming ? (
            <button
              onClick={onStop}
              className="grid size-9 shrink-0 place-items-center rounded-2xl bg-ink text-canvas transition hover:opacity-85"
              aria-label="Stop answering"
              title="Stop"
            >
              <Square className="size-3.5 fill-current" />
            </button>
          ) : (
            <button
              onClick={submit}
              disabled={!text.trim()}
              className="grid size-9 shrink-0 place-items-center rounded-2xl bg-brand text-on-brand transition hover:bg-brand-hover disabled:bg-surface-2 disabled:text-ink-3"
              aria-label="Send"
            >
              <ArrowUp className="size-4" />
            </button>
          )}
        </div>
        <p className="mt-2 text-center text-[11px] text-ink-3">
          Enter to send · Shift+Enter for a new line · Answers can be wrong, so check the sources.
        </p>
      </div>
    </div>
  );
}
