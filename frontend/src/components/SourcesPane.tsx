import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, History, LibraryBig, PanelLeftClose, PanelLeftOpen, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useMatch, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { api } from "../lib/api";
import { usePersistentFlag } from "../lib/panes";
import { SESSIONS_KEY } from "../lib/queryKeys";
import type { ChatSessionList, DocumentItem, DocumentList, SchoolClass } from "../lib/types";
import { useClassDocuments, useMyClasses } from "./ClassMaterials";
import { StatusBadge } from "./DocumentStatus";
import { Spinner } from "./ui";

const STEP = 20;
const MAX = 100; // the API's page limit; the Library lists the rest (cursor pages come with spec 014)

type Tab = "sources" | "history";

/** Left pane of the workspace (spec 015 AC-1, AC-3): the documents answers are drawn from, and
 * the chat history, as two tabs. Collapses to a rail of icons on wide screens. */
export function SourcesPane({
  collapsed,
  onCollapse,
  onNavigate,
  onCloseDrawer,
}: {
  collapsed: boolean;
  onCollapse: (value: boolean) => void;
  onNavigate: () => void;
  onCloseDrawer: () => void;
}) {
  const [tabFlag, setTabFlag] = usePersistentFlag("pane.sources.history-tab");
  const tab: Tab = tabFlag ? "history" : "sources";
  const setTab = (t: Tab) => setTabFlag(t === "history");
  const navigate = useNavigate();

  if (collapsed) {
    const rail = "grid size-10 place-items-center rounded-full text-ink-2 hover:bg-surface-2 hover:text-ink";
    return (
      <div className="hidden flex-col items-center gap-1 py-2 lg:flex">
        <button className={rail} onClick={() => onCollapse(false)} aria-label="Expand sources pane" aria-expanded={false}>
          <PanelLeftOpen className="size-4.5" />
        </button>
        <div className="my-1 h-px w-6 bg-line" />
        <button
          className={rail}
          onClick={() => {
            setTab("sources");
            onCollapse(false);
          }}
          aria-label="Sources"
          title="Sources"
        >
          <FileText className="size-4.5" />
        </button>
        <button
          className={rail}
          onClick={() => {
            setTab("history");
            onCollapse(false);
          }}
          aria-label="History"
          title="History"
        >
          <History className="size-4.5" />
        </button>
        <button className={rail} onClick={() => navigate("/chat")} aria-label="New question" title="New question">
          <Plus className="size-4.5" />
        </button>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 px-3 pt-3 pb-2">
        <div role="tablist" aria-label="Pane" className="grid flex-1 grid-cols-2 rounded-full bg-surface-2 p-1 text-sm">
          {(
            [
              ["sources", "Sources", FileText],
              ["history", "History", History],
            ] as const
          ).map(([value, label, Icon]) => (
            <button
              key={value}
              role="tab"
              id={`pane-tab-${value}`}
              aria-selected={tab === value}
              aria-controls={`pane-panel-${value}`}
              onClick={() => setTab(value)}
              className={`inline-flex items-center justify-center gap-1.5 rounded-full py-1.5 font-semibold transition ${
                tab === value ? "bg-surface text-ink shadow-soft" : "text-ink-2 hover:text-ink"
              }`}
            >
              <Icon className="size-3.5" aria-hidden /> {label}
            </button>
          ))}
        </div>
        <button
          onClick={() => onCollapse(true)}
          className="hidden size-9 place-items-center rounded-full text-ink-3 hover:bg-surface-2 hover:text-ink lg:grid"
          aria-label="Collapse sources pane"
          aria-expanded
        >
          <PanelLeftClose className="size-4.5" />
        </button>
        <button
          onClick={onCloseDrawer}
          className="grid size-9 place-items-center rounded-full text-ink-3 hover:bg-surface-2 lg:hidden"
          aria-label="Close"
        >
          <X className="size-4" />
        </button>
      </div>
      <div
        role="tabpanel"
        id={`pane-panel-${tab}`}
        aria-labelledby={`pane-tab-${tab}`}
        className="scrollbar-thin min-h-0 flex-1 overflow-y-auto px-3 pb-3"
      >
        {tab === "sources" ? <SourcesList onNavigate={onNavigate} /> : <HistoryList onNavigate={onNavigate} />}
      </div>
    </div>
  );
}

function SectionHeader({ children }: { children: ReactNode }) {
  return (
    <div className="px-1 pt-2 pb-1.5">
      <span className="text-xs font-semibold text-ink-2">{children}</span>
    </div>
  );
}

/** Loads the next step when the end of the list scrolls into view. */
function useMoreOnScroll(more: (() => void) | null) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !more) return;
    const observer = new IntersectionObserver((entries) => entries[0]?.isIntersecting && more());
    observer.observe(el);
    return () => observer.disconnect();
  }, [more]);
  return ref;
}

