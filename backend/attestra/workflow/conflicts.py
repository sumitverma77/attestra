"""A second source for the same fact: compare, classify and let a person decide.

EQUIVALENT  same after normalising            linked, nothing to decide
IMMATERIAL  tiny difference, no policy effect  suggested only, a person must confirm
MATERIAL    anything else                      blocks everything that depends on the fact
"""
import json
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from ..core import calc, policy
from ..core.calc import Value
from ..core.fields import FIELDS, OWN
from ..core.numbers import COMPANIES, company, display
from ..store import ledger
from ..store.ledger import Base, LedgerError, new_id, now

TOLERANCE = Decimal("0.001")  # amounts only; shares, prices, ratings and text must agree exactly
_OFFICIAL = {"NSE data": 1, "Price band advertisement": 2, "Anchor letter": 3, "RHP": 4}
_RHP_FIRST = {"RHP": 1, "NSE data": 2, "Price band advertisement": 2, "Anchor letter": 3}
_PREFERRED = {"Issue": _OFFICIAL, "Market": _OFFICIAL, "Peers": _RHP_FIRST, "Anchor": {"Anchor letter": 1, "NSE data": 2, "RHP": 4},
              "Rating": {"Rating rationale": 1, "RHP": 2}, "Exposure": {"Exposure summary": 1}}


class Alternative(Base):
    """A value for an already-filled fact, from another source. Never updated."""
    __tablename__ = "alternative"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(10))
    raw: Mapped[str] = mapped_column(String(1000))
    scale: Mapped[str] = mapped_column(String(10))
    number: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("document.id"))
    box: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(200))
    page: Mapped[int | None] = mapped_column(Integer)
    row_label: Mapped[str] = mapped_column(String(200))
    column_header: Mapped[str] = mapped_column(String(200))
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


class Resolution(Base):
    __tablename__ = "conflict_resolution"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    alternative_id: Mapped[str] = mapped_column(ForeignKey("alternative.id"), index=True)
    choice: Mapped[str] = mapped_column(String(12))  # KEEP_CURRENT, USE_OTHER
    kind: Mapped[str] = mapped_column(String(12))
    rationale: Mapped[str] = mapped_column(Text)
    not_used: Mapped[str] = mapped_column(Text)  # the value that lost, with its source
    settled_value: Mapped[str] = mapped_column(Text)  # reopens if the fact later takes another value
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


ledger.APPEND_ONLY += (Alternative, Resolution)


@dataclass
class Conflict:
    alternative: Alternative
    fact: ledger.FactVersion
    kind: str
    reason: str
    impact: list[str]
    suggestion: str
    suggestion_reason: str
    resolution: Resolution | None

    @property
    def open(self):
        return self.kind != "EQUIVALENT" and self.resolution is None


def _value(row) -> str:
    if row.number is not None:
        return str(Decimal(row.number).normalize())
    text = " ".join(row.raw.lower().split())
    for written in ("%B %d, %Y", "%d-%b-%Y", "%d %B %Y") if row.code.endswith("_DATE") else ():
        try:
            return datetime.strptime(text, written).date().isoformat()  # October 15, 2026 is 15-Oct-2026
        except ValueError:
            pass
    return text


def _as_input(row) -> Value:
    return Value(Decimal(row.number) if row.number is not None else None, row.raw, row.id)


def add(s, a, actor, **data) -> Alternative:
    checked = ledger.prepare(s, a, **data)
    doc, box = checked.pop("doc"), checked.pop("box")
    if checked["code"] in OWN:
        raise LedgerError("This is the bank's own decision, so it has no second source.")
    if not (checked["source"] and checked["page"] and checked["row_label"]):
        raise LedgerError("A second source needs a document, page and row label.")
    fact = ledger.current(s, a.id).get((checked["code"], checked["period"]))
    if not fact or fact.status in {"REJECTED", "NOT_APPLICABLE"}:
        raise LedgerError("There is no current value to compare with. Add this as the value instead.")
    if any((x.code, x.period, x.raw, x.scale, x.source) == tuple(checked[k] for k in ("code", "period", "raw", "scale", "source"))
           for x in s.scalars(select(Alternative).where(Alternative.appraisal_id == a.id))):
        raise LedgerError("This second source is already recorded.")
    row = Alternative(appraisal_id=a.id, document_id=doc.id if doc else None, box=box, actor=actor, created_at=now(),
                      **checked)
    s.add(row)
    s.flush()
    ledger.record(s, a.id, actor, "SECOND_SOURCE_ADDED", alternative_id=row.id, box=box,
                  document_sha256=doc.sha256 if doc else None, **checked)
    return row


def _statuses(values, latest_fy, pack):
    results = calc.compute(values, latest_fy)
    return {c.rule_id: c.status for c in policy.evaluate(values, results, latest_fy, pack)}


