"""Parse uploaded files into structured blocks (headings, text, tables) with page
numbers, so chunking can respect sections and answers can cite a page.

Runs in the worker (off the request path) so a malformed/huge file can't hang the
API. Office formats are zip archives, so we bound entry count and total
uncompressed size (zip-bomb guard).

PDF: headings from font size/weight, tables as Markdown, repeated headers/footers
removed, and OCR for pages without a text layer (when Tesseract is installed).
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import zipfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.config import get_settings
from app.core.logging import get_logger

log = get_logger("parsing")

_OOXML = "application/vnd.openxmlformats-officedocument."
_TEXT = {"text/*", "application/json", "application/csv"}

# allowed extension -> sniffed mime types that may back it ("text/*" = any text)
ALLOWED_TYPES: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".docx": {_OOXML + "wordprocessingml.document", "application/zip"},
    ".pptx": {_OOXML + "presentationml.presentation", "application/zip"},
    ".xlsx": {_OOXML + "spreadsheetml.sheet", "application/zip"},
    ".txt": _TEXT,
    ".md": _TEXT,
    ".csv": _TEXT,
    ".html": _TEXT,
    ".htm": _TEXT,
}

_MAX_ZIP_ENTRIES = 5000
_MAX_UNCOMPRESSED = 200 * 1024 * 1024   # 200 MiB expanded ceiling
_MAX_TABLE_ROWS = 50_000


class ParseError(Exception):
    """The file itself is the problem; retrying won't help. Safe to show."""


@dataclass(frozen=True)
class Block:
    kind: Literal["heading", "text", "table"]
    text: str
    page: int | None = None     # 1-based page / slide
    level: int = 0              # headings only: 1 = top


def type_matches(ext: str, mime: str) -> bool:
    allowed = ALLOWED_TYPES.get(ext, set())
    return mime in allowed or ("text/*" in allowed and mime.startswith("text/"))


#  helpers
def _guard_zip(path: str) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                raise ParseError("Archive has too many entries.")
            total = sum(i.file_size for i in infos)
            if total > _MAX_UNCOMPRESSED:
                raise ParseError("Archive expands beyond the allowed size.")
    except zipfile.BadZipFile as exc:
        raise ParseError("Corrupt office document.") from exc


def _cell(value: object) -> str:
    return " ".join(str(value if value is not None else "").split()).replace("|", "\\|")


def to_markdown_table(rows: Iterable[Iterable[object]]) -> str:
    """First row is the header. Empty rows are dropped; '' if nothing is left."""
    cleaned = [r for r in ([_cell(c) for c in row] for row in rows) if any(r)]
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    padded = [r + [""] * (width - len(r)) for r in cleaned]
    used = [i for i in range(width) if any(r[i] for r in padded)]  # merged cells leave gaps
    lines = ["| " + " | ".join(r[i] for i in used) + " |" for r in padded]
    lines.insert(1, "|" + " --- |" * len(used))
    return "\n".join(lines)


def _table_block(rows: Iterable[Iterable[object]], page: int | None = None) -> list[Block]:
    text = to_markdown_table(rows)
    return [Block("table", text, page)] if text else []


#  PDF
_BOLD = 1 << 4
_MARGIN = 0.08              # top/bottom share of the page where running heads live


@dataclass
class _Para:
    text: str
    size: float
    bold: bool
    y0: float
    y1: float


def _join_lines(lines: list[str]) -> str:
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out.endswith("-") and line[0].islower():
            out = out[:-1] + line           # re-join words hyphenated at line ends
        else:
            out = f"{out} {line}" if out else line
    return out


def _pdf_paragraphs(page, textpage, skip_rects) -> list[_Para]:
    import fitz

    paras = []
    for block in page.get_text("dict", textpage=textpage)["blocks"]:
        if block["type"] != 0:
            continue
        rect = fitz.Rect(block["bbox"])
        if any(rect.intersects(t) and (rect & t).get_area() > 0.5 * rect.get_area()
               for t in skip_rects):
            continue
        # one block can hold a heading line directly followed by body text
        run: list[tuple[str, float, bool]] = []
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            size = round(max(s["size"] for s in spans), 1)
            bold = all(s["flags"] & _BOLD for s in spans)
            if run and (abs(run[-1][1] - size) > 0.6 or run[-1][2] != bold):
                paras.append(_flush(run, rect))
                run = []
            run.append(("".join(s["text"] for s in line["spans"]), size, bold))
        if run:
            paras.append(_flush(run, rect))
    return [p for p in paras if p.text]


def _flush(run, rect) -> _Para:
    return _Para(_join_lines([r[0] for r in run]), run[0][1], run[0][2], rect.y0, rect.y1)


