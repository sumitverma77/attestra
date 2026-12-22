"""Find facts in tables by their row labels and column headers. Runs on this machine, with no AI."""
import re
from decimal import Decimal

from ..core.fields import FIELDS, INTERIM, INTERNAL, OWN, PEERS, years
from ..core.numbers import NumberError, comparable, normalise, parse_number
from ..store import ledger
from ..store.ledger import LedgerError
from . import anchor, pages, wording
from .suggest import CALCULATED, Absent, Found, Seen, Worked

NAME = "Table reader"
# Other wordings of the same row. Exact matches only: a near match could be a different line of the statement.
ALIASES = {
    "FIN.REV_OPS": ["revenue from operations", "total revenue from operations", "revenue from operation"],
    "FIN.OTHER_INCOME": ["other income"],
    "FIN.PBT": ["profit before tax", "profit loss before tax", "restated profit before tax",
                "restated profit loss before tax"],
    "FIN.PBEI": [f"{restated}{profit} before exceptional {items} and tax" for restated in ("", "restated ")
                 for profit in ("profit", "profit loss") for items in ("items", "item", "and extraordinary items")],
    "FIN.FIN_COST": ["finance costs", "finance cost"],
    "FIN.DA": ["depreciation and amortisation", "depreciation and amortisation expense",
               "depreciation and amortisation expenses",
               # printed as one line with impairment, there is no separate figure to use
               *(f"{three} {end}" for three in ("depreciation amortisation and impairment", "depreciation impairment and amortisation",
                                                "depreciation and amortisation and impairment") for end in ("expense", "expenses"))],
    "FIN.PAT": ["profit after tax", "restated profit after tax",
                *(f"{restated}{profit} after tax for the {time}" for restated in ("", "restated ") for profit in ("profit", "profit loss")
                  for time in ("year", "period", "period year", "year period")),
                *(f"{restated}{profit} for the {time}{tax}" for restated in ("", "restated ") for profit in ("profit", "profit loss")
                  for time in ("year", "period", "period year", "year period") for tax in ("", " net of tax", " after tax"))],
    "FIN.TOTAL_EQUITY": ["total equity"],
    "FIN.BORROWINGS": ["total borrowings"],
    "FIN.CASH": ["cash and cash equivalents"],
    "FIN.CFO": ["net cash generated from operating activities", "net cash flow from operating activities",
                "net cash flows from operating activities", "net cash from used in operating activities",
                "net cash generated from used in operating activities", "net cash flow generated from operating activities",
                "net cash flows generated from operating activities"],
    "FIN.EPS_DILUTED": [f"{restated}diluted {eps}{end}" for restated in ("", "restated ")
                        for eps in ("earnings per share", "earnings per equity share", "earnings loss per share", "eps")
                        for end in ("", " in", " in rs", " in inr", " rs", " face value of", " of face value of")],
    "BANK.NET_WORTH": ["net worth"], "BANK.CAPITAL_RESERVES": ["paid up capital and reserves", "paid up share capital and reserves"],
    "ISSUE.LOT_SIZE": ["lot size", "bid lot", "market lot"],
    "PRICE.LOWER": ["floor price"], "PRICE.UPPER": ["cap price"],
}
# The cash flow statement can define cash differently from the balance sheet. Reported when it differs, never used.
COMPARE = {"cash and cash equivalents at the end of the year": "FIN.CASH",
           "cash and cash equivalents at the end of the year period": "FIN.CASH",
           "cash and cash equivalents at the end of the period year": "FIN.CASH",
           "cash and cash equivalents at end of the year": "FIN.CASH"}
# The two parts of total borrowings. Their sum is used when no page prints the same total.
PARTS = {"borrowings", "non current borrowings", "current borrowings", "long term borrowings", "short term borrowings"}
_ENUMERATOR = re.compile(r"^(?:[ivxl]+|[a-z]|\d+)\s*[.)]\s*|^\((?:[ivxl]+|[a-z]|\d+)\)\s*|^[ivxl]+\s+(?=[a-z])", re.I)  # also 'VII Profit before tax'
_FORMULA = re.compile(r"\((?:[ivxl]+|[a-z]|\d+)(?:\s*[-–+=/]\s*(?:[ivxl]+|[a-z]|\d+))*\)\s*$|\(?\b(?:refer(?: to)? )?notes?(?: no\.?)?\s*$", re.I)
_BAND = re.compile(r"price (?:band|range)\W.{0,60}?(?:₹|rs\.?|`)?\s*<(\d+)>\s*(?:/-)?\s*(?:per equity share\s*)?(?:to|-|–)\s*(?:₹|rs\.?|`)?\s*<(\d+)>", re.I)

