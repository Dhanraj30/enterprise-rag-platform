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


@dataclass(frozen=True)
class _PdfPara:
    page: int
    text: str
    size: float  # largest font size in the paragraph


HEADING_SIZE_RATIO = 1.15  # a paragraph ≥ 15 % larger than body text is a heading candidate
HEADING_MAX_CHARS = 120  # ...as long as it is short; a big-font paragraph is a pull quote, not a heading
_DIGITS = re.compile(r"\d+")


def parse_pdf(data: bytes) -> list[Block]:
    """PDF → section blocks, using font size to recover the heading structure a PDF does not store.

    PDFs have no "heading" element, only positioned text with fonts. Layout-aware parsing reads PyMuPDF's
    blocks (≈ paragraphs) with their font sizes, takes the most common size as body text, and treats short
    paragraphs set noticeably larger as headings; distinct heading sizes, largest first, become levels 1, 2, 3.
    Result: PDFs get the same section paths ("Fleet Team Charter > On-call") and section-sized chunks that
    Markdown and DOCX already had. Lines repeated on most pages (running header/footer) are dropped.
    A PDF without detectable headings falls back to one block per page (page numbers stay exact).
    """
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # pymupdf raises a few different exception types for bad input
        raise ParseError(f"Could not open PDF: {e}") from e
    paras: list[_PdfPara] = []
    with doc:
        n_pages = doc.page_count
        for i, page in enumerate(doc, start=1):
            for b in page.get_text("dict")["blocks"]:
                if b.get("type") != 0:  # 1 = image block
                    continue
                # A PyMuPDF block is roughly a paragraph, but a small label line can share a block with a big
                # title. Split the block wherever the font size changes, so each run has one size.
                runs: list[tuple[float, list[str]]] = []
                for line in b["lines"]:
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    text = "".join(s["text"] for s in line["spans"]).strip()
                    size = round(max(s["size"] for s in spans), 1)
                    if runs and runs[-1][0] == size:
                        runs[-1][1].append(text)
                    else:
                        runs.append((size, [text]))
                for size, lines in runs:
                    # wrapped lines of one paragraph join with a space; table rows ("a | b") keep their line breaks
                    sep = "\n" if any(" | " in ln for ln in lines) else " "
                    paras.append(_PdfPara(i, normalize(sep.join(lines)), size))
    paras = _drop_running_lines(paras, n_pages)
    if paras and _CLASSIFICATION_LINE.match(paras[0].text):
        paras = paras[1:]  # metadata label, not content (same rule as Markdown)
    if not paras:
        raise ParseError("PDF contains no extractable text (scanned image? OCR not supported)")
    return _pdf_sections(paras)


def _drop_running_lines(paras: list[_PdfPara], n_pages: int) -> list[_PdfPara]:
    """Remove running headers/footers: text that repeats (ignoring digits, e.g. page numbers) on ≥ half the pages."""
    if n_pages < 2:
        return paras
    pages_with: dict[str, set[int]] = {}
    for p in paras:
        pages_with.setdefault(_DIGITS.sub("#", p.text.lower()), set()).add(p.page)
    threshold = max(2, (n_pages + 1) // 2)
    return [p for p in paras if len(pages_with[_DIGITS.sub("#", p.text.lower())]) < threshold]


def _pdf_sections(paras: list[_PdfPara]) -> list[Block]:
    weight: dict[float, int] = {}
    for p in paras:
        weight[p.size] = weight.get(p.size, 0) + len(p.text)
    body = max(weight, key=lambda s: weight[s])  # the size most characters are set in
    heading_sizes = sorted(
        {p.size for p in paras if p.size >= body * HEADING_SIZE_RATIO and len(p.text) <= HEADING_MAX_CHARS},
        reverse=True,
    )
    level_of = {s: i + 1 for i, s in enumerate(heading_sizes)}

    blocks: list[Block] = []
    path: list[str] = []
    buf: list[str] = []
    buf_page: int | None = None

    def flush() -> None:
        nonlocal buf_page
        text = "\n\n".join(buf).strip()
        if text:
            blocks.append(Block(text=text, page_number=buf_page, section_path=" > ".join(path) or None))
        buf.clear()
        buf_page = None

    for p in paras:
        level = level_of.get(p.size) if len(p.text) <= HEADING_MAX_CHARS else None
        if level is not None:
            flush()
            del path[level - 1 :]
            path.append(p.text)
            continue
        if not heading_sizes and buf_page is not None and p.page != buf_page:
            flush()  # no structure found → one block per page, as before
        if buf_page is None:
            buf_page = p.page  # a section's citation page is the page it starts on
        buf.append(p.text)
    flush()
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
