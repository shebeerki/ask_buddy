// Cursor-paged lists (backend ADR 0017) as infinite queries, plus a sentinel that loads the
// next page when it scrolls into view.

import { useInfiniteQuery, type QueryKey } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "./api";
import type { Page } from "./types";

/** `path` without a cursor; `params` are the filters (empty values are left out). */
export function usePagedList<T>(key: QueryKey, path: string, params: Record<string, string | number | null | undefined> = {}, enabled = true) {
  return useInfiniteQuery({
    queryKey: [...key, params],
    enabled,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams();
      for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "") query.set(k, String(v));
      if (pageParam) query.set("cursor", pageParam);
      const qs = query.toString();
      return api<Page<T>>(`${path}${qs ? `?${qs}` : ""}`);
    },
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useLoadMore(hasNext: boolean, fetching: boolean, fetchNext: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !hasNext) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting) && !fetching) fetchNext();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasNext, fetching, fetchNext]);
  return ref;
}

export function flatten<T>(pages: Page<T>[] | undefined): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const page of pages ?? []) {
    for (const item of page.items) {
      const id = (item as { id?: string }).id;
      if (id !== undefined) {
        if (seen.has(id)) continue; // a row can move between pages; show it once
        seen.add(id);
      }
      out.push(item);
    }
  }
  return out;
}
