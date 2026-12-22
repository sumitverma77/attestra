"""Read PDF pages: images, words with positions, and the row and column around a number.

Positions are fractions of the page as displayed (0 to 1), so they hold at any zoom and for rotated pages.
Everything here is rule-based. It suggests; a person verifies.
"""
import re
import threading
from collections import OrderedDict
from typing import NamedTuple

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)
_lock = threading.RLock()  # MuPDF is not thread-safe
_open: OrderedDict[str, "Pdf"] = OrderedDict()
_KEEP_OPEN = 4
_ocr = None
_ocr_lock = threading.Lock()

_RUPEE = re.compile(r"₹|`|\bRs\.?|\bINR\b", re.I)
_VALUE = re.compile(r"^[(\-−–]*(?:₹|`|Rs\.?)?[\d,]*\d(?:\.\d+)?%?\)?$|^[-–—]$")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_YEAR_RANGE = re.compile(r"(?<!\d)((?:19|20)\d\d)\s*[-–/]\s*(\d\d)(?!\d)")
_SHORT_FY = re.compile(r"\bFY\s*'?(\d\d)(?!\d)", re.I)
_DATE = re.compile(r"(?<!\d)\d{1,2}[-/ ][A-Z][a-z]{2}[-/ ]'?(\d\d)(?!\d)")  # 31-Mar-26
_NUMERIC_DATE = re.compile(r"(?<!\d)\d{1,2}[./-](\d{1,2})[./-](?:20)?\d\d(?!\d)")  # 30.09.2025
_SCALE = re.compile(r"(?:\bin\s+(?:₹|`|Rs\.?|INR|Rupees|Indian Rupees)?|₹|`|\bRs\.?|\bINR)\s*(lakhs?|lacs?|millions?|mn|crores?)\b", re.I)
_HEADER_LINE = re.compile(r"\b(?:ended|ending|as (?:at|of|on)|for the|fiscals?|financial|period|years?|march)\b", re.I)
_MONTH = re.compile(r"\b(Jan|Feb|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b|\bmonths?\b|\bquarter\b", re.I)
_SCALE_NAMES = {"la": "LAKH", "mi": "MILLION", "mn": "MILLION", "cr": "CRORE"}


class PageError(ValueError):
    pass


