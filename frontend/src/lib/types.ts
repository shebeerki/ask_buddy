// Mirrors the backend's Pydantic schemas in backend/app/api/schemas/.

export type Role = "admin" | "teacher" | "student";
export type AccountStatus = "incomplete" | "pending" | "approved" | "rejected";

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  avatar_url: string | null;
  role: Role;
  status: AccountStatus;
  review_note: string | null;
  school_id: string | null;
  class_id: string | null;
}

/** GET /auth/me: the user with their school and classes spelled out (spec 016). */
export interface Me extends User {
  school?: SchoolBrief | null;
  student_class?: SchoolClass | null;
  teacher_classes?: SchoolClass[];
}

export interface GradeLevel {
  id: number;
  code: string;
  name: string;
}

export interface SchoolBrief {
  id: string;
  name: string;
  emirate: string;
}

export interface SchoolClass {
  id: string;
  school_id: string;
  school_name: string | null;
  grade_level_id: number;
  grade_name: string;
}

export interface School extends SchoolBrief {
  curriculum: string | null;
  classes: SchoolClass[];
  created_at: string;
}

export const EMIRATES = [
  "Abu Dhabi",
  "Dubai",
  "Sharjah",
  "Ajman",
  "Umm Al Quwain",
  "Ras Al Khaimah",
  "Fujairah",
] as const;

/** One page of a cursor-paged list (backend ADR 0017). */
export interface Page<T> {
  items: T[];
  next_cursor: string | null;
  total: number | null;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  role: Role;
  status: AccountStatus;
  school_id: string | null;
  school_name: string | null;
  class_id: string | null;
  class_name: string | null;
  teacher_classes: string[];
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface Review {
  categories: string[];
  reason: string | null;
  decision: "approved" | "rejected" | null;
  note: string | null;
}

export interface Resource extends DocumentItem {
  owner_id: string;
  uploader_email: string;
  uploader_role: Role;
  school_name: string | null;
  class_name: string | null;
  batch_name: string | null;
  review_note: string | null;
  reviewed_at: string | null;
}

export type ResourceStatus = "pending_verification" | "successful" | "rejected" | "failed" | "processing";

export interface Batch {
  id: string;
  class_id: string;
  name: string;
  subject: string | null;
  uploaded_by: string | null;
  uploader_email: string | null;
  created_at: string;
  counts: Partial<Record<DocumentStatus, number>>;
  total: number;
}

export interface BatchDetail extends Batch {
  documents: DocumentItem[];
}

export interface BatchUpload {
  batch: Batch;
  files: { filename: string; document: DocumentItem | null; error: string | null; existing_id: string | null; note: string | null }[];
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

export type DocumentStatus =
  | "pending"
  | "processing"
  | "indexed"
  | "failed"
  | "pending_verification" // held by the content review (spec 016)
  | "rejected";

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
  class_id?: string | null;
  batch_id?: string | null;
  review?: Review | null;
}

export interface DocumentList {
  items: DocumentItem[];
  total: number;
}

/** Ready documents a question searches (`GET /documents/searchable`). */
export interface Searchable {
  own: number;
  class_materials: number;
  total: number;
}

/** One class's ready files, to narrow a question (`GET /documents/topics`, spec 017). */
export interface ClassTopics {
  class_id: string;
  grade_name: string;
  school_name: string;
  chapters: { id: string; title: string; subject: string | null }[];
}

/** What a question is narrowed to; everything optional, {} searches all. */
export interface Topic {
  class_id?: string;
  subject?: string;
  document_id?: string;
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
  kind: "chat" | "embed_query" | "embed_document" | "moderation";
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
