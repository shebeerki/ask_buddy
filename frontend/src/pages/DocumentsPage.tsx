import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  CloudUpload,
  Eye,
  FilePen,
  FileText,
  Trash2,
} from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { ClassMaterials } from "../components/ClassMaterials";
import { DocumentViewer } from "../components/DocumentViewer";
import { StatusBadge } from "../components/DocumentStatus";
import { useToast } from "../components/Toaster";
import { Alert, Button, Modal, Spinner } from "../components/ui";
import { ApiError, api, uploadWithProgress } from "../lib/api";
import { removeDocument, useLiveStatus } from "../lib/notifications";
import type { DocumentItem, DocumentList } from "../lib/types";
import { ALLOWED, checkFile, formatSize, typeLabel } from "../lib/uploads";

const PAGE_SIZE = 20;

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const staff = user !== null && user.role !== "student"; // students don't upload (AC-28)
  const [page, setPage] = useState(0);

  const documents = useQuery({
    queryKey: ["documents", page],
    queryFn: () => api<DocumentList>(`/api/v1/documents?limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`),
    // No polling: status changes arrive over the notifications WebSocket (spec 004).
  });
  const live = useLiveStatus();
  const [viewing, setViewing] = useState<DocumentItem | null>(null);
  const [deleting, setDeleting] = useState<DocumentItem | null>(null);
  const replace = useReplace();

  const pages = Math.max(1, Math.ceil((documents.data?.total ?? 0) / PAGE_SIZE));

  return (
    <div className="scrollbar-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl px-3 py-5 sm:px-6 sm:py-8 2xl:max-w-6xl">
        <div className="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
          <h1 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">Library</h1>
          <LiveBadge status={live} onRefresh={() => queryClient.invalidateQueries({ queryKey: ["documents"] })} />
        </div>
        <p className="mt-1 text-sm text-ink-2">
          {staff
            ? "The materials your classes study from. Upload to a class and its students can ask about a file as soon as it is ready."
            : "The materials your teachers share with your class. You can ask about any of them in a study session."}
        </p>
        {staff && (
          <Link
            to="/classes?tab=materials"
            className="mt-4 inline-flex items-center gap-2 rounded-full bg-action px-4 py-2.5 text-sm font-semibold text-on-action transition hover:bg-action-hover"
          >
            <CloudUpload className="size-4" aria-hidden /> Upload to a class
          </Link>
        )}

        <ClassMaterials />

        {/* Personal files: from before uploads went to classes (spec 016 AC-28, AC-29). */}
        {documents.data?.total !== 0 && (
        <section aria-label="Your own files">
        {(documents.data?.total ?? 0) > 0 && (
          <>
            <h2 className="mt-8 font-display text-xl font-semibold tracking-tight">Your own files</h2>
            <p className="mt-1 text-sm text-ink-2">Only you can see and search these.</p>
          </>
        )}
        <div className="mt-4 overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
          {documents.isLoading ? (
            <div className="flex justify-center p-12">
              <Spinner className="size-5 text-ink-3" />
            </div>
          ) : documents.isError ? (
            <div className="p-4">
              <Alert>{documents.error.message}</Alert>
            </div>
          ) : (
            <>
            {/* Phones: one card per document. */}
            <ul className="divide-y divide-line md:hidden">
              {documents.data?.items.map((d) => (
                <DocCard
                  key={d.id}
                  doc={d}
                  replacing={replace.target === d.id}
                  onView={() => setViewing(d)}
                  onReplace={staff ? () => replace.pick(d) : undefined}
                  onDelete={() => setDeleting(d)}
                />
              ))}
            </ul>
            {/* From 768 px: a table; the Name column takes the free width, more columns as space allows. */}
            <table className="hidden w-full text-sm md:table">
              <thead className="bg-surface-2 text-left text-xs tracking-wide text-ink-3 uppercase">
                <tr>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="hidden px-4 py-3 font-medium lg:table-cell">Type</th>
                  <th className="hidden px-4 py-3 font-medium lg:table-cell">Size</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 text-right font-medium">Passages</th>
                  <th className="hidden px-4 py-3 font-medium xl:table-cell">Uploaded</th>
                  <th className="px-4 py-3 text-right font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {documents.data?.items.map((d) => (
                  <Row
                    key={d.id}
                    doc={d}
                    replacing={replace.target === d.id}
                    onView={() => setViewing(d)}
                    onReplace={staff ? () => replace.pick(d) : undefined}
                    onDelete={() => setDeleting(d)}
                  />
                ))}
              </tbody>
            </table>
            </>
          )}
        </div>

        {replace.input}
        <DocumentViewer doc={viewing} onClose={() => setViewing(null)} />
        <DeleteDialog doc={deleting} onClose={() => setDeleting(null)} />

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
        </section>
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

