"""Business, strategies and risks. Each item is exact text from a document, which nobody can edit.

The analyst picks the items that matter and may add a short version in their own words. Only verified items reach the note.
"""
import json
import re
from dataclasses import dataclass

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from ..core.numbers import NUMBER_WORDS
from ..documents import pages
from . import ledger
from .ledger import Base, LedgerError, new_id, now

KINDS = {"BUSINESS": "Business", "STRENGTH": "Strength", "STRATEGY": "Strategy", "RISK": "Risk"}
LONGEST = 1500
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class Passage(Base):
    __tablename__ = "passage"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    document_id: Mapped[str] = mapped_column(ForeignKey("document.id"))
    page: Mapped[int] = mapped_column(Integer)
    box: Mapped[str] = mapped_column(Text)  # JSON, where it starts; it may end on the next page
    number: Mapped[int | None] = mapped_column(Integer)  # as printed in the document
    text: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


class PassageVersion(Base):
    """What was decided about a passage. One without a version has not been picked."""
    __tablename__ = "passage_version"
    __table_args__ = (UniqueConstraint("passage_id", "version_no"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    passage_id: Mapped[str] = mapped_column(ForeignKey("passage.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))  # PROPOSED, VERIFIED, REMOVED
    summary: Mapped[str] = mapped_column(Text)  # the short version, empty when the exact text is used
    origin: Mapped[str] = mapped_column(String(10))  # HUMAN, AI, RULE (chosen by the app, in the exact words)
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


ledger.APPEND_ONLY += (Passage, PassageVersion)


@dataclass
class Item:
    passage: Passage
    version: PassageVersion | None
    source: str

    @property
    def picked(self) -> bool:
        return bool(self.version) and self.version.status != "REMOVED"

    @property
    def verified(self) -> bool:
        return bool(self.version) and self.version.status == "VERIFIED"

    @property
    def text(self) -> str:
        """What the note says."""
        return (self.version.summary if self.version else "") or self.passage.text

    @property
    def mark(self) -> str:
        """Exact text is coloured as extracted, an AI draft as AI, and a person's own words are plain."""
        return "E" if not self.version or not self.version.summary else "AI" if self.version.origin == "AI" else ""


def load(s, appraisal_id) -> list[Item]:
    """Everything listed, in the order of the documents. An item read again replaces its earlier reading, unless that was picked."""
    versions = {v.passage_id: v for v in s.scalars(select(PassageVersion).where(PassageVersion.appraisal_id == appraisal_id)
                                                   .order_by(PassageVersion.version_no))}
    docs = {d.id: (i, d.filename) for i, d in enumerate(ledger.documents(s, appraisal_id))}
    out = {}
    for p in s.scalars(select(Passage).where(Passage.appraisal_id == appraisal_id).order_by(Passage.created_at)):
        item = Item(p, versions.get(p.id), docs[p.document_id][1])
        out[p.id if item.version or not p.number else (p.document_id, p.kind, p.number)] = item
    kinds = list(KINDS)
    return sorted(out.values(), key=lambda i: (kinds.index(i.passage.kind), docs[i.passage.document_id][0], i.passage.page,
                                               json.loads(i.passage.box)[1], i.passage.id))


def find(s, a, passage_id) -> Item:
    p = s.get(Passage, passage_id)
    if not p or p.appraisal_id != a.id:
        raise LedgerError("No such item in this appraisal.")
    v = s.scalars(select(PassageVersion).where(PassageVersion.passage_id == p.id)
                  .order_by(PassageVersion.version_no.desc()).limit(1)).first()
    return Item(p, v, s.get(ledger.Document, p.document_id).filename)


def _add(s, a, actor, doc, kind, page, box, number, text) -> Passage:
    p = Passage(appraisal_id=a.id, kind=kind, document_id=doc.id, page=page, box=json.dumps([round(v, 5) for v in box]),
                number=number, text=text, actor=actor, created_at=now())
    s.add(p)
    return p


def store(s, a, actor, doc, found, who) -> int:
    """List what the reader found. Reading a document again adds only what is new."""
    have = {(p.kind, p.page, p.text) for p in s.scalars(select(Passage).where(Passage.document_id == doc.id))}
    fresh = [f for f in found if (f.kind, f.page, f.text) not in have]
    for f in fresh:
        _add(s, a, who, doc, f.kind, f.page, f.box, f.number, f.text)
    s.flush()
    if fresh:
        ledger.record(s, a.id, actor, "TEXT_LISTED", finder=who, document_sha256=doc.sha256, filename=doc.filename,
                      **{k.lower(): sum(f.kind == k for f in fresh) for k in KINDS})
    return len(fresh)


def span(s, doc, page, start, end) -> tuple[str, list[float]]:
    """The words on a page from one word to another, in reading order."""
    words = ledger.page_words(s, doc, page)
    at = [next((i for i, w in enumerate(words) if abs(w.x0 - b[0]) < 1e-3 and abs(w.y0 - b[1]) < 1e-3), None) for b in (start, end)]
    if None in at:
        raise LedgerError("Click the first word on the page, then Shift-click the last word.")
    chosen = words[min(at):max(at) + 1]
    text = " ".join(w.text for w in chosen)
    if len(text) > LONGEST:
        raise LedgerError(f"This is {len(text)} characters. Choose at most {LONGEST}.")
    return text, pages.bounds(chosen)


def add(s, a, actor, kind, document_id, page, start, end) -> Item:
    """A person marks the text on a page. It is still copied by the app, so it is exact."""
    if kind not in KINDS:
        raise LedgerError("Choose business, strength, strategy or risk.")
    doc = ledger.find_document(s, a, document_id)
    if doc.kind in ledger.INTERNAL_KINDS:
        raise LedgerError("Choose text from the company's own documents, not from an internal one.")
    text, box = span(s, doc, page, start, end)
    if len(text) < 10:
        raise LedgerError("Choose at least a few words.")
    if any(i.passage.text == text and i.passage.document_id == doc.id and i.passage.page == page and i.passage.kind == kind
           for i in load(s, a.id)):
        raise LedgerError("This text is already in the list.")
    p = _add(s, a, actor, doc, kind, page, box, None, text)
    s.flush()
    return _version(s, a, actor, Item(p, None, doc.filename), "PROPOSED", "", "HUMAN")


def unsupported(summary: str, exact: str) -> list[str]:
    """Numbers in the short version that the exact text does not have."""
    plain = lambda text: {n.replace(",", "") for n in _NUMBER.findall(text)}
    words = lambda text: {m.group().lower() for m in NUMBER_WORDS.finditer(text)}
    return sorted(plain(summary) - plain(exact)) + sorted(words(summary) - words(exact))


def _version(s, a, actor, item, status, summary, origin) -> Item:
    p, previous = item.passage, item.version
    v = PassageVersion(appraisal_id=a.id, passage_id=p.id, version_no=previous.version_no + 1 if previous else 1, status=status,
                       summary=summary, origin=origin, actor=actor, created_at=now())
    s.add(v)
    s.flush()
    ledger.record(s, a.id, actor, f"TEXT_{status}", passage_id=p.id, version_id=v.id, version=v.version_no, kind=p.kind,
                  page=p.page, source=item.source, exact=p.text, short=summary, origin=origin)
    return Item(p, v, item.source)


def save(s, a, actor, passage_id, status, summary="", base_version=0, origin="HUMAN") -> Item:
    """Pick, change, verify or take out one item."""
    item = find(s, a, passage_id)
    previous = item.version
    if (previous.version_no if previous else 0) != base_version:
        raise ledger.StaleVersion("This item changed since you opened it. Reload and try again.")
    if status not in {"PROPOSED", "VERIFIED", "REMOVED"} or status == "REMOVED" and not item.picked:
        raise LedgerError("That is not possible for this item.")
    summary = " ".join(summary.split()) if status != "REMOVED" else previous.summary
    if summary == item.passage.text:
        summary = ""
    if len(summary) > LONGEST:
        raise LedgerError(f"The short version can be up to {LONGEST} characters.")
    if status != "REMOVED" and (bad := unsupported(summary, item.passage.text)):
        raise LedgerError(f"These numbers are not in the exact text: {', '.join(bad[:5])}. Use the numbers as printed, or leave them out.")
    if origin == "HUMAN" and previous and previous.origin == "AI" and previous.summary == summary:
        origin = "AI"  # accepted as drafted, so the note still says so
    return _version(s, a, actor, item, status, summary, origin)


def pick(s, a, actor, item: Item, why: str) -> Item:
    """The app's own choice. The text is exact, so it needs no check, and the checker confirms the selection."""
    chosen = _version(s, a, actor, item, "VERIFIED", "", "RULE")
    ledger.record(s, a.id, actor, "TEXT_CHOSEN", passage_id=item.passage.id, reason=why)
    return chosen


def missing_in_newer(items: list[Item], documents) -> list[tuple[Item, str]]:
    """Picked items whose text is not in a newer copy of the same kind of document."""
    kinds, out = {d.id: d.kind for d in documents}, []
    order = [d.id for d in documents]
    for i in items:
        p = i.passage
        listed = {x.passage.document_id for x in items if x.passage.kind == p.kind and kinds[x.passage.document_id] == kinds[p.document_id]}
        newest = max(listed, key=order.index)
        if i.picked and newest != p.document_id and not any(x.passage.document_id == newest and x.passage.text == p.text for x in items):
            out.append((i, next(d.filename for d in documents if d.id == newest)))
    return out
