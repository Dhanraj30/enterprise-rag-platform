"""Render Markdown sources into the mixed-format corpus the demo ingests.

    uv run python -m scripts.build_corpus_formats            # acme/hr → DOCX, acme/engineering → PDF, rest stays MD

Why: a production corpus is not clean Markdown. Rendering real DOCX (heading styles, tables) and real multi-page PDFs
from the same sources exercises the parsers (python-docx, PyMuPDF) and the page/section citation metadata, without
duplicating facts across formats (the Markdown source of a rendered folder is moved under `_source/`, which
ingestion ignores).

Idempotent: re-running re-renders from `_source/`.
"""

import re
import shutil
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument

CORPUS = Path(__file__).resolve().parents[1] / "datasets" / "corpus"
RENDER = {  # (tenant, folder) → format
    ("acme", "hr"): "docx",
    ("acme", "engineering"): "pdf",
}
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_TABLE_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_INLINE = re.compile(r"(\*\*|__|`)")


def md_blocks(text: str):
    """Yield ('h', level, text) | ('p', text) | ('table', rows) | ('li', text) from simple Markdown."""
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    para: list[str] = []

    def flush():
        nonlocal para
        if para:
            yield ("p", " ".join(s.strip() for s in para))
            para = []

    while i < len(lines):
        line = lines[i]
        m = _HEADING.match(line)
        if m:
            yield from flush()
            yield ("h", len(m.group(1)), _INLINE.sub("", m.group(2)))
        elif _TABLE_ROW.match(line):
            yield from flush()
            rows = []
            while i < len(lines) and _TABLE_ROW.match(lines[i]):
                if not _TABLE_SEP.match(lines[i]):
                    rows.append([_INLINE.sub("", c.strip()) for c in _TABLE_ROW.match(lines[i]).group(1).split("|")])
                i += 1
            yield ("table", rows)
            continue
        elif line.strip().startswith(("- ", "* ")) or re.match(r"^\s*\d+\.\s", line):
            yield from flush()
            yield ("li", _INLINE.sub("", re.sub(r"^\s*(-|\*|\d+\.)\s+", "", line)))
        elif not line.strip():
            yield from flush()
        else:
            para.append(_INLINE.sub("", line))
        i += 1
    yield from flush()


def strip_meta(text: str) -> tuple[str | None, str]:
    """Remove the 'Classification:' first line (kept as metadata) so it doesn't render as body text."""
    lines = text.split("\n")
    if lines and lines[0].lower().startswith("classification:"):
        return lines[0].split(":", 1)[1].strip(), "\n".join(lines[1:]).lstrip("\n")
    return None, text


def to_docx(md: str, out: Path) -> None:
    classification, body = strip_meta(md)
    doc = DocxDocument()
    if classification:
        doc.core_properties.category = classification
    for block in md_blocks(body):
        if block[0] == "h":
            doc.add_heading(block[2], level=min(block[1], 4))
        elif block[0] == "p":
            doc.add_paragraph(block[1])
        elif block[0] == "li":
            doc.add_paragraph(block[1], style="List Bullet")
        elif block[0] == "table" and block[1]:
            rows = block[1]
            cols = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    table.cell(r, c).text = cell
    doc.save(out)


def to_pdf(md: str, out: Path) -> None:
    """Multi-page PDF with real text (no images), headings larger/bold, simple wrapping, page footer."""
    classification, body = strip_meta(md)
    doc = pymupdf.open()
    width, height, margin = 595, 842, 56  # A4 points
    page = doc.new_page(width=width, height=height)
    y = margin
    page_no = 1

    def new_page():
        nonlocal page, y, page_no
        page.insert_text(
            (margin, height - 30), f"Acme Robotics — internal — page {page_no}", fontsize=8, color=(0.4, 0.4, 0.4)
        )
        page = doc.new_page(width=width, height=height)
        page_no += 1
        y = margin

    def write(text: str, size: float, bold: bool = False, indent: float = 0):
        nonlocal y
        font = "helvetica-bold" if bold else "helvetica"
        max_chars = int((width - 2 * margin - indent) / (size * 0.5))
        words, line = text.split(), ""
        lines = []
        for w in words:
            if len(line) + len(w) + 1 > max_chars and line:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        if line:
            lines.append(line)
        for ln in lines:
            if y + size * 1.4 > height - margin:
                new_page()
            page.insert_text((margin + indent, y + size), ln, fontsize=size, fontname=font)
            y += size * 1.45
        y += size * 0.5

    if classification:
        write(f"Classification: {classification}", 8)
    for block in md_blocks(body):
        if block[0] == "h":
            write(block[2], {1: 18, 2: 14, 3: 12}.get(block[1], 11), bold=True)
        elif block[0] == "p":
            write(block[1], 10)
        elif block[0] == "li":
            write("• " + block[1], 10, indent=12)
        elif block[0] == "table":
            for row in block[1]:
                write(" | ".join(row), 9, indent=8)
    page.insert_text(
        (margin, height - 30), f"Acme Robotics — internal — page {page_no}", fontsize=8, color=(0.4, 0.4, 0.4)
    )
    doc.set_metadata({"title": out.stem, "subject": classification or ""})
    doc.save(out)


def main() -> None:
    rendered = 0
    for (tenant, folder), fmt in RENDER.items():
        target = CORPUS / tenant / folder
        source = CORPUS / tenant / "_source" / folder
        source.mkdir(parents=True, exist_ok=True)
        # move any .md still in the target tree into _source (first run), then render everything in _source
        for md_path in list(target.rglob("*.md")):
            if md_path.name == "FACTS.md":
                continue
            rel = md_path.relative_to(target)
            dest = source / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(md_path), str(dest))
        for md_path in sorted(source.rglob("*.md")):
            rel = md_path.relative_to(source)
            out = (target / rel).with_suffix(f".{fmt}")
            out.parent.mkdir(parents=True, exist_ok=True)
            md = md_path.read_text(encoding="utf-8")
            (to_docx if fmt == "docx" else to_pdf)(md, out)
            rendered += 1
        print(f"{tenant}/{folder}: {rendered} files → {fmt}")
    counts = {}
    for p in CORPUS.rglob("*"):
        if (
            p.is_file()
            and "_source" not in p.parts
            and p.suffix in {".md", ".pdf", ".docx", ".txt"}
            and p.name not in {"FACTS.md", "DESIGN.md", "DESIGN-expansion.md"}
        ):
            counts[p.suffix] = counts.get(p.suffix, 0) + 1
    print("ingestable corpus by format:", counts, "total", sum(counts.values()))


if __name__ == "__main__":
    main()
