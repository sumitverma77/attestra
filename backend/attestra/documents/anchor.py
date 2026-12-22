"""Read the allocation table of an anchor letter. A row counts only if its own arithmetic holds."""
import re
from decimal import Decimal

from ..core.numbers import NumberError, comparable, display, parse_number
from ..store import ledger
from .suggest import CALCULATED, Found, Seen, Worked

_FUNDS = re.compile(r"<(\d+)> equity shares \(i\.e\.[^)]*\) (?:were|was|have been) allocated to <\d+> (?:domestic )?mutual funds?"
                    r"(?:[^<]{0,80}<(\d+)> schemes)?", re.I)
_INSURERS = re.compile(r"<(\d+)> equity shares \(i\.e\.[^)]*\) (?:were|was|have been) allocated to <\d+> (?:domestic )?(?:life )?insurance", re.I)


def _number(word):
    try:
        return parse_number(word.text.strip("()/-₹"))
    except NumberError:
        return None


def _entry(row):
    """Shares, share of the total, price and amount, in that order. The amount must be the shares times the price."""
    for k in range(len(row) - 3):
        shares, percent, price, amount = (_number(w) if "%" not in w.text else None for _, w in row[k:k + 4])
        if "%" in row[k + 1][1].text and shares and price and amount and abs(shares * price - amount) < 1:
            return row[k], shares, row[k + 2], price
    return None


def _name(words, index) -> tuple[str, range]:
    """The words between the row's serial number and its share count, in the order the page holds them."""
    for k in range(index - 1, max(index - 30, -1), -1):
        if re.fullmatch(r"\d{1,3}\.?", words[k].text):
            return " ".join(w.text for w in words[k + 1:index]), range(k + 1, index)
    return "", range(0)


def _percents(text, words, m) -> list[Decimal]:
    """The percentages printed in the same sentence as a share count."""
    near = text[max(0, m.start() - 40):m.end() + 160]
    return [n for i in re.findall(r"<(\d+)>", near) if "%" in words[int(i)].text and (n := _percent(words[int(i)]))]


def _percent(word):
    m = re.search(r"\d{1,3}\.\d{2}", word.text)
    return Decimal(m[0]) if m else None


def _sum(rows) -> str:
    """How the largest rows add up, such as 4 × 2,49,690 + 1,57,143."""
    counts = {}
    for e in rows:
        counts[e[2]] = counts.get(e[2], 0) + 1
    return " + ".join((f"{n} × " if n > 1 else "") + display(shares, "SHARES") for shares, n in counts.items())