_PRE_ISSUE = re.compile(r"equity shares outstanding (?:prior to|before)(?: and after)? the (?:offer|issue)\b[^<]{0,90}<(\d+)> equity shares", re.I)
# The capital structure table is as of the date of the document. Other pages can leave out a later allotment
_CAPITAL = re.compile(r"issued,? subscribed and (?:fully )?paid[- ]up (?:equity )?(?:share )?capital (?:prior to|before) the (?:offer|issue)\W{0,3}<(\d+)> (?:fully paid[- ]up )?equity shares", re.I)
_OFS = re.compile(r"offer for (?:sale|<\d+>)(?: by the (?:promoter|investor|selling|shareholders?|group|and|other|/| )+)?(?: <\d+>)*(?: of)? up to <(\d+)> equity shares", re.I)
_NO_PROCEEDS = re.compile(r"our company (?:will|shall) not receive any (?:portion of the )?proceeds (?:from|of) the (?:offer|issue)(?! for sale)\b", re.I)
# The statement itself comes before notes, ratios and reconciliations that repeat or adjust its figures
_STATEMENTS = {**dict.fromkeys(("FIN.REV_OPS", "FIN.OTHER_INCOME", "FIN.PBT", "FIN.PBEI", "FIN.FIN_COST", "FIN.DA", "FIN.PAT", "FIN.EPS_DILUTED",
                                *INTERIM.values()),
                               re.compile(r"statement of profit (?:and|&) loss|profit (?:and|&) loss (?:account|statement)")),
               **dict.fromkeys(("FIN.TOTAL_EQUITY", "FIN.BORROWINGS", "FIN.CASH"),
                               re.compile(r"statement of assets (?:and|&) liabilities|balance sheet"))}


# The cash flow statement adjusts profit by part of these lines, so its figure is not the one in the profit statement
_ADJUSTED = {"FIN.FIN_COST", "FIN.OTHER_INCOME", "FIN.DA"}
_CASH_FLOW = re.compile(r"statement of cash flows?|cash flows? statement|cash flows? from operating")


def _label(text: str) -> str:
    text = _ENUMERATOR.sub("", text.strip().lower().replace("amortization", "amortisation"))
    text = re.sub(r"\[[a-z]\]\s*$", "", text)  # 'Profit after tax [A]'
    text = re.sub(r"\s*\(\([a-z]\)\s*=.*$|\s\d{1,2}[a-z]$", "", text)  # 'Total borrowings ((C) = (A) + (B))', 'Borrowings 12A'
    text = _FORMULA.sub("", text.strip())  # 'Total income (I + II)', 'Finance costs (Refer Note'
    return " ".join(re.sub(r"[^a-z ]+", " ", text.replace("&", " and ")).split())


def _labels(internal: bool) -> dict[str, str]:
    out = {}
    for f in FIELDS.values():
        if f.numeric and not f.peer and f.code not in OWN and (f.section in INTERNAL) == internal:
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


_PERIOD_END = re.compile(r"\b(apr|may|jun|jul|aug|sep|oct|nov|dec|jan|feb)[a-z]*\.? (?:\d{1,2},? )?(20\d\d)\b", re.I)
_PERIOD = re.compile(r"(?:(?:three|six|nine)[- ]months?(?: period)? ended )?"
                     r"(?:(?:june|september|december) 3[01],? 20\d\d|3[01](?:st|th)? (?:june|september|december),? 20\d\d)", re.I)


def _after_year_end(header: str, latest: str) -> bool:
    """Whether a column covers months after the last full year, not the same months a year earlier."""
    if not (m := _PERIOD_END.search(header)):
        return False
    return int(m[2]) == int(latest[2:]) + (m[1].lower() in {"jan", "feb"})


