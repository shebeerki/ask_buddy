"""File validation and parsing into sections (spec 002: AC-6, AC-7)."""

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PdfReadError

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".docx": DOCX_MIME,
}

# A .docx is a zip. Refuse one whose main XML part would unpack to more than this (zip bombs).
DOCX_MAX_XML_BYTES = 50 * 1024 * 1024
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HEADING_STYLE = re.compile(r"^heading([1-6])$", re.IGNORECASE)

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
    if extension == ".docx":
        _docx_xml(path)  # raises UnsupportedFileError when it isn't a readable Word file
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
    elif extension == ".docx":
        doc = _parse_docx(path, fallback_title)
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


def _docx_xml(path: Path) -> bytes:
    """word/document.xml of a .docx, size-checked before it is unpacked."""
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > DOCX_MAX_XML_BYTES:
                raise UnsupportedFileError("The Word file is too large to read.")
            return archive.read(info)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise UnsupportedFileError("The file is not a valid Word (.docx) document.") from None


def _parse_docx(path: Path, fallback_title: str) -> ParsedDocument:
    """Paragraphs and table cells in order. Paragraphs styled "Heading N" (or "Title") become
    section headings, like Markdown headings (spec 016 AC-17)."""
    try:
        # Python's expat parser doesn't fetch external entities and limits entity expansion,
        # so a hostile document can't read files or blow up memory here.
        root = ElementTree.fromstring(_docx_xml(path))  # noqa: S314  # see comment above
    except ElementTree.ParseError:
        raise UnsupportedFileError("The Word document could not be read.") from None
    body = root.find(f"{_W}body")
    if body is None:
        raise NoTextError("No text found")

    title: str | None = None
    stack: list[tuple[int, str]] = []
    sections: list[Section] = []
    lines: list[str] = []

    def flush() -> None:
        text = "\n".join(lines).strip()
        if text:
            sections.append(Section(" > ".join(h for _, h in stack), text))
        lines.clear()

    for paragraph in body.iter(f"{_W}p"):
        text = "".join(
            node.text or ("\t" if node.tag == f"{_W}tab" else "")
            for node in paragraph.iter()
            if node.tag in (f"{_W}t", f"{_W}tab")
        ).strip()
        if not text:
            continue
        style_node = paragraph.find(f"{_W}pPr/{_W}pStyle")
        style = (style_node.get(f"{_W}val") or "") if style_node is not None else ""
        level = _heading_level(style)
        if level is None:
            lines.append(text)
            continue
        flush()
        if level == 0:
            title = title or text
            continue
        if level == 1 and title is None:
            title = text
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, text))
    flush()
    return ParsedDocument(title or fallback_title, sections)


def _heading_level(style: str) -> int | None:
    """0 for the document title, 1-6 for headings, None for body text."""
    compact = style.replace(" ", "")
    if compact.lower() == "title":
        return 0
    match = _HEADING_STYLE.match(compact)
    return int(match.group(1)) if match else None
