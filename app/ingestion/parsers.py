"""File bytes → structured text blocks.

A Block is a run of text with the metadata retrieval will later show as a citation: page number (PDF)
and/or section path (Markdown/DOCX headings, e.g. "Leave policy > Carry-over"). Parsing is deliberately
separate from chunking: parsers know file formats, the chunker knows token budgets.

Known limitations (see learning note 02): PyMuPDF extracts text in layout order, which is fine for
single-column documents and wrong for multi-column ones; scanned PDFs yield no text (OCR is out of scope);
DOCX tables are flattened to "cell | cell" rows.
"""

import io
import re
from dataclasses import dataclass

import pymupdf
from docx import Document as DocxDocument

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_CLASSIFICATION_LINE = re.compile(r"^\s*classification:\s*\w+\s*$", re.I)
_WS = re.compile(r"[ \t]+")


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Block:
    text: str
    page_number: int | None = None
    section_path: str | None = None


def normalize(text: str) -> str:
    """Collapse runs of spaces/tabs, strip trailing whitespace per line, cap blank runs at one empty line."""
    lines = [_WS.sub(" ", line).rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    out: list[str] = []
    for line in lines:
        if line == "" and out and out[-1] == "":
            continue
        out.append(line)
    return "\n".join(out).strip()


def parse(data: bytes, mime_type: str) -> list[Block]:
    if mime_type == "application/pdf":
        return parse_pdf(data)
    if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return parse_docx(data)
    if mime_type == "text/markdown":
        return parse_markdown(data.decode("utf-8", errors="replace"))
    if mime_type == "text/plain":
        text = normalize(data.decode("utf-8", errors="replace"))
        return [Block(text=text)] if text else []
    raise ParseError(f"No parser for {mime_type}")


def parse_pdf(data: bytes) -> list[Block]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # pymupdf raises a few different exception types for bad input
        raise ParseError(f"Could not open PDF: {e}") from e
    blocks: list[Block] = []
    with doc:
        for i, page in enumerate(doc, start=1):
            text = normalize(page.get_text("text"))
            if text:
                blocks.append(Block(text=text, page_number=i))
    if not blocks:
        raise ParseError("PDF contains no extractable text (scanned image? OCR not supported)")
    return blocks


def parse_docx(data: bytes) -> list[Block]:
    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception as e:
        raise ParseError(f"Could not open DOCX: {e}") from e

    blocks: list[Block] = []
    path: list[str] = []  # current heading stack, index = level-1
    buf: list[str] = []

    def flush() -> None:
        text = normalize("\n\n".join(buf))
        if text:
            blocks.append(Block(text=text, section_path=" > ".join(path) or None))
        buf.clear()

    for para in doc.paragraphs:
        style = (para.style.name if para.style is not None else "") or ""
        text = para.text.strip()
        if style.startswith("Heading") and text:
            flush()
            level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
            del path[level - 1 :]
            path.append(text)
        elif text:
            buf.append(text)
    flush()

    for table in doc.tables:  # tables come after body text in python-docx's model; flatten to rows
        rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
        text = normalize("\n".join(r for r in rows if r.strip(" |")))
        if text:
            blocks.append(Block(text=text, section_path=" > ".join(path) or None))
    return blocks


def parse_markdown(text: str) -> list[Block]:
    """One block per heading section. section_path = ancestors joined with ' > '."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and _CLASSIFICATION_LINE.match(lines[0]):
        lines = lines[1:]  # metadata line, not content

    blocks: list[Block] = []
    path: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        body = normalize("\n".join(buf))
        if body:
            blocks.append(Block(text=body, section_path=" > ".join(path) or None))
        buf.clear()

    in_code = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
            buf.append(line)
            continue
        m = None if in_code else _MD_HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            del path[level - 1 :]
            path.append(m.group(2).strip())
        else:
            buf.append(line)
    flush()
    return blocks
