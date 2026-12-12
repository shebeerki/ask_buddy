import type { ReactNode } from "react";
import { NavLink, Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../../auth/AuthProvider";
import { Spinner } from "../../components/ui";

export const field =
  "rounded-xl border border-line bg-surface px-3 py-2 text-sm outline-none transition placeholder:text-ink-3 focus:border-brand focus:ring-4 focus:ring-brand/15";

export const th = "px-4 py-3 text-left text-xs font-medium tracking-wide text-ink-3 uppercase";
export const td = "px-4 py-3 align-top";

const TABS = [
  { to: "/admin/resources", label: "Resources" },
  { to: "/admin/people", label: "People" },
  { to: "/admin/schools", label: "Schools" },
];

/** The admin area (spec 016): only for admins; others are sent back to study. */
export function AdminLayout() {
  const { user } = useAuth();
  if (user?.role !== "admin") return <Navigate to="/chat" replace />;
  return (
    <div className="scrollbar-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-6xl px-3 py-5 sm:px-6 sm:py-8">
        <nav aria-label="Admin sections" className="mb-6 flex gap-1 rounded-full bg-surface-2 p-1 sm:w-fit">
          {TABS.map((t) => (
            <NavLink
              key={t.to}
              to={t.to}
              className={({ isActive }) =>
                `flex-1 rounded-full px-4 py-2 text-center text-sm font-semibold transition sm:flex-none ${
                  isActive ? "bg-surface text-ink shadow-soft" : "text-ink-2 hover:text-ink"
                }`
              }
            >
              {t.label}
            </NavLink>
          ))}
        </nav>
        <Outlet />
      </div>
    </div>
  );
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
        {intro && <p className="mt-1 text-sm text-ink-2">{intro}</p>}
      </div>
      {actions}
    </div>
  );
}

export function LoadMore({
  sentinel,
  hasNext,
  fetching,
  onClick,
}: {
  sentinel: React.RefObject<HTMLDivElement | null>;
  hasNext: boolean;
  fetching: boolean;
  onClick: () => void;
}) {
  return (
    <div ref={sentinel} className="flex justify-center p-3">
      {fetching ? (
        <Spinner className="size-4 text-ink-3" />
      ) : hasNext ? (
        <button onClick={onClick} className="text-sm font-semibold text-brand-ink hover:underline">
          Load more
        </button>
      ) : null}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-10 text-center text-sm text-ink-3">{children}</p>;
}

export function fmtDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";
}

export function Chip({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "warn" | "danger" | "success" }) {
  const tones = {
    neutral: "bg-surface-2 text-ink-2",
    warn: "bg-warn-soft text-warn-ink",
    danger: "bg-danger-soft text-danger-ink",
    success: "bg-success-soft text-success-ink",
  };
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-semibold ${tones[tone]}`}>{children}</span>;
}
