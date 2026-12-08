// Collapsible blocks in answers. Answers are rendered as Markdown with raw HTML off (an answer
// can quote untrusted document text), but the model hides quiz answers in
// `<details><summary>Answer</summary>…</details>`. Rendered as Markdown, those tags showed as
// text and the Markdown inside them (emphasis, citations) was never parsed. So they are cut out
// here and rendered as real <details> elements, with their contents parsed as Markdown.
// No other HTML is ever interpreted.

export type AnswerBlock =
  | { kind: "markdown"; text: string }
  | { kind: "details"; summary: string; body: string; complete: boolean };

// An open tag, an optional summary, then the body up to the close tag — or to the end of the
// text while the answer is still streaming.
const DETAILS = /<details(?:\s+open)?\s*>\s*(?:<summary>([\s\S]*?)<\/summary>)?([\s\S]*?)(<\/details>|$)/gi;

export function splitAnswer(text: string): AnswerBlock[] {
  const blocks: AnswerBlock[] = [];
  let last = 0;
  for (const match of text.matchAll(DETAILS)) {
    const start = match.index;
    if (start > last) blocks.push({ kind: "markdown", text: text.slice(last, start) });
    blocks.push({
      kind: "details",
      summary: (match[1] ?? "").trim() || "Details",
      body: (match[2] ?? "").trim(),
      complete: match[3] !== "",
    });
    last = start + match[0].length;
    if (match[0].length === 0) break; // safety: never loop on an empty match
  }
  if (last < text.length) blocks.push({ kind: "markdown", text: text.slice(last) });
  return blocks.filter((b) => b.kind === "details" || b.text.trim() !== "");
}
