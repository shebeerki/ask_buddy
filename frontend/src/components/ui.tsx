import { GraduationCap, LoaderCircle, X } from "lucide-react";
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <div className={`flex items-center gap-2.5 ${className}`}>
      <div className="grid size-9 place-items-center rounded-xl bg-brand text-on-brand shadow-soft">
        <GraduationCap className="size-5" aria-hidden />
      </div>
      <span className="font-display text-lg font-semibold tracking-tight">AskBuddy</span>
    </div>
  );
}

export function Spinner({ className = "size-4" }: { className?: string }) {
  return <LoaderCircle className={`animate-spin ${className}`} aria-hidden />;
}

type Variant = "primary" | "secondary" | "ghost" | "danger";

// Pills (spec 015 AC-6): primary is the near-black / near-white action colour; the sage brand
// colour is kept for links, focus rings and status.
const variants: Record<Variant, string> = {
  primary: "bg-action text-on-action hover:bg-action-hover active:translate-y-px",
  secondary: "border border-line bg-surface text-ink hover:border-line-strong hover:bg-surface-2",
  ghost: "text-ink-2 hover:bg-surface-2 hover:text-ink",
  danger: "bg-danger text-white hover:opacity-90",
};

export function Button({
  variant = "primary",
  loading = false,
  className = "",
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; children: ReactNode }) {
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-50 ${variants[variant]} ${className}`}
    >
      {loading && <Spinner />}
      {children}
    </button>
  );
}

export function Alert({ children, tone = "error" }: { children: ReactNode; tone?: "error" | "success" }) {
  const styles =
    tone === "error"
      ? "border-danger/20 bg-danger-soft text-danger-ink"
      : "border-success-ink/20 bg-success-soft text-success-ink";
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`rounded-xl border px-3.5 py-2.5 text-sm ${styles}`}>
      {children}
    </div>
  );
}

export function Avatar({ name, url }: { name: string; url: string | null }) {
  if (url) return <img src={url} alt="" referrerPolicy="no-referrer" className="size-9 rounded-full object-cover ring-2 ring-surface" />;
  const initials = name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
  return (
    <div className="grid size-9 place-items-center rounded-full bg-peach-soft text-xs font-bold text-peach-ink">
      {initials || "?"}
    </div>
  );
}

/** A modal on the native <dialog>: focus is trapped, Esc and a click outside close it. */
export function Modal({
  open,
  onClose,
  title,
  subtitle,
  actions,
  size = "md",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  size?: "md" | "xl";
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={`m-auto w-[calc(100%-2rem)] rounded-3xl border border-line bg-surface p-0 text-ink shadow-lift backdrop:bg-black/40 backdrop:backdrop-blur-sm ${
        size === "xl"
          ? // Phones: a full-screen sheet. Larger screens: a big centred window.
            "h-[calc(100dvh-4rem)] max-w-5xl max-sm:m-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-full max-sm:max-w-none max-sm:rounded-none max-sm:border-0 2xl:max-w-6xl"
          : "max-w-md"
      }`}
    >
      {open && (
        <div className="flex h-full flex-col">
          {/* On phones the actions wrap onto their own row, so the title keeps the full width. */}
          <div className="flex flex-wrap items-start gap-x-3 gap-y-2 border-b border-line px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-3 sm:flex-nowrap sm:px-5 sm:py-4">
            <div className="min-w-0 flex-1">
              <h2 className="truncate font-display text-lg font-semibold tracking-tight">{title}</h2>
              {subtitle && <div className="mt-0.5 text-xs text-ink-3">{subtitle}</div>}
            </div>
            {actions && <div className="order-last w-full sm:order-none sm:w-auto">{actions}</div>}
            <button
              onClick={onClose}
              className="grid size-9 place-items-center rounded-lg text-ink-3 hover:bg-surface-2 hover:text-ink sm:size-8"
              aria-label="Close"
            >
              <X className="size-4" />
            </button>
          </div>
          <div className="min-h-0 flex-1">{children}</div>
        </div>
      )}
    </dialog>
  );
}
