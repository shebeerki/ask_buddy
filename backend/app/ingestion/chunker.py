"""Heading-aware chunking: ~400 tokens per chunk, ~15% overlap, tables never split."""

import math
import re
from dataclasses import dataclass

from app.ingestion.parsers import ParsedDocument

TARGET_TOKENS = 400
OVERLAP_RATIO = 0.15


@dataclass(frozen=True)
class ChunkDraft:
    chunk_index: int
    title: str
    heading_path: str
    content: str
    token_count: int
    page_number: int | None

    @property
    def embedding_input(self) -> str:
        """The exact text sent to the embedding provider (spec 001 FR-3); its sha256 is the
        cache key."""
        heading = f" > {self.heading_path}" if self.heading_path else ""
        return f"{self.title}{heading}\n\n{self.content}"


def estimate_tokens(text: str) -> int:
    """About 4 characters per token for English. Close enough for sizing chunks."""
    return max(1, math.ceil(len(text) / 4))


def _blocks(text: str) -> list[str]:
    """Paragraphs separated by blank lines. A run of table lines (`|...`) is one block."""
    blocks: list[str] = []
    current: list[str] = []
    in_table = False
    for line in text.splitlines():
        is_table = line.lstrip().startswith("|")
        if not line.strip() or is_table != in_table:
            if current:
                blocks.append("\n".join(current).strip())
                current = []
            in_table = is_table
            if not line.strip():
                continue
        current.append(line)
    if current:
        blocks.append("\n".join(current).strip())
    return [b for b in blocks if b]


def _split_long(block: str, target: int) -> list[str]:
    """Split a block bigger than the target at sentence ends, then at words."""
    if estimate_tokens(block) <= target or block.lstrip().startswith("|"):
        return [block]
    pieces: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", block):
        for word_group in _word_windows(sentence, target):
            candidate = f"{current} {word_group}".strip()
            if current and estimate_tokens(candidate) > target:
                pieces.append(current)
                current = word_group
            else:
                current = candidate
    if current:
        pieces.append(current)
    return pieces


def _word_windows(sentence: str, target: int) -> list[str]:
    if estimate_tokens(sentence) <= target:
        return [sentence]
    words = sentence.split()
    size = max(1, target * 4 // 6)  # ~6 characters per word with its space
    return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


def chunk_document(doc: ParsedDocument, target: int = TARGET_TOKENS) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []
    overlap_budget = int(target * OVERLAP_RATIO)
    for section in doc.sections:
        blocks = [p for b in _blocks(section.text) for p in _split_long(b, target)]
        current: list[str] = []
        for block in blocks:
            size = sum(estimate_tokens(b) for b in current) + estimate_tokens(block)
            if current and size > target:
                drafts.append(
                    _draft(doc, section.heading_path, section.page_number, current, drafts)
                )
                # Overlap: carry the last blocks (up to ~15% of the target) into the next chunk.
                carry: list[str] = []
                for prev in reversed(current):
                    if (
                        sum(estimate_tokens(b) for b in carry) + estimate_tokens(prev)
                        > overlap_budget
                    ):
                        break
                    carry.insert(0, prev)
                if not carry:
                    # The last block alone exceeds the budget: carry its tail words instead.
                    carry = [_tail_words(current[-1], overlap_budget)]
                current = carry
            current.append(block)
        if current:
            drafts.append(_draft(doc, section.heading_path, section.page_number, current, drafts))
    return drafts


def _tail_words(block: str, budget_tokens: int) -> str:
    tail: list[str] = []
    for word in reversed(block.split()):
        if estimate_tokens(" ".join([word, *tail])) > budget_tokens:
            break
        tail.insert(0, word)
    return " ".join(tail)


def _draft(
    doc: ParsedDocument,
    heading_path: str,
    page_number: int | None,
    blocks: list[str],
    drafts: list[ChunkDraft],
) -> ChunkDraft:
    content = "\n\n".join(blocks)
    return ChunkDraft(
        chunk_index=len(drafts),
        title=doc.title,
        heading_path=heading_path,
        content=content,
        token_count=estimate_tokens(content),
        page_number=page_number,
    )
