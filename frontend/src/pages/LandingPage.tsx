import { useQuery } from "@tanstack/react-query";
import { BookOpenCheck, FileText, History, Layers, Sparkles, Zap } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { RolePicker, SchoolClassPicker, type Placement } from "../components/SchoolClassPicker";
import { useAuth } from "../auth/AuthProvider";
import { Alert, Button, Logo, Spinner } from "../components/ui";
import { API_URL, ApiError, api } from "../lib/api";
import type { Providers } from "../lib/types";

const FEATURES = [
  {
    icon: Layers,
    tone: "bg-brand-soft text-brand-ink",
    title: "Finds the right page",
    text: "Keyword and meaning search together, so it finds the passage even when you don't know the exact word.",
  },
  {
    icon: Zap,
    tone: "bg-peach-soft text-peach-ink",
    title: "Answers as it thinks",
    text: "Replies appear word by word, so you're never left staring at a spinner.",
  },
  {
    icon: BookOpenCheck,
    tone: "bg-lavender-soft text-lavender-ink",
    title: "Every answer cited",
    text: "Each answer points to the passages it used, so you can check it against the material.",
  },
  {
    icon: History,
    tone: "bg-success-soft text-success-ink",
    title: "Pick up where you left off",
    text: "Every study session is saved, ready for your next revision.",
  },
];

export default function LandingPage() {
  const { user, loading } = useAuth();
  const location = useLocation();
  const oauthError = (location.state as { error?: string } | null)?.error;

  if (loading) {
    return (
      <div className="grid h-full place-items-center">
        <Spinner className="size-6 text-ink-3" />
      </div>
    );
  }
  if (user) return <Navigate to="/chat" replace />;

  return (
    <div className="relative min-h-full overflow-hidden">
      {/* Soft background: dotted paper plus two warm glows */}
      <div className="bg-dots pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_at_top,black_20%,transparent_70%)]" />
      <div className="pointer-events-none absolute -top-32 -left-32 size-[32rem] rounded-full bg-brand-soft blur-3xl" />
      <div className="pointer-events-none absolute top-20 -right-40 size-[28rem] rounded-full bg-peach-soft blur-3xl" />

      <header className="relative mx-auto flex max-w-6xl items-center justify-between px-5 pt-[max(1.5rem,env(safe-area-inset-top))] pb-6 sm:px-6">
        <Logo />
        <span className="hidden items-center gap-1.5 rounded-full border border-line bg-surface/70 px-3 py-1 text-xs font-medium text-ink-2 backdrop-blur sm:inline-flex">
          <Sparkles className="size-3.5 text-peach" aria-hidden /> Powered by Claude
        </span>
      </header>

      <main className="relative mx-auto grid max-w-6xl items-start gap-10 px-5 pt-2 pb-[max(4rem,env(safe-area-inset-bottom))] sm:gap-14 sm:px-6 sm:pt-4 lg:grid-cols-[1.15fr_1fr] lg:pt-14 2xl:max-w-7xl">
        <section className="animate-rise">
          <span className="inline-flex items-center gap-2 rounded-full bg-brand-soft px-3 py-1 text-xs font-semibold text-brand-ink">
            <span className="size-1.5 rounded-full bg-brand" /> Your class, your personal tutor
          </span>
          <h1 className="mt-5 font-display text-4xl leading-[1.1] font-semibold tracking-tight text-balance sm:text-5xl lg:text-6xl">
            Study smarter with answers from{" "}
            <span className="relative whitespace-nowrap text-brand">
              your class notes
              <svg viewBox="0 0 200 12" className="absolute -bottom-2 left-0 h-3 w-full text-peach" aria-hidden preserveAspectRatio="none">
                <path d="M2 9c40-6 120-9 196-3" fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
              </svg>
            </span>
          </h1>
          <p className="mt-6 max-w-xl text-lg text-pretty text-ink-2">
            Teachers share chapters and notes with their class. Students ask questions in plain language and get clear
            answers with citations, so they always know where they came from.
          </p>

          <PreviewCard />

          <div className="mt-10 grid max-w-xl gap-4 sm:grid-cols-2">
            {FEATURES.map(({ icon: Icon, tone, title, text }) => (
              <div
                key={title}
                className="rounded-2xl border border-line bg-surface/80 p-4 shadow-soft backdrop-blur transition hover:-translate-y-0.5 hover:shadow-lift"
              >
                <div className={`grid size-9 place-items-center rounded-xl ${tone}`}>
                  <Icon className="size-[18px]" aria-hidden />
                </div>
                <h3 className="mt-3 text-sm font-semibold">{title}</h3>
                <p className="mt-1 text-sm text-ink-2">{text}</p>
              </div>
            ))}
          </div>
        </section>

        <div className="animate-rise lg:sticky lg:top-8" style={{ animationDelay: "80ms" }}>
          <AuthCard initialError={oauthError} />
        </div>
      </main>
    </div>
  );
}

