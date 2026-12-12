import { useQueries } from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import { useState } from "react";
import { useAuth } from "../auth/AuthProvider";
import { api } from "../lib/api";
import { flatten, useLoadMore, usePagedList } from "../lib/paging";
import type { DocumentItem, Page, SchoolClass } from "../lib/types";
import { StatusBadge } from "./DocumentStatus";
import { DocumentViewer } from "./DocumentViewer";
import { Spinner } from "./ui";

/** The class's shared materials in the Library (spec 016 AC-18): read-only for students. */
export function ClassMaterials() {
  const { user } = useAuth();
  const classes: SchoolClass[] = user?.student_class ? [user.student_class] : (user?.teacher_classes ?? []);
  const [viewing, setViewing] = useState<DocumentItem | null>(null);
  if (classes.length === 0) return null;
  return (
    <section className="mt-8" aria-labelledby="class-materials">
      <h2 id="class-materials" className="font-display text-xl font-semibold tracking-tight">
        Class materials
      </h2>
      <p className="mt-1 text-sm text-ink-2">Shared by your teachers. Every study session searches these too.</p>
      <div className="mt-4 space-y-4">
        {classes.map((c) => (
          <ClassList key={c.id} schoolClass={c} onView={setViewing} showSchool={classes.length > 1} />
        ))}
      </div>
      <DocumentViewer doc={viewing} onClose={() => setViewing(null)} />
    </section>
  );
}

function ClassList({ schoolClass, onView, showSchool }: { schoolClass: SchoolClass; onView: (d: DocumentItem) => void; showSchool: boolean }) {
  const list = usePagedList<DocumentItem>(["class-documents", schoolClass.id], `/api/v1/classes/${schoolClass.id}/documents`, { limit: 20 });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  const items = flatten(list.data?.pages);
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft">
      <div className="border-b border-line bg-surface-2 px-4 py-2.5 text-sm font-semibold">
        {schoolClass.grade_name}
        {showSchool && schoolClass.school_name && <span className="font-normal text-ink-3"> · {schoolClass.school_name}</span>}
      </div>
      {list.isLoading ? (
        <div className="flex justify-center p-6">
          <Spinner className="size-4 text-ink-3" />
        </div>
      ) : items.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-ink-3">No materials shared yet.</p>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <BookOpen className="size-4 shrink-0 text-ink-3" aria-hidden />
              <button className="min-w-0 flex-1 truncate text-left font-medium hover:underline" onClick={() => onView(d)}>
                {d.title || d.filename}
              </button>
              {d.status !== "indexed" && <StatusBadge status={d.status} />}
            </li>
          ))}
        </ul>
      )}
      <div ref={sentinel} />
    </div>
  );
}

/** How many ready materials the user's classes share (null while loading), for the chat's
 * "what am I searching" line. */
export function useClassMaterialCount(): number | null {
  const { user } = useAuth();
  const ids = user?.student_class ? [user.student_class.id] : (user?.teacher_classes ?? []).map((c) => c.id);
  const counts = useQueries({
    queries: ids.map((id) => ({
      queryKey: ["class-documents", id, "count"],
      queryFn: () => api<Page<DocumentItem>>(`/api/v1/classes/${id}/documents?limit=1`),
    })),
  });
  if (ids.length === 0) return 0;
  if (counts.some((c) => c.data === undefined)) return null;
  return counts.reduce((sum, c) => sum + (c.data?.total ?? 0), 0);
}