def _period(words, header) -> str | None:
    """The words on the page that name the part-year, such as 'three months ended June 30, 2026'."""
    end = _PERIOD_END.search(header)
    text = " ".join(w.text for w in words)
    said = [m[0] for m in _PERIOD.finditer(text) if end and end[1].lower() in m[0].lower() and end[2] in m[0]]
    return max(said, key=len, default=None)


def _peers(s, doc, company) -> list[Found]:
    """The table that compares listed peers. A cell is used only when it sits under one clear heading."""
    heads = {"P/E": "PEER.PE", "(DILUTED)": "PEER.EPS", "RONW": "PEER.RONW", "WORTH": "PEER.RONW", "NAV": "PEER.NAV"}
    plain = lambda x: re.sub(r"\bltd\b\.?", "limited", x.lower())
    for number in range(1, doc.page_count + 1):
        words = ledger.page_words(s, doc, number)
        text = " ".join(w.text for w in words).lower()
        if "peer" not in text or "nav" not in text or "p/e" not in text:
            continue
        rows, found, count = _rows(words), [], 0
        for top in range(len(rows)):
            near = [x for r in rows[top:top + 6] for x in r if x[1].mid[1] - rows[top][0][1].mid[1] < 0.07]
            spot = {}
            for _, w in near:
                if (code := heads.get(w.text.upper().strip("*#^"))) and w.x0 > 0.3:
                    spot.setdefault(code, []).append(w.mid[0])
            if len(spot) == 4 and all(len(x) == 1 for x in spot.values()):
                break
        else:
            continue
        spot = {code: x[0] for code, x in spot.items()}
        for row in rows[top:]:
            if any("●" in w.text for _, w in row):  # the issuer itself, before its price is set
                continue
            cells = [(i, w) for i, w in row if w.x0 > 0.2 and (pages._VALUE.match(w.text) or w.text.upper() in {"NA", "N.A.", "N/A"})]
            if len(cells) < 3:
                if count and row[0][1].text.lower().startswith(("source", "note")):
                    break
                continue
            under = {}
            for i, w in cells:
                code = min(spot, key=lambda c: abs(spot[c] - w.mid[0]))
                if abs(spot[code] - w.mid[0]) < 0.04:
                    under.setdefault(code, []).append((i, w))
            first, name = min(i for i, _ in cells), []
            for i in range(first - 1, -1, -1):  # the name is the run of words just before the first figure
                w = words[i]
                if w.text.lower() in {"consolidated", "standalone"} and not name:
                    continue
                if re.search(r"\d", w.text) or w.text.upper() in {"NA", "N.A.", "N/A", "SHARE)", "(₹)"} or w.x0 > 0.35:
                    break
                name.insert(0, w.text)
            label = re.sub(r"^(?:listed )?(?:industry )?peers?(?: group)? ", "", " ".join(name), flags=re.I).rstrip("*#^")
            if not re.search(r"\b(?:limited|ltd\.?)$", label, re.I) or len(name) > 10 or plain(label) == plain(company):
                continue
            if count == len(PEERS):
                break
            peer, count = PEERS[count], count + 1
            found.append(Found(code="PEER.NAME", period=peer, page=number, word=None, quote=label))
            found += [Found(code=code, period=peer, page=number, word=x[0][0], quote=None) for code, x in under.items()
                      if len(x) == 1 and re.search(r"\d", x[0][1].text)]
            found += [Absent(code=code, period=peer, page=number, word=x[0][0], quote=None,
                             reason=f"Page {number} prints {x[0][1].text} for {label}") for code, x in under.items()
                      if len(x) == 1 and x[0][1].text.upper() in {"NA", "N.A.", "N/A"}]
        if count:
            return found
    return []


def _percent_column(words, index) -> bool:
    """Whether the heading above a figure says it is a percentage, such as '% of total income'."""
    w = words[index]
    return any(h.y1 <= w.y0 and h.x0 < w.x1 and h.x1 > w.x0 and (h.text.strip("*#^") in {"%", "(%)"} or h.text.lower().startswith("percent"))
               for h in words)


