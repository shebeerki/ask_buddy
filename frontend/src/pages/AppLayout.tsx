import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  ChevronLeft,
  LibraryBig,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Plus,
  School,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, Outlet, useMatch, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { SourcesPane } from "../components/SourcesPane";
import AccountStatusPage from "./AccountStatusPage";
import { Avatar, Logo, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { usePersistentFlag } from "../lib/panes";
import { useTheme, type Theme } from "../lib/theme";
import { totalInput, type UsageTotal } from "../lib/types";

export { SESSIONS_KEY } from "../lib/queryKeys";

/** The signed-in workspace (spec 015): a top bar, the sources pane on the left (a drawer below
 * 1024 px, collapsible to a rail above), and the page — chat or library — in the middle. */
export default function AppLayout() {
  const { user, loading } = useAuth();
  const [drawer, setDrawer] = useState(false); // left pane on small screens
  const [collapsed, setCollapsed] = usePersistentFlag("pane.sources.collapsed");

  if (loading) {
    return (
      <div className="grid h-full place-items-center">
        <Spinner className="size-6 text-ink-3" />
      </div>
    );
  }
  if (!user) return <Navigate to="/" replace />;
  // Pending, rejected or unfinished accounts see only their status (spec 016 AC-2).
  if (user.status !== "approved") return <AccountStatusPage />;

  return (
    <div className="flex h-full flex-col">
      <TopBar onMenu={() => setDrawer(true)} />
      <div className="flex min-h-0 flex-1">
        {drawer && (
          <div className="fixed inset-0 z-30 bg-ink/30 backdrop-blur-sm lg:hidden" onClick={() => setDrawer(false)} />
        )}
        <aside
          aria-label="Sources and history"
          className={`fixed inset-y-0 left-0 z-40 flex w-[min(20rem,88vw)] flex-col border-r border-line bg-surface pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] transition-[transform,width] max-lg:shadow-lift lg:static lg:z-auto lg:translate-x-0 lg:bg-canvas lg:pt-0 lg:pb-0 ${
            drawer ? "translate-x-0" : "-translate-x-full"
          } ${collapsed ? "lg:w-14" : "lg:w-80 2xl:w-88"}`}
        >
          <SourcesPane
            collapsed={collapsed}
            onCollapse={setCollapsed}
            onNavigate={() => setDrawer(false)}
            onCloseDrawer={() => setDrawer(false)}
          />
        </aside>
        <main className="flex min-w-0 flex-1 flex-col bg-surface lg:my-2 lg:mr-2 lg:rounded-3xl lg:border lg:border-line">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const navigate = useNavigate();
  const inLibrary = useMatch("/documents") !== null;
  const inAdmin = useMatch("/admin/*") !== null;
  const inClasses = useMatch("/classes/*") !== null;
  const { user } = useAuth();
  const section = inAdmin ? "Admin" : inClasses ? "Classes" : inLibrary ? "Library" : "Study";
  return (
    <header className="flex items-center gap-2 border-b border-line bg-canvas px-3 pt-[max(0.5rem,env(safe-area-inset-top))] pb-2 sm:px-4 lg:border-b-0">
      <button
        onClick={onMenu}
        className="grid size-10 place-items-center rounded-full text-ink-2 hover:bg-surface-2 lg:hidden"
        aria-label="Open sources and history"
      >
        <Menu className="size-5" />
      </button>
      <Link to="/chat" aria-label="AskBuddy home" className="rounded-xl">
        <Logo />
      </Link>
      <nav aria-label="Breadcrumb" className="ml-1 hidden items-center gap-2 text-sm sm:flex">
        <span className="text-line-strong" aria-hidden>
          /
        </span>
        <span className="font-semibold text-ink">{section}</span>
      </nav>
      <div className="ml-auto flex items-center gap-2">
        {user?.role === "admin" && !inAdmin && (
          <Link
            to="/admin/resources"
            className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 md:inline-flex"
          >
            <ShieldCheck className="size-4" aria-hidden /> Admin
          </Link>
        )}
        {(user?.role === "teacher" || user?.role === "admin") && !inClasses && (
          <Link
            to="/classes"
            className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 md:inline-flex"
          >
            <School className="size-4" aria-hidden /> Classes
          </Link>
        )}
        {inLibrary || inAdmin || inClasses ? (
          <Link
            to="/chat"
            className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 sm:inline-flex"
          >
            <ChevronLeft className="size-4" aria-hidden /> Back to study
          </Link>
        ) : (
          <Link
            to="/documents"
            className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-3.5 py-2 text-sm font-semibold text-ink hover:bg-surface-2 sm:inline-flex"
          >
            <LibraryBig className="size-4" aria-hidden /> Library
          </Link>
        )}
        <button
          onClick={() => navigate("/chat")}
          className="inline-flex items-center gap-1.5 rounded-full bg-action px-3 py-2 text-sm font-semibold text-on-action transition hover:bg-action-hover sm:px-4"
          aria-label="New question"
        >
          <Plus className="size-4" aria-hidden />
          <span className="hidden sm:inline">New question</span>
        </button>
        <AvatarMenu />
      </div>
    </header>
  );
}

const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "system", label: "System", icon: Monitor },
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

/** Name, email, usage, theme, library and sign out (spec 015 AC-6). */
function AvatarMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [showUsage, setShowUsage] = useState(false);
  const [theme, setTheme] = useTheme();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const name = user?.full_name || user?.email || "";
  const item = "flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm text-ink hover:bg-surface-2";

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
        className="rounded-full ring-offset-2 ring-offset-canvas transition hover:ring-2 hover:ring-line-strong"
      >
        <Avatar name={name} url={user?.avatar_url ?? null} />
      </button>
      {open && (
        <div
          role="menu"
          className="absolute top-full right-0 z-50 mt-2 w-[min(19rem,calc(100vw-1.5rem))] animate-rise rounded-2xl border border-line bg-surface p-1.5 shadow-lift"
        >
          <div className="border-b border-line px-3 pt-2 pb-3">
            <div className="truncate text-sm font-semibold">{user?.full_name || user?.email}</div>
            {user?.full_name && <div className="truncate text-xs text-ink-3">{user.email}</div>}
            <div className="mt-1 text-xs text-ink-3">
              <span className="font-semibold capitalize text-ink-2">{user?.role}</span>
              {user?.school && ` · ${user.school.name}`}
              {user?.student_class && ` · ${user.student_class.grade_name}`}
            </div>
          </div>
          <div className="py-1">
            <button role="menuitem" className={item} onClick={() => setShowUsage((v) => !v)} aria-expanded={showUsage}>
              <BarChart3 className="size-4 text-ink-3" aria-hidden /> Token usage
            </button>
            {showUsage && <UsagePanel />}
            <Link role="menuitem" to="/documents" className={item} onClick={() => setOpen(false)}>
              <LibraryBig className="size-4 text-ink-3" aria-hidden /> Library
            </Link>
            {(user?.role === "teacher" || user?.role === "admin") && (
              <Link role="menuitem" to="/classes" className={item} onClick={() => setOpen(false)}>
                <School className="size-4 text-ink-3" aria-hidden /> Classes
              </Link>
            )}
            {user?.role === "admin" && (
              <Link role="menuitem" to="/admin/resources" className={item} onClick={() => setOpen(false)}>
                <ShieldCheck className="size-4 text-ink-3" aria-hidden /> Admin
              </Link>
            )}
          </div>
          <div className="border-t border-line px-3 py-2.5">
            <div className="mb-1.5 text-xs font-semibold text-ink-3">Theme</div>
            <div className="grid grid-cols-3 gap-1 rounded-full bg-surface-2 p-1" role="radiogroup" aria-label="Theme">
              {THEMES.map(({ value, label, icon: Icon }) => (
                <button
                  key={value}
                  role="radio"
                  aria-checked={theme === value}
                  onClick={() => setTheme(value)}
                  className={`inline-flex items-center justify-center gap-1 rounded-full py-1.5 text-xs font-semibold transition ${
                    theme === value ? "bg-surface text-ink shadow-soft" : "text-ink-2 hover:text-ink"
                  }`}
                >
                  <Icon className="size-3.5" aria-hidden /> {label}
                </button>
              ))}
            </div>
          </div>
          <div className="border-t border-line pt-1">
            <button role="menuitem" className={item} onClick={logout}>
              <LogOut className="size-4 text-ink-3" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const KIND_LABEL: Record<UsageTotal["kind"], string> = {
  chat: "Answers",
  embed_query: "Question embeddings",
  embed_document: "Document embeddings",
  moderation: "Content review",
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

function UsagePanel() {
  const usage = useQuery({ queryKey: ["usage"], queryFn: () => api<UsageTotal[]>("/api/v1/usage") });
  const fmt = (n: number) => n.toLocaleString();
  return (
    <div className="mx-1 my-1 rounded-xl border border-line bg-canvas p-3 text-xs">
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

