import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronRight, FileUp, RotateCw, Upload, Users, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { DeleteButton } from "../components/ClassMaterials";
import { DeleteDocumentDialog } from "../components/DeleteDocumentDialog";
import { StatusBadge } from "../components/DocumentStatus";
import { Alert, Button, Spinner } from "../components/ui";
import { ApiError, api, uploadWithProgress } from "../lib/api";
import { TOPICS_KEY } from "../lib/queryKeys";
import { flatten, useLoadMore, usePagedList } from "../lib/paging";
import { classLabel } from "../lib/schools";
import type { AdminUser, Batch, BatchDetail, BatchUpload, DocumentItem, SchoolClass } from "../lib/types";
import { Chip, Empty, LoadMore, field, fmtDate } from "./admin/shared";

const MAX_FILES = 50;
const ACCEPT = ".pdf,.docx,.md,.txt";
/** Suggestions for the subject field; teachers can type any other. */
const COMMON_SUBJECTS = [
  "Arabic",
  "Art",
  "Biology",
  "Business Studies",
  "Chemistry",
  "Computer Science",
  "Economics",
  "English",
  "French",
  "Geography",
  "History",
  "Islamic Studies",
  "Mathematics",
  "Moral, Social and Cultural Studies",
  "Physics",
  "Science",
];

/** A teacher's classes (spec 016): approve students, upload materials in batches and track
 * them (AC-4, AC-13, AC-14). Admins see every class. */
