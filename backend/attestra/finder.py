"""Find facts in tables by their row labels and column headers. Runs on this machine, with no AI."""
import re
from decimal import Decimal

from . import ledger, pages
from .fields import FIELDS, INTERNAL, PROPOSAL, years
from .ledger import LedgerError
from .numbers import NumberError, normalise, parse_number
from .suggest import Found

NAME = "Table reader"
# Other wordings of the same row. Exact matches only: a near match could be a different line of the statement.
ALIASES = {
    "FIN.REV_OPS": ["revenue from operations", "total revenue from operations", "revenue from operation"],
    "FIN.OTHER_INCOME": ["other income"],
    "FIN.PBT": ["profit before tax", "profit loss before tax", "restated profit before tax",
                "restated profit loss before tax"],
    "FIN.FIN_COST": ["finance costs", "finance cost"],
    "FIN.DA": ["depreciation and amortisation", "depreciation and amortisation expense",
               "depreciation and amortisation expenses"],
    "FIN.PAT": ["profit for the year", "profit loss for the year", "profit after tax", "restated profit for the year",
                "restated profit loss for the year", "profit for the period year", "profit for the year period",
                "profit loss for the period year", "profit loss for the year period", "restated profit after tax"],
    "FIN.TOTAL_EQUITY": ["total equity"],
    "FIN.BORROWINGS": ["total borrowings"],
    "FIN.CASH": ["cash and cash equivalents"],
    "ISSUE.LOT_SIZE": ["lot size", "bid lot", "market lot"],
    "PRICE.LOWER": ["floor price"], "PRICE.UPPER": ["cap price"],
}
_ENUMERATOR = re.compile(r"^(?:[ivxl]+|[a-z]|\d+)\s*[.)]\s*|^\((?:[ivxl]+|[a-z]|\d+)\)\s*", re.I)
_FORMULA = re.compile(r"\((?:[ivxl]+|[a-z]|\d+)(?:\s*[-–+=/]\s*(?:[ivxl]+|[a-z]|\d+))*\)\s*$|\(?\b(?:refer(?: to)? )?notes?(?: no\.?)?\s*$", re.I)
_BAND = re.compile(r"price band\W.{0,60}?(?:₹|rs\.?|`)?\s*<(\d+)>\s*(?:/-)?\s*(?:per equity share\s*)?(?:to|-|–)\s*(?:₹|rs\.?|`)?\s*<(\d+)>", re.I)


def _label(text: str) -> str:
    text = _ENUMERATOR.sub("", text.strip().lower().replace("amortization", "amortisation"))
    text = _FORMULA.sub("", text.strip())  # 'Total income (I + II)', 'Finance costs (Refer Note'
    return " ".join(re.sub(r"[^a-z ]+", " ", text.replace("&", " and ")).split())


def _labels(internal: bool) -> dict[str, str]:
    out = {}
    for f in FIELDS.values():
        if f.numeric and f.code != PROPOSAL and (f.section in INTERNAL) == internal:
            for text in [f.label, *ALIASES.get(f.code, [])]:
                out[_label(text)] = f.code
    return out


def _rows(words):
    """Table rows as [(index, word)], left to right. The index points back into the page's words."""
    rows = []
    for i, w in sorted(enumerate(words), key=lambda x: x[1].mid[1]):
        if rows and abs(w.mid[1] - rows[-1][0][1].mid[1]) < (w.y1 - w.y0) * 0.5:
            rows[-1].append((i, w))
        else:
            rows.append([(i, w)])
    return [sorted(r, key=lambda x: x[1].x0) for r in rows]


def _number(words, index):
    try:
        return parse_number(pages.pick(words, list(words[index][:4]))["raw"])
    except NumberError:
        return None


def _first_value(row):
    return next((k for k, (_, w) in enumerate(row) if re.search(r"\d", w.text) and pages._VALUE.match(w.text)
                 and (k or w.x0 > 0.3)), None)


