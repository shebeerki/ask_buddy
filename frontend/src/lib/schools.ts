import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { GradeLevel, Page, School, SchoolClass } from "./types";

export function useGradeLevels() {
  return useQuery({ queryKey: ["grade-levels"], queryFn: () => api<GradeLevel[]>("/api/v1/grade-levels"), staleTime: Infinity });
}

/** Schools whose name contains `q` (first 20), for the sign-up drop-down. */
export function useSchoolSearch(q: string) {
  return useQuery({
    queryKey: ["schools", "search", q],
    queryFn: () => api<Page<School>>(`/api/v1/schools?limit=20${q ? `&q=${encodeURIComponent(q)}` : ""}`),
    staleTime: 30_000,
  });
}

export function useSchoolClasses(schoolId: string | null) {
  return useQuery({
    queryKey: ["schools", schoolId, "classes"],
    queryFn: () => api<SchoolClass[]>(`/api/v1/schools/${schoolId}/classes`),
    enabled: Boolean(schoolId),
  });
}

export function classLabel(c: SchoolClass): string {
  return c.school_name ? `${c.grade_name} · ${c.school_name}` : c.grade_name;
}