export default function ClassesPage() {
  const { user } = useAuth();
  const classes = useQuery({ queryKey: ["classes", "mine"], queryFn: () => api<SchoolClass[]>("/api/v1/classes/mine") });
  const [selected, setSelected] = useState<string | null>(null);
  // ?tab=materials: the "Upload" links in the chat and the Library land on the upload form.
  const [params] = useSearchParams();
  const [tab, setTab] = useState<"students" | "materials">(params.get("tab") === "materials" ? "materials" : "students");

  useEffect(() => {
    const first = classes.data?.[0];
    if (!selected && first) setSelected(first.id);
  }, [classes.data, selected]);

  if (user && user.role === "student") return <Navigate to="/chat" replace />;
  const current = classes.data?.find((c) => c.id === selected) ?? null;

  return (
    <div className="scrollbar-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-6xl px-3 py-5 sm:px-6 sm:py-8">
        <h1 className="font-display text-2xl font-semibold tracking-tight sm:text-3xl">Classes</h1>
        <p className="mt-1 text-sm text-ink-2">Approve your students and share learning material with each class.</p>

        {classes.isLoading && <Spinner className="mt-8 size-5 text-ink-3" />}
        {classes.data?.length === 0 && (
          <div className="mt-6">
            {user?.role === "admin" ? (
              <Alert>
                No classes yet. Add a school and its classes on the{" "}
                <Link to="/admin/schools" className="font-semibold underline">
                  Schools
                </Link>{" "}
                page; they appear here for you to manage.
              </Alert>
            ) : (
              <Alert>You don't teach any class yet. Ask an administrator to add you to one.</Alert>
            )}
          </div>
        )}

        {classes.data && classes.data.length > 0 && (
          <div className="mt-6 grid gap-5 lg:grid-cols-[16rem_1fr]">
            <nav aria-label="Your classes" className="flex gap-2 overflow-x-auto lg:flex-col">
              {classes.data.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setSelected(c.id)}
                  aria-current={c.id === selected}
                  className={`shrink-0 rounded-2xl border px-4 py-3 text-left text-sm transition ${
                    c.id === selected ? "border-ink bg-surface shadow-soft" : "border-line hover:bg-surface-2"
                  }`}
                >
                  <div className="font-semibold">{c.grade_name}</div>
                  <div className="text-xs text-ink-3">{c.school_name}</div>
                </button>
              ))}
            </nav>

            {current && (
              <section aria-label={classLabel(current)} className="min-w-0">
                <div className="mb-4 flex gap-1 rounded-full bg-surface-2 p-1 sm:w-fit" role="tablist">
                  {(
                    [
                      ["students", "Students", Users],
                      ["materials", "Materials", FileUp],
                    ] as const
                  ).map(([value, label, Icon]) => (
                    <button
                      key={value}
                      role="tab"
                      aria-selected={tab === value}
                      onClick={() => setTab(value)}
                      className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-full px-4 py-2 text-sm font-semibold transition sm:flex-none ${
                        tab === value ? "bg-surface text-ink shadow-soft" : "text-ink-2 hover:text-ink"
                      }`}
                    >
                      <Icon className="size-4" aria-hidden /> {label}
                    </button>
                  ))}
                </div>
                {tab === "students" ? <Students classId={current.id} /> : <Materials schoolClass={current} />}
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Students({ classId }: { classId: string }) {
  const [status, setStatus] = useState<"pending" | "approved" | "rejected" | "">("pending");
  const list = usePagedList<AdminUser>(["classes", classId, "students"], `/api/v1/classes/${classId}/students`, { status, limit: 25 });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  const items = flatten(list.data?.pages);
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <span className="text-sm text-ink-3">{list.isSuccess && `${list.data.pages[0]?.total ?? 0} students`}</span>
        <select className={field} value={status} onChange={(e) => setStatus(e.target.value as typeof status)} aria-label="Status">
          <option value="pending">Waiting for approval</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="">All</option>
        </select>
      </div>
      {list.isLoading ? (
        <div className="flex justify-center p-8">
          <Spinner className="size-5 text-ink-3" />
        </div>
      ) : items.length === 0 ? (
        <Empty>{status === "pending" ? "Nobody is waiting." : "No students here."}</Empty>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((s) => (
            <StudentRow key={s.id} classId={classId} student={s} />
          ))}
        </ul>
      )}
      <LoadMore sentinel={sentinel} hasNext={Boolean(list.hasNextPage)} fetching={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()} />
    </div>
  );
}

function StudentRow({ classId, student }: { classId: string; student: AdminUser }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const decide = async (decision: "approve" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      await api(`/api/v1/classes/${classId}/students/${student.id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
      await queryClient.invalidateQueries({ queryKey: ["classes", classId, "students"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save.");
      setBusy(false);
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
      <div className="min-w-0 flex-1">
        <div className="font-semibold">{student.full_name || student.email}</div>
        <div className="text-xs text-ink-3">
          {student.email} · signed up {fmtDate(student.created_at)}
        </div>
        {error && <div className="text-xs text-danger-ink">{error}</div>}
      </div>
      {student.status === "pending" ? (
        <div className="flex gap-2">
          <Button className="px-3 py-1.5" onClick={() => void decide("approve")} disabled={busy}>
            <Check className="size-4" aria-hidden /> Approve
          </Button>
          <Button variant="ghost" className="px-3 py-1.5" onClick={() => void decide("reject")} disabled={busy}>
            <X className="size-4" aria-hidden /> Reject
          </Button>
        </div>
      ) : (
        <Chip tone={student.status === "approved" ? "success" : "danger"}>{student.status}</Chip>
      )}
    </li>
  );
}

function Materials({ schoolClass }: { schoolClass: SchoolClass }) {
  const queryClient = useQueryClient();
  const batches = usePagedList<Batch>(["classes", schoolClass.id, "batches"], `/api/v1/classes/${schoolClass.id}/batches`, { limit: 20 });
  const sentinel = useLoadMore(Boolean(batches.hasNextPage), batches.isFetchingNextPage, () => void batches.fetchNextPage());
  const items = flatten(batches.data?.pages);
  // The class's own subjects first, then common ones it doesn't have yet.
  const own = [...new Set(items.flatMap((b) => (b.subject ? [b.subject] : [])))];
  const subjects = [...own, ...COMMON_SUBJECTS.filter((c) => !own.some((o) => o.toLowerCase() === c.toLowerCase()))];
  return (
    <div className="space-y-4">
      <datalist id="class-subjects">
        {subjects.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
      <BatchUploadForm
        classId={schoolClass.id}
        onDone={() => void queryClient.invalidateQueries({ queryKey: ["classes", schoolClass.id, "batches"] })}
      />
      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
        <div className="border-b border-line px-4 py-2.5 text-sm font-semibold">Uploads</div>
        {batches.isLoading ? (
          <div className="flex justify-center p-8">
            <Spinner className="size-5 text-ink-3" />
          </div>
        ) : items.length === 0 ? (
          <Empty>No materials yet. Upload the first chapters above.</Empty>
        ) : (
          <ul className="divide-y divide-line">
            {items.map((b) => (
              <BatchRow key={b.id} batch={b} />
            ))}
          </ul>
        )}
        <LoadMore sentinel={sentinel} hasNext={Boolean(batches.hasNextPage)} fetching={batches.isFetchingNextPage} onClick={() => void batches.fetchNextPage()} />
      </div>
    </div>
  );
}

/** Several files (one per chapter, say) as one named batch (AC-13). */
function BatchUploadForm({ classId, onDone }: { classId: string; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [subject, setSubject] = useState(""); // kept after an upload: the next is often the same
  const [files, setFiles] = useState<File[]>([]);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BatchUpload | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (files.length === 0) return setError("Choose at least one file.");
    if (files.length > MAX_FILES) return setError(`Upload at most ${MAX_FILES} files at a time.`);
    const form = new FormData();
    form.append("name", name.trim() || files[0]?.name || "Upload");
    if (subject.trim()) form.append("subject", subject.trim());
    for (const f of files) form.append("files", f);
    setError(null);
    setResult(null);
    setProgress(0);
    try {
      const out = await uploadWithProgress<BatchUpload>(`/api/v1/classes/${classId}/batches`, form, setProgress);
      setResult(out);
      setFiles([]);
      setName("");
      if (input.current) input.current.value = "";
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    } finally {
      setProgress(null);
    }
  };

  const rejected = result?.files.filter((f) => f.error) ?? [];
  const noted = result?.files.filter((f) => !f.error && f.note) ?? [];
  return (
    <form onSubmit={submit} className="space-y-3 rounded-2xl border border-line bg-surface p-4 shadow-soft">
      <div className="text-sm font-semibold">Upload materials</div>
      <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
        <input
          className={field}
          placeholder="Subject (optional), e.g. Science"
          list="class-subjects"
          maxLength={80}
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          aria-label="Subject"
        />
        <input className={field} placeholder="Name, e.g. Science term 1" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} aria-label="Batch name" />
        <label className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-full border border-line px-4 py-2 text-sm font-semibold hover:bg-surface-2">
          <FileUp className="size-4" aria-hidden /> Choose files
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPT}
            className="sr-only"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
          />
        </label>
      </div>
      {files.length > 0 && (
        <p className="text-xs text-ink-2">
          {files.length} file{files.length === 1 ? "" : "s"}: {files.map((f) => f.name).join(", ")}
        </p>
      )}
      <p className="text-xs text-ink-3">PDF, Word, Markdown or text, up to {MAX_FILES} files. Use one file per chapter, so students can pick a chapter. Every file is checked before students can see it.</p>
      {error && <Alert>{error}</Alert>}
      {result && (
        <Alert tone={rejected.length ? "error" : "success"}>
          {result.files.length - rejected.length} of {result.files.length} files accepted.
          {rejected.map((f) => (
            <div key={f.filename} className="text-xs">
              {f.filename}: {f.error}
            </div>
          ))}
          {noted.map((f) => (
            <div key={f.filename} className="text-xs">
              {f.filename}: {f.note}
            </div>
          ))}
        </Alert>
      )}
      <Button type="submit" loading={progress !== null} disabled={files.length === 0}>
        <Upload className="size-4" aria-hidden />
        {progress !== null ? `Uploading ${Math.round(progress * 100)}%` : "Upload"}
      </Button>
    </form>
  );
}

const COUNT_LABELS: [keyof Batch["counts"], string, "success" | "warn" | "danger" | "neutral"][] = [
  ["indexed", "ready", "success"],
  ["pending", "queued", "neutral"],
  ["processing", "processing", "neutral"],
  ["pending_verification", "pending verification", "warn"],
  ["failed", "failed", "danger"],
  ["rejected", "rejected", "danger"],
];

/** One batch with its counts; expands to its files in upload order (AC-14). */
function BatchRow({ batch }: { batch: Batch }) {
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState<DocumentItem | null>(null);
  const detail = useQuery({
    queryKey: ["classes", batch.class_id, "batches", batch.id],
    queryFn: () => api<BatchDetail>(`/api/v1/batches/${batch.id}`),
    enabled: open,
  });
  return (
    <li className="px-4 py-3 text-sm">
      <button className="flex w-full items-start gap-2 text-left" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        {open ? <ChevronDown className="mt-0.5 size-4 text-ink-3" /> : <ChevronRight className="mt-0.5 size-4 text-ink-3" />}
        <div className="min-w-0 flex-1">
          <div className="font-semibold">{batch.name}</div>
          <div className="text-xs text-ink-3">
            {batch.subject && <span className="font-semibold text-ink-2">{batch.subject} · </span>}
            {batch.total} file{batch.total === 1 ? "" : "s"} · {batch.uploader_email ?? "—"} · {fmtDate(batch.created_at)}
          </div>
        </div>
        <div className="flex flex-wrap justify-end gap-1">
          {COUNT_LABELS.filter(([k]) => batch.counts[k]).map(([k, label, tone]) => (
            <Chip key={k} tone={tone}>
              {batch.counts[k]} {label}
            </Chip>
          ))}
        </div>
      </button>
      {open && (
        <div className="mt-3 ml-6">
          <SubjectEditor batch={batch} />
          {detail.isLoading && <Spinner className="size-4 text-ink-3" />}
          {detail.data?.documents.length === 0 && <p className="text-xs text-ink-3">All files of this upload were deleted.</p>}
          <ul className="space-y-1.5">
            {detail.data?.documents.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 truncate">{d.title || d.filename}</span>
                <StatusBadge status={d.status} />
                {d.status === "failed" && <UploadAgainButton doc={d} batch={batch} />}
                <DeleteButton filename={d.filename} onClick={() => setDeleting(d)} />
                {(d.error || d.review?.reason) && <span className="w-full text-xs text-ink-3">{d.error || d.review?.reason}</span>}
              </li>
            ))}
          </ul>
          <DeleteDocumentDialog doc={deleting} onClose={() => setDeleting(null)} />
        </div>
      )}
    </li>
  );
}

/** Upload a failed file again in place: same upload, same position (spec 019 AC-1). The same
 * bytes just retry the processing. */
function UploadAgainButton({ doc, batch }: { doc: DocumentItem; batch: Batch }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    setError(null);
    try {
      await uploadWithProgress<DocumentItem>(`/api/v1/documents/${doc.id}/file`, form, () => {}, "PUT");
      await queryClient.invalidateQueries({ queryKey: ["classes", batch.class_id, "batches"] });
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  return (
    <>
      <button
        type="button"
        onClick={() => input.current?.click()}
        disabled={busy}
        aria-label={`Upload ${doc.filename} again`}
        title="Upload again"
        className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold text-ink-2 transition hover:bg-surface-2 hover:text-ink disabled:opacity-50 md:h-8"
      >
        {busy ? <Spinner className="size-4" /> : <RotateCw className="size-4" aria-hidden />} Upload again
      </button>
      <input ref={input} type="file" accept={ACCEPT} className="sr-only" onChange={(e) => void send(e.target.files?.[0])} />
      {error && <span className="w-full text-xs text-danger-ink">{error}</span>}
    </>
  );
}

/** Change or clear an upload's subject (spec 017 AC-2). */
function SubjectEditor({ batch }: { batch: Batch }) {
  const queryClient = useQueryClient();
  const [value, setValue] = useState(batch.subject ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setValue(batch.subject ?? ""), [batch.subject]);
  const changed = value.trim() !== (batch.subject ?? "");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!changed) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api<Batch>(`/api/v1/batches/${batch.id}`, { method: "PATCH", body: JSON.stringify({ subject: value.trim() || null }) });
      setValue(saved.subject ?? "");
      await queryClient.invalidateQueries({ queryKey: ["classes", batch.class_id, "batches"] });
      void queryClient.invalidateQueries({ queryKey: TOPICS_KEY });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the subject.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="mb-3 flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-2 text-xs font-semibold text-ink-2">
        Subject
        <input
          className={`${field} py-1.5 font-normal text-ink`}
          placeholder="None"
          list="class-subjects"
          maxLength={80}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      {changed && (
        <Button type="submit" className="px-3 py-1.5" loading={busy}>
          Save
        </Button>
      )}
      {error && <span className="text-xs text-danger-ink">{error}</span>}
    </form>
  );
}
