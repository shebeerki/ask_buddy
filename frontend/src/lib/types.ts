// Mirrors the backend's Pydantic schemas in backend/app/api/schemas/.

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  avatar_url: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Providers {
  password: boolean;
  google: boolean;
}

export type DocumentStatus = "pending" | "processing" | "indexed" | "failed";

export interface DocumentItem {
  id: string;
  filename: string;
  title: string | null;
  mime_type: string;
  size_bytes: number;
  status: DocumentStatus;
  error: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentList {
  items: DocumentItem[];
  total: number;
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionList {
  items: ChatSession[];
  total: number;
}

export interface Source {
  n: number;
  chunk_id: number;
  document_id: string;
  filename: string;
  title: string;
  heading_path: string;
  page: number | null;
  snippet: string;
  score: number;
}

export type MessageStatus = "complete" | "interrupted" | "failed";

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  status: MessageStatus;
  created_at: string;
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[];
}

export interface TurnUsage {
  model: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens: number;
  cache_creation_input_tokens: number;
  time_to_first_token_ms: number | null;
  total_ms: number;
}

export interface UsageTotal {
  kind: "chat" | "embed_query" | "embed_document";
  model: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens: number;
  cache_creation_input_tokens: number;
}

/** All input tokens of a call: the API's `input_tokens` excludes cache reads and writes. */
export function totalInput(u: { input_tokens: number; cache_read_input_tokens: number; cache_creation_input_tokens: number }) {
  return u.input_tokens + u.cache_read_input_tokens + u.cache_creation_input_tokens;
}
