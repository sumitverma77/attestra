"""Evidence ledger: append-only fact versions and a hash-chained audit trail."""
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, create_engine, event,
                        select)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, deferred, mapped_column

from . import pages
from .calc import Value
from .fields import FIELDS, OUTLOOKS, PROPOSAL, RATING_SCALE, expected_slots
from .numbers import normalise


class LedgerError(ValueError):
    """The request breaks a ledger rule."""


class StaleVersion(LedgerError):
    """Someone changed the fact after the caller read it."""


class Base(DeclarativeBase):
    pass


def _id():
    return uuid.uuid4().hex


class Appraisal(Base):
    __tablename__ = "appraisal"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    company: Mapped[str] = mapped_column(String(200))
    latest_fy: Mapped[int] = mapped_column(Integer)
    is_sample: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


class FactVersion(Base):
    """Never updated. Verifying or rejecting a fact appends a new version."""
    __tablename__ = "fact_version"
    __table_args__ = (UniqueConstraint("appraisal_id", "code", "period", "version_no"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(10))
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))  # PROPOSED, VERIFIED, REJECTED
    raw: Mapped[str] = mapped_column(String(200))
    scale: Mapped[str] = mapped_column(String(10))
    number: Mapped[str | None] = mapped_column(Text)  # exact decimal text, in rupees or shares
    source: Mapped[str] = mapped_column(String(200), default="")
    page: Mapped[int | None] = mapped_column(Integer)
    row_label: Mapped[str] = mapped_column(String(200), default="")
    column_header: Mapped[str] = mapped_column(String(200), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))


class Document(Base):
    """An uploaded PDF, kept exactly as received."""
    __tablename__ = "document"
    __table_args__ = (UniqueConstraint("appraisal_id", "sha256"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))
    sha256: Mapped[str] = mapped_column(String(64))
    page_count: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))


