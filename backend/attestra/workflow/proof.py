"""Approve a fact automatically when it is read cleanly from a document and nothing contradicts it.

A value read by the app is approved without a person when all of these hold:
  1. it is matched to its place on a page with real text, not a scan, under the right year;
  2. another document, another page, or figures that add up confirm it, or it is printed only once. A value printed
     once is marked so, and the checker is told how many there are. One from outside the financial statements, one that
     AI pointed to, or one that the app worked out, must be confirmed;
  3. nothing contradicts it: no other page or document shows a different value;
  4. no person has changed or rejected this field. A person's decision is never overruled.
Everything else waits for a person, with the reason. The bank's own data and judgements always do.
"""
from dataclasses import dataclass, field

from sqlalchemy import ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from ..core.fields import FIELDS, INTERNAL, OWN
from ..core.numbers import comparable
from ..documents import finder, pages, passages as reader
from ..documents.suggest import CALCULATED
from ..store import ledger, packs, passages
from ..store.ledger import Base, new_id, now
from . import conflicts

NAME = "Automatic check"
ONCE = "Found only once in the documents, and nothing contradicts it"


class Place(Base):
    """A page that gives a value for a field, whether or not that page was used. Never updated."""
    __tablename__ = "place"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("document.id"))
    code: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(10))
    page: Mapped[int] = mapped_column(Integer)
    value: Mapped[str] = mapped_column(Text)
    how: Mapped[str] = mapped_column(String(10))  # PRINTED, SUM, NAMES, ASIDE
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))


ledger.APPEND_ONLY += (Place,)


@dataclass
class Proof:
    """Why a value can be trusted, and what stops it from being approved without a person."""
    confirmed: list[str] = field(default_factory=list)
    doubts: list[str] = field(default_factory=list)
    once: bool = False  # nothing else in the documents gives this value

    @property
    def enough(self) -> bool:
        return not self.doubts


def _places(s, appraisal_id) -> list[Place]:
    return list(s.scalars(select(Place).where(Place.appraisal_id == appraisal_id).order_by(Place.page, Place.id)))


def remember(s, a, doc, seen):
    """Keep what each page said. Reading a document again adds only what is new."""
    have = {(p.code, p.period, p.page, p.value, p.how) for p in _places(s, a.id) if p.document_id == doc.id}
    for x in dict.fromkeys(seen):
        if (key := (x.code, x.period, x.page, x.value, x.how)) not in have:
            have.add(key)
            s.add(Place(appraisal_id=a.id, document_id=doc.id, code=x.code, period=x.period, page=x.page, value=x.value,
                        how=x.how, text=x.text, created_at=now()))
    s.flush()


def _by_app(actor: str) -> bool:
    return actor in {finder.NAME, NAME} or actor.startswith("AI (")


def _listed(numbers) -> str:
    numbers = [str(n) for n in dict.fromkeys(numbers)]
    more = f" and {len(numbers) - 3} more" if len(numbers) > 3 else ""
    return ("page " if len(numbers) == 1 else "pages ") + (", ".join(numbers[:3]) + more if more or len(numbers) < 2 else " and ".join([", ".join(numbers[:-1]), numbers[-1]]))


def assess(s, a, facts, evidence, found, documents, scanned) -> dict[tuple[str, str], Proof]:
    """The proof for each value read from a document. Nothing is stored here, so it always reflects what is known now."""
    names, places, people = {d.id: d.filename for d in documents}, {}, set()
    for p in _places(s, a.id):
        places.setdefault((p.code, p.period), []).append(p)
    for code, period, actor in s.execute(select(ledger.FactVersion.code, ledger.FactVersion.period, ledger.FactVersion.actor)
                                         .where(ledger.FactVersion.appraisal_id == a.id)):
        if not _by_app(actor):
            people.add((code, period))
    others = {}
    for c in found:
        others.setdefault((c.fact.code, c.fact.period), []).append(c)
    out = {}
    for slot, v in facts.items():
        f, e = FIELDS[v.code], evidence.get(v.id)
        if v.status not in {"PROPOSED", "VERIFIED"} or v.code in OWN or f.section in INTERNAL or not e:
            continue
        proof, value = Proof(), comparable(v.code, v.number, v.raw)
        mine = [p for p in places.get(slot, []) if (p.document_id, p.page) not in scanned]
        same = [p for p in mine if p.value == value]
        proof.confirmed += dict.fromkeys(p.text[0].upper() + p.text[1:] for p in same if p.how == "SUM")
        if again := [p.page for p in same if p.how == "PRINTED" and p.document_id == e.document_id and p.page != v.page]:
            proof.confirmed.append(f"The same value is on {_listed(again)}")
        proof.confirmed += [f"{p.text[0].upper() + p.text[1:]} also on page {p.page}" for p in same if p.how == "NAMES"][:1]
        agreeing = {c.alternative.document_id for c in others.get(slot, []) if c.kind == "EQUIVALENT" and c.alternative.box
                    and (c.alternative.document_id, c.alternative.page) not in scanned}
        agreeing |= {p.document_id for p in same if p.how == "PRINTED"}
        proof.confirmed += [f"{names[d]} shows the same value" for d in sorted(agreeing - {e.document_id, None}, key=names.get)]

        if slot in people:
            proof.doubts.append("A person entered or changed this field, so a person verifies it")
        for c in others.get(slot, []):
            if c.kind != "EQUIVALENT" and not (c.resolution and v.status == "VERIFIED"):
                proof.doubts.append(f"{c.alternative.source} shows {c.alternative.raw}")
        for d, shown in {(p.document_id, p.value): p for p in reversed(mine) if p.how == "PRINTED" and p.value != value
                         and not (f.unit == "TEXT" and (p.value in value or value in p.value))}.items():
            proof.doubts.append(f"Page {shown.page} of {names[d[0]]} shows a different value")
        if not e.box and not v.row_label.startswith(CALCULATED):
            proof.doubts.append("The value is not matched to a place on its page")
        if (e.document_id, v.page) in scanned:
            proof.doubts.append("It was read from a scan, where digits can be lost")
        if gaps := ledger.missing_citation(v):
            proof.doubts.append(f"Missing: {', '.join(gaps)}")
        if f.yearly and v.column_header and (w := pages.header_warning(v.column_header, v.period)):
            proof.doubts.append(w)
        if v.code == "CAP.LOCKED_IN_SHARES":
            proof.doubts.append("It is worked out from a rule in the document, so a person checks it")
        if not proof.confirmed and v.row_label.startswith(CALCULATED):
            proof.doubts.append("The app worked it out and nothing confirms it")
        if not proof.confirmed and v.actor.startswith("AI ("):
            proof.doubts.append("AI pointed to it and nothing else confirms it")
        if not proof.confirmed and any(p.how == "ASIDE" and p.page == v.page and p.document_id == e.document_id for p in same):
            proof.doubts.append("It is printed only once, and not in the financial statement itself")
        proof.once = not proof.confirmed and not proof.doubts
        out[slot] = proof
    return out


