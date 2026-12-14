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
- ``two page spread.pdf``: two landscape sheets, each holding two portrait book pages side by side
  (pp. 10|11, 12|13), like a scanned book. Each half has its own running header and page number,
  indented paragraphs and footnotes in smaller type with no rule; a paragraph runs from the left
  half into the right half with a line-end hyphen.
- ``landscape single column.pdf``: landscape pages with one wide column (must not be split).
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
FONT_FILES = {"F-body": Path("C:/Windows/Fonts/times.ttf"), "F-bold": Path("C:/Windows/Fonts/timesbd.ttf"),
              "F-italic": Path("C:/Windows/Fonts/timesi.ttf")}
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


# One entry per printed line; *asterisks* mark the italic runs.
ITALIC_LINES = [
    ["The Romans had a verb for this, *habito1*, which the farmers used of the place they kept and",
     "tended through the year, and another, *diligo*, for the care they took over it, so that the *recta ra-*",
     "*tio* of a field was never a matter of counting furrows. A thing known *a*",
     "*priori* is known before anyone has walked the ground to look at it for themselves."],
    ["A second paragraph is set here entirely in upright type, so that nothing at all is recorded for it,",
     "however long the reader looks and however many words of it are unfamiliar to them."],
]


def italic(out: Path) -> Path:
    """Italic words and phrases: inside a line, hyphenated across lines, split across lines, with a note marker."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=H)
    y = TOP
    for para in ITALIC_LINES:
        for n, line in enumerate(para):
            x = LEFT + (INDENT if n == 0 else 0)
            for k, run in enumerate(line.split("*")):
                if run:
                    font = "F-italic" if k % 2 else BODY_FONT
                    put(page, (x, y), run, font, BODY)
                    x += text_length(run, BODY, font)
            y += LEAD
    page.draw_line((LEFT, H - BOTTOM - 20), (LEFT + 100, H - BOTTOM - 20), width=0.5)
    put(page, (LEFT, H - BOTTOM - 8), "1 The verb is cited here only as an example.", BODY_FONT, 7.5)
    path = out / "italic words.pdf"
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


# --- landscape sheets ---------------------------------------------------------------------------

SW, SH = 760.0, 612.0              # landscape sheet (two 380 x 612 pages side by side)
S_BODY, S_LEAD, S_INDENT = 10.0, 13.0, 14.0
S_NOTE, S_NOTE_LEAD, S_NOTE_INDENT = 8.0, 9.5, 8.0
S_TOP, S_BOTTOM = 60.0, 576.0
SPREAD_COLUMNS = ((52.0, 300.0), (408.0, 300.0))   # (x, width) of the left and right page's text

# Notes per book page (slot), in order; they are typeset at the bottom in smaller type, no rule.
SPREAD_NOTES = [
    ["1 Meiklejohn renders Erkenntniss as cognition or knowledge.",
     "2 The Introduction was much enlarged in the second edition of 1787; this text follows that edition."],
    ["3 On the terms a priori and a posteriori see the opening of section II."],
    [],
    ["4 Translated by J. M. D. Meiklejohn."],
]


def wrap(text: str, width: float, size: float, indent: float = 0.0, hyphenate: bool = True) -> list[str]:
    """Greedy line breaking, the same rule as ``Writer.paragraph`` (long lowercase words that
    overflow are hyphenated in the middle)."""
    words = text.split()
    lines: list[str] = []
    line: list[str] = []
    while words:
        avail = width - (indent if not lines else 0)
        word = words[0]
        if text_length(" ".join(line + [word]), size) <= avail:
            line.append(words.pop(0))
            continue
        room = avail - text_length(" ".join(line) + " ", size) if line else avail
        if hyphenate and word.isalpha() and word.islower() and len(word) >= 8:
            cut = len(word) // 2
            if text_length(word[:cut] + "-", size) <= room:
                line.append(word[:cut] + "-")
                words[0] = word[cut:]
        lines.append(" ".join(line))
        line = []
    if line:
        lines.append(" ".join(line))
    return lines


class Slot:
    """One book page's text area on a sheet: body from the top, notes at the bottom."""

    def __init__(self, doc: pymupdf.Document, pno: int, x: float, width: float, notes: list[str]):
        # Page objects go stale when another page is added, so keep the number and load on use.
        self.doc, self.pno, self.x, self.width = doc, pno, x, width
        self.note_lines = [(t, S_NOTE_INDENT if i == 0 else 0.0) for n in notes
                           for i, t in enumerate(wrap(n, width, S_NOTE, S_NOTE_INDENT, hyphenate=False))]
        self.limit = S_BOTTOM - S_NOTE_LEAD * len(self.note_lines) - 12
        self.y = S_TOP

    def room(self) -> int:
        return int((self.limit - self.y) // S_LEAD)

    def line(self, text: str, indent: float) -> None:
        put(self.doc[self.pno], (self.x + indent, self.y + S_BODY), text, BODY_FONT, S_BODY)
        self.y += S_LEAD

    def finish(self) -> None:
        y = S_BOTTOM - S_NOTE_LEAD * len(self.note_lines)
        for text, indent in self.note_lines:
            put(self.doc[self.pno], (self.x + indent, y + S_NOTE), text, BODY_FONT, S_NOTE)
            y += S_NOTE_LEAD


class Flow:
    def __init__(self, slots: list[Slot]):
        self.slots = slots
        self.k = 0

    def paragraph(self, text: str, break_at_hyphen: bool = False) -> None:
        lines = wrap(text, self.slots[self.k].width, S_BODY, S_INDENT)
        if break_at_hyphen:
            # End the current page on a hyphenated line of this paragraph.
            room = self.slots[self.k].room()
            cut = next((i for i in range(1, min(room, len(lines) - 1)) if lines[i].endswith("-")), None)
            if cut is None:
                raise RuntimeError("fixture layout: no hyphenated line to end the page on")
            for i, t in enumerate(lines[:cut + 1]):
                self.slots[self.k].line(t, S_INDENT if i == 0 else 0.0)
            self.k += 1
            lines, first = lines[cut + 1:], False
        else:
            first = True
        for i, t in enumerate(lines):
            if self.slots[self.k].room() < 1:
                self.k += 1
            self.slots[self.k].line(t, S_INDENT if first and i == 0 else 0.0)

    def finish(self) -> None:
        for s in self.slots:
            s.finish()


def spread(out: Path) -> Path:
    doc = pymupdf.open()
    slots = []
    for sheet in range(2):
        page = doc.new_page(width=SW, height=SH)
        for half, (x, width) in enumerate(SPREAD_COLUMNS):
            number = str(10 + 2 * sheet + half)
            header = "THE CRITIQUE OF PURE REASON" if half == 0 else "INTRODUCTION"
            if half == 0:
                put(page, (x, 36), number, BODY_FONT, 8)
                put(page, (x + 90, 36), header, BODY_FONT, 8)
            else:
                put(page, (x + 110, 36), header, BODY_FONT, 8)
                put(page, (x + width - text_length(number, 8), 36), number, BODY_FONT, 8)
            slots.append(Slot(doc, sheet, x, width, SPREAD_NOTES[2 * sheet + half]))
    kant = paragraphs("kant_critique_introduction.txt")
    flow = Flow(slots)
    flow.paragraph(kant[1])
    flow.paragraph(kant[2])
    flow.paragraph(kant[3], break_at_hyphen=True)   # runs from p. 10 into p. 11 with a line-end hyphen
    flow.paragraph(kant[4])
    flow.k = 2                                      # p. 12 starts on the second sheet
    flow.paragraph(kant[6])
    flow.paragraph(kant[7])
    flow.finish()
    path = out / "two page spread.pdf"
    doc.save(path)
    return path


def landscape_single(out: Path) -> Path:
    """Landscape pages with one wide column, a running header and a page number: not a spread."""
    doc = pymupdf.open()
    slots = []
    for n in range(2):
        page = doc.new_page(width=SW, height=SH)
        put(page, (SW / 2 - text_length("BEYOND GOOD AND EVIL", 8) / 2, 36), "BEYOND GOOD AND EVIL", BODY_FONT, 8)
        put(page, (SW / 2 - 4, SH - 24), str(n + 1), BODY_FONT, 8)
        slots.append(Slot(doc, n, 60.0, SW - 120.0, []))
    flow = Flow(slots)
    for p in paragraphs("nietzsche_bge_chapter1.txt")[1:5]:
        flow.paragraph(p)
    flow.finish()
    path = out / "landscape single column.pdf"
    doc.save(path)
    return path


def make_all(out: Path) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    return {"bookmarks": with_bookmarks(out), "headings": without_bookmarks(out), "plain": plain(out),
            "scan": scan(out), "spread": spread(out), "landscape": landscape_single(out),
            "damaged": damaged_ocr(out), "unusable": unusable_text(out),
            "folios": folio_book(out)}



# --- damaged OCR variants (specs/002-source-repair, research R10) -------------------------------------
# Synthetic damage over public-domain text, with an answer key written next to each PDF as JSON.

def _damaged_paragraphs(count: int, seed: int, rate: float) -> tuple[list[str], list[dict]]:
    from tests.fixtures.damage import make_case

    paras = paragraphs("kant_critique_introduction.txt")[1:1 + count]
    out, key = [], []
    for i, p in enumerate(paras):
        case = make_case(p, seed=seed + i, rate=rate)
        out.append(case.damaged)
        key.append({"paragraph": i, "original": case.original, "damaged": case.damaged,
                    "items": [vars(it) for it in case.items], "protected": case.protected})
    return out, key


def damaged_ocr(out: Path) -> Path:
    """A damaged OCR book: letter confusions, run-together words, stray symbols, fused footnote markers,
    a paragraph that crosses a page break, marginal pagination ("H. 54"), and OCR-damaged printed folios."""
    import json

    doc = pymupdf.open()
    w = Writer(doc, "SEIN UND ZEIT", footer_start=None)
    paras, key = _damaged_paragraphs(8, seed=11, rate=0.25)
    for i, p in enumerate(paras):
        note = None
        if i in (1, 4):                       # fuse a footnote marker to the first word's end, note below
            words = p.split(" ")
            words[0] = words[0] + "1"
            p = " ".join(words)
            note = "1 A note on this paragraph."
        w.paragraph(p, note=note)
    w.finish_page()
    # printed folios in the footer, some OCR-damaged ("l3" for "13"), plus marginal pagination
    for n, page in enumerate(doc):
        folio = str(30 + n)
        if n % 3 == 1:
            folio = folio.replace("1", "l")
        put(page, (W / 2 - text_length(folio, 8, BODY_FONT) / 2, H - 36), folio, BODY_FONT, 8)
        put(page, (W - 34, 150), f"H. {50 + n}", BODY_FONT, 7)
    path = out / "beschädigter Scan.pdf"
    doc.save(path)
    path.with_suffix(".key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def folio_book(out: Path) -> Path:
    """Ten pages of clean text whose printed folios are OCR-damaged ("l34", "1 35") and whose outer margin carries
    another edition's pagination ("H. 54"), for printed-page locators and marginal pagination (US7)."""
    doc = pymupdf.open()
    w = Writer(doc, "SEIN UND ZEIT", footer_start=None)
    w.heading("Chapter 1", 15)
    pool = (paragraphs("kant_critique_introduction.txt")[1:] + paragraphs("hegel_logic_chapter1.txt")[2:]
            + paragraphs("nietzsche_bge_chapter1.txt")[1:])
    for para in pool:
        if w.page_count >= 10:
            break
        w.paragraph(para)
    w.finish_page()
    damaged = {0: "l34", 3: "1 37", 6: "I40", 8: "S42"}
    for n, page in enumerate(doc):
        folio = damaged.get(n, str(134 + n))
        put(page, (W / 2 - text_length(folio, 8, BODY_FONT) / 2, H - 36), folio, BODY_FONT, 8)
        put(page, (W - 34, 150 + 20 * (n % 3)), f"H. {54 + n}", BODY_FONT, 7)
    path = out / "folio book.pdf"
    doc.save(path)
    return path


def unusable_text(out: Path) -> Path:
    """A text layer that is mostly junk: should be classified unusable."""
    import random

    rng = random.Random(5)
    doc = pymupdf.open()
    w = Writer(doc, "?", footer_start=None)
    junk = r"~|^`<>[]{}\/ abc 1l1 ~~ ?? !! zq xk wv"
    for _ in range(12):
        w.paragraph(" ".join("".join(rng.choice(junk) for _ in range(rng.randrange(2, 9))) for _ in range(60)),
                    hyphenate=False)
    w.finish_page()
    path = out / "unusable junk text.pdf"
    doc.save(path)
    return path

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(1)
    for k, v in make_all(Path(sys.argv[1])).items():
        print(f"{k}: {v}")

