"""Word (.docx) parsing (spec 016 AC-17)."""

import zipfile
from pathlib import Path

import pytest

from app.ingestion.parsers import (
    NoTextError,
    UnsupportedFileError,
    check_content,
    parse,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def paragraph(text: str, style: str | None = None) -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"


def make_docx(path: Path, body: str) -> Path:
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", xml)
    return path


def test_headings_become_sections(tmp_path: Path) -> None:
    path = make_docx(
        tmp_path / "chapter.docx",
        paragraph("Plants", "Title")
        + paragraph("Intro text.")
        + paragraph("Photosynthesis", "Heading1")
        + paragraph("Light becomes sugar.")
        + paragraph("Chlorophyll", "Heading2")
        + paragraph("It is green.")
        + paragraph("Respiration", "Heading1")
        + paragraph("Sugar becomes energy."),
    )
    check_content(path, ".docx")
    doc = parse(path, ".docx", "fallback")
    assert doc.title == "Plants"
    assert [(s.heading_path, s.text) for s in doc.sections] == [
        ("", "Intro text."),
        ("Photosynthesis", "Light becomes sugar."),
        ("Photosynthesis > Chlorophyll", "It is green."),
        ("Respiration", "Sugar becomes energy."),
    ]


def test_title_falls_back_to_first_heading_then_file_name(tmp_path: Path) -> None:
    with_heading = make_docx(
        tmp_path / "a.docx", paragraph("Fractions", "Heading1") + paragraph("Halves.")
    )
    assert parse(with_heading, ".docx", "a").title == "Fractions"
    plain = make_docx(tmp_path / "b.docx", paragraph("Just text."))
    assert parse(plain, ".docx", "b").title == "b"


def test_empty_document_has_no_text(tmp_path: Path) -> None:
    path = make_docx(tmp_path / "empty.docx", paragraph("   "))
    with pytest.raises(NoTextError):
        parse(path, ".docx", "empty")


def test_not_a_word_file_is_rejected(tmp_path: Path) -> None:
    fake = tmp_path / "fake.docx"
    fake.write_bytes(b"plain text pretending")
    with pytest.raises(UnsupportedFileError):
        check_content(fake, ".docx")
    no_body = tmp_path / "nobody.docx"
    with zipfile.ZipFile(no_body, "w") as archive:
        archive.writestr("other.xml", "<x/>")
    with pytest.raises(UnsupportedFileError):
        check_content(no_body, ".docx")


def test_entities_are_not_expanded_from_outside(tmp_path: Path) -> None:
    # An external entity must not pull in a local file.
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    xml = (
        f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file://{secret}">]>'
        f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>a &x; b</w:t></w:r></w:p>'
        "</w:body></w:document>"
    )
    path = tmp_path / "xxe.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", xml)
    try:
        doc = parse(path, ".docx", "xxe")
    except UnsupportedFileError:
        return  # refusing the file is fine too
    assert "TOP-SECRET" not in " ".join(s.text for s in doc.sections)
