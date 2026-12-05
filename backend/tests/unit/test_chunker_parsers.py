import itertools
from pathlib import Path

import pytest

from app.ingestion.chunker import ChunkDraft, chunk_document, estimate_tokens
from app.ingestion.parsers import (
    NoTextError,
    ParsedDocument,
    Section,
    UnsupportedFileError,
    check_content,
    parse,
)


def test_markdown_headings_become_heading_paths(tmp_path: Path) -> None:
    path = tmp_path / "guide.md"
    path.write_text(
        "# Guide\nIntro.\n## Install\nRun it.\n### Linux\nUse apt.\n## Usage\nCall it.\n"
        "```\n# not a heading\n```\n"
    )
    doc = parse(path, ".md", "fallback")
    assert doc.title == "Guide"
    assert [s.heading_path for s in doc.sections] == [
        "Guide",
        "Guide > Install",
        "Guide > Install > Linux",
        "Guide > Usage",
    ]
    assert "# not a heading" in doc.sections[-1].text


def test_txt_uses_fallback_title(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("plain text")
    assert parse(path, ".txt", "notes").title == "notes"


def test_empty_text_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "blank.md"
    path.write_text("\n\n   \n")
    with pytest.raises(NoTextError):
        parse(path, ".md", "blank")


def test_spoofed_pdf_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"MZ\x90\x00 this is an exe")
    with pytest.raises(UnsupportedFileError):
        check_content(path, ".pdf")


def test_non_utf8_text_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "latin1.txt"
    path.write_bytes("café".encode("latin-1"))
    with pytest.raises(UnsupportedFileError):
        check_content(path, ".txt")


def _doc(text: str) -> ParsedDocument:
    return ParsedDocument("Title", [Section("A > B", text)])


def test_small_section_is_one_chunk_with_heading_in_embedding_input() -> None:
    [chunk] = chunk_document(_doc("One paragraph."))
    assert chunk.heading_path == "A > B"
    assert chunk.embedding_input == "Title > A > B\n\nOne paragraph."


def test_long_section_splits_near_target_with_overlap() -> None:
    paragraphs = [f"Paragraph {i}. " + "word " * 60 for i in range(20)]
    chunks = chunk_document(_doc("\n\n".join(paragraphs)), target=200)
    assert len(chunks) > 3
    assert all(c.token_count <= 260 for c in chunks)
    # Overlap: each chunk after the first starts with the end of the previous chunk,
    # about 15% of the target.
    for prev, nxt in itertools.pairwise(chunks):
        carried = nxt.content.split("\n\n")[0]
        assert prev.content.endswith(carried)
        assert 0 < estimate_tokens(carried) <= 30
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_small_paragraphs_overlap_whole() -> None:
    paragraphs = [f"Short paragraph number {i}." for i in range(80)]
    chunks = chunk_document(_doc("\n\n".join(paragraphs)), target=100)
    for prev, nxt in itertools.pairwise(chunks):
        assert nxt.content.split("\n\n")[0] in prev.content.split("\n\n")


def test_table_is_never_split() -> None:
    table = "\n".join(["| a | b |", "|---|---|", *[f"| {i} | {'x' * 40} |" for i in range(60)]])
    chunks = chunk_document(_doc(f"Before.\n\n{table}\n\nAfter."), target=100)
    holding = [c for c in chunks if "| 0 |" in c.content]
    assert len(holding) == 1
    assert "| 59 |" in holding[0].content


def test_estimate_tokens_is_positive() -> None:
    assert estimate_tokens("") == 1
    assert estimate_tokens("abcd" * 10) == 10


def test_chunk_draft_without_heading() -> None:
    draft = ChunkDraft(0, "T", "", "body", 1, 3)
    assert draft.embedding_input == "T\n\nbody"
