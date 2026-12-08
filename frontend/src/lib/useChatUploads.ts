// Uploads started from the chat page (spec 013): progress while sending, then the document's
// live status. Status updates arrive over the notifications WebSocket, which patches every
// cached ["documents", …] query, including the one used here.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, uploadWithProgress } from "./api";
import type { DocumentItem, DocumentList, DocumentStatus } from "./types";
import { checkFile } from "./uploads";

export interface ChatUpload {
  key: string;
  filename: string;
  progress: number | null; // 0–1 while sending, null afterwards
  documentId?: string;
  status?: DocumentStatus; // live, once the server has the file
  error?: string; // why it failed (checks, server, or processing)
  note?: string; // e.g. already in the library
}

let counter = 0;

/** How long a finished upload ("Ready") stays in the tray before it clears itself. */
export const READY_DISMISS_MS = 3000;

export function useChatUploads() {
  const queryClient = useQueryClient();
  const [uploads, setUploads] = useState<Omit<ChatUpload, "status">[]>([]);
  const tracking = uploads.some((u) => u.documentId);

  // Newest first, so files uploaded from here are on the first page.
  const recent = useQuery({
    queryKey: ["documents", "chat-uploads"],
    queryFn: () => api<DocumentList>("/api/v1/documents?limit=50"),
    enabled: tracking,
  });

  const patch = useCallback(
    (key: string, change: Partial<ChatUpload>) =>
      setUploads((all) => all.map((u) => (u.key === key ? { ...u, ...change } : u))),
    [],
  );

  const upload = useCallback(
    async (file: File) => {
      const key = `upload-${++counter}`;
      const problem = checkFile(file);
      setUploads((all) => [
        ...all,
        { key, filename: file.name, progress: problem ? null : 0, ...(problem ? { error: problem } : {}) },
      ]);
      if (problem) return;
      const form = new FormData();
      form.append("file", file);
      try {
        const doc = await uploadWithProgress<DocumentItem>("/api/v1/documents", form, (p) => patch(key, { progress: p }));
        patch(key, { progress: null, documentId: doc.id });
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          // Already uploaded: track the existing document instead of failing.
          const existing = (err.body as { existing_id?: string } | null)?.existing_id;
          patch(key, { progress: null, note: err.message, ...(existing ? { documentId: existing } : {}) });
        } else {
          patch(key, { progress: null, error: err instanceof ApiError ? err.message : "Upload failed. Please try again." });
        }
      } finally {
        void queryClient.invalidateQueries({ queryKey: ["documents"] });
      }
    },
    [patch, queryClient],
  );

  const dismiss = useCallback((key: string) => setUploads((all) => all.filter((u) => u.key !== key)), []);

  const items: ChatUpload[] = useMemo(
    () =>
      uploads.map((u) => {
        const doc = recent.data?.items.find((d) => d.id === u.documentId);
        return doc
          ? { ...u, status: doc.status, ...(doc.status === "failed" && doc.error ? { error: doc.error } : {}) }
          : u;
      }),
    [uploads, recent.data],
  );

  // Finished uploads clear themselves after a moment; failures stay until dismissed, so the
  // reason can be read. One timer per upload, started when it first shows Ready.
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  // Sticky: "Ask again" after a no-documents reply stays offered once a file is ready,
  // even after its tray entry has cleared.
  const [anyReady, setAnyReady] = useState(false);
  useEffect(() => {
    for (const u of items) {
      if (u.status !== "indexed" || u.error || timers.current.has(u.key)) continue;
      setAnyReady(true);
      timers.current.set(
        u.key,
        setTimeout(() => {
          timers.current.delete(u.key);
          dismiss(u.key);
        }, READY_DISMISS_MS),
      );
    }
  }, [items, dismiss]);
  useEffect(() => {
    const pending = timers.current;
    return () => {
      for (const t of pending.values()) clearTimeout(t);
      pending.clear();
    };
  }, []);

  return { items, upload, dismiss, anyReady };
}
