import { ArrowLeft, Download, ExternalLink, Quote } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ApiError, fetchFile } from "../lib/api";
import { Alert, Modal, Spinner } from "./ui";

/** What the viewer needs to know about a document: from the Documents page or a citation. */
export interface ViewerDoc {
  id: string;
  filename: string;
  title?: string | null;
  mime_type?: string;
}

/** A passage an answer cited (spec 009): where it is and what it says. */
export interface CitedPassage {
  n?: number;
  page: number | null;
  text: string;
}

type Loaded = { url: string; pdf: boolean; word?: boolean; text: string | null };

/** Shows the stored file exactly as uploaded: PDFs in the browser's viewer, Markdown rendered
 * (with a source toggle), plain text as is. With `cited`, it opens at that passage: PDFs on its
 * page, text and Markdown with the passage highlighted.
 *
 * `variant="pane"` shows it beside the chat (spec 015 AC-2) instead of as a modal sheet. */
export function DocumentViewer({
  doc,
  cited = null,
  onClose,
  variant = "modal",
}: {
  doc: ViewerDoc | null;
  cited?: CitedPassage | null;
  onClose: () => void;
  variant?: "modal" | "pane";
}) {
  const [file, setFile] = useState<Loaded | null>(null);
  const [error, setError] = useState<{ gone: boolean; message: string } | null>(null);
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
        // Word files (spec 016) can't be shown in a browser: offer them as a download.
        if (blob.type.includes("officedocument")) {
          url = URL.createObjectURL(blob);
          setFile({ url, pdf: false, word: true, text: null });
          return;
        }
        // The server sends PDFs as application/pdf and everything else as text/plain.
        const pdf = blob.type.startsWith("application/pdf");
        // Typed blob so the browser's PDF viewer opens it; text stays text/plain (never HTML).
        const typed = new Blob([blob], { type: pdf ? "application/pdf" : "text/plain;charset=utf-8" });
        url = URL.createObjectURL(typed);
        setFile({ url, pdf, text: pdf ? null : await blob.text() });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 404) {
          setError({ gone: true, message: "This document is no longer in your library." });
        } else {
          setError({ gone: false, message: err instanceof ApiError ? err.message : "Couldn't open the file." });
        }
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc]);

  const isMarkdown = doc?.mime_type === "text/markdown" || /\.(md|markdown)$/i.test(doc?.filename ?? "");
  const found = file?.text != null && cited ? findPassage(file.text, cited.text) : null;
  // A found passage is easiest to see highlighted in the source view.
  const showSource = source || (found !== null && isMarkdown);
  // The PDF viewer jumps to the cited page from the URL fragment.
  const pdfSrc = file?.pdf && cited?.page ? `${file.url}#page=${cited.page}` : file?.url;

  const subtitle: ReactNode =
        cited
          ? `Cited passage${cited.n ? ` [${cited.n}]` : ""}${cited.page ? ` · page ${cited.page}` : ""}`
          : doc?.title && doc.title !== doc.filename
            ? doc.title
            : "As you uploaded it";
  const actions: ReactNode =
        file && doc ? (
          <div className="flex items-center gap-1">
            {isMarkdown && file.text !== null && (
              <button
                onClick={() => setSource((s) => !s)}
                className="rounded-lg border border-line px-2.5 py-1 text-xs font-medium text-ink-2 hover:bg-surface-2"
              >
                {showSource ? "Rendered" : "Source"}
              </button>
            )}
            {!file.word && <a
              href={pdfSrc}
              target="_blank"
              rel="noopener"
              className="rounded-lg p-1.5 text-ink-3 hover:bg-surface-2 hover:text-ink"
              aria-label="Open in a new tab"
              title="Open in a new tab"
            >
              <ExternalLink className="size-4" />
            </a>}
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
        ) : null;
  const body = (
      <div className="flex h-full flex-col">
        {/* PDFs can't be highlighted from outside the browser's viewer, and a passage that isn't
            in the file any more (replaced since) can't either: show it above the document. */}
        {cited && (error || file?.pdf || (file && found === null)) && <CitedBanner cited={cited} pdf={!!file?.pdf} />}
        <div className="min-h-0 flex-1">
          {error ? (
            <div className="p-5">
              <Alert>{error.message}</Alert>
            </div>
          ) : !file ? (
            <div className="flex h-full items-center justify-center p-12">
              <Spinner className="size-5 text-ink-3" />
            </div>
          ) : file.word ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 p-10 text-center text-sm text-ink-2">
              <p>Word documents can't be shown here.</p>
              <a href={file.url} download={doc?.filename} className="rounded-full bg-action px-4 py-2 font-semibold text-on-action">
                Download {doc?.filename}
              </a>
            </div>
          ) : file.pdf ? (
            // key: a new page number reloads the viewer at that page.
            <iframe key={pdfSrc} src={pdfSrc} title={doc?.filename} className={`size-full ${variant === "modal" ? "rounded-b-3xl" : ""}`} />
          ) : isMarkdown && !showSource ? (
            <div className="scrollbar-thin h-full overflow-y-auto px-6 py-5">
              <article className="prose prose-sm prose-study max-w-none">
                {/* react-markdown never renders raw HTML, so the file can't inject markup. */}
                <Markdown remarkPlugins={[remarkGfm]}>{file.text}</Markdown>
              </article>
            </div>
          ) : (
            <TextWithHighlight text={file.text ?? ""} range={found} />
          )}
        </div>
      </div>
  );

  if (variant === "pane") {
    if (!doc) return null;
    return (
      <DocumentPaneFrame title={doc.filename} subtitle={subtitle} actions={actions} onClose={onClose}>
        {body}
      </DocumentPaneFrame>
    );
  }

  return (
    <Modal open={doc !== null} onClose={onClose} size="xl" title={doc?.filename ?? ""} subtitle={subtitle} actions={actions}>
      {body}
    </Modal>
  );
}

