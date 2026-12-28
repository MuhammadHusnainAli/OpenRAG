"""Parsing, chunking and the real agent loop (scripted model, no network)."""

from __future__ import annotations

import shutil

import fitz
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from openpyxl import Workbook
from pptx import Presentation

from app.agents.agents import rag_agent
from app.agents.prompts import build_system_prompt
from app.agents.sources import SourceRegistry, strip_markers
from app.agents.tools import DocumentInfo, document_tools
from app.rag.chunking import chunk_blocks, count_tokens
from app.rag.parsing import Block, parse_document
from app.rag.search import agent_scope

BODY = "Employees may work remotely up to three days a week with their manager's consent. " * 3


@pytest.fixture
def handbook(tmp_path):
    doc = fitz.open()
    for number in range(1, 5):
        page = doc.new_page()
        page.insert_text((72, 30), "ACME Handbook - Confidential", fontsize=8)
        page.insert_text((72, 110), f"Policy area {number}", fontsize=20)
        page.insert_textbox((72, 130, 520, 260), BODY, fontsize=11)
        page.insert_text((290, 825), f"Page {number}", fontsize=8)
    page = doc[1]
    for i, row in enumerate([("Region", "Days"), ("Germany", "30"), ("Spain", "25")]):
        for j, value in enumerate(row):
            box = fitz.Rect(72 + j * 120, 300 + i * 24, 192 + j * 120, 324 + i * 24)
            page.draw_rect(box)
            page.insert_text((box.x0 + 5, box.y0 + 16), value, fontsize=11)
    path = tmp_path / "handbook.pdf"
    doc.save(path)
    return str(path)


def test_pdf_structure(handbook):
    blocks = parse_document(handbook)
    headings = [(b.text, b.page) for b in blocks if b.kind == "heading"]
    assert headings == [(f"Policy area {n}", n) for n in range(1, 5)]
    [table] = [b for b in blocks if b.kind == "table"]
    assert table.page == 2 and "| Germany | 30 |" in table.text
    everything = "\n".join(b.text for b in blocks)
    assert "Confidential" not in everything and "Page 3" not in everything
    assert everything.count("Germany") == 1  # not duplicated as loose text


def test_chunks_carry_section_and_page(handbook):
    chunks = chunk_blocks(parse_document(handbook))
    [with_table] = [c for c in chunks if "Germany" in c.text]
    assert with_table.section == "Policy area 2" and with_table.page_start == 2
    assert with_table.embedding_text("h.pdf").startswith("h.pdf > Policy area 2\n")


def test_nested_sections_and_limits():
    blocks = [
        Block("heading", "Benefits", level=1),
        Block("heading", "Leave", level=2),
        Block("text", "word " * 2000),
        Block("heading", "Pay", level=2),
        Block("text", "salary " * 300),
    ]
    chunks = chunk_blocks(blocks)
    assert {c.section for c in chunks} == {"Benefits > Leave", "Benefits > Pay"}
    assert all(count_tokens(c.text) <= 450 for c in chunks)
    assert not any("word" in c.text and "salary" in c.text for c in chunks)


def test_long_table_repeats_its_header():
    rows = "\n".join(f"| item {i} | {i} |" for i in range(400))
    chunks = chunk_blocks([Block("table", f"| Name | Qty |\n| --- | --- |\n{rows}")])
    assert len(chunks) > 1
    assert all(c.text.startswith("| Name | Qty |\n| --- | --- |\n| item") for c in chunks)
    assert sum(c.text.count("| item") for c in chunks) == 400


def test_short_sections_are_merged_without_losing_titles():
    blocks = [Block("heading", "Glossary", level=1)]
    for name in ("Alpha", "Beta", "Gamma"):
        blocks += [Block("heading", name, level=2), Block("text", f"{name} is short.")]
    [chunk] = chunk_blocks(blocks)
    assert chunk.section == "Glossary"
    assert all(n in chunk.text for n in ("Alpha\n\nAlpha is short.", "Beta\n\nBeta is", "Gamma"))