class Evidence(Base):
    """Ties a fact version to a document page and, when the text was matched, to a place on it."""
    __tablename__ = "evidence"
    fact_version_id: Mapped[str] = mapped_column(ForeignKey("fact_version.id"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("document.id"))
    box: Mapped[str | None] = mapped_column(Text)  # JSON [x0, y0, x1, y1] as fractions of the page


class AuditEvent(Base):
    __tablename__ = "audit_event"
    __table_args__ = (UniqueConstraint("appraisal_id", "seq"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(40))
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


@event.listens_for(Session, "before_flush")
def _append_only(session, *_):
    for obj in [*session.dirty, *session.deleted]:
        if isinstance(obj, (FactVersion, AuditEvent, Document, Evidence)):
            raise LedgerError(f"{type(obj).__name__} is append-only.")


def make_engine(url: str | None = None):
    engine = create_engine(url or os.environ.get("DATABASE_URL", "sqlite:///attestra.db"))
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    return engine


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash(e: AuditEvent) -> str:
    body = json.dumps([e.appraisal_id, e.seq, e.actor, e.action, e.payload, e.created_at, e.prev_hash])
    return hashlib.sha256(body.encode()).hexdigest()


def audit_events(s: Session, appraisal_id: str) -> list[AuditEvent]:
    return list(s.scalars(select(AuditEvent).where(AuditEvent.appraisal_id == appraisal_id).order_by(AuditEvent.seq)))


def record(s: Session, appraisal_id: str, actor: str, action: str, **payload):
    last = s.scalars(select(AuditEvent).where(AuditEvent.appraisal_id == appraisal_id)
                     .order_by(AuditEvent.seq.desc()).limit(1)).first()
    e = AuditEvent(appraisal_id=appraisal_id, seq=last.seq + 1 if last else 1, actor=actor, action=action,
                   payload=json.dumps(payload, sort_keys=True, ensure_ascii=False), created_at=_now(),
                   prev_hash=last.hash if last else "0" * 64)
    e.hash = _hash(e)
    s.add(e)
    s.flush()


def chain_intact(events: list[AuditEvent]) -> bool:
    prev = "0" * 64
    for i, e in enumerate(events, 1):
        if e.seq != i or e.prev_hash != prev or e.hash != _hash(e):
            return False
        prev = e.hash
    return True


def create_appraisal(s, company, latest_fy, actor, is_sample=False) -> Appraisal:
    a = Appraisal(company=company, latest_fy=latest_fy, created_by=actor, created_at=_now(), is_sample=is_sample)
    s.add(a)
    s.flush()
    record(s, a.id, actor, "APPRAISAL_CREATED", company=company, latest_fy=latest_fy)
    return a


def current(s, appraisal_id) -> dict[tuple[str, str], FactVersion]:
    rows = s.scalars(select(FactVersion).where(FactVersion.appraisal_id == appraisal_id)
                     .order_by(FactVersion.version_no))
    return {(v.code, v.period): v for v in rows}


KINDS = ["RHP", "Anchor letter", "NSE data", "Price band advertisement", "Rating rationale", "Investment Policy",
         "Exposure summary", "Other"]


def documents(s, appraisal_id) -> list[Document]:
    return list(s.scalars(select(Document).where(Document.appraisal_id == appraisal_id).order_by(Document.created_at)))


def open_document(s, doc: Document) -> pages.Pdf:
    return pages.opened(doc.id, lambda: doc.content)


def find_document(s, a, document_id) -> Document:
    doc = s.get(Document, document_id)
    if not doc or doc.appraisal_id != a.id:
        raise LedgerError("No such document in this appraisal.")
    return doc


def add_document(s, a, actor, filename, kind, data: bytes) -> Document:
    if kind not in KINDS:
        raise LedgerError(f"Unknown document type '{kind}'.")
    sha = hashlib.sha256(data).hexdigest()
    same = next((d for d in documents(s, a.id) if d.sha256 == sha), None)
    if same:
        raise LedgerError(f"This file is already uploaded as '{same.filename}'.")
    doc = Document(appraisal_id=a.id, filename=filename, kind=kind, sha256=sha, content=data, actor=actor,
                   page_count=pages.Pdf(data).doc.page_count, created_at=_now())
    s.add(doc)
    s.flush()
    record(s, a.id, actor, "DOCUMENT_ADDED", document_id=doc.id, filename=filename, kind=kind, sha256=sha,
           pages=doc.page_count)
    return doc


def evidence(s, appraisal_id) -> dict[str, Evidence]:
    rows = s.scalars(select(Evidence).join(FactVersion, FactVersion.id == Evidence.fact_version_id)
                     .where(FactVersion.appraisal_id == appraisal_id))
    return {e.fact_version_id: e for e in rows}


def _clean(code, raw, scale) -> tuple[str, str, str | None]:
    f, raw = FIELDS[code], raw.strip()
    if not raw:
        raise LedgerError("Enter a value.")
    if not f.numeric:
        if f.unit in {"RATING", "OUTLOOK"}:
            raw = raw.upper().replace("−", "-")
            if raw not in (RATING_SCALE if f.unit == "RATING" else OUTLOOKS):
                raise LedgerError(f"'{raw}' is not a recognised {f.label.lower()}.")
        return raw, "UNITS", None
    if f.unit == "INR_PER_SHARE" and scale != "UNITS":
        raise LedgerError("A price per share is always in rupees.")
    n = normalise(raw, scale)
    if n < 0 and not f.may_be_negative:
        raise LedgerError(f"{f.label} cannot be negative.")
    if f.unit == "SHARES" and n != n.to_integral_value():
        raise LedgerError("Shares must be a whole number.")
    if code == PROPOSAL and n == 0:
        raise LedgerError("The proposed amount must be above zero.")
    return raw, scale, format(n, "f")


def _append(s, a, action, actor, previous, doc=None, box=None, **data) -> FactVersion:
    v = FactVersion(appraisal_id=a.id, version_no=previous.version_no + 1 if previous else 1,
                    actor=actor, created_at=_now(), **data)
    s.add(v)
    s.flush()
    if doc:
        s.add(Evidence(fact_version_id=v.id, document_id=doc.id, box=box))
    record(s, a.id, actor, action, document_sha256=doc.sha256 if doc else None, box=box, code=v.code, period=v.period, version=v.version_no, version_id=v.id,
           raw=v.raw, scale=v.scale, number=v.number, source=v.source, page=v.page, row_label=v.row_label,
           column_header=v.column_header, reason=v.reason)
    return v


def propose(s, a, actor, code, period, raw, scale="UNITS", base_version=0, source="", page=None,
            row_label="", column_header="", reason="", document_id=None, box=None) -> FactVersion:
    if (code, period) not in expected_slots(a.latest_fy):
        raise LedgerError(f"{code} {period} is not a field of this appraisal.")
    previous = current(s, a.id).get((code, period))
    if (previous.version_no if previous else 0) != base_version:
        raise StaleVersion("This fact changed since you opened it. Reload and try again.")
    if previous and not reason.strip():
        raise LedgerError("Give a reason for changing an existing value.")
    raw, scale, number = _clean(code, raw, scale)
    doc = find_document(s, a, document_id) if document_id else None
    if doc:
        source = doc.filename
        if page is None:
            raise LedgerError("Give the page in the linked document.")
        words = open_document(s, doc).words(page)  # also refuses a page that does not exist
        if box:
            pages.confirm(words, box, raw, FIELDS[code].unit)
    elif box:
        raise LedgerError("A place on a page needs a linked document.")
    return _append(s, a, "FACT_PROPOSED", actor, previous, doc, json.dumps(box) if box else None, code=code, period=period, status="PROPOSED", raw=raw,
                   scale=scale, number=number, source=source.strip(), page=page, row_label=row_label.strip(),
                   column_header=column_header.strip(), reason=reason.strip())


def missing_citation(v: FactVersion) -> list[str]:
    if v.code == PROPOSAL:  # the bank's own decision: it needs a reason, not a source page
        return [] if v.reason else ["reason"]
    need = {"source document": v.source, "page": v.page, "row label": v.row_label}
    if FIELDS[v.code].yearly:
        need["column header"] = v.column_header
    return [k for k, x in need.items() if not x]


def decide(s, a, actor, version_id, verified: bool, reason="") -> FactVersion:
    v = s.get(FactVersion, version_id)
    if not v or v.appraisal_id != a.id:
        raise LedgerError("No such fact.")
    if current(s, a.id)[(v.code, v.period)].id != v.id:
        raise StaleVersion("A newer version of this fact exists. Reload and try again.")
    if v.status != "PROPOSED":
        raise LedgerError(f"This fact is already {v.status.lower()}.")
    if verified and (gaps := missing_citation(v)):
        raise LedgerError(f"Cannot verify without: {', '.join(gaps)}.")
    if not verified and not reason.strip():
        raise LedgerError("Give a reason for rejecting this fact.")
    e = s.get(Evidence, v.id)
    return _append(s, a, "FACT_VERIFIED" if verified else "FACT_REJECTED", actor, v,
                   s.get(Document, e.document_id) if e else None, e.box if e else None, code=v.code, period=v.period,
                   status="VERIFIED" if verified else "REJECTED", raw=v.raw, scale=v.scale, number=v.number,
                   source=v.source, page=v.page, row_label=v.row_label, column_header=v.column_header,
                   reason=reason.strip() or v.reason)


def eligible(facts: dict[tuple[str, str], FactVersion]) -> dict[tuple[str, str], Value]:
    """The only door from the ledger to calculations and policy. Unverified values do not pass."""
    out = {}
    for slot, v in facts.items():
        if v.status == "VERIFIED":
            out[slot] = Value(Decimal(v.number) if v.number is not None else None, v.raw, v.id)
        else:
            out[slot] = Value(version_id=v.id, reason="UNVERIFIED" if v.status == "PROPOSED" else "REJECTED")
    return out
