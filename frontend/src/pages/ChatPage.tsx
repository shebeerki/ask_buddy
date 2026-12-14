import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowUp,
  BookOpen,
  ExternalLink,
  FileText,
  FlaskConical,
  Layers,
  Lightbulb,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Upload,
} from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import Markdown, { type Components } from "react-markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import remarkGfm from "remark-gfm";
import { useMyClasses, useSearchable } from "../components/ClassMaterials";
import { TopicPicker, useTopicScope, useTopics } from "../components/TopicPicker";
import { DocumentViewer, type CitedPassage, type ViewerDoc } from "../components/DocumentViewer";
import { Alert, Spinner } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { useMediaQuery, WIDE } from "../lib/panes";
import { SESSIONS_KEY } from "../lib/queryKeys";
import { splitAnswer } from "../lib/answerBlocks";
import { streamChat } from "../lib/sse";
import {
  totalInput,
  type ChatSession,
  type ChatSessionDetail,
  type ChatSessionList,
  type Searchable,
  type Source,
  type Topic,
  type TurnUsage,
} from "../lib/types";

interface UiMessage {
  key: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  streaming?: boolean;
  status?: "complete" | "interrupted" | "failed";
  usage?: TurnUsage;
  error?: string;
  reason?: FixedReason; // a fixed reply: why there was no answer (spec 003 AC-8a, spec 013)
  notice?: string; // guardrails: the question was redacted (spec 010) or the answer flagged (spec 011)
}

type FixedReason = "no_documents" | "processing" | "nothing_found" | "topic_empty";

const SUGGESTIONS = [
  "Summarise the key ideas",
  "Quiz me on the main concepts",
  "Explain the hardest topic simply",
];

/** Where teachers and admins upload: every upload goes to a class (spec 016 AC-29). */
const UPLOAD_PATH = "/classes?tab=materials";

const SUGGESTION_TONES = ["bg-brand-soft text-brand-ink", "bg-peach-soft text-peach-ink", "bg-lavender-soft text-lavender-ink"];

