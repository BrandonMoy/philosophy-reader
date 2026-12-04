"""Generate fixture PDFs from the public-domain texts in tests/fixtures/texts/.

Run: ``uv run python -m tests.fixtures.make_pdfs <output-folder>``

Produces (all deterministic):

- ``with bookmarks.pdf``: three chapters with an outline (bookmarks), PDF page labels that differ
  from file indices (two roman front pages, then 1, 2, ...), running headers, printed page numbers,
  hyphenation across lines and across a page break, and a paragraph continuing across pages.
- ``Phänomenologie des Geistes.pdf``: no bookmarks and no page labels; "Chapter n" / "§ n"
  headings in larger bold type, running headers and footers with printed page numbers that start
  at 37, footnotes below a rule in smaller type.
- ``plain no numbers.pdf``: no bookmarks, labels, or printed page numbers (file-index fallback).
- ``scan without text.pdf``: pages that hold only an image (no text layer).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

TEXTS = Path(__file__).parent / "texts"
W, H = 432.0, 648.0           # 6 x 9 in
LEFT, RIGHT = 54.0, 54.0
TOP, BOTTOM = 72.0, 72.0
BODY, LEAD = 10.5, 14.0
INDENT = 18.0
# Embedded TrueType fonts (Windows Times New Roman) so curly quotes and dashes are encoded exactly.
FONT_FILES = {"F-body": Path("C:/Windows/Fonts/times.ttf"), "F-bold": Path("C:/Windows/Fonts/timesbd.ttf")}
BODY_FONT, BOLD_FONT = "F-body", "F-bold"
_FONTS = {name: pymupdf.Font(fontfile=str(path)) for name, path in FONT_FILES.items()}


def text_length(text: str, size: float, font: str = BODY_FONT) -> float:
    return _FONTS[font].text_length(text, fontsize=size)


def put(page, point, text, font, size):
    page.insert_text(point, text, fontname=font, fontfile=str(FONT_FILES[font]), fontsize=size)


def paragraphs(name: str, n: int | None = None) -> list[str]:
    paras = (TEXTS / name).read_text(encoding="utf-8").strip().split("\n\n")
    return paras[:n] if n else paras


class Writer:
    """Very small typesetter: wraps paragraphs, hyphenates long words that overflow, adds pages."""

    def __init__(self, doc: pymupdf.Document, header: str, footer_start: int | None, footnotes: dict | None = None):
        self.doc = doc
        self.header = header
        self.footer_start = footer_start
        self.footnotes = footnotes or {}
        self.page = None
        self.y = 0.0
        self.page_count = 0
        self.notes_on_page: list[str] = []
        self.new_page()

    def width(self, text: str, size: float = BODY, font: str = BODY_FONT) -> float:
        return text_length(text, size, font)

    def finish_page(self) -> None:
        if self.page is None:
            return
        if self.notes_on_page:
            y = H - BOTTOM - 4 - 10 * len(self.notes_on_page)
            self.page.draw_line((LEFT, y - 6), (LEFT + 100, y - 6), width=0.5)
            for note in self.notes_on_page:
                put(self.page, (LEFT, y + 6), note, BODY_FONT, 7.5)
                y += 10
        if self.footer_start is not None:
            num = str(self.footer_start + self.page_count - 1)
            put(self.page, (W / 2 - self.width(num, 8) / 2, H - 36), num, BODY_FONT, 8)
        self.notes_on_page = []

    def new_page(self) -> None:
        self.finish_page()
        self.page = self.doc.new_page(width=W, height=H)
        self.page_count += 1
        put(self.page, (LEFT, 40), self.header, BODY_FONT, 8)
        self.y = TOP

    def ensure(self, h: float) -> None:
        if self.y + h > H - BOTTOM - 10 * (len(self.notes_on_page) + 1):
            self.new_page()

    def heading(self, text: str, size: float = 15) -> tuple[int, float]:
        self.ensure(LEAD * 4)
        self.y += 10
        put(self.page, (LEFT, self.y + size), text, BOLD_FONT, size)
        pos = (self.page.number, self.y)
        self.y += size + 16
        return pos

    def paragraph(self, text: str, hyphenate: bool = True, note: str | None = None) -> None:
        words = text.split()
        line: list[str] = []
        first = True
        maxw = W - LEFT - RIGHT
        while words:
            avail = maxw - (INDENT if first else 0)
            word = words[0]
            trial = " ".join(line + [word])
            if self.width(trial) <= avail:
                line.append(words.pop(0))
                continue
            # Hyphenate a long overflowing word (only plain lowercase words, at a fixed position).
            room = avail - self.width(" ".join(line) + " ") if line else avail
            if hyphenate and word.isalpha() and word.islower() and len(word) >= 8:
                cut = len(word) // 2
                head = word[:cut] + "-"
                if self.width(head) <= room:
                    line.append(head)
                    words[0] = word[cut:]
            self.emit_line(" ".join(line), first)
            first = False
            line = []
        if line:
            self.emit_line(" ".join(line), first)
        if note:
            self.notes_on_page.append(note)

    def emit_line(self, text: str, first: bool) -> None:
        self.ensure(LEAD)
        x = LEFT + (INDENT if first else 0)
        put(self.page, (x, self.y + BODY), text, BODY_FONT, BODY)
        self.y += LEAD


def with_bookmarks(out: Path) -> Path:
    doc = pymupdf.open()
    # Two front-matter pages (roman labels).
    for title in ("THE CRITIQUE OF PURE REASON", "CONTENTS"):
        p = doc.new_page(width=W, height=H)
        put(p, (LEFT, 200), title, BOLD_FONT, 16)
    w = Writer(doc, "PHILOSOPHY READER FIXTURE", footer_start=1)
    toc = []
    chapters = [("Kant: Introduction", "kant_critique_introduction.txt"),
                ("Hegel: Logic, Chapter I", "hegel_logic_chapter1.txt"),
                ("Nietzsche: Prejudices of Philosophers", "nietzsche_bge_chapter1.txt")]
    for title, name in chapters:
        if w.y > TOP:
            w.new_page()
        page_no, y = w.heading(title)
        toc.append([1, title, page_no + 1, {"kind": pymupdf.LINK_GOTO, "page": page_no, "to": pymupdf.Point(LEFT, y)}])
        for p in paragraphs(name):
            w.paragraph(p)
    w.finish_page()
    doc.set_toc(toc)
    doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
                         {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1}])
    path = out / "with bookmarks.pdf"
    doc.save(path)
    return path


def without_bookmarks(out: Path) -> Path:
    doc = pymupdf.open()
    w = Writer(doc, "HEGEL — THE LOGIC", footer_start=37)
    w.heading("Chapter 1", 15)
    kant = paragraphs("kant_critique_introduction.txt", 5)[1:]
    for i, p in enumerate(kant):
        w.paragraph(p, note="1 Meiklejohn renders Erkenntniss as cognition or knowledge." if i == 1 else None)
    w.heading("§ 2. The Method of Philosophy", 13)
    for p in paragraphs("hegel_logic_chapter1.txt")[2:6]:
        w.paragraph(p)
    w.heading("Chapter 3", 15)
    for p in paragraphs("nietzsche_bge_chapter1.txt")[1:4]:
        w.paragraph(p, note="* Zimmern's translation, 1906." if p.startswith("2.") else None)
    w.finish_page()
    path = out / "Phänomenologie des Geistes.pdf"
    doc.save(path)
    return path


def plain(out: Path) -> Path:
    """No bookmarks, no page labels, and no printed page numbers (page-number fallback)."""
    doc = pymupdf.open()
    w = Writer(doc, "BEYOND GOOD AND EVIL", footer_start=None)
    for p in paragraphs("nietzsche_bge_chapter1.txt")[1:4]:
        w.paragraph(p)
    w.finish_page()
    path = out / "plain no numbers.pdf"
    doc.save(path)
    return path


def scan(out: Path) -> Path:
    doc = pymupdf.open()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    pix.set_rect(pix.irect, (200, 200, 190))
    for _ in range(3):
        p = doc.new_page(width=W, height=H)
        p.insert_image(pymupdf.Rect(LEFT, TOP, W - RIGHT, H - BOTTOM), pixmap=pix)
    path = out / "scan without text.pdf"
    doc.save(path)
    return path


def make_all(out: Path) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    return {"bookmarks": with_bookmarks(out), "headings": without_bookmarks(out), "plain": plain(out),
            "scan": scan(out)}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(1)
    for k, v in make_all(Path(sys.argv[1])).items():
        print(f"{k}: {v}")
