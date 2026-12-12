// Upload rules shared by the Library and the chat (spec 013). The server checks them again.

export const MAX_MB = 20;
export const ALLOWED = [".pdf", ".docx", ".md", ".txt"];

/** A reason the file can't be uploaded, or null. Saves a pointless upload (spec 002 AC-9). */
export function checkFile(file: File): string | null {
  const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  if (!ALLOWED.includes(ext)) return `Only ${ALLOWED.join(", ")} files are supported.`;
  if (file.size > MAX_MB * 1024 * 1024) return `This file is larger than the ${MAX_MB} MB limit.`;
  return null;
}

export function typeLabel(mime: string): string {
  return { "application/pdf": "PDF", "text/markdown": "Markdown", "text/plain": "Text" }[mime] ?? mime;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
