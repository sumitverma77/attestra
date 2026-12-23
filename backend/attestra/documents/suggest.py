"""Turn pointers into facts. A finder says where a value is; the value itself is always read from the page."""
import re
from typing import NamedTuple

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


STATED = {"COND.NO_DEFAULT"}  # a condition the company makes a statement about. Our code may quote it; a person always answers
CALCULATED = "Calculated: "  # starts the row label of a value that is a sum, so no single printed figure can match it


class Worked(Found):
    """A value worked out from several rows, by our own code and never by an AI service.

    When it only joins texts printed on the page, `words` are the places and `parts` the texts, so each can be matched there."""
    raw: str
    row_label: str
    scale: str = "UNITS"
    words: list[int] = []
    parts: list[str] = []


class Seen(NamedTuple):
    """What a page says about a field, kept so that a value can be confirmed, or doubted, by another place."""
    code: str
    period: str
    page: int
    value: str  # in the form of `comparable`
    how: str = "PRINTED"  # or SUM, when figures on the page add up to it, or ASIDE, when the page is not the statement itself
    text: str = ""


class Absent(Found):
    """The document itself says the field does not apply. Only our own code can say so, never an AI service."""
    reason: str


def _find_quote(words, quote):
    bare = lambda text: re.sub(r"(?<=\w)(?:\(\d\))+$", "", text.lower().rstrip("*#^")).rstrip(".,;:")  # without footnote marks and closing punctuation
    wanted, have = [bare(t) for t in quote.split()], [bare(w.text) for w in words]
    for i in range(len(have) - len(wanted) + 1):
        if wanted and have[i:i + len(wanted)] == wanted:
            return pages.bounds(words[i:i + len(wanted)])
    raise LedgerError("the quoted words are not on the page")


def _widened(box):
    """A box can cut through a word's edge when rounded, so widen it slightly."""
    box = [round(v, 5) for v in box]
    return [max(box[0] - 1e-4, 0), max(box[1] - 1e-4, 0), min(box[2] + 1e-4, 1), min(box[3] + 1e-4, 1)]


def _around(words):
    return _widened(pages.bounds(words))


def _read(s, doc, item: Found, allowed, internal) -> dict:
    """Turn a pointer into a value by reading the page. Raises with the reason when it does not hold up."""
    f = FIELDS.get(item.code)
    if not f or (f.section in INTERNAL and not internal and not (item.code in STATED and isinstance(item, Worked))) or item.code in OWN or (item.code, item.period) not in allowed:
        raise LedgerError("not a requested field")
    if isinstance(item, Worked):
        data = {"code": item.code, "period": item.period, "raw": item.raw, "scale": item.scale, "page": item.page,
                "row_label": item.row_label[:200], "document_id": doc.id}
        if item.words and pages.shows(words := ledger.page_words(s, doc, item.page), box := _around([words[i] for i in item.words]), item.parts):
            data |= {"box": box, "parts": item.parts}
        return data
    words = ledger.page_words(s, doc, item.page)
    if not f.numeric:
        box = _find_quote(words, item.quote or "")
        raw, got = " ".join((item.quote or "").split())[:1000], pages.pick(words, box)
        if f.unit in CHOICES:
            options = sorted(CHOICES[f.unit], key=len, reverse=True)
            raw = next((o for o in options if pages.matches(words, box, o, f.unit)[0]), "")
        scale, box = "UNITS", _widened(box)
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
        if isinstance(item, Absent):
            fact = ledger.current(s, a.id).get(slot)
            label = f"{FIELDS[item.code].label} {when(item.period)}".strip()
            unlinked = fact and fact.status == "NOT_APPLICABLE" and fact.actor == who and not s.get(ledger.Evidence, fact.id)
            if fact is None or unlinked:
                box = [round(v, 5) for v in ledger.page_words(s, doc, item.page)[item.word][:4]] if item.word is not None else None
                ledger.not_applicable(s, a, who, item.code, item.period, fact.version_no if fact else 0, item.reason, doc, item.page, box)
                summary["added"] += 1
                summary["skipped"].append(f"{label}: marked not applicable. {item.reason}")
            elif fact.status == "NOT_APPLICABLE":
                summary["same"] += 1
            else:  # a value or a person's decision is never overwritten
                summary["skipped"].append(f"{label}: left as it is, but this document says it does not apply. {item.reason}")
            continue
        try:
            data = _read(s, doc, item, allowed, internal)
            fact, e = ledger.current(s, a.id).get(slot), None
            if fact:
                e = s.get(ledger.Evidence, fact.id)
            if fact is None or fact.status in {"REJECTED", "NOT_APPLICABLE"}:
                ledger.propose(s, a, who, base_version=fact.version_no if fact else 0,
                               reason=f"Suggested by {who}, requested by {actor}", **data)
                summary["added"] += 1
            elif (e and e.document_id == doc.id and not e.box and (data.get("box") or fact.row_label != data["row_label"]) and fact.status == "PROPOSED" and fact.actor == who
                  and fact.page == data["page"]):  # its own earlier reading, which nobody has checked; now with its place or its calculation
                ledger.propose(s, a, who, base_version=fact.version_no, reason="Read again, now with its place on the page or its calculation", **data)
                summary["same"] += 1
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
