import { useQueryClient } from "@tanstack/react-query";
import { Check, Plus, X } from "lucide-react";
import { useState } from "react";
import { Alert, Button, Modal, Spinner } from "../../components/ui";
import { ApiError, api } from "../../lib/api";
import { flatten, useLoadMore, usePagedList } from "../../lib/paging";
import { useSchoolClasses, useSchoolSearch } from "../../lib/schools";
import type { AccountStatus, AdminUser, Role } from "../../lib/types";
import { Chip, Empty, LoadMore, PageHeader, field, fmtDate, td, th } from "./shared";

const STATUS_TONE: Record<AccountStatus, "warn" | "success" | "danger" | "neutral"> = {
  pending: "warn",
  approved: "success",
  rejected: "danger",
  incomplete: "neutral",
};

/** Approve teachers (and students of classes with no teacher), and find anyone (spec 016
 * AC-3, AC-12, AC-27). */
export default function PeoplePage() {
  const [role, setRole] = useState<Role | "">("teacher");
  const [status, setStatus] = useState<AccountStatus | "">("pending");
  const [schoolId, setSchoolId] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [assigning, setAssigning] = useState<AdminUser | null>(null);
  const schools = useSchoolSearch("");

  const list = usePagedList<AdminUser>(["admin", "users"], "/api/v1/admin/users", { role, status, school_id: schoolId, q: search, limit: 25 });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  const items = flatten(list.data?.pages);

  return (
    <>
      <PageHeader title="People" intro="Teachers wait here for your approval. Students are approved by their class's teacher." />
      <form
        className="mb-4 grid gap-2 rounded-2xl border border-line bg-surface p-3 sm:grid-cols-2 lg:grid-cols-5"
        onSubmit={(e) => {
          e.preventDefault();
          setSearch(q);
        }}
      >
        <select className={field} value={role} onChange={(e) => setRole(e.target.value as Role | "")} aria-label="Role">
          <option value="">All roles</option>
          <option value="teacher">Teachers</option>
          <option value="student">Students</option>
          <option value="admin">Admins</option>
        </select>
        <select className={field} value={status} onChange={(e) => setStatus(e.target.value as AccountStatus | "")} aria-label="Status">
          <option value="">Any status</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="incomplete">Incomplete</option>
        </select>
        <select className={field} value={schoolId} onChange={(e) => setSchoolId(e.target.value)} aria-label="School">
          <option value="">All schools</option>
          {schools.data?.items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <input className={field} placeholder="Name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Name or email" />
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
        {list.isLoading ? (
          <div className="flex justify-center p-10">
            <Spinner className="size-5 text-ink-3" />
          </div>
        ) : list.isError ? (
          <div className="p-4">
            <Alert>{list.error.message}</Alert>
          </div>
        ) : items.length === 0 ? (
          <Empty>Nobody matches these filters.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[48rem] text-sm">
              <thead className="bg-surface-2">
                <tr>
                  <th className={th}>Person</th>
                  <th className={th}>School and classes</th>
                  <th className={th}>Status</th>
                  <th className={th}>Signed up</th>
                  <th className={th}>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((u) => (
                  <PersonRow key={u.id} user={u} onAssign={() => setAssigning(u)} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        <LoadMore sentinel={sentinel} hasNext={Boolean(list.hasNextPage)} fetching={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()} />
      </div>
      <AssignDialog teacher={assigning} onClose={() => setAssigning(null)} />
    </>
  );
}

function PersonRow({ user, onAssign }: { user: AdminUser; onAssign: () => void }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const decide = async (decision: "approve" | "reject") => {
    const note = decision === "reject" ? window.prompt("Reason (shown to them, optional)") : null;
    if (note === null && decision === "reject") return; // cancelled
    setBusy(true);
    setError(null);
    try {
      await api(`/api/v1/admin/users/${user.id}/decision`, { method: "POST", body: JSON.stringify({ decision, note: note || null }) });
      await queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <tr>
      <td className={td}>
        <div className="font-semibold">{user.full_name || user.email}</div>
        <div className="text-xs text-ink-3">
          {user.email} · <span className="capitalize">{user.role}</span>
        </div>
      </td>
      <td className={td}>
        {user.school_name ?? "—"}
        <div className="text-xs text-ink-3">
          {user.role === "student" ? (user.class_name ?? "No class") : user.teacher_classes.join(", ") || "No classes"}
        </div>
      </td>
      <td className={td}>
        <Chip tone={STATUS_TONE[user.status]}>{user.status}</Chip>
        {user.review_note && <div className="mt-1 text-xs text-ink-3">“{user.review_note}”</div>}
        {error && <div className="mt-1 text-xs text-danger-ink">{error}</div>}
      </td>
      <td className={`${td} whitespace-nowrap text-ink-2`}>{fmtDate(user.created_at)}</td>
      <td className={`${td} text-right whitespace-nowrap`}>
        {user.role !== "admin" && user.status !== "approved" && user.status !== "incomplete" && (
          <Button className="px-3 py-1.5" onClick={() => void decide("approve")} disabled={busy}>
            <Check className="size-4" aria-hidden /> Approve
          </Button>
        )}{" "}
        {user.role !== "admin" && user.status !== "rejected" && user.status !== "incomplete" && (
          <Button variant="ghost" className="px-3 py-1.5" onClick={() => void decide("reject")} disabled={busy}>
            <X className="size-4" aria-hidden /> Reject
          </Button>
        )}{" "}
        {user.role === "teacher" && (
          <Button variant="secondary" className="px-3 py-1.5" onClick={onAssign}>
            <Plus className="size-4" aria-hidden /> Class
          </Button>
        )}
      </td>
    </tr>
  );
}

/** Add a teacher to any class of any school (AC-12). */
function AssignDialog({ teacher, onClose }: { teacher: AdminUser | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const schools = useSchoolSearch("");
  const [schoolId, setSchoolId] = useState("");
  const [classId, setClassId] = useState("");
  const classes = useSchoolClasses(schoolId || null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    if (!teacher || !classId) return;
    setSaving(true);
    setError(null);
    try {
      await api(`/api/v1/admin/teachers/${teacher.id}/classes/${classId}`, { method: "PUT" });
      await queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add the class.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={teacher !== null} onClose={onClose} title="Add a class" subtitle={teacher?.email}>
      <div className="space-y-3 p-5">
        <select className={`${field} w-full`} value={schoolId} onChange={(e) => (setSchoolId(e.target.value), setClassId(""))} aria-label="School">
          <option value="">Choose a school</option>
          {schools.data?.items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.emirate}
            </option>
          ))}
        </select>
        <select className={`${field} w-full`} value={classId} onChange={(e) => setClassId(e.target.value)} disabled={!schoolId} aria-label="Class">
          <option value="">Choose a class</option>
          {classes.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.grade_name}
            </option>
          ))}
        </select>
        {error && <Alert>{error}</Alert>}
        <Button onClick={() => void save()} loading={saving} disabled={!classId}>
          Add class
        </Button>
      </div>
    </Modal>
  );
}