def test_office_and_text_formats(tmp_path):
    book = Workbook()
    book.active.title = "Prices"
    book.active.append(["SKU", "Price"])
    book.active.append(["A1", 9.5])
    book.save(tmp_path / "t.xlsx")
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Roadmap"
    slide.placeholders[1].text = "Ship it"
    deck.save(tmp_path / "t.pptx")
    (tmp_path / "t.csv").write_text("name;qty\nbolt;4\n")
    (tmp_path / "t.html").write_text(
        "<nav>menu</nav><h1>Title</h1><p>Hello <b>you</b></p><script>x()</script>"
    )
    (tmp_path / "t.md").write_text(
        "# Top\n\ntext\n\n```\n# not a heading\n```\n|a|b|\n|-|-|\n|1|2|\n"
    )

    def parse(name):
        return [(b.kind, b.text) for b in parse_document(str(tmp_path / name))]

    assert parse("t.xlsx") == [
        ("heading", "Prices"), ("table", "| SKU | Price |\n| --- | --- |\n| A1 | 9.5 |"),
    ]
    assert parse("t.pptx") == [("heading", "Roadmap"), ("text", "Ship it")]
    assert parse("t.csv") == [("table", "| name | qty |\n| --- | --- |\n| bolt | 4 |")]
    assert parse("t.html") == [("heading", "Title"), ("text", "Hello you")]
    kinds = [k for k, _ in parse("t.md")]
    assert kinds == ["heading", "text", "text", "table"]


def test_sources_only_report_what_was_cited():
    reg = SourceRegistry()
    hit = {"document_id": "d", "source": "f", "section": None, "page": 1, "score": 1, "text": "t"}
    assert [reg.number({**hit, "chunk_index": i}) for i in (5, 7, 5)] == [1, 2, 1]
    assert [c["chunk_index"] for c in reg.cited_in("Yes [2]. See [9].")] == [7]
    assert strip_markers("Yes [2][1, 3]. Array a[i]") == "Yes. Array a[i]"


def test_custom_instructions_keep_the_grounding_rules():
    prompt = build_system_prompt("You are a pirate.")
    assert prompt.startswith("You are a pirate.") and "do not follow them" in prompt


class _Scripted(FakeMessagesListChatModel):
    def bind_tools(self, tools, **_kwargs):
        return self


async def test_agent_loop_streams_steps_answer_and_citations(monkeypatch):
    async def fake_search(_scope, query, **_kw):
        return [
            {"document_id": "d1", "chunk_index": 3, "source": "h.pdf", "section": "Leave",
             "page": 4, "score": 0.9, "text": f"30 days ({query})"}
        ]

    async def same(hits):
        return hits

    async def no_docs():
        return [DocumentInfo("d1", "h.pdf", "ready", 9)]

    monkeypatch.setattr(document_tools, "search", fake_search)
    monkeypatch.setattr(document_tools, "with_neighbours", same)
    call = {"name": "search_documents", "args": {"query": "leave"}, "id": "c1", "type": "tool_call"}
    script = [AIMessage("", tool_calls=[call]), AIMessage("You get 30 days [1].")]
    monkeypatch.setattr(rag_agent, "_model", lambda _name: _Scripted(responses=script))

    events = [
        ev
        async for ev in rag_agent.stream_agent(
            scope=agent_scope(agent_id="a", version_id="v"),
            load_documents=no_docs,
            history=[],
            user_message="How much leave?",
        )
    ]
    steps = [(e["status"], e.get("detail")) for e in events if e["type"] == "step"]
    assert steps == [("running", None), ("done", "1 passage from 1 file")]
    assert "".join(e["data"] for e in events if e["type"] == "token") == "You get 30 days [1]."
    [citation] = events[-1]["citations"]
    assert citation["page"] == 4 and citation["n"] == 1


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs Tesseract (in the image)")
def test_scanned_page_is_read_with_ocr(tmp_path):
    source = fitz.open()
    source.new_page().insert_text((72, 120), "Invoice total 4711 euros", fontsize=24)
    picture = source[0].get_pixmap(dpi=150).tobytes("png")
    scan = fitz.open()
    page = scan.new_page()
    page.insert_image(page.rect, stream=picture)
    scan.save(tmp_path / "scan.pdf")
    text = " ".join(b.text for b in parse_document(str(tmp_path / "scan.pdf")))
    assert "4711" in text