/** The document beside the chat. Esc closes it and focus goes back to what opened it (AC-9). */
function DocumentPaneFrame({
  title,
  subtitle,
  actions,
  onClose,
  children,
}: {
  title: string;
  subtitle: ReactNode;
  actions: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  const back = useRef<HTMLButtonElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    back.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      opener?.focus();
    };
  }, []);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2.5">
        <button
          ref={back}
          onClick={onClose}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-surface-2 px-3 py-1.5 text-xs font-semibold text-ink transition hover:bg-line"
        >
          <ArrowLeft className="size-3.5" aria-hidden /> Back to answer
        </button>
        <div className="min-w-0 flex-1 px-1">
          <h2 className="truncate text-sm font-semibold" title={title}>
            {title}
          </h2>
          <div className="truncate text-xs text-ink-3">{subtitle}</div>
        </div>
        {actions}
      </div>
      <div className="min-h-0 flex-1">{children}</div>
    </div>
  );
}

function CitedBanner({ cited, pdf }: { cited: CitedPassage; pdf: boolean }) {
  return (
    <div className="flex gap-2.5 border-b border-line bg-brand-soft/60 px-5 py-3 text-sm">
      <Quote className="mt-0.5 size-4 shrink-0 text-brand-ink" aria-hidden />
      <div className="min-w-0">
        <p className="text-xs font-semibold text-brand-ink">
          {pdf && cited.page ? `Cited on page ${cited.page}` : "Cited passage"}
        </p>
        <p className="mt-0.5 line-clamp-3 text-ink-2">{cited.text}</p>
      </div>
    </div>
  );
}

function TextWithHighlight({ text, range }: { text: string; range: [number, number] | null }) {
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center" });
  }, [range]);
  return (
    <pre className="scrollbar-thin h-full overflow-auto px-6 py-5 font-mono text-[13px] leading-relaxed whitespace-pre-wrap text-ink">
      {range ? (
        <>
          {text.slice(0, range[0])}
          <mark ref={mark} className="rounded bg-peach-soft px-0.5 text-ink ring-1 ring-peach/50">
            {text.slice(range[0], range[1])}
          </mark>
          {text.slice(range[1])}
        </>
      ) : (
        text
      )}
    </pre>
  );
}

// Characters ignored when matching: whitespace differences and Markdown markup, because a stored
// passage is the parsed text of the file, not its exact bytes.
const IGNORED = /[\s*_`#>|]/;

/** Where `passage` starts and ends in `text`, or null. Matches on the passage's opening
 * (it may be cut off at 300 characters), ignoring case, whitespace and Markdown markup. */
export function findPassage(text: string, passage: string): [number, number] | null {
  const norm: string[] = [];
  const at: number[] = []; // index in `text` of each normalised character
  // split(""): UTF-16 units, the same indices `slice` uses for the highlight.
  for (const [i, ch] of text.split("").entries()) {
    if (!IGNORED.test(ch)) {
      norm.push(ch.toLowerCase());
      at.push(i);
    }
  }
  const haystack = norm.join("");
  const needle = passage
    .split("")
    .filter((c) => !IGNORED.test(c))
    .join("")
    .toLowerCase();
  for (const length of [needle.length, 160, 80, 40]) {
    const probe = needle.slice(0, length);
    if (probe.length < 20) break; // too short to be a reliable match
    const start = haystack.indexOf(probe);
    const first = at[start];
    const last = at[start + probe.length - 1];
    if (start !== -1 && first !== undefined && last !== undefined) return [first, last + 1];
  }
  return null;
}
