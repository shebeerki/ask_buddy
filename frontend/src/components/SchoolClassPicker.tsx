import { useEffect, useState } from "react";
import { useSchoolClasses, useSchoolSearch } from "../lib/schools";
import type { Role } from "../lib/types";

export interface Placement {
  schoolId: string | null;
  classIds: string[];
}

const field =
  "w-full rounded-xl border border-line bg-surface px-3.5 py-2.5 text-sm outline-none transition placeholder:text-ink-3 focus:border-brand focus:ring-4 focus:ring-brand/15";

/** School from a searchable list, then the class (students: one) or classes (teachers: any
 * number) that school runs (spec 016 AC-1). */
export function SchoolClassPicker({
  role,
  value,
  onChange,
}: {
  role: Exclude<Role, "admin">;
  value: Placement;
  onChange: (value: Placement) => void;
}) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(q.trim()), 250);
    return () => window.clearTimeout(t);
  }, [q]);
  const schools = useSchoolSearch(debounced);
  const classes = useSchoolClasses(value.schoolId);

  // A student keeps one class when switching from teacher.
  useEffect(() => {
    if (role === "student" && value.classIds.length > 1) onChange({ ...value, classIds: value.classIds.slice(0, 1) });
  }, [role, value, onChange]);

  const options = schools.data?.items ?? [];
  return (
    <div className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium" htmlFor="school-search">
          School
        </label>
        <input
          id="school-search"
          className={`${field} mb-2`}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search by name"
          autoComplete="off"
        />
        <select
          aria-label="Choose your school"
          className={field}
          required
          value={value.schoolId ?? ""}
          onChange={(e) => onChange({ schoolId: e.target.value || null, classIds: [] })}
        >
          <option value="">{schools.isLoading ? "Loading schools…" : options.length ? "Choose your school" : "No school found"}</option>
          {options.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.emirate}
            </option>
          ))}
        </select>
      </div>

      {value.schoolId && (
        <div>
          <span className="mb-1.5 block text-sm font-medium" id="class-label">
            {role === "student" ? "Class" : "Classes you teach"}
          </span>
          {classes.isLoading && <p className="text-sm text-ink-3">Loading classes…</p>}
          {role === "student" ? (
            <select
              aria-labelledby="class-label"
              className={field}
              required
              value={value.classIds[0] ?? ""}
              onChange={(e) => onChange({ ...value, classIds: e.target.value ? [e.target.value] : [] })}
            >
              <option value="">Choose your class</option>
              {classes.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.grade_name}
                </option>
              ))}
            </select>
          ) : (
            <div role="group" aria-labelledby="class-label" className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
              {classes.data?.map((c) => {
                const checked = value.classIds.includes(c.id);
                return (
                  <label
                    key={c.id}
                    className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-sm transition ${
                      checked ? "border-brand bg-brand-soft" : "border-line hover:bg-surface-2"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        onChange({
                          ...value,
                          classIds: checked ? value.classIds.filter((id) => id !== c.id) : [...value.classIds, c.id],
                        })
                      }
                    />
                    {c.grade_name}
                  </label>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function RolePicker({ role, onChange }: { role: "student" | "teacher"; onChange: (r: "student" | "teacher") => void }) {
  return (
    <div className="grid grid-cols-2 gap-1 rounded-full bg-surface-2 p-1" role="radiogroup" aria-label="I am a">
      {(["student", "teacher"] as const).map((r) => (
        <button
          key={r}
          type="button"
          role="radio"
          aria-checked={role === r}
          onClick={() => onChange(r)}
          className={`rounded-full py-2 text-sm font-semibold capitalize transition ${
            role === r ? "bg-surface text-ink shadow-soft" : "text-ink-2 hover:text-ink"
          }`}
        >
          {r}
        </button>
      ))}
    </div>
  );
}