def _in_page(words, number, labels, periods) -> list[Found]:
    found, rows = [], _rows(words)
    for n, row in enumerate(rows):
        first = _first_value(row)
        if first is None:
            continue
        label = _label(_row_label(rows, n, first))
        code = labels.get(label)
        if not code and "FIN.CASH" in labels.values():
            code = COMPARE.get(label) or ("FIN.BORROWINGS" if label in PARTS else None)
        values = [i for i, w in row[first:] if re.search(r"\d", w.text) and pages._VALUE.match(w.text) and "%" not in w.text]
        if not code or not values or any(re.fullmatch(r"(?:19|20)\d\d", words[i].text) for i in values):  # a year in a sentence
            continue
        if not FIELDS[code].yearly:
            if len(values) == 1:
                found.append(Found(code=code, period="-", page=number, word=values[0], quote=None))
            continue
        mine = []
        for i in values:
            header = pages.pick(words, list(words[i][:4]))["column_header"]
            fits = [p for p in periods if header and not pages.header_warning(header, p)]
            if not fits and code in INTERIM and label not in COMPARE and _after_year_end(header, periods[0]):
                mine.append(Found(code=INTERIM[code], period="-", page=number, word=i, quote=None))
            if len(fits) == 1:  # a note number has no year above it, so it falls out here
                mine.append(Found(code=code, period=fits[0], page=number, word=i,
                                  quote="compare" if label in COMPARE else "part" if label in PARTS else None))
        # two columns that both look like one year cannot be told apart, so neither is used
        taken = [m.period for m in mine]
        found += [m for m in mine if taken.count(m.period) == 1 and not _percent_column(words, m.word)]
    text = " ".join(f"<{i}>" if re.search(r"\d", w.text) else w.text for i, w in enumerate(words))
    if "PRICE.LOWER" in labels.values() and (m := _BAND.search(text)):
        ends = [int(g) for g in m.groups()]
        low, high = (_number(words, i) for i in ends)
        if low and high and low <= high <= low * Decimal("1.2"):  # the cap may be at most 120% of the floor
            found += [Found(code=c, period="-", page=number, word=i, quote=None)
                      for c, i in zip(("PRICE.LOWER", "PRICE.UPPER"), ends)]
    if "ISSUE.OFS_SHARES" in labels.values():
        found += [Found(code=code, period="-", page=number, word=int(m[1]), quote=None)
                  for code, shape in (("CAP.PRE_ISSUE_SHARES", _PRE_ISSUE), ("CAP.PRE_ISSUE_SHARES", _CAPITAL), ("ISSUE.OFS_SHARES", _OFS)) if (m := shape.search(text))]
    return found


def _confirm(seen, best, amounts, joined, words_on):
    """Sums that hold only when every figure in them was read correctly."""
    form = lambda n: comparable("", n, "")
    ratios = {slot: amounts(f) for slot, f in best.items() if slot[0] == "PEER.PE"}
    average = best.get(("MARKET.PEER_PE", "-"))
    if average and len(ratios) > 1 and None not in ratios.values() and (printed := amounts(average)) is not None:
        if abs(sum(ratios.values()) / len(ratios) - printed) <= Decimal("0.0051"):
            text = f"the {len(ratios)} peer ratios average to the printed {printed}"
            seen.append(Seen("MARKET.PEER_PE", "-", average.page, form(printed), "SUM", text))
            seen += [Seen(c, p, best[(c, p)].page, form(n), "SUM", text) for (c, p), n in ratios.items()]
    sale, after = best.get(("ISSUE.OFS_SHARES", "-")), best.get(("CAP.PROMOTER_POST_SHARES", "-"))
    if sale and (total := amounts(sale)) and (hit := wording.sellers(joined, total)):
        page, sold = hit
        text = f"the sellers listed on page {page} add up to the offer for sale"
        seen.append(Seen("ISSUE.OFS_SHARES", "-", page, form(total), "SUM", text))
        if isinstance(after, Worked) and {parse_number(n) for n in re.findall(r"[\d,]{4,}", after.row_label.split(" less ")[-1])} <= sold:
            seen.append(Seen("CAP.PROMOTER_POST_SHARES", "-", page, form(parse_number(after.raw)), "SUM", text))
    whole, held = best.get(("CAP.PRE_ISSUE_SHARES", "-")), best.get(("CAP.PROMOTER_PRE_SHARES", "-"))
    if whole and held and (total := amounts(whole)) and (part := amounts(held)):
        row = " ".join(w.text for w in words_on(held.page)[held.word:held.word + 25])
        if any(abs(part / total * 100 - Decimal(x)) < Decimal("0.01") for x in re.findall(r"\b\d{1,2}\.\d{2}\b", row)):
            text = "the printed percentage is this holding divided by all shares"
            seen += [Seen(c, "-", held.page, form(n), "SUM", text) for c, n in (("CAP.PRE_ISSUE_SHARES", total), ("CAP.PROMOTER_PRE_SHARES", part))]


