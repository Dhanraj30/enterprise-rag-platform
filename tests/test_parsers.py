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
