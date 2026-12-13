"""Turn pointers into facts. A finder says where a value is; the value itself is always read from the page."""
from pydantic import BaseModel

from ..core.fields import CHOICES, FIELDS, INTERIM, INTERNAL, OWN, when
from ..core.numbers import NumberError
from ..store import ledger
from ..store.ledger import LedgerError
from ..workflow import conflicts
from . import pages


class Found(BaseModel):
    code: str
    period: str
    page: int
    word: int | None
    quote: str | None


def _find_quote(words, quote):
    wanted = quote.lower().split()
    have = [w.text.lower().rstrip("*#^") for w in words]  # without footnote marks
    for i in range(len(have) - len(wanted) + 1):
        if wanted and have[i:i + len(wanted)] == wanted:
            return pages.bounds(words[i:i + len(wanted)])
    raise LedgerError("the quoted words are not on the page")


def _read(s, doc, item: Found, allowed, internal) -> dict:
    """Turn a pointer into a value by reading the page. Raises with the reason when it does not hold up."""
    f = FIELDS.get(item.code)
    if not f or (f.section in INTERNAL and not internal) or item.code in OWN or (item.code, item.period) not in allowed:
        raise LedgerError("not a requested field")
    words = ledger.page_words(s, doc, item.page)
    if not f.numeric:
        box = _find_quote(words, item.quote or "")
        raw, got = " ".join((item.quote or "").split())[:200], pages.pick(words, box)
        if f.unit in CHOICES:
            options = sorted(CHOICES[f.unit], key=len, reverse=True)
            raw = next((o for o in options if pages.matches(words, box, o, f.unit)[0]), "")
        scale, box = "UNITS", [round(v, 5) for v in box]
        # a quoted box can cut through a word's edge when rounded, so widen it slightly
        box = [max(box[0] - 1e-4, 0), max(box[1] - 1e-4, 0), min(box[2] + 1e-4, 1), min(box[3] + 1e-4, 1)]
    else:
        if item.word is None or not 0 <= item.word < len(words):
            raise LedgerError("no such place on the page")
        got = pages.pick(words, list(words[item.word][:4]))
        raw, box = got["raw"], got["box"]
        scale = got["scale"] if f.unit == "INR" else "UNITS"
        if scale is None:
            raise LedgerError("the page does not state one clear scale")
        if f.yearly and got["column_header"] and (w := pages.header_warning(got["column_header"], item.period)):
            raise LedgerError(w)
    return {"code": item.code, "period": item.period, "raw": raw, "scale": scale, "page": item.page, "box": box,
            "row_label": got["row_label"] or ("" if f.numeric else f.label),
            "column_header": got["column_header"] if f.yearly or item.code in INTERIM.values() else "", "document_id": doc.id}


def store(s, a, actor, doc, items: list[Found], who: str, internal=False) -> dict:
    """Add each suggestion as an unverified fact, or as a second source when the fact already has a value."""
    allowed = set(ledger.expected_slots(a.latest_fy))
    summary = {"added": 0, "second_source": 0, "same": 0, "skipped": []}
    seen = set()
    for item in items:
        slot = (item.code, item.period)
        if slot in seen:
            continue
        seen.add(slot)
        try:
            data = _read(s, doc, item, allowed, internal)
            fact, e = ledger.current(s, a.id).get(slot), None
            if fact:
                e = s.get(ledger.Evidence, fact.id)
            if fact is None or fact.status in {"REJECTED", "NOT_APPLICABLE"}:
                ledger.propose(s, a, who, base_version=fact.version_no if fact else 0,
                               reason=f"Suggested by {who}, requested by {actor}", **data)
                summary["added"] += 1
            elif e and e.document_id == doc.id:
                summary["same"] += 1  # already filled from this document; a person has the last word
            else:
                conflicts.add(s, a, who, **data)
                summary["second_source"] += 1
        except (LedgerError, pages.PageError, NumberError) as err:
            label = FIELDS[item.code].label if item.code in FIELDS else item.code
            summary["skipped"].append(f"{label} {when(item.period)}".strip() + f": {err}")
    ledger.record(s, a.id, actor, "SUGGESTIONS_ADDED", finder=who, document_sha256=doc.sha256, **summary)
    return summary