function SourceRow({ doc }: { doc: DocumentItem }) {
  return (
    <li className="flex items-center gap-2.5 rounded-xl px-2 py-2 hover:bg-surface-2">
      <FileText className="size-4 shrink-0 text-ink-3" aria-hidden />
      <span className="min-w-0 flex-1 truncate text-sm text-ink" title={doc.filename}>
        {doc.filename}
      </span>
      {doc.status !== "indexed" && <StatusBadge status={doc.status} />}
    </li>
  );
}

/** A class's materials: searched with the user's own documents (spec 016 AC-15). */
function ClassSources({ schoolClass }: { schoolClass: SchoolClass }) {
  const { list, sentinel, items, total } = useClassDocuments(schoolClass.id);
  return (
    <section className="mt-3">
      <SectionHeader>{`${schoolClass.grade_name} materials${total === null ? "" : ` · ${total}`}`}</SectionHeader>
      {list.isLoading && <Skeleton />}
      {total === 0 && <p className="px-1 py-1 text-sm text-ink-3">No materials shared yet.</p>}
      <ul className="space-y-0.5">
        {items.map((d) => (
          <SourceRow key={d.id} doc={d} />
        ))}
      </ul>
      <div ref={sentinel} />
      {list.isFetchingNextPage && <Spinner className="mx-auto mt-2 size-4 text-ink-3" />}
    </section>
  );
}

function SourcesList({ onNavigate }: { onNavigate: () => void }) {
  const [limit, setLimit] = useState(STEP);
  const classes = useMyClasses();
  const { user } = useAuth();
  const staff = user !== null && user.role !== "student";
  // Key under ["documents"], so live status updates (spec 004) patch it like the Library.
  const docs = useQuery({
    queryKey: ["documents", "pane", limit],
    queryFn: () => api<DocumentList>(`/api/v1/documents?limit=${limit}`),
    placeholderData: (prev) => prev,
  });
  const total = docs.data?.total ?? 0;
  const shown = docs.data?.items.length ?? 0;
  const canLoad = shown < total && limit < MAX && !docs.isFetching;
  const sentinel = useMoreOnScroll(canLoad ? () => setLimit((l) => Math.min(l + STEP, MAX)) : null);

  return (
    <>
      {staff && (
        <Link
          to="/classes?tab=materials"
          onClick={onNavigate}
          className="mt-1 flex items-center justify-center gap-1.5 rounded-full border border-line py-2 text-xs font-semibold text-ink-2 hover:bg-surface-2 hover:text-ink"
        >
          <Plus className="size-3.5" aria-hidden /> Upload to a class
        </Link>
      )}
      {classes.map((c) => (
        <ClassSources key={c.id} schoolClass={c} />
      ))}
      {classes.length === 0 && total === 0 && !docs.isLoading && (
        <p className="px-1 py-3 text-sm text-ink-3">{staff ? "You have no classes to show here." : "You are not in a class yet."}</p>
      )}
      {docs.isLoading && <Skeleton />}
      {/* Personal files, where there are any from before uploads went to classes (AC-28). */}
      {total > 0 && <SectionHeader>{`Your own files · ${total}`}</SectionHeader>}
      <ul className="space-y-0.5">
        {docs.data?.items.map((d) => (
          <SourceRow key={d.id} doc={d} />
        ))}
      </ul>
      <div ref={sentinel} />
      {docs.isFetching && !docs.isLoading && <Spinner className="mx-auto mt-2 size-4 text-ink-3" />}
      {shown >= MAX && total > shown && (
        <Link
          to="/documents"
          onClick={onNavigate}
          className="mt-2 flex items-center justify-center gap-1.5 rounded-full border border-line py-2 text-xs font-semibold text-ink-2 hover:bg-surface-2"
        >
          <LibraryBig className="size-3.5" aria-hidden /> All {total} in the Library
        </Link>
      )}
    </>
  );
}