/** Opens a cited document: in the pane beside the chat on wide screens, as a sheet otherwise. */
const OpenDocument = createContext<(source: Source) => void>(() => {});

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

  const { user } = useAuth();
  const wide = useMediaQuery(WIDE);
  const [viewing, setViewing] = useState<Source | null>(null);
  // Stable objects: the viewer fetches the file again whenever `doc` changes.
  const viewingDoc = useMemo<ViewerDoc | null>(
    () => (viewing ? { id: viewing.document_id, filename: viewing.filename, title: viewing.title } : null),
    [viewing],
  );
  const viewingCited = useMemo<CitedPassage | null>(
    () => (viewing ? { n: viewing.n, page: viewing.page, text: viewing.snippet } : null),
    [viewing],
  );
  const closeViewer = useCallback(() => setViewing(null), []);

  // Load a session's history when its id changes, except the one this page just created
  // (its messages are already on screen and streaming).
  useEffect(() => {
    if (sessionId && justCreatedRef.current === sessionId) {
      justCreatedRef.current = null; // keep the stream that is filling this new chat
      return;
    }
    abortRef.current?.abort(); // switching chats stops any answer in progress
    setLoadError(null);
    setViewing(null);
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

  // What the next question is narrowed to (spec 017). Optional; stays picked until changed.
  const topics = useTopics();
  const [topic, setTopic] = useState<Topic>({});
  const topicScope = useTopicScope(topics, topic);

  async function send(text: string, within: Topic = topicScope.effective) {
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
        within,
        (ev) => {
          switch (ev.event) {
            case "user_message":
              if (ev.data.guardrails?.includes("secret_redacted") && ev.data.content !== undefined) {
                const stored = ev.data.content;
                updateAssistant(userKey, () => ({
                  content: stored,
                  notice: "A key or token was removed before sending, so it isn't shared or stored.",
                }));
              }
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
              updateAssistant(assistantKey, () => ({
                streaming: false,
                status: "complete",
                usage: ev.data.usage ?? undefined,
                ...(ev.data.reason ? { reason: ev.data.reason } : {}),
              }));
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

  // Teachers and admins upload (to a class) and try questions; students only ask (spec 016 AC-28).
  const staff = user !== null && user.role !== "student";
  const searchable = useSearchable();
  const noDocuments = searchable?.total === 0;
  const firstName = (user?.full_name || "").trim().split(/\s+/)[0] || null;
  const empty = messages.length === 0 && !loadingHistory;

  /** The question just before an assistant message, to ask it again after a fixed reply. */
  function questionBefore(key: string): string | null {
    const i = messages.findIndex((m) => m.key === key);
    for (let j = i - 1; j >= 0; j--) if (messages[j]?.role === "user") return messages[j]?.content ?? null;
    return null;
  }

  return (
    <OpenDocument.Provider value={setViewing}>
    <div className="relative flex min-h-0 flex-1">
    <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
      {staff && <TestModeBar admin={user?.role === "admin"} narrowed={topicScope.narrowed} />}
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
        className="scrollbar-thin flex-1 overflow-y-auto"
      >
        <div className="mx-auto w-full max-w-3xl px-3 py-5 sm:px-6 sm:py-8 2xl:max-w-4xl">
          {loadingHistory && (
            <div className="flex justify-center py-20">
              <Spinner className="size-6 text-ink-3" />
            </div>
          )}
          {loadError && <Alert>{loadError}</Alert>}
          {empty && !loadError && (
            <EmptyState
              firstName={firstName}
              searchable={searchable}
              noDocuments={noDocuments}
              onPick={(q) => void send(q)}
              hasTopics={topics.length > 0}
              narrowed={topicScope.narrowed}
              staff={staff}
            />
          )}
          <div className="space-y-7">
            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.key} className="flex animate-rise flex-col items-end">
                  <div className="max-w-[88%] rounded-3xl rounded-br-lg bg-surface-2 px-4 py-2.5 text-[15px] break-words whitespace-pre-wrap text-ink sm:max-w-[85%]">
                    {m.content}
                  </div>
                  {m.notice && (
                    <p className="mt-1 flex max-w-[85%] items-center gap-1 text-[11px] text-ink-3">
                      <ShieldCheck className="size-3.5 shrink-0" aria-hidden />
                      {m.notice}
                    </p>
                  )}
                </div>
              ) : (
                <AssistantMessage
                  key={m.key}
                  message={m}
                  staff={staff}
                  // After a fixed reply: materials may have become ready since.
                  onRetry={
                    m.reason && !streaming
                      ? () => {
                          const q = questionBefore(m.key);
                          if (q) void send(q);
                        }
                      : undefined
                  }
                  // Nothing in the picked topic: ask all the materials instead (spec 017 AC-6).
                  onSearchAll={
                    (m.reason === "topic_empty" || m.reason === "nothing_found") && topicScope.narrowed && !streaming
                      ? () => {
                          const q = questionBefore(m.key);
                          setTopic({});
                          if (q) void send(q, {});
                        }
                      : undefined
                  }
                />
              ),
            )}
          </div>
        </div>
      </div>

      <Composer
        streaming={streaming}
        onSend={(q) => void send(q)}
        topicPicker={<TopicPicker topics={topics} scope={topicScope} onChange={setTopic} />}
        topicCount={topicScope.narrowed ? topicScope.count : null}
        onStop={() => abortRef.current?.abort()}
        placeholder={staff ? "Try a question your students might ask…" : "Ask anything about your class materials…"}
        searchable={searchable}
      />
    </div>
    {/* The cited document: a pane beside the chat from 1280 px, over it at 1024–1279 px
        (spec 015 AC-2, plan "Risks"), and today's full-screen sheet below 1024 px. */}
    {wide && viewing && (
      <aside
        aria-label="Document"
        className="absolute inset-y-0 right-0 z-20 w-[min(36rem,92%)] animate-rise border-l border-line bg-surface shadow-lift xl:static xl:z-auto xl:w-[46%] xl:max-w-3xl xl:shadow-none xl:rounded-r-3xl"
      >
        <DocumentViewer variant="pane" doc={viewingDoc} cited={viewingCited} onClose={closeViewer} />
      </aside>
    )}
    {!wide && <DocumentViewer doc={viewingDoc} cited={viewingCited} onClose={closeViewer} />}
    </div>
    </OpenDocument.Provider>
  );
}

