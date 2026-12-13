"""Read the allocation table of an anchor letter. A row counts only if its own arithmetic holds."""
import re
from decimal import Decimal

from ..core.numbers import NumberError, display, parse_number
from ..store import ledger
from .suggest import Found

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


def read(s, doc, rows_of) -> tuple[list[Found], list[str]]:
    found, notes, entries, total = [], [], [], None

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
            if m[2]:
                add("ANCHOR.MF_SCHEMES", n, int(m[2]))
        if m := _INSURERS.search(text):
            add("ANCHOR.INSURANCE_SHARES", n, int(m[1]))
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
    largest = lambda n: display(sum((e[2] for e in ranked[:n]), Decimal(0)), "SHARES")
    notes.append(f"Anchor table: {len(entries)} rows add up to the printed total. The largest 5 hold {largest(5)} shares and the "
                 f"largest 10 hold {largest(10)}. The letter does not print these two sums, so enter them by hand")
    if (tied := sum(e[2] == ranked[0][2] for e in entries)) > 1:
        notes.append(f"{tied} anchor investors share the largest allocation, {largest(1)} shares each. Name them all")
    return found, notes
