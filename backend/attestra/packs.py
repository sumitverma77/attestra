"""Versions of the policy rule pack. One compliance officer writes a version, a different one approves it."""
import copy
import json
from decimal import Decimal, InvalidOperation

from sqlalchemy import Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .fields import RATING_SCALE
from .ledger import Base, LedgerError, new_id, now
from .policy import PACK

BUILT_IN = "built-in"
NEEDS_AMOUNT = ("R2", "R4", "R5", "R6", "R7", "L1", "L2", "L3")
FRACTIONS = ("R4", "R5", "R7")


class PackVersion(Base):
    __tablename__ = "policy_version"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    body: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    approver: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[str | None] = mapped_column(String(40))


def _load(row: PackVersion) -> dict:
    return json.loads(row.body) | {"id": row.id, "version": f"v{row.number}", "confirmed": row.approver is not None,
                                   "approver": row.approver}


def built_in() -> dict:
    return copy.deepcopy(PACK) | {"id": BUILT_IN, "approver": None}


def by_id(s, pack_id: str) -> dict:
    return built_in() if pack_id == BUILT_IN else _load(s.get(PackVersion, pack_id))


def current(s) -> dict:
    row = s.scalars(select(PackVersion).where(PackVersion.approver.is_not(None))
                    .order_by(PackVersion.number.desc()).limit(1)).first()
    return _load(row) if row else built_in()


def history(s) -> list[dict]:
    rows = s.scalars(select(PackVersion).order_by(PackVersion.number.desc()))
    return [_load(r) | {"author": r.author, "reason": r.reason, "created_at": r.created_at,
                        "approved_at": r.approved_at} for r in rows]


def propose(s, actor, rules: dict[str, dict], reason: str) -> PackVersion:
    if not reason.strip():
        raise LedgerError("Say where these rules come from or why they change.")
    if set(rules) != set(PACK["rules"]):
        raise LedgerError("Every rule must be included.")
    clean = {}
    for rule_id, r in rules.items():
        title, clause, threshold = (r.get(k) for k in ("title", "clause", "threshold"))
        if not (title or "").strip() or not (clause or "").strip():
            raise LedgerError(f"{rule_id} needs a title and a policy clause.")
        clean[rule_id] = {"title": title.strip()[:200], "clause": clause.strip()[:200]}
        if rule_id == "R1":
            if r.get("grade") not in RATING_SCALE:
                raise LedgerError("R1 needs a rating from the scale.")
            clean[rule_id]["grade"] = r["grade"]
        if rule_id in NEEDS_AMOUNT:
            try:
                value = Decimal(str(threshold))
                valid = value.is_finite() and value > 0 and (rule_id not in FRACTIONS or value < 1)
            except InvalidOperation:
                valid = False
            if not valid:
                raise LedgerError(f"{rule_id} needs a threshold above zero"
                                  + (" and below 100%." if rule_id in FRACTIONS else "."))
            clean[rule_id]["threshold"] = format(value, "f")
    last = s.scalar(select(PackVersion.number).order_by(PackVersion.number.desc()).limit(1)) or 0
    row = PackVersion(number=last + 1, reason=reason.strip(), author=actor, created_at=now(),
                      body=json.dumps({"name": PACK["name"], "rules": clean, "source": reason.strip()},
                                      ensure_ascii=False))
    s.add(row)
    s.flush()
    return row


def approve(s, actor, pack_id) -> PackVersion:
    row = s.get(PackVersion, pack_id)
    if not row or row.approver:
        raise LedgerError("This version is not waiting for approval.")
    if row.author == actor:
        raise LedgerError("You wrote this version, so someone else must approve it.")
    newest = s.scalar(select(PackVersion.number).where(PackVersion.approver.is_not(None))
                      .order_by(PackVersion.number.desc()).limit(1)) or 0
    if row.number < newest:
        raise LedgerError("A newer version is already in force.")
    row.approver, row.approved_at = actor, now()
    s.flush()
    return row
