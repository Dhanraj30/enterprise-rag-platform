"""Blocks → chunks within a token budget.

Two strategies, so they can be compared (spec 6.2):

- fixed_window: the classic baseline. Tokenize the whole text, cut windows of `size` tokens that overlap by
  `overlap` tokens. Simple, format-agnostic, and blind to structure: it happily splits a table in half or
  glues the end of one section to the start of the next.

- structure_aware (default): respects section boundaries from the parser. Paragraphs are packed greedily into
  chunks up to `size` tokens; a paragraph that is itself too long falls back to fixed windows. Each chunk's
  text is prefixed with its section path ("Leave policy > Carry-over") so the embedding carries the context
  the chunk was cut away from. Known as "contextual chunk headers"; cheap and measurably helpful.

Token counts use tiktoken's cl100k_base. It is not the embedding model's tokenizer, but token budgets only
need to be approximately right, and one tokenizer for the whole platform keeps numbers comparable.
"""

import re
from dataclasses import dataclass
from typing import Literal

import tiktoken

from app.ingestion.parsers import Block

_enc = tiktoken.get_encoding("cl100k_base")
_PARA_SPLIT = re.compile(r"\n\s*\n")

Strategy = Literal["fixed_window", "structure_aware"]


@dataclass(frozen=True)
class ChunkDraft:
    index: int
    text: str
    token_count: int
    page_number: int | None = None
    section_path: str | None = None


def count_tokens(text: str) -> int:
    return len(_enc.encode(text, disallowed_special=()))


def fixed_window(text: str, size: int, overlap: int) -> list[str]:
    """Token windows of `size` with `overlap` shared tokens between neighbours."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("need size > 0 and 0 <= overlap < size")
    tokens = _enc.encode(text, disallowed_special=())
    if not tokens:
        return []
    step = size - overlap
    pieces: list[str] = []
    for start in range(0, len(tokens), step):
        window = tokens[start : start + size]
        pieces.append(_enc.decode(window).strip())
        if start + size >= len(tokens):
            break
    return [p for p in pieces if p]


def chunk_blocks(
    blocks: list[Block],
    *,
    size: int = 400,
    overlap: int = 60,
    strategy: Strategy = "structure_aware",
) -> list[ChunkDraft]:
    if strategy == "fixed_window":
        return _fixed_window_blocks(blocks, size, overlap)
    return _structure_aware_blocks(blocks, size, overlap)


def _fixed_window_blocks(blocks: list[Block], size: int, overlap: int) -> list[ChunkDraft]:
    """Baseline: concatenate everything, ignore structure. Page number is kept only when a block is a page."""
    drafts: list[ChunkDraft] = []
    for block in blocks:  # one pass per block so page numbers survive for PDFs; md/docx = per section
        for piece in fixed_window(block.text, size, overlap):
            drafts.append(
                ChunkDraft(
                    index=len(drafts),
                    text=piece,
                    token_count=count_tokens(piece),
                    page_number=block.page_number,
                    section_path=block.section_path,
                )
            )
    return drafts


def _pack_paragraphs(paragraphs: list[str], budget: int, overlap: int) -> list[str]:
    """Greedy packing: fill a chunk with whole paragraphs up to `budget` tokens; oversized paragraphs
    (or a whole PDF page with no blank lines) fall back to fixed windows."""
    packed: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for para in paragraphs:
        n = count_tokens(para)
        if n > budget:
            if current:
                packed.append("\n\n".join(current))
                current, current_tokens = [], 0
            packed.extend(fixed_window(para, budget, overlap))
            continue
        if current and current_tokens + n > budget:
            packed.append("\n\n".join(current))
            current, current_tokens = [], 0
        current.append(para)
        current_tokens += n
    if current:
        packed.append("\n\n".join(current))
    return packed


def _structure_aware_blocks(blocks: list[Block], size: int, overlap: int) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []

    for block in blocks:
        header = f"{block.section_path}\n\n" if block.section_path else ""
        header_tokens = count_tokens(header)
        budget = max(size - header_tokens, size // 2)  # never let a long heading eat the whole budget

        paragraphs = [p.strip() for p in _PARA_SPLIT.split(block.text) if p.strip()]
        packed = _pack_paragraphs(paragraphs, budget, overlap)

        for piece in packed:
            text = header + piece
            drafts.append(
                ChunkDraft(
                    index=len(drafts),
                    text=text,
                    token_count=count_tokens(text),
                    page_number=block.page_number,
                    section_path=block.section_path,
                )
            )
    return drafts