/** A small, static example of a cited answer, so visitors see what they get. */
function PreviewCard() {
  return (
    <div className="mt-8 max-w-xl rounded-2xl border border-line bg-surface p-4 shadow-lift" aria-hidden>
      <div className="flex justify-end">
        <div className="rounded-2xl rounded-br-md bg-peach-soft px-3.5 py-2 text-sm text-ink">
          What's the difference between mitosis and meiosis?
        </div>
      </div>
      <div className="mt-3 flex gap-2.5">
        <div className="grid size-7 shrink-0 place-items-center rounded-lg bg-brand text-on-brand">
          <Sparkles className="size-3.5" />
        </div>
        <div className="min-w-0 text-sm text-ink">
          Mitosis makes two identical cells for growth and repair
          <Chip n={1} />, while meiosis makes four cells with half the chromosomes, used for reproduction
          <Chip n={2} />.
          <div className="mt-2.5 flex flex-wrap gap-2 text-xs text-ink-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-2 py-1">
              <FileText className="size-3.5" /> Biology_Ch4.pdf · p. 52
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-2 py-1">
              <FileText className="size-3.5" /> Lecture-7-notes.md
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

function Chip({ n }: { n: number }) {
  return (
    <span className="mx-0.5 inline-flex h-5 min-w-5 -translate-y-0.5 items-center justify-center rounded-md bg-brand-soft px-1.5 align-middle text-[11px] font-bold text-brand-ink">
      {n}
    </span>
  );
}

function AuthCard({ initialError }: { initialError?: string }) {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<"student" | "teacher">("student");
  const [placement, setPlacement] = useState<Placement>({ schoolId: null, classIds: [] });
  const [error, setError] = useState<string | null>(initialError ?? null);
  const [submitting, setSubmitting] = useState(false);
  const providers = useQuery({ queryKey: ["providers"], queryFn: () => api<Providers>("/api/v1/auth/providers") });
  const google = providers.data?.google ?? false;
  // With Google available, email is one click away (spec 015 AC-7); an error keeps it open.
  const [emailOpen, setEmailOpen] = useState(Boolean(initialError));
  const showForm = !google || emailOpen;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") await login(email, password);
      else {
        if (!placement.schoolId || placement.classIds.length === 0) {
          setError(role === "student" ? "Choose your school and class." : "Choose your school and at least one class.");
          return;
        }
        await signup({
          email,
          password,
          full_name: fullName || null,
          role,
          school_id: placement.schoolId,
          class_ids: placement.classIds,
        });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  const input =
    // text-base on phones: iOS Safari zooms in on inputs smaller than 16 px.
    "w-full rounded-2xl border border-line bg-canvas px-4 py-3 text-base text-ink placeholder:text-ink-3 sm:text-sm transition focus:border-brand focus:bg-surface focus:ring-4 focus:ring-brand/15 focus:outline-none";

  return (
    <div className="rounded-[2rem] border border-line bg-surface p-7 shadow-lift sm:p-9">
      <h2 className="text-center font-display text-3xl font-semibold tracking-tight">
        {mode === "login" ? "Sign in" : "Create your account"}
      </h2>
      <p className="mt-2 text-center text-sm text-ink-2">
        {mode === "login" ? "Pick up where you left off." : "Join your school's class on AskBuddy."}
      </p>

      {google && (
        <a
          href={`${API_URL}/api/v1/auth/google/login`}
          className="mt-7 flex w-full items-center justify-center gap-3 rounded-full bg-surface-2 px-4 py-3.5 text-[15px] font-semibold text-ink transition hover:bg-line"
        >
          <GoogleIcon /> Continue with Google
        </a>
      )}

      {google && !emailOpen && (
        <button
          type="button"
          onClick={() => setEmailOpen(true)}
          className="mx-auto mt-5 block text-sm font-semibold text-ink underline decoration-line-strong underline-offset-4 hover:decoration-ink"
        >
          Use email instead
        </button>
      )}

      {showForm && (
        <form onSubmit={onSubmit} className={`space-y-4 ${google ? "mt-6 border-t border-line pt-6" : "mt-7"}`}>
          {mode === "signup" && <RolePicker role={role} onChange={setRole} />}
          {mode === "signup" && (
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-ink-2">Full name</span>
              <input className={input} value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Ada Lovelace" autoComplete="name" />
            </label>
          )}
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-ink-2">Email</span>
            <input
              className={input}
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              autoComplete="email"
              autoFocus={google}
            />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium text-ink-2">Password</span>
            <input
              className={input}
              type="password"
              required
              minLength={mode === "signup" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "signup" ? "At least 8 characters" : "••••••••"}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
            />
          </label>
          {mode === "signup" && <SchoolClassPicker role={role} value={placement} onChange={setPlacement} />}
          {mode === "signup" && (
            <p className="text-xs text-ink-3">
              {role === "student"
                ? "A teacher of your class approves your account before you can start."
                : "An administrator approves teacher accounts before you can start."}
            </p>
          )}
          {error && <Alert>{error}</Alert>}
          <Button type="submit" loading={submitting} className="w-full py-3.5 text-[15px]">
            {mode === "login" ? "Sign in" : "Create account"}
          </Button>
        </form>
      )}
      {!showForm && error && (
        <div className="mt-5">
          <Alert>{error}</Alert>
        </div>
      )}

      <p className="mt-6 text-center text-sm text-ink-2">
        {mode === "login" ? "New here? " : "Already have an account? "}
        <button
          type="button"
          onClick={() => {
            setMode(mode === "login" ? "signup" : "login");
            setError(null);
          }}
          className="font-semibold text-brand-ink hover:underline"
        >
          {mode === "login" ? "Create an account" : "Sign in"}
        </button>
      </p>
    </div>
  );
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 48 48" className="size-4" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}
