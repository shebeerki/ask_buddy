import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, FileText, LogOut, Menu, MessageSquare, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, NavLink, Outlet, useMatch, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { Avatar, Logo, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { totalInput, type ChatSessionList, type UsageTotal } from "../lib/types";

export const SESSIONS_KEY = ["chat-sessions"] as const;

export default function AppLayout() {
  const { user, loading } = useAuth();
  const [open, setOpen] = useState(false); // sidebar on small screens

  if (loading) {
    return (
      <div className="grid h-full place-items-center">
        <Spinner className="size-6 text-ink-3" />
      </div>
    );
  }
  if (!user) return <Navigate to="/" replace />;

  return (
    <div className="flex h-full">
      {open && <div className="fixed inset-0 z-30 bg-ink/30 backdrop-blur-sm lg:hidden" onClick={() => setOpen(false)} />}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-[min(18rem,85vw)] flex-col pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] lg:w-72 lg:pt-0 lg:pb-0 border-r border-line bg-surface-2/60 backdrop-blur transition-transform max-lg:bg-surface lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <Sidebar onNavigate={() => setOpen(false)} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-3 border-b border-line bg-surface px-3 pt-[max(0.75rem,env(safe-area-inset-top))] pb-3 sm:px-4 lg:hidden">
          <button onClick={() => setOpen(true)} className="grid size-10 place-items-center rounded-xl text-ink-2 hover:bg-surface-2" aria-label="Open menu">
            <Menu className="size-5" />
          </button>
          <Logo />
          <Link
            to="/chat"
            className="ml-auto grid size-10 place-items-center rounded-xl bg-brand text-on-brand shadow-soft hover:bg-brand-hover"
            aria-label="New question"
            title="New question"
          >
            <Plus className="size-5" />
          </Link>
        </div>
        <Outlet />
      </div>
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeId = useMatch("/chat/:sessionId")?.params.sessionId;
  const [confirming, setConfirming] = useState<string | null>(null);
  const [showUsage, setShowUsage] = useState(false);

  const sessions = useQuery({
    queryKey: SESSIONS_KEY,
    queryFn: () => api<ChatSessionList>("/api/v1/chat/sessions?limit=100"),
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

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${
      isActive ? "bg-brand-soft font-semibold text-brand-ink" : "text-ink-2 hover:bg-surface hover:text-ink"
    }`;

  return (
    <>
      <div className="flex items-center justify-between px-4 pt-4 pb-3">
        <Logo />
        <button onClick={onNavigate} className="rounded-lg p-1.5 text-ink-3 hover:bg-surface lg:hidden" aria-label="Close menu">
          <X className="size-4" />
        </button>
      </div>

      <div className="px-3">
        <button
          onClick={() => {
            navigate("/chat");
            onNavigate();
          }}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand px-3 py-2.5 text-sm font-semibold text-on-brand shadow-soft transition hover:bg-brand-hover hover:shadow-lift"
        >
          <Plus className="size-4" /> New question
        </button>
        <nav className="mt-3 space-y-0.5">
          <NavLink to="/chat" end onClick={onNavigate} className={navClass}>
            <MessageSquare className="size-4" /> Study
          </NavLink>
          <NavLink to="/documents" onClick={onNavigate} className={navClass}>
            <FileText className="size-4" /> Library
          </NavLink>
        </nav>
      </div>

      <div className="mt-5 px-5 text-xs font-semibold tracking-wide text-ink-3 uppercase">Recent sessions</div>
      <div className="scrollbar-thin mt-2 flex-1 overflow-y-auto px-3 pb-3">
        {sessions.isLoading && (
          <div className="space-y-2 px-2 pt-1">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-7 animate-pulse rounded-lg bg-line" />
            ))}
          </div>
        )}
        {sessions.data?.items.length === 0 && (
          <p className="px-3 py-2 text-sm text-ink-3">Your study sessions will appear here.</p>
        )}
        <ul className="space-y-0.5">
          {sessions.data?.items.map((s) => (
            <li key={s.id} className="group relative">
              <NavLink
                to={`/chat/${s.id}`}
                onClick={onNavigate}
                title={s.title}
                className={({ isActive }) =>
                  `block truncate rounded-xl py-2 pr-9 pl-3 text-sm transition ${
                    isActive ? "bg-surface font-medium text-ink shadow-soft" : "text-ink-2 hover:bg-surface hover:text-ink"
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
      </div>

      {showUsage && <UsagePanel onClose={() => setShowUsage(false)} />}
      <div className="flex items-center gap-3 border-t border-line p-3">
        <Avatar name={user?.full_name || user?.email || ""} url={user?.avatar_url ?? null} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium">{user?.full_name || user?.email}</div>
          {user?.full_name && <div className="truncate text-xs text-ink-3">{user.email}</div>}
        </div>
        <button
          onClick={() => setShowUsage((v) => !v)}
          className="rounded-lg p-2 text-ink-3 hover:bg-surface hover:text-ink"
          aria-label="Token usage"
          title="Token usage"
        >
          <BarChart3 className="size-4" />
        </button>
        <button onClick={logout} className="rounded-lg p-2 text-ink-3 hover:bg-surface hover:text-ink" aria-label="Sign out" title="Sign out">
          <LogOut className="size-4" />
        </button>
      </div>
    </>
  );
}

const KIND_LABEL: Record<UsageTotal["kind"], string> = {
  chat: "Answers",
  embed_query: "Question embeddings",
  embed_document: "Document embeddings",
};

/** How much chat input came from Claude's prompt cache (spec 007). */
function CacheLine({ usage }: { usage: UsageTotal }) {
  const total = totalInput(usage);
  const share = total > 0 ? Math.round((usage.cache_read_input_tokens / total) * 100) : 0;
  return (
    <div className="mt-1">
      <div className="flex justify-between text-ink-3">
        <span>From cache</span>
        <span className="font-medium text-ink">{share}%</span>
      </div>
      <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <div className="h-full rounded-full bg-success-ink/70" style={{ width: `${share}%` }} />
      </div>
      <div className="mt-0.5 text-ink-3">
        {usage.cache_read_input_tokens.toLocaleString()} read · {usage.cache_creation_input_tokens.toLocaleString()} written
      </div>
    </div>
  );
}

function UsagePanel({ onClose }: { onClose: () => void }) {
  const usage = useQuery({ queryKey: ["usage"], queryFn: () => api<UsageTotal[]>("/api/v1/usage") });
  const fmt = (n: number) => n.toLocaleString();
  return (
    <div className="mx-3 mb-2 animate-rise rounded-2xl border border-line bg-surface p-3 text-xs shadow-lift">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-semibold text-ink">Token usage</span>
        <button onClick={onClose} className="text-ink-3 hover:text-ink" aria-label="Close usage">
          <X className="size-3.5" />
        </button>
      </div>
      {usage.isLoading && <Spinner className="size-3.5 text-ink-3" />}
      {usage.data?.length === 0 && <p className="text-ink-3">No usage yet.</p>}
      <ul className="space-y-2">
        {usage.data?.map((u) => (
          <li key={`${u.kind}-${u.model}`}>
            <div className="flex justify-between font-medium text-ink">
              <span>{KIND_LABEL[u.kind]}</span>
              <span className="text-ink-3">{u.calls} calls</span>
            </div>
            <div className="text-ink-3">
              {u.model} · {fmt(totalInput(u))} in{u.kind === "chat" && ` · ${fmt(u.output_tokens)} out`}
            </div>
            {u.kind === "chat" && <CacheLine usage={u} />}
          </li>
        ))}
      </ul>
    </div>
  );
}