def _words_only(rows, n, beside) -> str:
    """A line of text with no values, printed close to this row. It may be the rest of a wrapped label."""
    if not 0 <= n < len(rows) or _first_value(rows[n]) is not None or rows[n][0][1].x0 > 0.3:
        return ""
    here, there = beside[0][1], rows[n][0][1]
    return " ".join(w.text for _, w in rows[n]) if abs(here.mid[1] - there.mid[1]) < (here.y1 - here.y0) * 1.6 else ""


def _row_label(rows, n, first) -> str:
    """The whole label, including the part on the line above or below. A continued line starts in lower case."""
    row = rows[n]
    label = " ".join(w.text for _, w in row[:first]).rstrip("(-₹` ")
    above, below = _words_only(rows, n - 1, row), _words_only(rows, n + 1, row)
    if not label:  # the values sit between the two lines of the label
        return f"{above} {below}" if above and below[:1].islower() else ""
    if above and label[0].islower():
        label = f"{above} {label}"
    return f"{label} {below}" if below[:1].islower() else label


def _in_page(words, number, labels, periods) -> list[Found]:
    found, rows = [], _rows(words)
    for n, row in enumerate(rows):
        first = _first_value(row)
        if first is None:
            continue
        code = labels.get(_label(_row_label(rows, n, first)))
        values = [i for i, w in row[first:] if re.search(r"\d", w.text) and pages._VALUE.match(w.text) and "%" not in w.text]
        if not code or not values:
            continue
        if not FIELDS[code].yearly:
            if len(values) == 1:
                found.append(Found(code=code, period="-", page=number, word=values[0], quote=None))
            continue
        for i in values:
            header = pages.pick(words, list(words[i][:4]))["column_header"]
            fits = [p for p in periods if header and not pages.header_warning(header, p)]
            if len(fits) == 1:  # a note number has no year above it, so it falls out here
                found.append(Found(code=code, period=fits[0], page=number, word=i, quote=None))
    text = " ".join(f"<{i}>" if re.search(r"\d", w.text) else w.text for i, w in enumerate(words))
    if "PRICE.LOWER" in labels.values() and (m := _BAND.search(text)):
        ends = [int(g) for g in m.groups()]
        low, high = (_number(words, i) for i in ends)
        if low and high and low <= high <= low * Decimal("1.2"):  # the cap may be at most 120% of the floor
            found += [Found(code=c, period="-", page=number, word=i, quote=None)
                      for c, i in zip(("PRICE.LOWER", "PRICE.UPPER"), ends)]
    return found


def find(s, a, doc) -> tuple[list[Found], list[str]]:
    """The best candidate for each fact, and a note wherever other pages show another value."""
    internal = doc.kind == "Exposure summary"
    labels, periods, hits = _labels(internal), years(a.latest_fy), []
    readable = False
    for n in range(1, doc.page_count + 1):
        words = ledger.page_words(s, doc, n)
        readable = readable or bool(words)
        text = " ".join(w.text for w in words).lower()
        if "standalone" in text and "consolidated" not in text:
            continue
        found = _in_page(words, n, labels, periods)
        if found:
            hits.append((("restated" in text) + ("consolidated" in text), len(found), -n, words, found))
    if not readable:
        raise LedgerError("This document has no readable text. Read the scanned pages first.")
    best, value, notes = {}, {}, []
    for *_, words, found in sorted(hits, key=lambda h: h[:3], reverse=True):
        for item in found:
            got, slot = pages.pick(words, list(words[item.word][:4])), (item.code, item.period)
            scale = got["scale"] if FIELDS[item.code].unit == "INR" else "UNITS"
            try:
                number = normalise(got["raw"], scale) if scale else None
            except NumberError:
                continue
            if slot not in best or value[slot] is None and number is not None:
                best[slot], value[slot] = item, number
            elif number is not None and number != value[slot]:
                notes.append(f"{FIELDS[item.code].label} {'' if item.period == '-' else item.period}".strip()
                             + f": page {item.page} shows {got['raw']}, page {best[slot].page} was used")
    return list(best.values()), notes[:40]