def read(s, doc, rows_of, seen=None) -> tuple[list[Found], list[str]]:
    found, notes, entries, total = [], [], [], None
    seen, shares = [] if seen is None else seen, []

    def add(code, page, word):
        if not any(f.code == code for f in found):
            found.append(Found(code=code, period="-", page=page, word=word, quote=None))

    for n in range(1, doc.page_count + 1):
        words = ledger.page_words(s, doc, n)
        for row in rows_of(words) if total is None else []:
            if row[0][1].text.upper().startswith("TOTAL"):
                if entries and (first := next(((i, v) for i, w in row if (v := _number(w))), None)):
                    total = (n, *first)
                    break  # later tables repeat the same investors by type
            elif e := _entry(row):
                entries.append((n, *e))
        text = " ".join(f"<{i}>" if re.search(r"\d", w.text) else w.text for i, w in enumerate(words))
        if m := _FUNDS.search(text):
            add("ANCHOR.MF_SHARES", n, int(m[1]))
            shares.append(("ANCHOR.MF_SHARES", n, _number(words[int(m[1])]), _percents(text, words, m)))
            if m[2]:
                add("ANCHOR.MF_SCHEMES", n, int(m[2]))
        if m := _INSURERS.search(text):
            add("ANCHOR.INSURANCE_SHARES", n, int(m[1]))
            shares.append(("ANCHOR.INSURANCE_SHARES", n, _number(words[int(m[1])]), _percents(text, words, m)))
    if not entries:
        return found, notes
    added = sum(e[2] for e in entries)
    if total is None or total[2] != added:
        notes.append(f"The {len(entries)} rows read from the anchor table add up to {display(added, 'SHARES')} shares, "
                     + (f"but its total says {display(total[2], 'SHARES')}. " if total else "and no total was found. ")
                     + "The table was not used. Enter the anchor figures by hand")
        return found, notes
    ranked = sorted(entries, key=lambda e: -e[2])
    add("ANCHOR.SHARES", total[0], total[1])
    add("ANCHOR.TOP_SHARES", ranked[0][0], ranked[0][1][0])
    if len({e[4] for e in entries}) == 1:
        add("ANCHOR.PRICE", entries[0][0], entries[0][3][0])
    for n, code in ((5, "ANCHOR.TOP5_SHARES"), (10, "ANCHOR.TOP10_SHARES")):
        if len(ranked) >= n:
            rows = ", ".join(str(entries.index(e) + 1) for e in ranked[:n])
            found.append(Worked(code=code, period="-", page=ranked[0][0], word=None, quote=None,
                                raw=display(sum((e[2] for e in ranked[:n]), Decimal(0)), "SHARES"), row_label=f"{CALCULATED}{_sum(ranked[:n])} (rows {rows} of the anchor table)"))
    named = [(e[0], *_name(ledger.page_words(s, doc, e[0]), e[1][0])) for e in entries if e[2] == ranked[0][2]]
    names, on = [name for _, name, _ in named], {}
    for page, *_ in named:
        on[page] = on.get(page, 0) + 1
    where = ": " + ", ".join(f"{n} on page {p}" for p, n in on.items()) if len(on) > 1 else ""
    if all(names) and len(together := "; ".join(names)) <= 1000:
        found.append(Worked(code="ANCHOR.TOP_NAME", period="-", page=ranked[0][0], word=None, quote=None, raw=together if len(names) == 1 else f"{together} ({len(names)} tied)",
                            words=[i for p, _, at in named if p == ranked[0][0] for i in at],
                            parts=[name for p, name, _ in named if p == ranked[0][0]],
                            row_label="Investor with the largest allocation" if len(names) == 1 else
                            f"The {len(names)} investors that share the largest allocation{where}"))
    proof = f"the {len(entries)} rows of the anchor table add up to the printed total, and each amount is shares times price"
    form = lambda code, value: comparable(code, value, "")
    seen += [Seen("ANCHOR.SHARES", "-", total[0], form("", added), "SUM", proof),
             Seen("ANCHOR.TOP_SHARES", "-", ranked[0][0], form("", ranked[0][2]), "SUM", proof)]
    if len({e[4] for e in entries}) == 1:
        seen.append(Seen("ANCHOR.PRICE", "-", entries[0][0], form("", entries[0][4]), "SUM", proof))
    seen += [Seen(code, "-", ranked[0][0], form("", sum(e[2] for e in ranked[:n])), "SUM", proof)
             for n, code in ((5, "ANCHOR.TOP5_SHARES"), (10, "ANCHOR.TOP10_SHARES")) if len(ranked) >= n]
    seen += [Seen(f.code, "-", f.page, comparable(f.code, None, f.raw), "SUM", proof) for f in found if f.code == "ANCHOR.TOP_NAME"]
    seen += [Seen(code, "-", page, form("", part), "SUM", "it is the printed percentage of the anchor total")
             for code, page, part, percents in shares if part and any(abs(part / added * 100 - x) <= Decimal("0.0051") for x in percents)]
    largest = lambda n: display(sum((e[2] for e in ranked[:n]), Decimal(0)), "SHARES")
    notes.append(f"Anchor table: {len(entries)} rows add up to the printed total. The largest 5 hold {largest(5)} shares and the "
                 f"largest 10 hold {largest(10)}. The letter does not print these two sums, so check them")
    if (tied := sum(e[2] == ranked[0][2] for e in entries)) > 1:
        notes.append(f"{tied} anchor investors share the largest allocation, {largest(1)} shares each. Check that all are named")
    return found, notes
