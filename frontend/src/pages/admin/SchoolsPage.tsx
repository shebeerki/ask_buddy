import { useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Modal, Spinner } from "../../components/ui";
import { ApiError, api } from "../../lib/api";
import { flatten, useLoadMore, usePagedList } from "../../lib/paging";
import { useGradeLevels } from "../../lib/schools";
import { EMIRATES, type School } from "../../lib/types";
import { Empty, LoadMore, PageHeader, field, td, th } from "./shared";

/** Schools and the grades (classes) each runs, from Pre-KG to Grade 13 (spec 016 AC-8 to
 * AC-10). */
export default function SchoolsPage() {
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState<School | "new" | null>(null);
  const list = usePagedList<School>(["schools", "admin"], "/api/v1/schools", { q, limit: 25 });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  const items = flatten(list.data?.pages);

  return (
    <>
      <PageHeader
        title="Schools"
        intro="Each grade a school runs is one class that students and teachers can sign up to."
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus className="size-4" aria-hidden /> Add school
          </Button>
        }
      />
      <input className={`${field} mb-4 w-full sm:w-80`} placeholder="Search schools" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search schools" />
      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
        {list.isLoading ? (
          <div className="flex justify-center p-10">
            <Spinner className="size-5 text-ink-3" />
          </div>
        ) : items.length === 0 ? (
          <Empty>No schools yet. Add the first one.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-sm">
              <thead className="bg-surface-2">
                <tr>
                  <th className={th}>School</th>
                  <th className={th}>Grades</th>
                  <th className={th}>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((s) => (
                  <tr key={s.id}>
                    <td className={td}>
                      <div className="font-semibold">{s.name}</div>
                      <div className="text-xs text-ink-3">
                        {s.emirate}
                        {s.curriculum && ` · ${s.curriculum}`}
                      </div>
                    </td>
                    <td className={`${td} text-ink-2`}>{s.classes.map((c) => c.grade_name).join(", ")}</td>
                    <td className={`${td} text-right`}>
                      <Button variant="ghost" className="px-3 py-1.5" onClick={() => setEditing(s)}>
                        <Pencil className="size-4" aria-hidden /> Edit
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <LoadMore sentinel={sentinel} hasNext={Boolean(list.hasNextPage)} fetching={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()} />
      </div>
      <SchoolDialog school={editing} onClose={() => setEditing(null)} />
    </>
  );
}

function SchoolDialog({ school, onClose }: { school: School | "new" | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const grades = useGradeLevels();
  const existing = school && school !== "new" ? school : null;
  const [name, setName] = useState("");
  const [emirate, setEmirate] = useState<string>(EMIRATES[1]);
  const [curriculum, setCurriculum] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setError(null);
    setName(existing?.name ?? "");
    setEmirate(existing?.emirate ?? EMIRATES[1]);
    setCurriculum(existing?.curriculum ?? "");
    setSelected(existing?.classes.map((c) => c.grade_level_id) ?? []);
  }, [school]); // reset when another school opens

  const toggle = (id: number) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (selected.length === 0) {
      setError("Choose at least one grade.");
      return;
    }
    setSaving(true);
    setError(null);
    const body = JSON.stringify({ name, emirate, curriculum: curriculum || null, grade_level_ids: selected });
    try {
      if (existing) await api(`/api/v1/admin/schools/${existing.id}`, { method: "PATCH", body });
      else await api("/api/v1/admin/schools", { method: "POST", body });
      await queryClient.invalidateQueries({ queryKey: ["schools"] });
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the school.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={school !== null} onClose={onClose} title={existing ? "Edit school" : "Add a school"}>
      <form onSubmit={save} className="space-y-3 p-5 text-sm">
        <label className="block">
          <span className="mb-1.5 block font-medium">Name</span>
          <input className={`${field} w-full`} required minLength={2} maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="mb-1.5 block font-medium">Emirate</span>
            <select className={`${field} w-full`} value={emirate} onChange={(e) => setEmirate(e.target.value)}>
              {EMIRATES.map((e) => (
                <option key={e}>{e}</option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1.5 block font-medium">Curriculum</span>
            <input className={`${field} w-full`} placeholder="e.g. British, CBSE" maxLength={80} value={curriculum} onChange={(e) => setCurriculum(e.target.value)} />
          </label>
        </div>
        <fieldset>
          <legend className="mb-1.5 font-medium">Grades it runs</legend>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
            {grades.data?.map((g) => (
              <label
                key={g.id}
                className={`flex cursor-pointer items-center gap-2 rounded-xl border px-2.5 py-1.5 whitespace-nowrap transition ${
                  selected.includes(g.id) ? "border-brand bg-brand-soft" : "border-line hover:bg-surface-2"
                }`}
              >
                <input type="checkbox" checked={selected.includes(g.id)} onChange={() => toggle(g.id)} />
                {g.name}
              </label>
            ))}
          </div>
          <div className="mt-2 flex gap-3 text-xs">
            <button type="button" className="font-semibold text-brand-ink hover:underline" onClick={() => setSelected(grades.data?.map((g) => g.id) ?? [])}>
              All
            </button>
            <button type="button" className="font-semibold text-brand-ink hover:underline" onClick={() => setSelected([])}>
              None
            </button>
          </div>
        </fieldset>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" loading={saving}>
          {existing ? "Save changes" : "Add school"}
        </Button>
      </form>
    </Modal>
  );
}