def find(s, a, doc, seen=None) -> tuple[list[Found], list[str]]:
    """The best candidate for each fact, and a note wherever other pages show another value.

    `seen` collects every page that shows a value for a field, to confirm the one that is used."""
    seen = [] if seen is None else seen
    internal = doc.kind == "Exposure summary"
    labels, periods, hits = _labels(internal), years(a.latest_fy), []
    readable, no_proceeds, aside = False, None, set()
    for n in range(1, doc.page_count + 1):
        words = ledger.page_words(s, doc, n)
        readable = readable or bool(words)
        text = " ".join(w.text for w in words).lower()
        if "standalone" in text and "consolidated" not in text:
            continue
        if not no_proceeds and _NO_PROCEEDS.search(text):
            no_proceeds = n
        found, title = _in_page(words, n, labels, periods), " ".join(text.split()[:60])
        capital = bool(_CAPITAL.search(" ".join(f"<{i}>" if re.search(r"\d", w.text) else w.text for i, w in enumerate(words))))
        for item in found:
            main = item.code in _STATEMENTS and bool(_STATEMENTS[item.code].search(title)) or item.code == "CAP.PRE_ISSUE_SHARES" and capital
            if item.code in _STATEMENTS and FIELDS[item.code].yearly and not main:
                aside.add((item.code, item.period, n))
            hits.append(((main, ("restated" in text) + ("consolidated" in text), len(found), -n), words, item))
    if not readable:
        raise LedgerError("This document has no readable text. Read the scanned pages first.")
    best, value, notes = {}, {}, []
    basis, compare, parts, halves, scales = {}, [], {}, {}, {}
    for _, words, item in sorted(hits, key=lambda h: h[0], reverse=True):
        got, slot, f = pages.pick(words, list(words[item.word][:4])), (item.code, item.period), FIELDS[item.code]
        scale = got["scale"] if f.unit == "INR" else "UNITS"
        try:
            number = normalise(got["raw"], scale) if scale else None
        except NumberError:
            continue
        if number is not None and number < 0 and not f.may_be_negative:
            continue  # a deduction in a reconciliation, not the figure itself
        if item.quote == "part":
            if number is not None and _STATEMENTS["FIN.BORROWINGS"].search(" ".join(w.text for w in words[:60]).lower()):
                parts.setdefault(item.page, {}).setdefault(item.period, []).append(got["raw"])
                halves.setdefault((item.page, item.period), []).append(number)
                scales[item.page] = scale
            continue
        if item.quote:
            compare.append((slot, number, got["raw"], item.page))
            continue
        other_line = item.code in _ADJUSTED and _CASH_FLOW.search(" ".join(w.text for w in words[:80]).lower())
        if number is not None and not other_line:
            seen.append(Seen(item.code, item.period, item.page, comparable(item.code, number, "")))
        standalone = bool(f.yearly and pages.basis_warning(got["column_header"]))
        if slot not in best or value[slot] is None and number is not None:
            best[slot], value[slot], basis[slot] = item, number, standalone
        elif number is not None and number != value[slot]:
            notes.append(f"{f.label} {'' if item.period == '-' else item.period}".strip()
                         + f": page {item.page} shows {got['raw']}, page {best[slot].page} was used")
        elif number is not None and standalone and not basis[slot]:
            best[slot], basis[slot] = item, True  # same figure, but this page says it is standalone
    for slot, number, raw, page in compare:
        if slot in best and number is not None and value[slot] is not None and number != value[slot]:
            notes.insert(0, f"{FIELDS[slot[0]].label} {slot[1]}: the cash flow statement on page {page} ends the year at {raw}, "
                            f"page {best[slot].page} was used. Read the note that explains the difference")
    notes = list(dict.fromkeys(notes))[:40]
    for (page, period), two in sorted(halves.items()):  # the first balance sheet with both parts
        slot, shown = ("FIN.BORROWINGS", period), parts[page][period]
        if internal or len(two) != 2 or isinstance(best.get(slot), Worked):
            continue
        total = sum(two)
        if (printed := value.get(slot)) is not None and abs(printed - total) <= abs(total) * Decimal("0.00001"):
            continue  # a page prints this total, but for rounding
        if slot in best:
            notes.append(f"Total borrowings {period}: page {best[slot].page} shows another total than the two parts on page {page}, which were used")
        raw = f"{sum(parse_number(x) for x in shown):,}"
        best[slot], value[slot] = Worked(code=slot[0], period=period, page=page, word=None, quote=None, raw=raw, scale=scales[page],
                                         row_label=f"{CALCULATED}{shown[0]} + {shown[1]}, non-current and current borrowings"), total
    seen += [Seen("FIN.BORROWINGS", period, page, comparable("", sum(two), ""), "SUM", 
                  f"the two parts on page {page} add up to it" if len(two) == 2 else f"it is the only part that page {page} shows")
             for (page, period), two in halves.items() if not (isinstance(f := best.get(("FIN.BORROWINGS", period)), Worked) and f.page == page)  # its own source
             and (len(two) == 2 or len(two) == 1 and any(n == page and len(x) == 2 for (n, _), x in halves.items()))]
    seen += [Seen(*slot, f.page, comparable(slot[0], value[slot], ""), "ASIDE") for slot, f in best.items()
             if value.get(slot) is not None and (*slot, f.page) in aside]
    page_words = [(n, ledger.page_words(s, doc, n)) for n in range(1, doc.page_count + 1)]
    printed, told = wording.read(doc.kind, page_words, seen)
    best = {(f.code, f.period): f for f in printed} | best  # a labelled table row beats a sentence
    if no_proceeds and not internal and ("ISSUE.FRESH_AMOUNT", "-") not in best:
        notes.insert(0, f"Page {no_proceeds} says the company gets no proceeds from the offer. If there is no fresh issue, "
                        "mark Fresh issue amount as not applicable")
    if years_alone := sorted({p for (_, p), alone in basis.items() if alone}):
        notes.insert(0, f"{', '.join(years_alone)}: the column is headed 'Standalone'. Check that it can be compared with the other years")
    if (at := best.get(("INTERIM.PAT", "-")) or best.get(("INTERIM.PBT", "-"))) and not internal:
        words = ledger.page_words(s, doc, at.page)
        header = pages.pick(words, list(words[at.word][:4]))["column_header"]
        said = [(n, x) for n in [at.page, *range(1, doc.page_count + 1)] if (x := _period(ledger.page_words(s, doc, n), header))]
        if said:  # 'three months ended' says more than a date alone
            n, quote = next((x for x in said if "ended" in x[1].lower()), said[0])
            best[("INTERIM.PERIOD", "-")] = Found(code="INTERIM.PERIOD", period="-", page=n, word=None, quote=quote)
    if doc.kind in {"RHP", "Other"}:
        best |= {(f.code, f.period): f for f in _peers(s, doc, a.company)}
    if doc.kind in {"RHP", "Other"}:
        def amounts(f):
            return parse_number(f.raw) if isinstance(f, Worked) else _number(ledger.page_words(s, doc, f.page), f.word)

        joined = [(n, w, *wording._joined(w)) for n, w in page_words if w]
        _confirm(seen, best, amounts, joined, lambda n: ledger.page_words(s, doc, n))
        shares = {c: amounts(f) for (c, _), f in best.items() if FIELDS[c].unit == "SHARES"}
        best |= {(f.code, f.period): f for f in wording.locked_in(joined, shares, told)}
        for (code, period), f in best.items():
            if code == "PEER.NAME" and (again := wording._others(joined, code, [f.quote], {f.page})):
                seen.append(again._replace(period=period, value=comparable(code, None, f.quote), text="the name is"))
    notes = told + notes
    if doc.kind == "Anchor letter":  # its own table beats a label found elsewhere in the letter
        found, told = anchor.read(s, doc, _rows, seen)
        best |= {(f.code, f.period): f for f in found}
        notes = told + notes
    return list(best.values()), notes