class Word(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def mid(self):
        return (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2


class Pdf:
    def __init__(self, data: bytes):
        try:
            self.doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception as e:
            raise PageError("This file is not a readable PDF.") from e
        if self.doc.needs_pass:
            raise PageError("This PDF is password-protected. Remove the password and upload it again.")
        if not self.doc.page_count:
            raise PageError("This PDF has no pages.")
        self._words: dict[int, list[Word]] = {}

    def _page(self, number: int):
        if not 1 <= number <= self.doc.page_count:
            raise PageError(f"There is no page {number}. The document has {self.doc.page_count} pages.")
        return self.doc[number - 1]

    def words(self, number: int) -> list[Word]:
        with _lock:
            if number not in self._words:
                page = self._page(number)
                w, h = page.rect.width, page.rect.height
                out = []
                for x0, y0, x1, y1, text, *_ in page.get_text("words"):
                    r = pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix
                    r.normalize()
                    out.append(Word(r.x0 / w, r.y0 / h, r.x1 / w, r.y1 / h, text))
                self._words[number] = out
            return self._words[number]

    def png(self, number: int) -> bytes:
        with _lock:
            page = self._page(number)
            zoom = min(1500 / page.rect.width, 2600 / page.rect.height)
            return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")

    def search(self, query: str, limit=100) -> list[int]:
        wanted = " ".join(query.lower().split())
        if not wanted:
            return []
        hits = []
        for n in range(1, self.doc.page_count + 1):
            if wanted in " ".join(w.text for w in self.words(n)).lower():
                hits.append(n)
                if len(hits) == limit:
                    break
        return hits


def opened(key: str, read) -> Pdf:
    """Keep the last few documents open. Stored documents never change, so the key is enough."""
    with _lock:
        if key not in _open:
            _open[key] = Pdf(read())
            while len(_open) > _KEEP_OPEN:
                _open.popitem(last=False)
        _open.move_to_end(key)
        return _open[key]


def ocr(png: bytes) -> tuple[list[Word], float]:
    """Read a scanned page. The engine finds lines; words are placed in proportion to their length."""
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as e:
        raise PageError("Reading scans is not installed. Run: pip install rapidocr-onnxruntime") from e
    global _ocr
    with _ocr_lock:
        _ocr = _ocr or RapidOCR()
        lines, _ = _ocr(png)
    size = pymupdf.Pixmap(png)
    out, scores = [], []
    for corners, text, score in lines or []:
        x0, x1 = min(c[0] for c in corners) / size.width, max(c[0] for c in corners) / size.width
        y0, y1 = min(c[1] for c in corners) / size.height, max(c[1] for c in corners) / size.height
        scores.append(float(score))
        for m in re.finditer(r"\S+", text):
            step = (x1 - x0) / len(text)
            out.append(Word(round(x0 + step * m.start(), 5), round(y0, 5), round(x0 + step * m.end(), 5),
                            round(y1, 5), m.group()))
    return out, min(scores, default=0.0)


def inside(words: list[Word], box) -> list[Word]:
    x0, y0, x1, y1 = box
    return [w for w in words if x0 <= w.mid[0] <= x1 and y0 <= w.mid[1] <= y1]


def bounds(words):
    return [min(w.x0 for w in words), min(w.y0 for w in words), max(w.x1 for w in words), max(w.y1 for w in words)]


def _row(words, anchor: Word) -> list[Word]:
    height = anchor.y1 - anchor.y0
    return sorted((w for w in words if abs(w.mid[1] - anchor.mid[1]) < height * 0.5), key=lambda w: w.x0)


def _text(words) -> str:
    return " ".join(w.text for w in words)


def clean_number(text: str) -> str:
    return re.sub(r"\s+", "", _RUPEE.sub("", text))


def _with_brackets(words, chosen: list[Word]) -> list[Word]:
    """'(5.2)' is sometimes three words. Losing the brackets would turn a loss into a profit."""
    row = _row(words, chosen[0])
    if any(w not in row for w in chosen):
        return chosen
    i, j = row.index(min(chosen, key=lambda w: w.x0)), row.index(max(chosen, key=lambda w: w.x1))
    near = (chosen[0].y1 - chosen[0].y0) * 1.0
    while i > 0 and row[i - 1].text in {"(", "-", "−", "₹", "`", "(₹"} and row[i].x0 - row[i - 1].x1 < near:
        i -= 1
    if j + 1 < len(row) and row[j + 1].text == ")" and row[j + 1].x0 - row[j].x1 < near:
        j += 1
    return row[i:j + 1]


def _has_year(text: str) -> bool:
    return bool(_YEAR.search(text) or _SHORT_FY.search(text) or _DATE.search(text))


def _header(words, chosen) -> str:
    """The nearest text above that names a year and sits over the same column."""
    x0, y0, x1, y1 = bounds(chosen)
    above = [w for w in words if w.y1 <= y0 and w.x1 > x0 - (x1 - x0) and w.x0 < x1 + (x1 - x0)
             and _has_year(w.text)]
    if not above:
        return ""
    nearest = max(w.mid[1] for w in above)
    level = [w for w in above if nearest - w.mid[1] < (w.y1 - w.y0) / 2]
    centre = (x0 + x1) / 2
    anchor = min(level, key=lambda w: abs(w.mid[0] - centre))
    # with one heading per value, the order decides: a heading can sit far from a right-aligned number,
    # and the years can be printed on different lines
    heads = sorted((w for w in words if _has_year(w.text) and w.x0 > 0.3 and w.y1 <= y0
                    and abs(w.mid[1] - anchor.mid[1]) < (anchor.y1 - anchor.y0) * 1.2), key=lambda w: w.x0)
    values = [w for w in _row(words, chosen[0]) if w.x0 > 0.3 and _VALUE.match(w.text)]
    place = next((k for k, w in enumerate(values) if w in chosen), None)
    if place is not None and len(heads) == len(values) > 1:
        anchor = heads[place]
    row = _row(words, anchor)
    i = j = row.index(anchor)
    gap = (anchor.y1 - anchor.y0) * 0.8
    while i > 0 and row[i].x0 - row[i - 1].x1 < gap and not _has_year(row[i - 1].text):
        i -= 1
    while j + 1 < len(row) and row[j + 1].x0 - row[j].x1 < gap and re.match(r"^[-–/(\d]", row[j + 1].text):
        j += 1
    header = _above(words, anchor, _text(row[i:j + 1]))
    basis = _basis(words, anchor)
    return f"{basis}, {header}" if basis else header


def _basis(words, year: Word) -> str:
    """'Consolidated' or 'Standalone', when the table prints both as headings over groups of columns."""
    def alone(w):
        row = _row(words, w)
        k, gap = row.index(w), (w.y1 - w.y0) * 0.8
        return (k == 0 or w.x0 - row[k - 1].x1 > gap) and (k + 1 == len(row) or row[k + 1].x0 - w.x1 > gap)

    height = year.y1 - year.y0
    marks = [w for w in words if w.text.lower() in {"consolidated", "standalone"} and 0 < year.mid[1] - w.mid[1] < height * 8 and alone(w)]
    pair = next(([a, b] for a in marks for b in marks if a.x0 < b.x0 and a.text.lower() != b.text.lower()
                 and abs(a.mid[1] - b.mid[1]) < height / 2), None)
    if not pair:
        return ""
    heads = sorted((w for w in words if _has_year(w.text) and w.x0 > 0.3 and abs(w.mid[1] - year.mid[1]) < height * 1.6),
                   key=lambda w: w.x0)

    def centre(w):  # of the whole heading, such as 'March 31, 2026', not just its year
        row = _row(words, w)
        i = row.index(w)
        while i > 0 and row[i].x0 - row[i - 1].x1 < height * 0.8 and not _has_year(row[i - 1].text):
            i -= 1
        return (row[i].x0 + w.x1) / 2

    middles = [centre(w) for w in heads]

    def off(k):  # how far the two headings are from the middle of their columns
        groups = middles[:k], middles[k:]
        return sum(abs(m.mid[0] - (g[0] + g[-1]) / 2) for m, g in zip(pair, groups))

    if len(heads) < 2:
        return ""
    cut = min(range(1, len(heads)), key=off)
    return pair[heads.index(year) >= cut].text.capitalize()


def _above(words, year: Word, header: str) -> str:
    """Add header lines stacked over the year, such as 'Nine months ended December 31,' above '2025'."""
    current, reach = year, year.x1 - year.x0
    for _ in range(3):
        height = current.y1 - current.y0
        lines = [w for w in words if height * 0.5 < current.mid[1] - w.mid[1] < height * 2.2
                 and w.x0 < year.x1 + reach and w.x1 > year.x0 - reach]
        if not lines:
            break
        phrases = []
        for w in _row(words, max(lines, key=lambda w: w.mid[1])):
            if phrases and w.x0 - phrases[-1][-1].x1 < height * 0.8 and not _has_year(phrases[-1][-1].text):
                phrases[-1].append(w)
            else:
                phrases.append([w])
        over = [p for p in phrases if p[0].x0 < year.x1 + reach and p[-1].x1 > year.x0 - reach]
        part = min(over, key=lambda p: abs((p[0].x0 + p[-1].x1) / 2 - year.mid[0]), default=None)
        if part and len(part) > 8:
            break  # a sentence above the table, not a heading
        if not part or not (_MONTH.search(_text(part)) or _HEADER_LINE.search(_text(part))):
            break
        header, current = f"{_text(part)} {header}", part[0]
    return header


def pick(words: list[Word], box) -> dict:
    """Read the value in a box and suggest its row label, column header and scale."""
    chosen = inside(words, box)
    if not chosen:
        raise PageError("There is no text at that place. Type the value and check it against the page.")
    if any(re.search(r"\d", w.text) for w in chosen):
        chosen = _with_brackets(words, chosen)
    label = []
    for w in _row(words, chosen[0]):
        if w.x0 >= min(c.x0 for c in chosen) or (label and _VALUE.match(w.text)):
            break
        label.append(w)
    scales = {_SCALE_NAMES[m[:2].lower()] for m in _SCALE.findall(_text(words))}
    return {"raw": _RUPEE.sub("", _text(chosen)).strip(), "box": [round(v, 5) for v in bounds(chosen)],
            "row_label": _text(label)[:200], "column_header": _header(words, chosen)[:200],
            "scale": scales.pop() if len(scales) == 1 else None}


def matches(words: list[Word], box, raw: str, unit: str) -> tuple[bool, str]:
    """Whether the page shows this value at that place, and what it does show."""
    chosen = inside(words, box)
    if not chosen:
        raise PageError("There is no text at the selected place on the page.")
    if unit == "YESNO":  # a person read the passage and answered, so any text there can be the evidence
        return True, _text(chosen)
    if unit not in {"RATING", "OUTLOOK", "TEXT", "SEGMENT"}:
        chosen = _with_brackets(words, chosen)
    found = _text(chosen)
    if unit in {"RATING", "OUTLOOK"}:
        dash = str.maketrans("−–", "--")
        wanted = re.escape(raw.upper().translate(dash))
        # 'BBB' must not match inside 'BBB-' or 'BBB+'
        ok = re.search(rf"(?<![A-Z]){wanted}(?![A-Z]|\s*[+-])", found.upper().translate(dash))
    elif unit == "SEGMENT":  # "Main Board" on the page is MAINBOARD
        ok = raw.lower() in re.sub(r"[^a-z]", "", found.lower())
    elif unit == "TEXT":
        ok = " ".join(raw.lower().split()) in " ".join(found.lower().split())
    else:
        ok = clean_number(found) == clean_number(raw)
    return bool(ok), found


def confirm(words: list[Word], box, raw: str, unit: str) -> None:
    """The stored value must be what the page shows at that place."""
    ok, found = matches(words, box, raw, unit)
    if not ok:
        raise PageError(f"The page shows '{found[:80]}' at the selected place, not '{raw}'.")


def shows(words: list[Word], box, parts: list[str]) -> bool:
    """Whether every part of a value put together from several places is printed inside the box. Spacing and punctuation may differ."""
    bare = lambda text: re.sub(r"[^\w%]", "", text.lower())
    page = bare("".join(w.text for w in inside(words, box)))
    return bool(parts) and all(bare(p) and bare(p) in page for p in parts)


def places(words: list[Word], names: list[str]) -> list[list[float]]:
    """The box around each name printed on the page. A name can wrap onto the next line of its own cell."""
    bare = lambda text: re.sub(r"[^\w%]", "", text.lower())
    printed = [(w, bare(w.text)) for w in words if bare(w.text)]

    def follow(first, parts):
        found = [first]
        for part in parts:
            last, high = found[-1], found[-1].y1 - found[-1].y0
            following = next((w for w, text in printed if text == part and (
                last.x0 < w.x0 < last.x1 + 0.03 if abs(w.y0 - last.y0) < high / 2
                else 0 < w.y0 - last.y0 < high * 2.2 and abs(w.x0 - first.x0) < 0.02)), None)
            if following is None:
                return None
            found.append(following)
        return [min(w.x0 for w in found), min(w.y0 for w in found), max(w.x1 for w in found), max(w.y1 for w in found)]

    boxes = []
    for name in names:
        parts = [bare(p) for p in name.split() if bare(p)]
        hit = next((box for w, text in printed if parts and text == parts[0] and (box := follow(w, parts[1:]))), None)
        if hit:
            boxes.append(hit)
    return boxes


def header_warning(header: str, period: str) -> str | None:
    """Catch the classic slip: a figure taken from another year's column, or from a part-year."""
    found = {int(y) for y in _YEAR.findall(header)} | {2000 + int(y) for y in _SHORT_FY.findall(header) + _DATE.findall(header)}
    for start, end in _YEAR_RANGE.findall(header):
        found.discard(int(start))
        found.add(int(start) // 100 * 100 + int(end))
    if found and int(period[2:]) not in found:
        return f"The column header says '{header}', but this fact is for {period}."
    if _MONTH.search(header) or any(int(m) != 3 for m in _NUMERIC_DATE.findall(header)):
        return f"The column header says '{header}'. Check that it is a full year to March."
    return None


def basis_warning(header: str) -> str | None:
    """One column of a consolidated table can be standalone, for a year before there were subsidiaries."""
    if "standalone" in header.lower():
        return "The column is headed 'Standalone'. Check that it can be compared with the consolidated years."
    return None