/** Tells a teacher or admin that this chat is for trying out materials (spec 016 AC-30). */
function TestModeBar({ admin, narrowed }: { admin: boolean; narrowed: boolean }) {
  const grades = useMyClasses().map((c) => c.grade_name);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-lavender-soft px-4 py-2 text-xs text-lavender-ink lg:rounded-t-3xl">
      <span className="inline-flex items-center gap-1.5 font-semibold">
        <FlaskConical className="size-3.5" aria-hidden /> {admin ? "Admin test mode" : "Teacher test mode"}
      </span>
      <span>
        {narrowed ? "Searches only the topic picked below." : admin ? "Searches the files you uploaded." : grades.length > 0 ? `Searches ${grades.join(", ")} materials.` : ""} Students can't see
        this chat.
      </span>
      <Link to={UPLOAD_PATH} className="ml-auto inline-flex items-center gap-1 font-semibold hover:underline">
        <Upload className="size-3.5" aria-hidden /> Upload to a class
      </Link>
    </div>
  );
}

/** "2 of your documents and 3 class materials", or null when nothing is ready (or loaded). */
function searchedParts(s: Searchable | undefined): string | null {
  if (!s?.total) return null;
  const shared = `${s.class_materials} class material${s.class_materials === 1 ? "" : "s"}`;
  return [s.own ? `${s.own} of your documents` : "", s.class_materials ? shared : ""].filter(Boolean).join(" and ");
}

