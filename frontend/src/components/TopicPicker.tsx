import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useMemo } from "react";
import { api } from "../lib/api";
import { TOPICS_KEY } from "../lib/queryKeys";
import type { ClassTopics, Topic } from "../lib/types";

export function useTopics(): ClassTopics[] {
  return useQuery({ queryKey: TOPICS_KEY, queryFn: () => api<ClassTopics[]>("/api/v1/documents/topics") }).data ?? NONE;
}
const NONE: ClassTopics[] = [];

const same = (a: string | null, b: string | undefined) => a !== null && b !== undefined && a.toLowerCase() === b.toLowerCase();

/** The files a pick covers, and the pick without parts that no longer exist (a deleted chapter,
 * say), so what the lists show is always what is searched. */
export function useTopicScope(topics: ClassTopics[], topic: Topic) {
  return useMemo(() => {
    const classes = topics.some((c) => c.class_id === topic.class_id) ? topics.filter((c) => c.class_id === topic.class_id) : topics;
    const inClass = classes.flatMap((c) => c.chapters.map((d) => ({ ...d, grade: c.grade_name })));
    const ofSubject = inClass.filter((d) => same(d.subject, topic.subject));
    const inSubject = ofSubject.length > 0 ? ofSubject : inClass;
    const chapter = inSubject.find((d) => d.id === topic.document_id);
    const effective: Topic = {
      ...(classes !== topics ? { class_id: topic.class_id } : {}),
      ...(ofSubject.length > 0 ? { subject: ofSubject[0]?.subject ?? undefined } : {}),
      ...(chapter ? { document_id: chapter.id } : {}),
    };
    // One entry per subject, whatever its letter case in different classes.
    const subjects = new Map<string, string>();
    for (const d of inClass) if (d.subject && !subjects.has(d.subject.toLowerCase())) subjects.set(d.subject.toLowerCase(), d.subject);
    return {
      effective,
      narrowed: Object.keys(effective).length > 0,
      count: chapter ? 1 : inSubject.length,
      subjects: [...subjects.values()].sort((a, b) => a.localeCompare(b)),
      chapters: inSubject,
    };
  }, [topics, topic]);
}

const select =
  "max-w-40 truncate rounded-full border py-1.5 pr-7 pl-3 text-xs font-semibold transition sm:max-w-52";
const idle = "border-line bg-surface text-ink-2 hover:bg-surface-2 hover:text-ink";
const picked = "border-brand/50 bg-brand-soft text-brand-ink";

/** Optional class, subject and chapter for the next question (spec 017 AC-3). */
export function TopicPicker({
  topics,
  scope,
  onChange,
}: {
  topics: ClassTopics[];
  scope: ReturnType<typeof useTopicScope>;
  onChange: (topic: Topic) => void;
}) {
  const { effective: value, subjects, chapters, narrowed } = scope;
  const severalClasses = topics.length > 1;
  if (topics.length === 0) return null;
  return (
    <div role="group" aria-label="Topic (optional)" className="contents">
      {severalClasses && (
        <select
          aria-label="Class"
          className={`${select} ${value.class_id ? picked : idle}`}
          value={value.class_id ?? ""}
          onChange={(e) => onChange(e.target.value ? { class_id: e.target.value } : {})}
        >
          <option value="">All classes</option>
          {topics.map((c) => (
            <option key={c.class_id} value={c.class_id}>
              {topics.some((o) => o !== c && o.grade_name === c.grade_name) ? `${c.grade_name} · ${c.school_name}` : c.grade_name}
            </option>
          ))}
        </select>
      )}
      {subjects.length > 0 && (
        <select
          aria-label="Subject"
          className={`${select} ${value.subject ? picked : idle}`}
          value={value.subject ?? ""}
          onChange={(e) => onChange({ class_id: value.class_id, subject: e.target.value || undefined })}
        >
          <option value="">All subjects</option>
          {subjects.map((s) => (
            <option key={s} value={subjects.find((x) => same(x, value.subject)) === s ? value.subject : s}>
              {s}
            </option>
          ))}
        </select>
      )}
      <select
        aria-label="Chapter"
        className={`${select} ${value.document_id ? picked : idle}`}
        value={value.document_id ?? ""}
        onChange={(e) => onChange({ ...value, document_id: e.target.value || undefined })}
      >
        <option value="">All chapters</option>
        {chapters.map((d) => (
          <option key={d.id} value={d.id}>
            {severalClasses && !value.class_id ? `${d.title} (${d.grade})` : d.title}
          </option>
        ))}
      </select>
      {narrowed ? (
        <button
          type="button"
          onClick={() => onChange({})}
          className="inline-flex items-center gap-1 rounded-full px-2 py-1.5 text-xs font-semibold text-ink-3 hover:bg-surface-2 hover:text-ink"
        >
          <X className="size-3.5" aria-hidden /> Clear
        </button>
      ) : (
        <span className="text-xs text-ink-3">Optional</span>
      )}
    </div>
  );
}
