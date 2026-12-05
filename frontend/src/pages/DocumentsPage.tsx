import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, ChevronLeft, ChevronRight, CloudUpload, FileText, LoaderCircle } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Alert, Spinner } from "../components/ui";
import { ApiError, api, uploadWithProgress } from "../lib/api";
import { useLiveStatus } from "../lib/notifications";
import type { DocumentItem, DocumentList, DocumentStatus } from "../lib/types";

const MAX_MB = 20;
const ALLOWED = [".pdf", ".md", ".txt"];
const PAGE_SIZE = 20;

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(0);

  const documents = useQuery({
    queryKey: ["documents", page],
    queryFn: () => api<DocumentList>(`/api/v1/documents?limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`),
    // No polling: status changes arrive over the notifications WebSocket (spec 004).
  });
  const live = useLiveStatus();

  const pages = Math.max(1, Math.ceil((documents.data?.total ?? 0) / PAGE_SIZE));

  return (
    <div className="scrollbar-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
        <div className="flex items-center justify-between gap-4">
          <h1 className="font-display text-3xl font-semibold tracking-tight">Your library</h1>
          <LiveBadge status={live} onRefresh={() => queryClient.invalidateQueries({ queryKey: ["documents"] })} />
        </div>
        <p className="mt-1 text-sm text-ink-2">
          Your notes are private to your account. Once a file is <span className="font-semibold text-success-ink">Ready</span>,
          you can ask about it in a study session.
        </p>

        <UploadZone onUploaded={() => queryClient.invalidateQueries({ queryKey: ["documents"] })} />

        <div className="mt-8 overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
          {documents.isLoading ? (
            <div className="flex justify-center p-12">
              <Spinner className="size-5 text-ink-3" />
            </div>
          ) : documents.isError ? (
            <div className="p-4">
              <Alert>{documents.error.message}</Alert>
            </div>
          ) : documents.data?.total === 0 ? (
            <div className="flex flex-col items-center px-6 py-14 text-center">
              <div className="grid size-12 place-items-center rounded-2xl bg-peach-soft text-peach-ink">
                <FileText className="size-6" />
              </div>
              <p className="mt-3 font-semibold">Your library is empty</p>
              <p className="mt-1 max-w-sm text-sm text-ink-2">
                Drop a PDF, Markdown or text file above. It is split into passages and indexed for keyword and meaning
                search, usually within a minute.
              </p>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-surface-2 text-left text-xs tracking-wide text-ink-3 uppercase">
                <tr>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="hidden px-4 py-3 font-medium sm:table-cell">Type</th>
                  <th className="hidden px-4 py-3 font-medium md:table-cell">Size</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="hidden px-4 py-3 text-right font-medium sm:table-cell">Passages</th>
                  <th className="hidden px-4 py-3 font-medium lg:table-cell">Uploaded</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {documents.data?.items.map((d) => <Row key={d.id} doc={d} />)}
              </tbody>
            </table>
          )}
        </div>

        {pages > 1 && (
          <div className="mt-4 flex items-center justify-end gap-3 text-sm text-ink-2">
            <span>
              Page {page + 1} of {pages}
            </span>
            <button
              onClick={() => setPage((p) => p - 1)}
              disabled={page === 0}
              className="rounded-lg border border-line bg-surface p-1.5 hover:bg-surface-2 disabled:opacity-40"
              aria-label="Previous page"
            >
              <ChevronLeft className="size-4" />
            </button>
            <button
              onClick={() => setPage((p) => p + 1)}
              disabled={page + 1 >= pages}
              className="rounded-lg border border-line bg-surface p-1.5 hover:bg-surface-2 disabled:opacity-40"
              aria-label="Next page"
            >
              <ChevronRight className="size-4" />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function LiveBadge({ status, onRefresh }: { status: ReturnType<typeof useLiveStatus>; onRefresh: () => void }) {
  if (status === "live") {
    return (
      <span className="inline-flex items-center gap-2 rounded-full bg-success-soft px-3 py-1 text-xs font-medium text-success-ink" title="Status updates arrive instantly">
        <span className="relative flex size-2">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-success-ink opacity-50" />
          <span className="relative inline-flex size-2 rounded-full bg-success-ink" />
        </span>
        Live updates
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-2 text-xs text-ink-3">
      <span className="size-2 rounded-full bg-line-strong" />
      {status === "connecting" ? "Connecting…" : "Updates paused"}
      <button onClick={onRefresh} className="rounded-lg border border-line bg-surface px-2 py-0.5 font-medium text-ink-2 hover:bg-surface-2">
        Refresh
      </button>
    </span>
  );
}

function Row({ doc }: { doc: DocumentItem }) {
  return (
    <tr className="align-top transition hover:bg-surface-2/60">
      <td className="max-w-0 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-brand-soft text-brand-ink">
            <FileText className="size-4" />
          </span>
          <div className="min-w-0">
            <div className="truncate font-semibold" title={doc.filename}>
              {doc.filename}
            </div>
            {doc.title && doc.title !== doc.filename && <div className="truncate text-xs text-ink-3">{doc.title}</div>}
            {doc.status === "failed" && doc.error && <div className="mt-1 text-xs text-danger-ink">{doc.error}</div>}
          </div>
        </div>
      </td>
      <td className="hidden px-4 py-3 text-ink-2 sm:table-cell">{typeLabel(doc.mime_type)}</td>
      <td className="hidden px-4 py-3 text-ink-2 md:table-cell">{formatSize(doc.size_bytes)}</td>
      <td className="px-4 py-3">
        <StatusBadge status={doc.status} />
      </td>
      <td className="hidden px-4 py-3 text-right text-ink-2 tabular-nums sm:table-cell">
        {doc.status === "indexed" ? doc.chunk_count : "–"}
      </td>
      <td className="hidden px-4 py-3 whitespace-nowrap text-ink-2 lg:table-cell">
        {new Date(doc.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
      </td>
    </tr>
  );
}

// Status is text plus colour plus an icon, never colour alone (AC-14).
const STATUS: Record<DocumentStatus, { label: string; className: string; icon: typeof CheckCircle2; spin?: boolean }> = {
  pending: { label: "Queued", className: "bg-surface-2 text-ink-2", icon: LoaderCircle, spin: true },
  processing: { label: "Processing", className: "bg-warn-soft text-warn-ink", icon: LoaderCircle, spin: true },
  indexed: { label: "Ready", className: "bg-success-soft text-success-ink", icon: CheckCircle2 },
  failed: { label: "Failed", className: "bg-danger-soft text-danger-ink", icon: AlertCircle },
};

function StatusBadge({ status }: { status: DocumentStatus }) {
  const { label, className, icon: Icon, spin } = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${className}`}>
      <Icon className={`size-3.5 ${spin ? "animate-spin" : ""}`} aria-hidden />
      {label}
    </span>
  );
}

function UploadZone({ onUploaded }: { onUploaded: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [message, setMessage] = useState<{ tone: "error" | "success"; text: string } | null>(null);

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return uploadWithProgress<DocumentItem>("/api/v1/documents", form, setProgress);
    },
    onSuccess: (doc) => {
      setMessage({ tone: "success", text: `“${doc.filename}” uploaded. It will be ready to search shortly.` });
      onUploaded();
    },
    onError: (err) =>
      setMessage({ tone: "error", text: err instanceof ApiError ? err.message : "Upload failed. Please try again." }),
    onSettled: () => setProgress(null),
  });

  function pick(file: File | undefined) {
    if (!file || upload.isPending) return;
    setMessage(null);
    // Checked again by the server; this just saves a pointless upload (AC-9).
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!ALLOWED.includes(ext)) {
      setMessage({ tone: "error", text: `Only ${ALLOWED.join(", ")} files are supported.` });
      return;
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      setMessage({ tone: "error", text: `This file is larger than the ${MAX_MB} MB limit.` });
      return;
    }
    upload.mutate(file);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  }

  return (
    <div className="mt-6">
      <div
        role="button"
        tabIndex={0}
        aria-disabled={upload.isPending}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex cursor-pointer flex-col items-center rounded-3xl border-2 border-dashed px-6 py-10 text-center transition ${
          dragging ? "border-brand bg-brand-soft" : "border-line-strong bg-surface/60 hover:border-brand/50 hover:bg-surface"
        } ${upload.isPending ? "pointer-events-none opacity-80" : ""}`}
      >
        <div className="grid size-14 place-items-center rounded-2xl bg-brand-soft text-brand-ink shadow-soft">
          <CloudUpload className="size-7" />
        </div>
        <p className="mt-4 font-semibold">{upload.isPending ? "Uploading…" : "Drop your notes here, or click to browse"}</p>
        <p className="mt-1 text-sm text-ink-3">PDF (with a text layer), Markdown or plain text · up to {MAX_MB} MB</p>
        {progress !== null && (
          <div className="mt-5 h-2 w-full max-w-xs overflow-hidden rounded-full bg-surface-2" aria-label="Upload progress">
            <div className="h-full rounded-full bg-gradient-to-r from-brand to-peach transition-all" style={{ width: `${Math.round(progress * 100)}%` }} />
          </div>
        )}
        <input
          ref={input}
          type="file"
          accept={ALLOWED.join(",")}
          className="hidden"
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      {message && (
        <div className="mt-3">
          <Alert tone={message.tone}>{message.text}</Alert>
        </div>
      )}
    </div>
  );
}

function typeLabel(mime: string): string {
  return { "application/pdf": "PDF", "text/markdown": "Markdown", "text/plain": "Text" }[mime] ?? mime;
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
