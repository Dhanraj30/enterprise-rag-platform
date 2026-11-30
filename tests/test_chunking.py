from app.ingestion.chunking import chunk_blocks, count_tokens, fixed_window
from app.ingestion.parsers import Block, parse_markdown

LOREM = " ".join(f"word{i}" for i in range(1000))  # ~1000 distinct tokens-ish


def test_fixed_window_respects_size_and_overlap() -> None:
    pieces = fixed_window(LOREM, size=100, overlap=20)
    assert len(pieces) > 5
    assert all(count_tokens(p) <= 100 for p in pieces)
    # neighbours share text (overlap)
    tail = pieces[0].split()[-3:]
    assert all(w in pieces[1] for w in tail)


def test_fixed_window_short_text_is_one_piece() -> None:
    assert fixed_window("hello world", size=100, overlap=10) == ["hello world"]


def test_structure_aware_keeps_sections_and_prefixes_header() -> None:
    md = "# Leave policy\n\nEmployees get 24 days.\n\n## Carry-over\n\nUp to 8 days carry over.\n"
    drafts = chunk_blocks(parse_markdown(md), size=400, overlap=60)
    assert [d.section_path for d in drafts] == ["Leave policy", "Leave policy > Carry-over"]
    assert drafts[1].text.startswith("Leave policy > Carry-over\n\n")
    assert drafts[1].index == 1


def test_structure_aware_splits_long_sections_within_budget() -> None:
    blocks = [Block(text=LOREM, section_path="Big")]
    drafts = chunk_blocks(blocks, size=120, overlap=20)
    assert len(drafts) > 5
    assert all(d.token_count <= 120 + 5 for d in drafts)  # header + window; small slack for the join
    assert all(d.section_path == "Big" for d in drafts)


def test_structure_aware_packs_small_paragraphs_together() -> None:
    blocks = [Block(text="\n\n".join(f"Paragraph {i} is short." for i in range(20)), section_path="S")]
    drafts = chunk_blocks(blocks, size=400, overlap=60)
    assert len(drafts) == 1
    assert "Paragraph 19" in drafts[0].text


def test_markdown_parser_drops_classification_line_and_handles_code_fences() -> None:
    md = "Classification: Restricted\n\n# T\n\n```\n# not a heading\n```\n\ntext\n"
    blocks = parse_markdown(md)
    assert len(blocks) == 1
    assert blocks[0].section_path == "T"
    assert "Classification" not in blocks[0].text
    assert "# not a heading" in blocks[0].text
