import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Filter, X } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "../../components/DocumentStatus";
import { Alert, Button, Modal, Spinner } from "../../components/ui";
import { ApiError, api, fetchFile } from "../../lib/api";
import { flatten, useLoadMore, usePagedList } from "../../lib/paging";
import { useSchoolClasses, useSchoolSearch } from "../../lib/schools";
import type { Resource, ResourceStatus } from "../../lib/types";
import { Chip, Empty, LoadMore, PageHeader, field, fmtDate, td, th } from "./shared";

const STATUSES: { value: ResourceStatus; label: string }[] = [
  { value: "pending_verification", label: "Pending verification" },
  { value: "successful", label: "Successful" },
  { value: "rejected", label: "Rejected" },
  { value: "failed", label: "Failed" },
  { value: "processing", label: "Processing" },
];

interface Filters {
  status: ResourceStatus | "";
  uploader: string;
  school_id: string;
  class_id: string;
  date_from: string;
  date_to: string;
  q: string;
}

const EMPTY: Filters = { status: "", uploader: "", school_id: "", class_id: "", date_from: "", date_to: "", q: "" };

/** Every resource in the portal, filtered and paged (spec 016 AC-24); held files are reviewed
 * here (AC-23, AC-25). */
export default function ResourcesPage() {
  const [filters, setFilters] = useState<Filters>({ ...EMPTY, status: "pending_verification" });
  const [draft, setDraft] = useState<Filters>(filters);
  const [open, setOpen] = useState<Resource | null>(null);
  const schools = useSchoolSearch("");
  const classes = useSchoolClasses(draft.school_id || null);

  const { status, ...rest } = filters;
  const list = usePagedList<Resource>(["admin", "resources"], "/api/v1/admin/resources", { ...filters, limit: 25 });
  const summary = useQuery({
    queryKey: ["admin", "resources-summary", rest],
    queryFn: () => {
      const q = new URLSearchParams(Object.entries(rest).filter(([, v]) => v) as [string, string][]);
      return api<{ counts: Record<ResourceStatus, number> }>(`/api/v1/admin/resources/summary?${q}`);
    },
  });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  const items = flatten(list.data?.pages);
  const total = list.data?.pages[0]?.total ?? 0;

  return (
    <>
      <PageHeader title="Resources" intro="Everything uploaded to AskBuddy, newest first. Held files wait for your decision." />

      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by status">
        <StatusTab active={status === ""} onClick={() => setFilters({ ...filters, status: "" })} label="All" />
        {STATUSES.map((s) => (
          <StatusTab
            key={s.value}
            active={status === s.value}
            onClick={() => {
              setFilters({ ...filters, status: s.value });
              setDraft({ ...draft, status: s.value });
            }}
            label={s.label}
            count={summary.data?.counts[s.value]}
            alert={s.value === "pending_verification"}
          />
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          setFilters(draft);
        }}
        className="mb-4 grid gap-2 rounded-2xl border border-line bg-surface p-3 sm:grid-cols-2 lg:grid-cols-4"
      >
        <input className={field} placeholder="File name" value={draft.q} onChange={(e) => setDraft({ ...draft, q: e.target.value })} aria-label="File name" />
        <input
          className={field}
          placeholder="Uploader email"
          value={draft.uploader}
          onChange={(e) => setDraft({ ...draft, uploader: e.target.value })}
          aria-label="Uploader email"
        />
        <select
          className={field}
          value={draft.school_id}
          onChange={(e) => setDraft({ ...draft, school_id: e.target.value, class_id: "" })}
          aria-label="School"
        >
          <option value="">All schools</option>
          {schools.data?.items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <select
          className={field}
          value={draft.class_id}
          onChange={(e) => setDraft({ ...draft, class_id: e.target.value })}
          disabled={!draft.school_id}
          aria-label="Class"
        >
          <option value="">All classes</option>
          {classes.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.grade_name}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-sm text-ink-2">
          From
          <input type="date" className={`${field} flex-1`} value={draft.date_from} onChange={(e) => setDraft({ ...draft, date_from: e.target.value })} />
        </label>
        <label className="flex items-center gap-2 text-sm text-ink-2">
          To
          <input type="date" className={`${field} flex-1`} value={draft.date_to} onChange={(e) => setDraft({ ...draft, date_to: e.target.value })} />
        </label>
        <div className="flex gap-2 lg:col-span-2">
          <Button type="submit">
            <Filter className="size-4" aria-hidden /> Apply
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setDraft(EMPTY);
              setFilters(EMPTY);
            }}
          >
            <X className="size-4" aria-hidden /> Clear
          </Button>
        </div>
      </form>

      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
        <div className="border-b border-line px-4 py-2.5 text-sm text-ink-3">{list.isSuccess && `${total} resource${total === 1 ? "" : "s"}`}</div>
        {list.isLoading ? (
          <div className="flex justify-center p-10">
            <Spinner className="size-5 text-ink-3" />
          </div>
        ) : list.isError ? (
          <div className="p-4">
            <Alert>{list.error.message}</Alert>
          </div>
        ) : items.length === 0 ? (
          <Empty>No resources match these filters.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[52rem] text-sm">
              <thead className="bg-surface-2">
                <tr>
                  <th className={th}>File</th>
                  <th className={th}>Uploader</th>
                  <th className={th}>School · class</th>
                  <th className={th}>Status</th>
                  <th className={th}>Uploaded</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((r) => (
                  <tr key={r.id} className="cursor-pointer hover:bg-surface-2" onClick={() => setOpen(r)}>
                    <td className={td}>
                      <button className="text-left font-semibold text-ink hover:underline">{r.title || r.filename}</button>
                      <div className="text-xs text-ink-3">
                        {r.filename}
                        {r.batch_name && ` · batch “${r.batch_name}”`}
                      </div>
                    </td>
                    <td className={td}>
                      <div className="truncate">{r.uploader_email}</div>
                      <div className="text-xs text-ink-3 capitalize">{r.uploader_role}</div>
                    </td>
                    <td className={td}>
                      {r.school_name ?? "—"}
                      <div className="text-xs text-ink-3">{r.class_name ?? "Personal upload"}</div>
                    </td>
                    <td className={td}>
                      <StatusBadge status={r.status} />
                      {r.review?.categories.length ? (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {r.review.categories.map((c) => (
                            <Chip key={c} tone="warn">
                              {c.replace("_", " ")}
                            </Chip>
                          ))}
                        </div>
                      ) : null}
                    </td>
                    <td className={`${td} whitespace-nowrap text-ink-2`}>{fmtDate(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <LoadMore sentinel={sentinel} hasNext={Boolean(list.hasNextPage)} fetching={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()} />
      </div>

      <ReviewDialog resource={open} onClose={() => setOpen(null)} />
    </>
  );
}

function StatusTab({ active, onClick, label, count, alert }: { active: boolean; onClick: () => void; label: string; count?: number; alert?: boolean }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-semibold transition ${
        active ? "border-ink bg-action text-on-action" : "border-line bg-surface text-ink-2 hover:bg-surface-2"
      }`}
    >
      {label}
      {count !== undefined && (
        <span
          className={`rounded-full px-1.5 text-xs ${
            alert && count > 0 ? "bg-warn-soft text-warn-ink" : active ? "bg-white/20" : "bg-surface-2 text-ink-3"
          }`}
        >
          {count}
        </span>
      )}
    </button>
  );
}

/** Details of one resource; a held one can be approved or rejected (AC-23). */
function ReviewDialog({ resource, onClose }: { resource: Resource | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);

  const decide = async (decision: "approve" | "reject") => {
    if (!resource) return;
    setBusy(decision);
    setError(null);
    try {
      await api(`/api/v1/admin/resources/${resource.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, note: note || null }),
      });
      await queryClient.invalidateQueries({ queryKey: ["admin"] });
      setNote("");
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the decision.");
    } finally {
      setBusy(null);
    }
  };

  const openFile = async () => {
    if (!resource) return;
    setOpening(true);
    try {
      const blob = await fetchFile(`/api/v1/admin/resources/${resource.id}/file`);
      const pdf = blob.type.startsWith("application/pdf");
      const text = blob.type.startsWith("text/");
      // Shown as PDF or plain text only (never HTML); Word files download.
      const typed = new Blob([blob], { type: pdf ? "application/pdf" : text ? "text/plain;charset=utf-8" : blob.type });
      const url = URL.createObjectURL(typed);
      if (pdf || text) window.open(url, "_blank", "noopener");
      else {
        const a = document.createElement("a");
        a.href = url;
        a.download = resource.filename;
        a.click();
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't open the file.");
    } finally {
      setOpening(false);
    }
  };

  const held = resource?.status === "pending_verification";
  return (
    <Modal open={resource !== null} onClose={onClose} title={resource?.title || resource?.filename || ""} subtitle={resource?.filename}>
      {resource && (
        <div className="space-y-4 p-5 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={resource.status} />
            {resource.review?.categories.map((c) => (
              <Chip key={c} tone="warn">
                {c.replace("_", " ")}
              </Chip>
            ))}
          </div>
          {resource.review?.reason && (
            <p className="rounded-xl bg-warn-soft px-3 py-2 text-warn-ink">
              <span className="font-semibold">Automatic check: </span>
              {resource.review.reason}
            </p>
          )}
          <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1.5">
            <dt className="text-ink-3">Uploader</dt>
            <dd>
              {resource.uploader_email} <span className="text-ink-3 capitalize">({resource.uploader_role})</span>
            </dd>
            <dt className="text-ink-3">School</dt>
            <dd>{resource.school_name ?? "—"}</dd>
            <dt className="text-ink-3">Class</dt>
            <dd>{resource.class_name ?? "Personal upload"}</dd>
            {resource.batch_name && (
              <>
                <dt className="text-ink-3">Batch</dt>
                <dd>{resource.batch_name}</dd>
              </>
            )}
            <dt className="text-ink-3">Uploaded</dt>
            <dd>{fmtDate(resource.created_at)}</dd>
            {resource.review?.decision && (
              <>
                <dt className="text-ink-3">Decision</dt>
                <dd className="capitalize">
                  {resource.review.decision} · {fmtDate(resource.reviewed_at)}
                  {resource.review.note && <span className="normal-case text-ink-2"> — {resource.review.note}</span>}
                </dd>
              </>
            )}
          </dl>
          <Button variant="secondary" onClick={openFile} loading={opening}>
            <ExternalLink className="size-4" aria-hidden /> Open file
          </Button>
          {held && (
            <div className="space-y-3 border-t border-line pt-4">
              <label className="block">
                <span className="mb-1.5 block font-medium">Note to the uploader (optional)</span>
                <textarea className={`${field} w-full`} rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              {error && <Alert>{error}</Alert>}
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => void decide("approve")} loading={busy === "approve"} disabled={busy !== null}>
                  Approve and index
                </Button>
                <Button variant="danger" onClick={() => void decide("reject")} loading={busy === "reject"} disabled={busy !== null}>
                  Reject
                </Button>
              </div>
            </div>
          )}
          {!held && error && <Alert>{error}</Alert>}
        </div>
      )}
    </Modal>
  );
}