def _ocr_textpage(page):
    """A text layer for a scanned page, or None if OCR is unavailable."""
    languages = get_settings().ocr_languages
    if not languages or shutil.which("tesseract") is None:
        return None
    try:
        return page.get_textpage_ocr(language=languages, dpi=200, full=True)
    except RuntimeError as exc:
        log.warning("parse.ocr_failed", page=page.number + 1, error=str(exc))
        return None


def _pdf_tables(page) -> list[tuple[object, str]]:
    import fitz

    found = []
    for table in page.find_tables().tables:
        text = to_markdown_table(table.extract())
        # a one-column / one-row "table" is just a boxed paragraph
        if table.col_count > 1 and table.row_count > 1 and text:
            found.append((fitz.Rect(table.bbox), text))
    return found


def _margin_key(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower()).strip()


def _parse_pdf(path: str) -> list[Block]:
    import fitz  # PyMuPDF

    pages: list[tuple[float, list[_Para], list[tuple[object, str]]]] = []
    unreadable = 0
    with fitz.open(path) as doc:
        if doc.needs_pass:
            raise ParseError("The PDF is password-protected.")
        for page in doc:
            textpage, tables = None, []
            is_image = page.get_images() or page.get_drawings()
            if len(page.get_text("text").strip()) < 20 and is_image:
                textpage = _ocr_textpage(page)
                unreadable += textpage is None
            else:
                tables = _pdf_tables(page)
            paras = _pdf_paragraphs(page, textpage, [rect for rect, _ in tables])
            pages.append((page.rect.height, paras, tables))
    if unreadable:
        log.warning("parse.pages_without_text", pages=unreadable)
        if unreadable == len(pages):
            raise ParseError("This looks like a scanned document and OCR is not available.")

    sizes: Counter[float] = Counter()
    margins: Counter[str] = Counter()
    for height, paras, _ in pages:
        for p in paras:
            sizes[p.size] += len(p.text)
        margins.update({_margin_key(p.text) for p in paras if _in_margin(p, height)})
    body = sizes.most_common(1)[0][0] if sizes else 0
    repeated = {k for k, n in margins.items() if len(pages) >= 3 and n >= max(3, len(pages) / 2)}
    heading_sizes = sorted({s for s in sizes if s >= body * 1.12}, reverse=True)

    blocks: list[Block] = []
    for number, (height, paras, tables) in enumerate(pages, start=1):
        pending = sorted(tables, key=lambda t: t[0].y0)
        for p in paras:
            if _in_margin(p, height) and (
                _margin_key(p.text) in repeated or re.fullmatch(r"[\W\d]*", p.text)
            ):
                continue
            while pending and pending[0][0].y0 < p.y0:
                blocks.append(Block("table", pending.pop(0)[1], number))
            level = _heading_level(p, body, heading_sizes)
            blocks.append(Block("heading" if level else "text", p.text, number, level))
        blocks.extend(Block("table", text, number) for _, text in pending)
    return blocks


def _in_margin(p: _Para, height: float) -> bool:
    return p.y1 < height * _MARGIN or p.y0 > height * (1 - _MARGIN)


def _heading_level(p: _Para, body: float, heading_sizes: list[float]) -> int:
    if len(p.text) > 160 or not re.search(r"[^\W\d_]", p.text):
        return 0
    if p.size in heading_sizes:
        return min(heading_sizes.index(p.size) + 1, 5)
    if p.bold and len(p.text) < 90 and p.text[-1] not in ".,;:":
        return min(len(heading_sizes) + 1, 6)
    return 0


#  Office
def _parse_docx(path: str) -> list[Block]:
    _guard_zip(path)
    from docx import Document as DocxDocument
    from docx.table import Table

    blocks: list[Block] = []
    for item in DocxDocument(path).iter_inner_content():  # document order
        if isinstance(item, Table):
            blocks += _table_block([c.text for c in row.cells] for row in item.rows)
            continue
        text = item.text.strip()
        if not text:
            continue
        style = (item.style.name or "") if item.style is not None else ""
        if style == "Title":
            blocks.append(Block("heading", text, level=1))
        elif match := re.match(r"Heading (\d)", style):
            blocks.append(Block("heading", text, level=int(match[1])))
        else:
            blocks.append(Block("text", f"- {text}" if style.startswith("List") else text))
    return blocks


def _parse_pptx(path: str) -> list[Block]:
    _guard_zip(path)
    from pptx import Presentation

    blocks: list[Block] = []
    for number, slide in enumerate(Presentation(path).slides, start=1):
        title = slide.shapes.title
        heading = title.text_frame.text.strip() if title is not None else ""
        blocks.append(Block("heading", heading or f"Slide {number}", number, 1))
        for shape in slide.shapes:
            if title is not None and shape.shape_id == title.shape_id:
                continue
            if shape.has_text_frame and shape.text_frame.text.strip():
                blocks.append(Block("text", shape.text_frame.text.strip(), number))
            elif getattr(shape, "has_table", False) and shape.has_table:
                blocks += _table_block(
                    ([c.text for c in row.cells] for row in shape.table.rows), number
                )
        if slide.has_notes_slide and (notes := slide.notes_slide.notes_text_frame):
            if notes.text.strip():
                blocks.append(Block("text", f"Speaker notes: {notes.text.strip()}", number))
    return blocks