def find(s, a, pack, facts=None) -> list[Conflict]:
    rows = list(s.scalars(select(Alternative).where(Alternative.appraisal_id == a.id).order_by(Alternative.created_at)))
    if not rows:
        return []
    facts = facts or ledger.current(s, a.id)
    base = ledger.eligible(facts)
    kinds = {d.id: d.kind for d in ledger.documents(s, a.id)}
    evidence = ledger.evidence(s, a.id)
    decided = {}
    for r in s.scalars(select(Resolution).join(Alternative, Alternative.id == Resolution.alternative_id)
                       .where(Alternative.appraisal_id == a.id).order_by(Resolution.created_at)):
        decided.setdefault(r.alternative_id, []).append(r)
    out = []
    for row in rows:
        slot = (row.code, row.period)
        fact, f = facts[slot], FIELDS[row.code]
        if fact.status not in {"PROPOSED", "VERIFIED"}:
            continue  # no current value to compare with
        impact = []
        if _value(row) == _value(fact):
            kind, reason = "EQUIVALENT", "Same value after normalising."
        elif row.code in COMPANIES and company(row.raw) == company(fact.raw) != "":
            kind, reason = "EQUIVALENT", "The same company. Only the form of its name differs."
        else:
            before = _statuses(base | {slot: _as_input(fact)}, a.latest_fy, pack)
            after = _statuses(base | {slot: _as_input(row)}, a.latest_fy, pack)
            impact = [f"{k}: {before[k]} becomes {after[k]}" for k in before if before[k] != after[k]]
            kind, reason = "MATERIAL", "The values differ, and this field must agree exactly."
            if f.unit == "INR":
                x, y = Decimal(fact.number), Decimal(row.number)
                gap = abs(x - y)
                if x * y > 0 and gap <= TOLERANCE * max(abs(x), abs(y)):
                    kind, reason = "IMMATERIAL", f"Differs by {display(gap, 'INR')}, which is within rounding."
                else:
                    reason = f"Differs by {display(gap, 'INR')}."
            if impact:
                kind, reason = "MATERIAL", "The choice changes a policy result."
        ranks = _PREFERRED.get("" if row.code.startswith("CAP.") else f.section, _RHP_FIRST)
        current = evidence.get(fact.id)
        a_kind, b_kind = kinds.get(current.document_id if current else None, "Other"), kinds.get(row.document_id, "Other")
        rank_a, rank_b = ranks.get(a_kind, 9), ranks.get(b_kind, 9)
        suggestion = "" if rank_a == rank_b else "KEEP_CURRENT" if rank_a < rank_b else "USE_OTHER"
        settled = next((r for r in reversed(decided.get(row.id, [])) if r.settled_value == _value(fact)), None)
        out.append(Conflict(row, fact, kind, reason, impact, suggestion,
                            f"{a_kind if rank_a < rank_b else b_kind} is the preferred source for this field."
                            if suggestion else "Neither source ranks higher for this field.", settled))
    return out


def block(values: dict, conflicts: list[Conflict]) -> dict:
    """A material conflict makes the fact ineligible until someone decides."""
    out = dict(values)
    for c in conflicts:
        slot = (c.fact.code, c.fact.period)
        if c.open and c.kind == "MATERIAL" and out[slot].ok:
            out[slot] = replace(out[slot], number=None, text=None, reason="CONFLICTED")
    return out


def resolve(s, a, actor, pack, alternative_id, choice, rationale, seen_fact_id) -> Resolution:
    c = next((c for c in find(s, a, pack) if c.alternative.id == alternative_id), None)
    if not c or not c.open:
        raise LedgerError("This conflict is not open.")
    if c.fact.id != seen_fact_id:
        raise ledger.StaleVersion("The fact changed since you opened this conflict. Reload and try again.")
    if choice not in {"KEEP_CURRENT", "USE_OTHER"}:
        raise LedgerError("Choose which value to use.")
    if len(rationale.strip()) < 20:
        raise LedgerError("Explain the decision in at least 20 characters.")
    row, fact = c.alternative, c.fact
    chosen, lost = (fact, row) if choice == "KEEP_CURRENT" else (row, fact)
    if choice == "USE_OTHER":
        ledger.append_version(s, a, "CONFLICT_VALUE_USED", actor, fact,
                              s.get(ledger.Document, row.document_id) if row.document_id else None, row.box,
                              code=row.code, period=row.period, status="VERIFIED", raw=row.raw, scale=row.scale,
                              number=row.number, source=row.source, page=row.page, row_label=row.row_label,
                              column_header=row.column_header, reason=rationale.strip())
    elif fact.status == "PROPOSED":
        ledger.decide(s, a, actor, fact.id, True, rationale)
    r = Resolution(alternative_id=row.id, choice=choice, kind=c.kind, rationale=rationale.strip(),
                   not_used=f"{lost.raw} {lost.scale.lower()} ({lost.source}, p.{lost.page})", settled_value=_value(chosen), actor=actor, created_at=now())
    s.add(r)
    s.flush()
    ledger.record(s, a.id, actor, "CONFLICT_RESOLVED", resolution_id=r.id, code=row.code, period=row.period,
                  choice=choice, kind=c.kind, kept=chosen.raw, not_used=r.not_used,
                  raw=chosen.raw, scale=chosen.scale, reason=r.rationale)
    return r


def as_json(c: Conflict) -> dict:
    f = FIELDS[c.fact.code]

    def side(row, box):
        return {"display": display(Decimal(row.number), f.unit) if row.number is not None else row.raw,
                "raw": row.raw, "scale": row.scale, "source": row.source, "page": row.page,
                "row_label": row.row_label, "column_header": row.column_header, "actor": row.actor} | box

    return {"id": c.alternative.id, "fact_id": c.fact.id, "code": c.fact.code, "period": c.fact.period,
            "label": f.label, "section": f.section, "kind": c.kind, "reason": c.reason, "impact": c.impact,
            "open": c.open, "suggestion": c.suggestion, "suggestion_reason": c.suggestion_reason,
            "current": side(c.fact, {}),
            "other": side(c.alternative, {"document_id": c.alternative.document_id,
                                          "box": json.loads(c.alternative.box) if c.alternative.box else None}),
            "resolution": {k: getattr(c.resolution, k) for k in ("id", "choice", "rationale", "not_used", "actor", "created_at")}
            if c.resolution else None}
