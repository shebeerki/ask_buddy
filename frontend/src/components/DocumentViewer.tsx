import { Download, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ApiError, fetchFile } from "../lib/api";
import type { DocumentItem } from "../lib/types";
import { Alert, Modal, Spinner } from "./ui";

type Loaded = { url: string; text: string | null };

/** Shows the stored file exactly as uploaded: PDFs in the browser's viewer, Markdown rendered
 * (with a source toggle), plain text as is. */
export function DocumentViewer({ doc, onClose }: { doc: DocumentItem | null; onClose: () => void }) {
  const [file, setFile] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState(false);

  useEffect(() => {
    if (!doc) return;
    const controller = new AbortController();
    let url: string | null = null;
    setFile(null);
    setError(null);
    setSource(false);
    fetchFile(`/api/v1/documents/${doc.id}/file`, controller.signal)
      .then(async (blob) => {
        const isPdf = doc.mime_type === "application/pdf";
        // Typed blob so the browser's PDF viewer opens it; text stays text/plain (never HTML).
        const typed = new Blob([blob], { type: isPdf ? "application/pdf" : "text/plain;charset=utf-8" });
        url = URL.createObjectURL(typed);
        setFile({ url, text: isPdf ? null : await blob.text() });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof ApiError ? err.message : "Couldn't open the file.");
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc]);

  const isMarkdown = doc?.mime_type === "text/markdown";

  return (
    <Modal
      open={doc !== null}
      onClose={onClose}
      size="xl"
      title={doc?.filename ?? ""}
      subtitle={doc?.title && doc.title !== doc.filename ? doc.title : "As you uploaded it"}
      actions={
        file && doc ? (
          <div className="flex items-center gap-1">
            {isMarkdown && (
              <button
                onClick={() => setSource((s) => !s)}
                className="rounded-lg border border-line px-2.5 py-1 text-xs font-medium text-ink-2 hover:bg-surface-2"
              >
                {source ? "Rendered" : "Source"}
              </button>
            )}
            <a
              href={file.url}
              target="_blank"
              rel="noopener"
              className="rounded-lg p-1.5 text-ink-3 hover:bg-surface-2 hover:text-ink"
              aria-label="Open in a new tab"
              title="Open in a new tab"
            >
              <ExternalLink className="size-4" />
            </a>
            <a
              href={file.url}
              download={doc.filename}
              className="rounded-lg p-1.5 text-ink-3 hover:bg-surface-2 hover:text-ink"
              aria-label="Download"
              title="Download"
            >
              <Download className="size-4" />
            </a>
          </div>
        ) : null
      }
    >
      {error ? (
        <div className="p-5">
          <Alert>{error}</Alert>
        </div>
      ) : !file ? (
        <div className="flex h-full items-center justify-center p-12">
          <Spinner className="size-5 text-ink-3" />
        </div>
      ) : file.text === null ? (
        <iframe src={file.url} title={doc?.filename} className="size-full rounded-b-3xl" />
      ) : isMarkdown && !source ? (
        <div className="scrollbar-thin h-full overflow-y-auto px-6 py-5">
          <article className="prose prose-sm max-w-none">
            {/* react-markdown never renders raw HTML, so the file can't inject markup. */}
            <Markdown remarkPlugins={[remarkGfm]}>{file.text}</Markdown>
          </article>
        </div>
      ) : (
        <pre className="scrollbar-thin h-full overflow-auto px-6 py-5 font-mono text-[13px] leading-relaxed whitespace-pre-wrap text-ink">
          {file.text}
        </pre>
      )}
    </Modal>
  );
}