def _all(s, a, pack):
    facts = ledger.current(s, a.id)
    return facts, assess(s, a, facts, ledger.evidence(s, a.id), conflicts.find(s, a, pack, facts), ledger.documents(s, a.id),
                         ledger.scanned(s, a.id))


def settle(s, a, doc=None) -> dict:
    """Approve what the documents confirm and, after `doc` is read, choose texts for the note if nobody has. Says how many of each.

    An automatic approval is withdrawn when a later document contradicts it, so nothing is calculated from it until a person decides."""
    facts, proofs = _all(s, a, packs.current(s))
    read = {p.document_id for p in _places(s, a.id)} | {doc and doc.id}  # only these were searched for a second place
    done = withdrawn = 0
    for slot, proof in proofs.items():
        v = facts[slot]
        if v.status == "VERIFIED" and v.actor == NAME and proof.doubts:
            e = s.get(ledger.Evidence, v.id)
            ledger.append_version(s, a, "FACT_AUTO_WITHDRAWN", NAME, v, s.get(ledger.Document, e.document_id), e.box,
                                  reason="Automatic approval withdrawn. " + ". ".join(proof.doubts[:3]), status="PROPOSED",
                                  **{k: getattr(v, k) for k in ("code", "period", "raw", "scale", "number", "source", "page", "row_label", "column_header")})
            withdrawn += 1
        if v.status == "PROPOSED" and proof.enough and (not proof.once or s.get(ledger.Evidence, v.id).document_id in read):
            ledger.decide(s, a, NAME, v.id, True, "Approved automatically. " + (". ".join(proof.confirmed[:3]) or ONCE), "FACT_AUTO_VERIFIED")
            done += 1
    done += _listing(s, a)
    return {"approved": done, "withdrawn": withdrawn, "chosen": _choose(s, a) if doc else 0}


def _listing(s, a) -> int:
    """The policy asks whether the shares will be listed on a registered Indian exchange. The offer document names them."""
    facts = ledger.current(s, a.id)
    v = facts.get(("ISSUE.EXCHANGES", "-"))
    if not v or v.status != "VERIFIED" or ("COND.LISTING", "-") in facts or not (e := s.get(ledger.Evidence, v.id)):
        return 0
    if not any(name in v.raw for name in ("BSE", "National Stock Exchange of India")):
        return 0
    ledger.append_version(s, a, "FACT_AUTO_VERIFIED", NAME, None, s.get(ledger.Document, e.document_id), e.box, code="COND.LISTING",
                          period="-", status="VERIFIED", raw="YES", scale="UNITS", number=None, source=v.source, page=v.page,
                          row_label=v.row_label, column_header="", reason=f"Approved automatically. The verified listing exchanges are {v.raw}"[:900])
    return 1


def _choose(s, a) -> int:
    """Pick texts for the note by the same rules for every company. Only for a kind that nobody has touched."""
    items, scanned, done = passages.load(s, a.id), ledger.scanned(s, a.id), 0
    for kind in passages.KINDS:
        listed = [i for i in items if i.passage.kind == kind]
        if not listed or any(i.version for i in listed):
            continue
        newest = next(d.id for d in reversed(ledger.documents(s, a.id)) if any(i.passage.document_id == d.id for i in listed))
        listed = [i for i in listed if i.passage.document_id == newest and (newest, i.passage.page) not in scanned]
        for at, why in reader.choose(kind, [i.passage.text for i in listed]):
            passages.pick(s, a, NAME, listed[at], why)
            done += 1
    return done
