"""File validation and parsing into sections (spec 002: AC-6, AC-7)."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MIME_TYPES = {".pdf": "application/pdf", ".md": "text/markdown", ".txt": "text/plain"}

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


class UnsupportedFileError(Exception):
    """Wrong extension, or content that doesn't match it (415)."""


class NoTextError(Exception):
    """Parsed fine but contains no text, e.g. a scanned PDF (document fails)."""


@dataclass
class Section:
    heading_path: str  # "Guide > Install > Linux", or "" for none
    text: str
    page_number: int | None = None


@dataclass
class ParsedDocument:
    title: str
    sections: list[Section] = field(default_factory=list)


def check_content(path: Path, extension: str) -> None:
    """Content check on top of the extension allow-list: a `.pdf` must start with the PDF
    header; `.md` and `.txt` must be UTF-8 text."""
    with path.open("rb") as f:
        head = f.read(1024)
    if extension == ".pdf":
        if not head.startswith(b"%PDF-"):
            raise UnsupportedFileError("The file is not a valid PDF.")
        return
    try:
        path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise UnsupportedFileError("Text files must be UTF-8 encoded.") from None
    if b"\x00" in head:
        raise UnsupportedFileError("The file looks binary, not text.")


def parse(path: Path, extension: str, fallback_title: str) -> ParsedDocument:
    if extension == ".pdf":
        doc = _parse_pdf(path, fallback_title)
    elif extension == ".md":
        doc = _parse_markdown(path.read_text(encoding="utf-8"), fallback_title)
    else:
        text = path.read_text(encoding="utf-8")
        doc = ParsedDocument(fallback_title, [Section("", text)])
    if not any(s.text.strip() for s in doc.sections):
        raise NoTextError("No text found")
    return doc


def _parse_pdf(path: Path, fallback_title: str) -> ParsedDocument:
    try:
        reader = PdfReader(path)
        sections = [
            Section("", page.extract_text() or "", page_number=i)
            for i, page in enumerate(reader.pages, start=1)
        ]
        meta_title = reader.metadata.title if reader.metadata else None
    except PdfReadError as exc:
        raise UnsupportedFileError(f"The PDF could not be read: {exc}") from exc
    return ParsedDocument((meta_title or "").strip() or fallback_title, sections)


def _parse_markdown(text: str, fallback_title: str) -> ParsedDocument:
    title: str | None = None
    stack: list[tuple[int, str]] = []  # (level, heading)
    sections: list[Section] = []
    lines: list[str] = []
    in_fence = False

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            sections.append(Section(" > ".join(h for _, h in stack), body))
        lines.clear()

    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        match = None if in_fence else _HEADING.match(line)
        if match is None:
            lines.append(line)
            continue
        flush()
        level, heading = len(match.group(1)), match.group(2).strip()
        if level == 1 and title is None:
            title = heading
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, heading))
    flush()
    return ParsedDocument(title or fallback_title, sections)
