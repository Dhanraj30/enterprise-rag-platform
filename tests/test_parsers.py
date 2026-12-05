import io

import pymupdf
import pytest
from docx import Document as DocxDocument

from app.ingestion.parsers import ParseError, parse, parse_docx, parse_pdf


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)
    return doc.tobytes()


def make_docx() -> bytes:
    d = DocxDocument()
    d.add_heading("Leave policy", level=1)
    d.add_paragraph("Employees get 24 days of annual leave.")
    d.add_heading("Carry-over", level=2)
    d.add_paragraph("Up to 8 days carry over into the next year.")
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Type", "Days"
    table.cell(1, 0).text, table.cell(1, 1).text = "Sick", "12"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_pdf_pages_become_blocks_with_page_numbers() -> None:
    blocks = parse_pdf(make_pdf(["First page text.", "Second page text."]))
    assert [b.page_number for b in blocks] == [1, 2]
    assert "First page" in blocks[0].text and "Second page" in blocks[1].text


def make_structured_pdf() -> bytes:
    """Two pages: title 18 pt, sections 14 pt, body 10 pt, and a running footer on every page."""
    content = [
        [
            ("Classification: Internal", 8),
            ("Fleet Team Charter", 18),
            ("Mission", 14),
            ("We build and run the fleet platform for warehouse robots.", 10),
            ("On-call", 14),
            ("The on-call handover is on Monday at 09:30 IST.", 10),
        ],
        [
            ("The allowance is 8,000 rupees per week.", 10),
            ("Channels", 14),
            ("Pages go to the fleet-oncall channel.", 10),
        ],
    ]
    doc = pymupdf.open()
    for page_no, items in enumerate(content, start=1):
        page = doc.new_page()  # fill each page before creating the next (older Page objects are invalidated)
        y = 72.0
        for text, size in items:
            page.insert_text((72, y), text, fontsize=size, fontname="helvetica-bold" if size > 10 else "helvetica")
            y += size * 2.2
        page.insert_text((72, 800), f"Acme Robotics internal page {page_no}", fontsize=8)
    return doc.tobytes()


def test_pdf_headings_from_font_size_become_section_paths() -> None:
    blocks = parse_pdf(make_structured_pdf())
    by_section = {b.section_path: b for b in blocks}
    assert set(by_section) == {
        "Fleet Team Charter > Mission",
        "Fleet Team Charter > On-call",
        "Fleet Team Charter > Channels",
    }
    oncall = by_section["Fleet Team Charter > On-call"]
    # a section continues across the page break and cites the page it starts on
    assert "09:30 IST" in oncall.text and "8,000 rupees" in oncall.text and oncall.page_number == 1
    assert by_section["Fleet Team Charter > Channels"].page_number == 2
    assert not any("page 1" in b.text or "page 2" in b.text for b in blocks)  # running footer removed


def test_pdf_without_text_raises() -> None:
    doc = pymupdf.open()
    doc.new_page()  # blank page, no text layer: behaves like a scanned document
    with pytest.raises(ParseError):
        parse_pdf(doc.tobytes())


def test_garbage_pdf_raises_parse_error() -> None:
    with pytest.raises(ParseError):
        parse(b"%PDF-1.4 this is not really a pdf", "application/pdf")


def test_docx_headings_build_section_path_and_tables_flatten() -> None:
    blocks = parse_docx(make_docx())
    paths = [b.section_path for b in blocks]
    assert "Leave policy" in paths
    assert "Leave policy > Carry-over" in paths
    table_block = blocks[-1]
    assert "Type | Days" in table_block.text and "Sick | 12" in table_block.text


def test_plain_text_is_one_block() -> None:
    blocks = parse(b"hello\n\n\n\nworld   again", "text/plain")
    assert len(blocks) == 1
    assert blocks[0].text == "hello\n\nworld again"