function EmptyState({
  firstName,
  searchable,
  noDocuments,
  staff,
  hasTopics,
  narrowed,
  onPick,
}: {
  firstName: string | null;
  searchable: Searchable | undefined;
  noDocuments: boolean;
  staff: boolean;
  hasTopics: boolean;
  narrowed: boolean;
  onPick: (q: string) => void;
}) {
  const searched = searchedParts(searchable);
  return (
    <div className="pt-8 sm:pt-16">
      <div className="grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand-ink">
        <Sparkles className="size-6" aria-hidden />
      </div>
      <h1 className="mt-5 font-display text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
        {staff ? "Test your materials" : firstName ? `Hi ${firstName}, what are we studying?` : "What are we studying today?"}
      </h1>
      <p className="mt-3 max-w-xl text-ink-2">
        {narrowed ? "Searching only the topic you picked below. " : searched && `Searching ${searched}. `}
        {staff ? "Ask what a student might ask, and check the answer and its sources." : "Answers come only from your class materials, with sources you can check."}
        {hasTopics && !narrowed && " To narrow it, pick a subject or chapter below. If you don't, everything is searched."}
      </p>
      {noDocuments ? (
        <div className="mt-8 rounded-3xl border border-line bg-canvas p-6">
          <h2 className="font-display text-xl font-semibold">{staff ? "Nothing to test yet" : "No class materials yet"}</h2>
          <p className="mt-1 text-sm text-ink-2">
            {staff
              ? "Upload chapters or notes to a class. Once they are ready, you and the class's students can ask about them."
              : "Your teacher hasn't shared anything that is ready yet. Check back soon."}
          </p>
          {staff && (
            <Link
              to={UPLOAD_PATH}
              className="mt-5 inline-flex items-center gap-2 rounded-full bg-action px-5 py-3 text-sm font-semibold text-on-action transition hover:bg-action-hover"
            >
              <Upload className="size-4" aria-hidden /> Upload class materials
            </Link>
          )}
        </div>
      ) : (
        <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-3">
          {SUGGESTIONS.map((s, i) => (
            <button
              key={s}
              onClick={() => onPick(s)}
              className="group rounded-2xl border border-line bg-canvas p-4 text-left text-sm font-medium text-ink transition hover:-translate-y-0.5 hover:border-line-strong hover:bg-surface"
            >
              <span className={`mb-3 grid size-8 place-items-center rounded-xl ${SUGGESTION_TONES[i % SUGGESTION_TONES.length]}`}>
                <Lightbulb className="size-4" aria-hidden />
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

function AssistantMessage({
  message,
  staff,
  onRetry,
  onSearchAll,
}: {
  message: UiMessage;
  staff: boolean;
  onRetry?: () => void;
  onSearchAll?: () => void;
}) {
  const [highlight, setHighlight] = useState<number | null>(null);
  const waiting = message.streaming && !message.content;

  const components: Components = {
    // Wide tables scroll inside the answer instead of widening the page.
    table: ({ children }) => (
      <div className="-mx-1 overflow-x-auto px-1">
        <table>{children}</table>
      </div>
    ),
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
  };

  return (
    <div className="flex animate-rise gap-3.5">
      <div className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-brand-soft text-brand-ink">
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
            {message.sources.length > 0 ? `Reading ${message.sources.length} passages…` : "Searching the materials…"}
          </div>
        )}
        {message.content && (
          <div className="prose prose-study max-w-none text-[15px] leading-7 prose-headings:font-display prose-headings:font-semibold prose-code:rounded prose-code:bg-surface-2 prose-code:px-1 prose-code:py-0.5 prose-code:font-medium prose-code:before:content-none prose-code:after:content-none prose-pre:ring-1 prose-pre:ring-line break-words prose-pre:overflow-x-auto prose-pre:bg-surface-2 prose-pre:text-ink [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_pre_code]:font-normal [&_pre_code]:text-inherit">
            {splitAnswer(linkCitations(message.content)).map((block, i) =>
              block.kind === "markdown" ? (
                <Markdown key={i} remarkPlugins={[remarkGfm]} components={components}>
                  {block.text}
                </Markdown>
              ) : (
                // A hidden quiz answer (lib/answerBlocks.ts): a real <details>, contents as Markdown.
                <details key={i} className="not-prose my-3 rounded-2xl border border-line bg-canvas px-4 py-2.5 open:pb-1">
                  <summary className="cursor-pointer text-sm font-semibold text-brand-ink select-none">
                    <Markdown remarkPlugins={[remarkGfm]} components={{ ...components, p: ({ children }) => <>{children}</> }}>
                      {block.summary}
                    </Markdown>
                  </summary>
                  <div className="prose prose-study max-w-none pt-1 text-[15px] leading-7">
                    <Markdown remarkPlugins={[remarkGfm]} components={components}>
                      {block.body}
                    </Markdown>
                  </div>
                </details>
              ),
            )}
            {message.streaming && <span className="ml-0.5 inline-block h-4 w-2 animate-blink rounded-sm bg-brand align-middle" />}
          </div>
        )}
        {message.reason && !message.streaming && (
          <div className="mt-3 flex flex-wrap gap-2">
            {staff && message.reason !== "processing" && (
              <Link
                to={UPLOAD_PATH}
                className="inline-flex items-center gap-1.5 rounded-full bg-action px-3.5 py-2 text-sm font-semibold text-on-action transition hover:bg-action-hover"
              >
                <Upload className="size-4" aria-hidden /> Upload class materials
              </Link>
            )}
            {onSearchAll && (
              <button
                type="button"
                onClick={onSearchAll}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink transition hover:bg-surface-2"
              >
                <Layers className="size-4" aria-hidden /> Search all materials
              </button>
            )}
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink transition hover:bg-surface-2"
              >
                <RotateCcw className="size-4" aria-hidden /> Ask again
              </button>
            )}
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
  const openDocument = useContext(OpenDocument);
  const shown = open || highlight !== null ? sources : sources.slice(0, 3);
  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink-2">
        <BookOpen className="size-3.5" /> Sources
      </div>
      {/* grid-cols-1 (minmax(0,1fr)): a long file name can't stretch the column past the screen. */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {shown.map((s) => (
          <div
            key={s.chunk_id}
            className={`rounded-xl border p-3 text-xs transition ${
              highlight === s.n ? "border-brand/50 bg-brand-soft" : "border-line bg-canvas"
            }`}
          >
            <div className="flex items-center gap-2 text-ink">
              <span className="grid size-4.5 shrink-0 place-items-center rounded-md bg-brand-soft text-[10px] font-bold text-brand-ink">{s.n}</span>
              <FileText className="size-3.5 shrink-0 text-ink-3" />
              <span className="min-w-0 flex-1 truncate font-medium" title={s.filename}>
                {s.filename}
              </span>
              {s.page !== null && <span className="shrink-0 text-ink-3">p. {s.page}</span>}
            </div>
            {s.heading_path && <div className="mt-1 truncate text-ink-3">{s.heading_path}</div>}
            <p className="mt-1.5 line-clamp-3 text-ink-2">{s.snippet}</p>
            <button
              type="button"
              onClick={() => openDocument(s)}
              className="mt-2 inline-flex items-center gap-1 rounded-lg px-1.5 py-0.5 font-medium text-brand-ink hover:bg-brand-soft"
              aria-label={`Open ${s.filename}${s.page !== null ? ` at page ${s.page}` : ""}`}
            >
              <ExternalLink className="size-3.5" aria-hidden />
              {s.page !== null ? `Open at page ${s.page}` : "Open in document"}
            </button>
          </div>
        ))}
      </div>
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
  searchable,
  topicPicker,
  topicCount,
}: {
  streaming: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
  placeholder: string;
  searchable: Searchable | undefined;
  topicPicker: ReactNode;
  topicCount: number | null; // files in the picked topic; null when nothing is picked
}) {
  const [text, setText] = useState("");
  const searched = searchedParts(searchable);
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
    <div className="bg-gradient-to-t from-surface via-surface to-transparent px-3 pt-2 pb-[max(1rem,env(safe-area-inset-bottom))] sm:px-6 sm:pb-5">
      <div className="mx-auto max-w-3xl 2xl:max-w-4xl">
        {/* What this question will search (spec 015 AC-5), and the optional topic (spec 017). */}
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          <Link
            to="/documents"
            className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-ink-2 transition hover:bg-surface-2 hover:text-ink"
            title={`${searched ? `Searching ${searched}` : "Searches class materials once they are ready"}. Open the Library.`}
          >
            <Layers className="size-3.5" aria-hidden />
            {topicCount !== null ? `Searching ${topicCount} file${topicCount === 1 ? "" : "s"}` : searchable ? `All documents · ${searchable.total}` : "All documents"}
          </Link>
          {topicPicker}
        </div>
        <div className="flex items-end gap-1.5 rounded-[1.75rem] border border-line-strong/70 bg-canvas p-2 transition focus-within:border-ink-3 focus-within:bg-surface">
          <textarea
            ref={ref}
            rows={1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder={placeholder}
            aria-label="Message"
            className="scrollbar-thin max-h-[200px] min-w-0 flex-1 resize-none bg-transparent px-3 py-2 text-base text-ink placeholder:text-ink-3 focus:outline-none focus-visible:outline-none sm:text-[15px]"
          />
          {streaming ? (
            <button
              onClick={onStop}
              className="grid size-10 shrink-0 place-items-center rounded-full bg-action text-on-action transition hover:bg-action-hover sm:size-9"
              aria-label="Stop answering"
              title="Stop"
            >
              <Square className="size-3.5 fill-current" />
            </button>
          ) : (
            <button
              onClick={submit}
              disabled={!text.trim()}
              className="grid size-10 shrink-0 place-items-center rounded-full bg-action text-on-action transition hover:bg-action-hover disabled:bg-surface-2 disabled:text-ink-3 sm:size-9"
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