function Row({
  doc,
  replacing,
  onView,
  onReplace,
  onDelete,
}: {
  doc: DocumentItem;
  replacing: boolean;
  onView: () => void;
  onReplace?: () => void;
  onDelete: () => void;
}) {
  return (
    <tr className="align-top transition hover:bg-surface-2/60">
      {/* w-full + max-w-0: the column takes the remaining width and long names truncate. */}
      <td className="w-full max-w-0 px-4 py-3">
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
      <td className="hidden px-4 py-3 whitespace-nowrap text-ink-2 lg:table-cell">{typeLabel(doc.mime_type)}</td>
      <td className="hidden px-4 py-3 whitespace-nowrap text-ink-2 lg:table-cell">{formatSize(doc.size_bytes)}</td>
      <td className="px-4 py-3 whitespace-nowrap">
        <StatusBadge status={doc.status} />
      </td>
      <td className="px-4 py-3 text-right text-ink-2 tabular-nums">
        {doc.status === "indexed" ? doc.chunk_count : "–"}
      </td>
      <td className="hidden px-4 py-3 whitespace-nowrap text-ink-2 xl:table-cell">
        {new Date(doc.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
      </td>
      <td className="px-3 py-2.5">
        <RowActions doc={doc} replacing={replacing} onView={onView} onReplace={onReplace} onDelete={onDelete} />
      </td>
    </tr>
  );
}

type RowProps = {
  doc: DocumentItem;
  replacing: boolean;
  onView: () => void;
  onReplace?: () => void;
  onDelete: () => void;
};

function RowActions({ doc, replacing, onView, onReplace, onDelete }: RowProps) {
  return (
    <div className="flex justify-end gap-0.5">
      <IconButton label={`View ${doc.filename}`} onClick={onView}>
        <Eye className="size-4" />
      </IconButton>
      {onReplace && (
        <IconButton label={`Replace ${doc.filename} with a new version`} onClick={onReplace} disabled={replacing}>
          {replacing ? <Spinner /> : <FilePen className="size-4" />}
        </IconButton>
      )}
      <IconButton label={`Delete ${doc.filename}`} onClick={onDelete} danger>
        <Trash2 className="size-4" />
      </IconButton>
    </div>
  );
}

/** A document on a phone: name on its own line, details and actions below. */
function DocCard({ doc, replacing, onView, onReplace, onDelete }: RowProps) {
  return (
    <li className="px-3 py-3">
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-soft text-brand-ink">
          <FileText className="size-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold" title={doc.filename}>
            {doc.filename}
          </div>
          {doc.title && doc.title !== doc.filename && <div className="truncate text-xs text-ink-3">{doc.title}</div>}
          <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-3">
            <StatusBadge status={doc.status} />
            <span>{typeLabel(doc.mime_type)}</span>
            <span aria-hidden>·</span>
            <span>{formatSize(doc.size_bytes)}</span>
            {doc.status === "indexed" && (
              <>
                <span aria-hidden>·</span>
                <span>{doc.chunk_count} passages</span>
              </>
            )}
          </div>
          {doc.status === "failed" && doc.error && <div className="mt-1 text-xs text-danger-ink">{doc.error}</div>}
        </div>
      </div>
      <div className="mt-1 -mr-1">
        <RowActions doc={doc} replacing={replacing} onView={onView} onReplace={onReplace} onDelete={onDelete} />
      </div>
    </li>
  );
}

function IconButton({
  label,
  onClick,
  disabled,
  danger,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className={`grid size-10 place-items-center rounded-lg text-ink-3 transition disabled:opacity-50 md:size-8 ${
        danger ? "hover:bg-danger-soft hover:text-danger-ink" : "hover:bg-surface-2 hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}

/** Replace a document's file: pick a file, PUT it, the row re-indexes live (spec 005). */
function useReplace() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const targetRef = useRef<DocumentItem | null>(null);
  const [target, setTarget] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: ({ doc, file }: { doc: DocumentItem; file: File }) => {
      const form = new FormData();
      form.append("file", file);
      return uploadWithProgress<DocumentItem>(`/api/v1/documents/${doc.id}/file`, form, () => {}, "PUT");
    },
    onSuccess: (updated, { doc }) => {
      // Identical bytes are a no-op on the server: the document comes back still indexed.
      if (updated.status !== "pending") {
        toast({ tone: "info", title: "Nothing changed", body: `That file is identical to “${doc.filename}”.` });
      } else {
        toast({ tone: "info", title: `Replacing “${doc.filename}”`, body: "Re-indexing now. Unchanged passages are reused." });
      }
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err) =>
      toast({ tone: "error", title: "Couldn't replace the file", body: err instanceof ApiError ? err.message : undefined }),
    onSettled: () => setTarget(null),
  });

  function pick(doc: DocumentItem) {
    targetRef.current = doc;
    input.current?.click();
  }

  function onFile(file: File | undefined) {
    const doc = targetRef.current;
    if (!file || !doc) return;
    const problem = checkFile(file);
    if (problem) {
      toast({ tone: "error", title: "Couldn't replace the file", body: problem });
      return;
    }
    setTarget(doc.id);
    mutation.mutate({ doc, file });
  }

  return {
    target,
    pick,
    input: (
      <input
        ref={input}
        type="file"
        accept={ALLOWED.join(",")}
        className="hidden"
        onChange={(e) => {
          onFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    ),
  };
}

function DeleteDialog({ doc, onClose }: { doc: DocumentItem | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: (d: DocumentItem) => api<void>(`/api/v1/documents/${d.id}`, { method: "DELETE" }),
    onSuccess: (_, d) => {
      removeDocument(queryClient, d.id);
      toast({ tone: "success", title: `“${d.filename}” deleted` });
      onClose();
    },
    onError: (err) =>
      toast({ tone: "error", title: "Couldn't delete the file", body: err instanceof ApiError ? err.message : undefined }),
  });

  return (
    <Modal open={doc !== null} onClose={() => !mutation.isPending && onClose()} title="Delete this file?">
      <div className="px-5 py-4 text-sm text-ink-2">
        <p>
          <span className="font-semibold text-ink">“{doc?.filename}”</span> will be removed from your library and from
          search. Answers you already received keep their quotes.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button variant="danger" loading={mutation.isPending} onClick={() => doc && mutation.mutate(doc)}>
            Delete
          </Button>
        </div>
      </div>
    </Modal>
  );
}
