import { AlertCircle, Ban, CheckCircle2, LoaderCircle, ShieldAlert } from "lucide-react";
import type { DocumentStatus } from "../lib/types";

// Status is text plus colour plus an icon, never colour alone (spec 002 AC-14).
export const STATUS: Record<DocumentStatus, { label: string; className: string; icon: typeof CheckCircle2; spin?: boolean }> = {
  pending: { label: "Queued", className: "bg-surface-2 text-ink-2", icon: LoaderCircle, spin: true },
  processing: { label: "Processing", className: "bg-warn-soft text-warn-ink", icon: LoaderCircle, spin: true },
  indexed: { label: "Ready", className: "bg-success-soft text-success-ink", icon: CheckCircle2 },
  failed: { label: "Failed", className: "bg-danger-soft text-danger-ink", icon: AlertCircle },
  pending_verification: { label: "Pending verification", className: "bg-warn-soft text-warn-ink", icon: ShieldAlert },
  rejected: { label: "Rejected", className: "bg-danger-soft text-danger-ink", icon: Ban },
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  const { label, className, icon: Icon, spin } = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${className}`}>
      <Icon className={`size-3.5 ${spin ? "animate-spin" : ""}`} aria-hidden />
      {label}
    </span>
  );
}
