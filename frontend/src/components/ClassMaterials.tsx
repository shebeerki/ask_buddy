import { useQuery } from "@tanstack/react-query";
import { BookOpen, Trash2 } from "lucide-react";
import { useState } from "react";
import { useAuth } from "../auth/AuthProvider";
import { api } from "../lib/api";
import { flatten, useLoadMore, usePagedList } from "../lib/paging";
import { SEARCHABLE_KEY } from "../lib/queryKeys";
import type { DocumentItem, SchoolClass, Searchable } from "../lib/types";
import { DeleteDocumentDialog } from "./DeleteDocumentDialog";
import { StatusBadge } from "./DocumentStatus";
import { DocumentViewer } from "./DocumentViewer";
import { Spinner } from "./ui";

/** The class's shared materials in the Library (spec 016 AC-18): read-only for students. */
export function ClassMaterials() {
  const classes = useMyClasses();
  const [viewing, setViewing] = useState<DocumentItem | null>(null);
  const [deleting, setDeleting] = useState<DocumentItem | null>(null);
  const { user } = useAuth();
  const staff = user !== null && user.role !== "student"; // only they may delete (spec 017 AC-7)
  if (classes.length === 0) return null;
  return (
    <section className="mt-8" aria-labelledby="class-materials">
      <h2 id="class-materials" className="font-display text-xl font-semibold tracking-tight">
        Class materials
      </h2>
      <p className="mt-1 text-sm text-ink-2">Shared by your teachers. Every study session searches these too.</p>
      <div className="mt-4 space-y-4">
        {classes.map((c) => (
          <ClassList key={c.id} schoolClass={c} onView={setViewing} onDelete={staff ? setDeleting : undefined} showSchool={classes.length > 1} />
        ))}
      </div>
      <DocumentViewer doc={viewing} onClose={() => setViewing(null)} />
      <DeleteDocumentDialog doc={deleting} onClose={() => setDeleting(null)} />
    </section>
  );
}

function ClassList({
  schoolClass,
  onView,
  onDelete,
  showSchool,
}: {
  schoolClass: SchoolClass;
  onView: (d: DocumentItem) => void;
  onDelete?: (d: DocumentItem) => void;
  showSchool: boolean;
}) {
  const { list, sentinel, items } = useClassDocuments(schoolClass.id);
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
              {onDelete && <DeleteButton filename={d.filename} onClick={() => onDelete(d)} />}
            </li>
          ))}
        </ul>
      )}
      <div ref={sentinel} />
    </div>
  );
}

export function DeleteButton({ filename, onClick }: { filename: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`Delete ${filename}`}
      title={`Delete ${filename}`}
      className="grid size-10 shrink-0 place-items-center rounded-lg text-ink-3 transition hover:bg-danger-soft hover:text-danger-ink md:size-8"
    >
      <Trash2 className="size-4" />
    </button>
  );
}

/** Ready documents the next question searches, own and class (undefined while loading). */
export function useSearchable(): Searchable | undefined {
  return useQuery({ queryKey: SEARCHABLE_KEY, queryFn: () => api<Searchable>("/api/v1/documents/searchable") }).data;
}

/** The classes whose materials the user studies. */
export function useMyClasses(): SchoolClass[] {
  const { user } = useAuth();
  return user?.student_class ? [user.student_class] : (user?.teacher_classes ?? []);
}

/** One class's materials, page by page. The Library and the sources pane share the cache. */
export function useClassDocuments(classId: string) {
  const list = usePagedList<DocumentItem>(["class-documents", classId], `/api/v1/classes/${classId}/documents`, { limit: 20 });
  const sentinel = useLoadMore(Boolean(list.hasNextPage), list.isFetchingNextPage, () => void list.fetchNextPage());
  return { list, sentinel, items: flatten(list.data?.pages), total: list.data?.pages[0]?.total ?? null };
}