function HistoryList({ onNavigate }: { onNavigate: () => void }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeId = useMatch("/chat/:sessionId")?.params.sessionId;
  const [confirming, setConfirming] = useState<string | null>(null);

  const sessions = useQuery({
    queryKey: SESSIONS_KEY,
    queryFn: () => api<ChatSessionList>(`/api/v1/chat/sessions?limit=${MAX}`),
  });

  const remove = useMutation({
    mutationFn: (id: string) => api<void>(`/api/v1/chat/sessions/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) => {
      queryClient.setQueryData<ChatSessionList>(SESSIONS_KEY, (old) =>
        old ? { items: old.items.filter((s) => s.id !== id), total: old.total - 1 } : old,
      );
      queryClient.removeQueries({ queryKey: ["chat-session", id] });
      if (id === activeId) navigate("/chat");
    },
    onSettled: () => setConfirming(null),
  });

  return (
    <>
      <SectionHeader>Recent chats</SectionHeader>
      {sessions.isLoading && <Skeleton />}
      {sessions.data?.items.length === 0 && <p className="px-1 py-2 text-sm text-ink-3">Your chats will appear here.</p>}
      <ul className="space-y-0.5">
        {sessions.data?.items.map((s) => (
          <li key={s.id} className="group relative">
            <NavLink
              to={`/chat/${s.id}`}
              onClick={onNavigate}
              title={s.title}
              className={({ isActive }) =>
                `block truncate rounded-xl py-2 pr-10 pl-3 text-sm transition ${
                  isActive ? "bg-surface font-semibold text-ink ring-1 ring-line" : "text-ink-2 hover:bg-surface-2 hover:text-ink"
                }`
              }
            >
              {s.title}
            </NavLink>
            {confirming === s.id ? (
              <div className="absolute inset-y-0 right-1 flex items-center gap-1 rounded-lg bg-surface pl-2 shadow-soft">
                <button
                  onClick={() => remove.mutate(s.id)}
                  className="rounded-md px-2 py-1 text-xs font-semibold text-danger-ink hover:bg-danger-soft"
                >
                  {remove.isPending ? <Spinner className="size-3" /> : "Delete"}
                </button>
                <button onClick={() => setConfirming(null)} className="rounded-md px-2 py-1 text-xs text-ink-2 hover:bg-surface-2">
                  Cancel
                </button>
              </div>
            ) : (
              <button
                onClick={() => setConfirming(s.id)}
                className="absolute top-1/2 right-1 -translate-y-1/2 rounded-lg p-2 text-ink-3 transition hover:bg-danger-soft hover:text-danger-ink focus:opacity-100 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100"
                aria-label={`Delete chat “${s.title}”`}
              >
                <Trash2 className="size-3.5" />
              </button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function Skeleton() {
  return (
    <div className="space-y-2 px-1 pt-1">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-8 animate-pulse rounded-xl bg-surface-2" />
      ))}
    </div>
  );
}
