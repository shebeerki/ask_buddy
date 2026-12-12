// Live notifications over one WebSocket (backend ADR 0006). The server replays every event
// after the last id this browser handled, so events that happened while the user was offline
// arrive as soon as they reconnect.

import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useAuth } from "../auth/AuthProvider";
import { useToast } from "../components/Toaster";
import { API_URL, tokenStore } from "./api";
import { STORAGE_PREFIX } from "./storage";
import type { DocumentList, DocumentStatus } from "./types";

export type LiveStatus = "connecting" | "live" | "offline";

export interface DocumentStatusEvent {
  kind: "document.status";
  document_id: string;
  filename: string;
  title: string | null;
  status: DocumentStatus;
  chunk_count: number;
  error: string | null;
  at: string;
}

export interface DocumentDeletedEvent {
  kind: "document.deleted";
  document_id: string;
  filename: string;
}

/** To approvers: someone signed up (spec 016 AC-5). */
export interface AccountPendingEvent {
  kind: "account.pending";
  user_id: string;
  email: string;
  full_name: string | null;
  role: "teacher" | "student";
  class: string | null;
}

/** To admins: an upload was held by the content review (spec 016 AC-21). */
export interface ReviewFlaggedEvent {
  kind: "review.flagged";
  document_id: string;
  filename: string;
  uploader: string;
  school: string | null;
  class: string | null;
  categories: string[];
  reason: string;
}

type ServerEvent = DocumentStatusEvent | DocumentDeletedEvent | AccountPendingEvent | ReviewFlaggedEvent;

type ServerMessage =
  | { type: "ready"; last_id: string }
  | { type: "notification"; id: string; event: ServerEvent }
  | { type: "ping" };

const LiveContext = createContext<LiveStatus>("offline");

// With an empty API_URL (production: API on the page's own origin) build an absolute URL;
// relative WebSocket URLs aren't supported by every browser.
const WS_BASE = API_URL
  ? API_URL.replace(/^http/, "ws")
  : `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}`;
const WS_URL = `${WS_BASE}/api/v1/notifications/ws`;
const lastIdKey = (userId: string) => `${STORAGE_PREFIX}notifications.last-id.${userId}`;

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [status, setStatus] = useState<LiveStatus>("offline");

  useEffect(() => {
    if (!user) {
      setStatus("offline");
      return;
    }
    let socket: WebSocket | null = null;
    let retryTimer = 0;
    let attempt = 0;
    let stopped = false;

    const connect = () => {
      if (stopped) return;
      window.clearTimeout(retryTimer);
      setStatus("connecting");
      socket = new WebSocket(WS_URL);
      socket.onopen = () => {
        // The token goes in the first message, not the URL, so it never lands in access logs.
        socket?.send(
          JSON.stringify({ type: "auth", token: tokenStore.get(), last_id: localStorage.getItem(lastIdKey(user.id)) }),
        );
      };
      socket.onmessage = (e) => {
        let message: ServerMessage;
        try {
          message = JSON.parse(e.data as string) as ServerMessage;
        } catch {
          return;
        }
        if (message.type === "ready") {
          attempt = 0;
          setStatus("live");
          localStorage.setItem(lastIdKey(user.id), message.last_id);
          // Resync once: covers anything Redis may not have kept.
          void queryClient.invalidateQueries({ queryKey: ["documents"] });
        } else if (message.type === "notification") {
          localStorage.setItem(lastIdKey(user.id), message.id);
          if (message.event.kind === "document.status") applyDocumentEvent(queryClient, message.event, toast);
          // Deleted here or in another tab: drop the row everywhere (no toast, the action was the user's).
          else if (message.event.kind === "document.deleted") removeDocument(queryClient, message.event.document_id);
          else if (message.event.kind === "account.pending") {
            const e = message.event;
            void queryClient.invalidateQueries({ queryKey: e.role === "teacher" ? ["admin", "users"] : ["classes"] });
            void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
            toast({
              tone: "info",
              title: `${e.full_name || e.email} is waiting for approval`,
              body: e.role === "teacher" ? "New teacher account." : `New student${e.class ? ` in ${e.class}` : ""}.`,
            });
          } else if (message.event.kind === "review.flagged") {
            const e = message.event;
            void queryClient.invalidateQueries({ queryKey: ["admin"] });
            toast({
              tone: "error",
              title: `“${e.filename}” is held for review`,
              body: `${e.reason} Uploaded by ${e.uploader}${e.school ? `, ${e.school}` : ""}.`,
            });
          }
        }
      };
      socket.onclose = (e) => {
        socket = null;
        if (stopped) return;
        setStatus("offline");
        if (e.code === 4401) {
          logout(); // token expired or revoked
          return;
        }
        // Back off: 1 s, 2 s, 4 s … up to 30 s.
        const delay = Math.min(30_000, 1000 * 2 ** attempt++);
        retryTimer = window.setTimeout(connect, delay);
      };
    };

    const reconnectNow = () => {
      if (!socket) {
        attempt = 0;
        connect();
      }
    };

    connect();
    window.addEventListener("online", reconnectNow);
    return () => {
      stopped = true;
      window.clearTimeout(retryTimer);
      window.removeEventListener("online", reconnectNow);
      socket?.close(1000);
    };
  }, [user, logout, queryClient, toast]);

  return <LiveContext.Provider value={status}>{children}</LiveContext.Provider>;
}

export function useLiveStatus(): LiveStatus {
  return useContext(LiveContext);
}

function applyDocumentEvent(
  queryClient: QueryClient,
  event: DocumentStatusEvent,
  toast: ReturnType<typeof useToast>,
) {
  // Update every cached page of the documents list in place: the row changes instantly.
  queryClient.setQueriesData<DocumentList>({ queryKey: ["documents"] }, (old) =>
    old?.items // the searchable counts share this key prefix but have no rows
      ? {
          ...old,
          items: old.items.map((d) =>
            d.id === event.document_id
              ? { ...d, status: event.status, chunk_count: event.chunk_count, error: event.error, title: event.title ?? d.title }
              : d,
          ),
        }
      : old,
  );
  if (event.status !== "pending" && event.status !== "processing") {
    void queryClient.invalidateQueries({ queryKey: ["documents"] }); // counts, timestamps
    void queryClient.invalidateQueries({ queryKey: ["classes"] }); // batch counts
    void queryClient.invalidateQueries({ queryKey: ["class-documents"] });
  }
  if (event.status === "indexed") {
    toast({ tone: "success", title: `“${event.filename}” is ready`, body: `${event.chunk_count} passages indexed. You can ask about it now.` });
  } else if (event.status === "failed") {
    toast({ tone: "error", title: `“${event.filename}” couldn't be processed`, body: event.error ?? undefined });
  } else if (event.status === "pending_verification") {
    toast({ tone: "info", title: `“${event.filename}” is waiting for verification`, body: "An administrator checks it before it can be searched." });
  } else if (event.status === "rejected") {
    toast({ tone: "error", title: `“${event.filename}” was not approved`, body: event.error ?? undefined });
  }
}

export function removeDocument(queryClient: QueryClient, documentId: string) {
  queryClient.setQueriesData<DocumentList>({ queryKey: ["documents"] }, (old) =>
    old?.items?.some((d) => d.id === documentId)
      ? { ...old, items: old.items.filter((d) => d.id !== documentId), total: old.total - 1 }
      : old,
  );
  void queryClient.invalidateQueries({ queryKey: ["documents"] });
  void queryClient.invalidateQueries({ queryKey: ["classes"] }); // upload counts and file lists
  void queryClient.invalidateQueries({ queryKey: ["class-documents"] });
}