def _limited(rows: Iterable) -> Iterable:
    for i, row in enumerate(rows):
        if i >= _MAX_TABLE_ROWS:
            raise ParseError(f"Spreadsheets are limited to {_MAX_TABLE_ROWS:,} rows per sheet.")
        yield row


def _parse_xlsx(path: str) -> list[Block]:
    _guard_zip(path)
    from openpyxl import load_workbook

    blocks: list[Block] = []
    book = load_workbook(path, read_only=True, data_only=True)  # values, not formulas
    try:
        for sheet in book.worksheets:
            table = _table_block(_limited(sheet.iter_rows(values_only=True)))
            if table:
                blocks += [Block("heading", sheet.title, level=1), *table]
    finally:
        book.close()
    return blocks


#  Text formats
def _read_text(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    for encoding in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _paragraphs(text: str) -> list[Block]:
    return [Block("text", p.strip()) for p in re.split(r"\n\s*\n", text) if p.strip()]


def _parse_text(path: str) -> list[Block]:
    return _paragraphs(_read_text(path))


def _parse_markdown(path: str) -> list[Block]:
    blocks: list[Block] = []
    buffer: list[str] = []
    kind: Literal["text", "table"] = "text"
    fenced = False

    def flush() -> None:
        text = "\n".join(buffer).strip()
        buffer.clear()
        if text:
            blocks.append(Block(kind, text))

    for line in _read_text(path).splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            if match := re.match(r"(#{1,6})\s+(.+?)\s*#*$", line):
                flush()
                blocks.append(Block("heading", match[2], level=len(match[1])))
                continue
            row = line.lstrip().startswith("|")
            if row != (kind == "table"):
                flush()
                kind = "table" if row else "text"
            if not line.strip():
                flush()
                continue
        buffer.append(line)
    flush()
    return blocks


def _parse_csv(path: str) -> list[Block]:
    text = _read_text(path)
    try:
        dialect: type[csv.Dialect] = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _table_block(_limited(csv.reader(text.splitlines(), dialect)))


def _parse_html(path: str) -> list[Block]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(_read_text(path), "lxml")
    for tag in soup(["script", "style", "noscript", "template", "nav", "footer", "aside", "svg"]):
        tag.decompose()
    blocks: list[Block] = []
    names = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote", "table"]
    for tag in soup.find_all(names):
        if tag.find_parent(["table", "li", "blockquote", "pre"]):
            continue  # already covered by its container
        if tag.name == "table":
            blocks += _table_block(
                [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
                for row in tag.find_all("tr")
            )
        elif text := tag.get_text() if tag.name == "pre" else tag.get_text(" ", strip=True):
            if tag.name[0] == "h":
                blocks.append(Block("heading", text, level=int(tag.name[1])))
            else:
                blocks.append(Block("text", f"- {text}" if tag.name == "li" else text))
    return blocks or _paragraphs(soup.get_text("\n", strip=True))


_PARSERS = {
    ".pdf": _parse_pdf,
    ".docx": _parse_docx,
    ".pptx": _parse_pptx,
    ".xlsx": _parse_xlsx,
    ".txt": _parse_text,
    ".md": _parse_markdown,
    ".csv": _parse_csv,
    ".html": _parse_html,
    ".htm": _parse_html,
}


def count_pages(path: str) -> int | None:
    """Pages of a PDF, slides of a presentation; None for formats without fixed pages."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import fitz

        with fitz.open(path) as doc:
            return doc.page_count
    if ext == ".pptx":
        with zipfile.ZipFile(path) as zf:
            return sum(bool(re.fullmatch(r"ppt/slides/slide\d+\.xml", n)) for n in zf.namelist())
    return None


def parse_document(path: str) -> list[Block]:
    """Dispatch by extension; no extractable content is a ParseError."""
    ext = os.path.splitext(path)[1].lower()
    parser = _PARSERS.get(ext)
    if parser is None:
        raise ParseError(f"Unsupported file type: {ext}")
    try:
        blocks = parser(path)
    except (ParseError, OSError, MemoryError):
        raise
    except Exception as exc:  # third-party parsers raise all sorts on malformed files
        log.warning("parse.failed", ext=ext, error=f"{type(exc).__name__}: {exc}"[:500])
        raise ParseError("The file is corrupt or password-protected.") from exc

    blocks = [
        Block(b.kind, b.text.replace("\x00", ""), b.page, b.level) for b in blocks if b.text.strip()
    ]
    if not any(b.kind != "heading" for b in blocks):
        if not blocks:
            raise ParseError("No extractable text found in document.")
        blocks = [Block("text", b.text, b.page) for b in blocks]
    return blocks
