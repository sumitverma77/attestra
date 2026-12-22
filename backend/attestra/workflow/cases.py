"""Evaluate an appraisal, list its exceptions, and take it through submit, review and approval."""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, deferred, mapped_column

from ..core import calc, policy
from ..core.fields import FIELDS, MOVED, OWN, PROPOSAL, ZERO_IF_NONE, describe, expected_slots
from ..documents import pages
from ..documents.suggest import CALCULATED
from ..outputs import note, templates, working
from ..store import ledger, packs, passages
from ..store.ledger import Base, LedgerError, new_id, now
from . import conflicts, proof

FRESH_DAYS = {"NSE data": 1}  # a working default until the policy extract confirms it


class Decision(Base):
    __tablename__ = "decision"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    version_no: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(12))  # SUBMITTED, RETURNED, APPROVED, REOPENED
    comment: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    pack_id: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("appraisal_id", "seq"),)


class Signoff(Base):
    """A checker's confirmation of one sensitive item in one version."""
    __tablename__ = "signoff"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    subject: Mapped[str] = mapped_column(String(120))
    remark: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("appraisal_id", "version_no", "subject"),)


class Comment(Base):
    __tablename__ = "review_comment"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[str] = mapped_column(String(40))
    resolved_by: Mapped[str | None] = mapped_column(String(80))


class Artifact(Base):
    """Final files, stored when the version is approved."""
    __tablename__ = "artifact"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    appraisal_id: Mapped[str] = mapped_column(ForeignKey("appraisal.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(60))
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))


ledger.APPEND_ONLY += (Decision, Signoff, Artifact)


@dataclass
class Case:
    """One appraisal with everything derived from it, evaluated together."""
    a: ledger.Appraisal
    pack: dict
    state: str
    version_no: int
    decisions: list
    facts: dict
    values: dict
    conflicts: list
    results: dict
    checks: list
    head: dict
    notes: dict
    evidence: dict
    documents: list
    infos: dict
    metas: dict
    scanned: set
    comments: list
    signoffs: list
    events: list
    templates: dict
    passages: list  # business, strategies and risks
    proofs: dict  # why each value read from a document can, or cannot, be approved without a person


def _rows(s, table, appraisal_id, order):
    return list(s.scalars(select(table).where(table.appraisal_id == appraisal_id).order_by(order)))


def decisions(s, appraisal_id) -> list[Decision]:
    return _rows(s, Decision, appraisal_id, Decision.seq)


def load_state(s, a) -> str:
    made = decisions(s, a.id)
    return made[-1].action if made and made[-1].action in {"SUBMITTED", "APPROVED"} else "DRAFT"


def load(s, a) -> Case:
    made, state = decisions(s, a.id), load_state(s, a)
    version_no = 1 + sum(d.action in {"RETURNED", "REOPENED"} for d in made)
    # an approved version keeps the policy it was approved under
    pack = packs.by_id(s, made[-1].pack_id) if state == "APPROVED" else packs.current(s)
    facts, evidence = ledger.current(s, a.id), ledger.evidence(s, a.id)
    documents, scanned = ledger.documents(s, a.id), ledger.scanned(s, a.id)
    found = conflicts.find(s, a, pack, facts)
    values = conflicts.block(ledger.eligible(facts), found)
    results = calc.compute(values, a.latest_fy)
    checks = policy.evaluate(values, results, a.latest_fy, pack)
    return Case(a=a, pack=pack, state=state, version_no=version_no, decisions=made, facts=facts, values=values,
                conflicts=found, results=results, checks=checks, head=policy.headline(checks, pack),
                notes=note.current(s, a.id), evidence=evidence, documents=documents,
                infos=ledger.infos(s, a.id), metas=ledger.metas(s, a.id), scanned=scanned,
                comments=_rows(s, Comment, a.id, Comment.created_at),
                signoffs=_rows(s, Signoff, a.id, Signoff.created_at), events=ledger.audit_events(s, a.id),
                templates=templates.current(s), passages=passages.load(s, a.id),
                proofs=proof.assess(s, a, facts, evidence, found, documents, scanned))


def require_draft(s, a):
    if load_state(s, a) != "DRAFT":
        raise LedgerError("This version is with the checker or approved, so it cannot be changed.")


def confidence(case: Case, v) -> list[dict] | None:
    """Checks on how well a value is tied to its source. The score is the share that pass, nothing is estimated."""
    if v.code in OWN or v.status == "NOT_APPLICABLE":
        return None
    e = case.evidence.get(v.id)
    if e and v.row_label.startswith(CALCULATED):  # no single figure on the page to match
        return [{"text": "Source file attached", "ok": True}, {"text": "Calculation recorded", "ok": True},
                {"text": "Read from text, not a scan", "ok": (e.document_id, v.page) not in case.scanned}]
    found = [("Source file attached", bool(e)), ("Value matches the page", bool(e and e.box)),
             ("Read from text, not a scan", bool(e and e.box and (e.document_id, v.page) not in case.scanned)),
             ("Row label recorded", bool(v.row_label))]
    if FIELDS[v.code].yearly:
        found.append(("Column is for the right year",
                      bool(v.column_header) and not pages.header_warning(v.column_header, v.period)))
    return [{"text": t, "ok": ok} for t, ok in found]


def _stale(case, at: datetime):
    # issue terms on a snapshot do not change by the day; only market figures do
    used = {case.evidence[f.id].document_id for f in case.facts.values() if f.id in case.evidence and f.code.startswith("MARKET.")}
    for d in case.documents:
        info, days = case.infos.get(d.id), FRESH_DAYS.get(d.kind)
        if days and d.id in used and info and info.as_of:
            taken = datetime.fromisoformat(info.as_of)
            taken = taken if taken.tzinfo else taken.replace(tzinfo=timezone.utc)
            if at - taken > timedelta(days=days):
                yield d


def interim_loss(values) -> str | None:
    v = values.get(("INTERIM.PAT", "-"))
    return policy.since_year_end(values) if v and v.ok and v.number < 0 else None


def exceptions(case: Case) -> list[dict]:
    """Everything a reviewer should know. `blocks` marks what stops submission."""
    out = []

    def add(kind, severity, detail, blocks=False, subject=""):
        out.append({"kind": kind, "severity": severity, "detail": detail, "blocks": blocks, "subject": subject})

    columns = {}  # one warning about a column usually covers a whole year of figures
    for code, period in expected_slots(case.a.latest_fy):
        f, v = FIELDS[code], case.facts.get((code, period))
        subject = f"{code} {period}"
        if v is None and f.peer and not (code != "PEER.NAME" and ("PEER.NAME", period) in case.facts):
            continue  # companies have different numbers of peers
        if v is None and code == "MARKET.PEER_PE" and any(c == "PEER.PE" for c, _ in case.facts):
            continue
        if v is None or v.status == "REJECTED":
            add("MISSING", "CRITICAL" if f.critical else "MINOR",
                describe(code, period, "MISSING" if v is None else "REJECTED"), f.critical, subject)
            continue
        if v.status == "NOT_APPLICABLE":
            add("NOT_APPLICABLE", "MAJOR" if f.critical else "MINOR", f"{describe(code, period, v.status)}. {v.reason}"
                + (". Counted as zero" if code in ZERO_IF_NONE else ""), subject=subject)
            continue
        if v.status == "PROPOSED":
            add("UNVERIFIED", "CRITICAL", describe(code, period, "UNVERIFIED"), True, subject)
        e = case.evidence.get(v.id)
        name = describe(code, period, "")[:-2]
        if code not in OWN and not (e and e.box):
            add("LOW_CONFIDENCE", "MAJOR", f"{name}: " + ("added up from several rows, so check the calculation" if v.row_label.startswith(CALCULATED)
                                                    else "the value was typed and not matched on its page"), subject=subject)
        elif e and (e.document_id, v.page) in case.scanned:
            add("LOW_CONFIDENCE", "MAJOR", f"{name}: matched on text read from a scan", subject=subject)
        warning = (pages.header_warning(v.column_header, period) or pages.basis_warning(v.column_header)) if f.yearly and v.column_header else None
        if warning:
            columns.setdefault((period, warning), []).append((name, subject))
    for (period, warning), hit in columns.items():
        names = ", ".join(n.removesuffix(" " + period) for n, _ in hit)
        add("PERIOD", "MAJOR", f"{period}, {len(hit)} figure{'s' * (len(hit) > 1)}: {warning} ({names})", subject=hit[0][1])
    for c in case.conflicts:
        if c.open:
            add("CONFLICT", "CRITICAL" if c.kind == "MATERIAL" else "MINOR",
                f"{describe(c.fact.code, c.fact.period, 'sources differ')}. {c.reason}", True, "CONFLICT")
    low, high = case.values.get(("PRICE.LOWER", "-")), case.values.get(("PRICE.UPPER", "-"))
    if low and high and low.ok and high.ok and low.number > high.number:
        add("CONSISTENCY", "CRITICAL", "The lower price is above the upper price", True, "PRICE.LOWER -")
    premium, taken = (case.values.get((f"MARKET.{c}", "-")) for c in ("GMP", "GMP_DATE"))
    if premium and premium.ok and not (taken and taken.ok):
        add("CONSISTENCY", "MAJOR", "The grey market premium has no date, so it cannot be judged", False, "MARKET.GMP -")
    if loss := interim_loss(case.values):
        add("CONSISTENCY", "MAJOR", f"The company made a loss after the last full year: {loss}", False, "INTERIM.PAT -")
    for kind, label in (("BUSINESS", "Business"), ("STRENGTH", "Competitive strengths"), ("STRATEGY", "Business strategies"), ("RISK", "Key risks")):
        picked = [i for i in case.passages if i.passage.kind == kind and i.picked]
        if not picked and not any(k == kind and (v := case.values.get((c, "-"))) and v.ok for c, (k, _) in MOVED.items()):
            add("MISSING", "MINOR", f"{label}: none picked for the note", subject="TEXT")
        for i in picked:
            name = f"{label}, page {i.passage.page}: {i.passage.text[:80]}{'...' if len(i.passage.text) > 80 else ''}"
            if not i.verified:
                add("UNVERIFIED", "CRITICAL", f"{name} unverified", True, "TEXT")
            if (i.passage.document_id, i.passage.page) in case.scanned:
                add("LOW_CONFIDENCE", "MAJOR", f"{name} was read from a scan", subject="TEXT")
    for i, newer in passages.missing_in_newer(case.passages, case.documents):
        add("STALE_DATA", "MAJOR", f"{i.source}, page {i.passage.page}: this text is not worded the same in {newer}", subject="TEXT")
    if not any(c == "PEER.NAME" for c, _ in case.facts):
        add("MISSING", "MINOR", "Listed peers: missing", False, "PEER.NAME PEER1")
    for d in _stale(case, datetime.now(timezone.utc)):
        add("STALE_DATA", "CRITICAL", f"{d.filename} was taken {case.infos[d.id].as_of}. Upload a newer copy", True,
            "DOCUMENT")
    for r in case.results.values():
        if r.status in {"NOT_MEANINGFUL", "DIV_BY_ZERO"}:
            label = " ".join(x for x in (calc.BY_CODE[r.code].label, r.period, r.case.lower()) if x != "-")
            add("UNSUPPORTED_CALCULATION", "MAJOR", f"{label}: not meaningful, {r.detail}", subject="CALCULATION")
    for c in case.checks:
        if c.status not in {"PASS", "NOT_APPLICABLE"}:
            detail = f"{c.rule_id} {c.threshold}: {c.trace}" + (f" {'; '.join(c.blocking)}" if c.blocking else "")
            add("POLICY", "CRITICAL" if c.status in {"FAIL", "BLOCKED"} else "MAJOR",
                f"{c.status.replace('_', ' ')}. {detail}", c.status == "BLOCKED", "POLICY")
    if not case.pack["confirmed"]:
        add("POLICY", "CRITICAL", case.pack.get("outdated") or "No approved policy version. Compliance must add and approve one", True, "POLICY")
    for t in note.TEMPLATE:
        body, *_ = note.body_of(case, t["id"])
        typed = note.typed_numbers(body, case.a.latest_fy)
        if typed:
            add("UNSOURCED_NUMBER", "CRITICAL", f"{t['title']}: {', '.join(typed[:5])} has no source", True, "NOTE")
        if note.needs_text(case, t):
            add("NOTE", "CRITICAL", f"{t['title']} has no text" + (", and no item is verified under Business and risks"
                                                                   if t.get("passages") else ""), True, "NOTE")
    for c in case.comments:
        if not c.resolved_by:
            add("COMMENT", "MAJOR", f"Open comment from {c.actor}: {c.body}", True, "REVIEW")
    if not ledger.chain_intact(case.events):
        add("AUDIT", "CRITICAL", "The audit trail does not verify", True, "AUDIT")
    return out


def content_hash(case: Case) -> str:
    """Changes if anything the approver relies on changes, including the policy version."""
    body = [case.a.id, case.version_no, case.pack["id"], sorted(f.id for f in case.facts.values()),
            sorted(n.id for n in case.notes.values()), sorted(d.id for d in case.documents),
            sorted([c.alternative.id, c.resolution.id if c.resolution else ""] for c in case.conflicts)]
    if any(i.version for i in case.passages):
        body.append(sorted(i.version.id for i in case.passages if i.version))
    if case.templates:
        body.append(sorted(t.id for t in case.templates.values()))
    return hashlib.sha256(json.dumps(body).encode()).hexdigest()


def to_sign(s, case: Case) -> list[dict]:
    """Items the checker must confirm one by one before approving."""
    items = []
    amount = case.facts.get((PROPOSAL, "-"))
    if amount:
        items.append((f"AMOUNT:{amount.id}", f"Proposed application amount {amount.raw} {amount.scale.lower()}. "
                                             f"Reason: {amount.reason}", False))
    for (code, _), v in case.facts.items():
        if code in OWN - {PROPOSAL} and v.raw:
            items.append((f"JUDGEMENT:{v.id}", f"{FIELDS[code].label}: {v.raw}. Reason: {v.reason}", False))
        if code in ZERO_IF_NONE and v.status == "NOT_APPLICABLE":
            items.append((f"ZERO:{v.id}", f"{FIELDS[code].label} counted as zero. Reason: {v.reason}", False))
    if loss := interim_loss(case.values):
        items.append((f"INTERIM:{case.facts[('INTERIM.PAT', '-')].id}", f"Loss after the last full year: {loss}", True))
    if used := [i for i in case.passages if i.verified]:
        own = sum(bool(i.version.summary) for i in used)
        chosen = sum(i.version.origin == "RULE" for i in used)
        listed = sum(i.passage.kind == "RISK" for i in case.passages)
        count = {k: sum(i.passage.kind == k for i in used) for k in passages.KINDS}
        key = hashlib.sha256(",".join(sorted(i.version.id for i in used)).encode()).hexdigest()[:32]
        items.append((f"TEXT:{key}", f"Business and risks: {count['RISK']} of {listed} listed risks, {count['STRENGTH']} strengths, {count['STRATEGY']} strategies and "
                                     f"{count['BUSINESS']} business text are in the note, {own} in short form, {chosen} chosen by the app. Compare them with the "
                                     "exact text, and check that no important risk is left out", False))
    if auto := [v for v in case.facts.values() if v.actor == proof.NAME]:
        key = hashlib.sha256(",".join(sorted(v.id for v in auto)).encode()).hexdigest()[:32]
        once = sum(case.proofs[slot].once for v in auto if (slot := (v.code, v.period)) in case.proofs)
        items.append((f"AUTO:{key}", f"{len(auto)} values were approved automatically. {len(auto) - once} are confirmed by a second place in the documents or by "
                                     f"figures that add up, and {once} were found only once. Open Facts, choose Automatic, and look at the ones that matter", False))
    settled = set()
    for c in case.conflicts:
        if c.resolution and c.resolution.kind == "MATERIAL":
            settled.add((c.fact.code, c.fact.period))
            items.append((f"CONFLICT:{c.resolution.id}", f"{FIELDS[c.fact.code].label}: using {c.fact.raw} from "
                                                         f"{c.fact.source}. Reason: {c.resolution.rationale}", False))
    history = {}
    for v in s.scalars(select(ledger.FactVersion).where(ledger.FactVersion.appraisal_id == case.a.id)
                       .order_by(ledger.FactVersion.version_no)):
        history.setdefault((v.code, v.period), []).append(v)
    for (code, period), versions in history.items():
        numbers = list(dict.fromkeys((v.raw, v.scale) for v in versions if v.raw))
        if code not in OWN and (code, period) not in settled and len(numbers) > 1:
            items.append((f"CHANGE:{versions[-1].id}", f"{describe(code, period, 'changed')} from {numbers[0][0]} to "
                                                       f"{versions[-1].raw or 'not applicable'}. "
                                                       f"Reason: {versions[-1].reason}", False))
    for c in case.checks:
        if c.status in {"FAIL", "CONDITIONAL", "MANUAL_REVIEW"}:
            items.append((f"CHECK:{c.rule_id}:{c.status}", f"{c.rule_id} {c.threshold}: "
                                                           f"{c.status.replace('_', ' ').lower()}. {c.trace}", True))
    signed = {x.subject: x for x in case.signoffs if x.version_no == case.version_no}
    return [{"subject": k, "text": text, "needs_remark": remark,
             "signed_by": signed[k].actor if k in signed else None,
             "remark": signed[k].remark if k in signed else ""} for k, text, remark in items]


def editors(s, case: Case) -> set[str]:
    out = {d.actor for d in case.decisions if d.action == "SUBMITTED"}
    for table in (ledger.FactVersion, ledger.Document, conflicts.Alternative, note.NoteVersion, passages.Passage, passages.PassageVersion):
        out |= set(s.scalars(select(table.actor).where(table.appraisal_id == case.a.id).distinct()))
    return out | {c.resolution.actor for c in case.conflicts if c.resolution}


def _decide(s, case, actor, action, comment):
    d = Decision(appraisal_id=case.a.id, seq=len(case.decisions) + 1, version_no=case.version_no, action=action,
                 comment=comment.strip(), content_hash=content_hash(case), pack_id=case.pack["id"], actor=actor,
                 created_at=now())
    s.add(d)
    s.flush()
    ledger.record(s, case.a.id, actor, f"VERSION_{action}", version=case.version_no, content_hash=d.content_hash,
                  policy_version=case.pack["version"], reason=d.comment,
                  **({"templates": {k: t.sha256 for k, t in case.templates.items()}} if case.templates else {}))
    return d


def _expect(case, state):
    if case.state != state:
        raise ledger.StaleVersion(f"This version is {case.state.lower()}, so that is not possible now. Reload the page.")


def submit(s, a, actor, comment=""):
    case = load(s, a)
    _expect(case, "DRAFT")
    blockers = [e["detail"] for e in exceptions(case) if e["blocks"]]
    if blockers:
        raise LedgerError(f"{len(blockers)} items must be settled first. The first is: {blockers[0]}.")
    _check_note(case, _word(case, case.events[-1].hash))
    _decide(s, case, actor, "SUBMITTED", comment)


def _word(case, head) -> bytes:
    t = case.templates.get("NOTE")
    return templates.fill_note(case, t, head) if t else note.build(case, head)


def _check_note(case, data):
    t = case.templates.get("NOTE")
    if bad := templates.unsourced(data, t) if t else note.unsourced(data):
        raise LedgerError(f"The note contains numbers without a source: {', '.join(bad[:3])}.")


def send_back(s, a, actor, comment):
    case = load(s, a)
    _expect(case, "SUBMITTED")
    if len(comment.strip()) < 10:
        raise LedgerError("Say what needs to change, in at least 10 characters.")
    _decide(s, case, actor, "RETURNED", comment)


def sign(s, a, actor, subject, remark):
    case = load(s, a)
    _expect(case, "SUBMITTED")
    item = next((i for i in to_sign(s, case) if i["subject"] == subject), None)
    if not item or item["signed_by"]:
        raise LedgerError("This item is not waiting for confirmation.")
    if actor in editors(s, case):
        raise LedgerError("You edited this appraisal, so someone else must confirm it.")
    if item["needs_remark"] and len(remark.strip()) < 10:
        raise LedgerError("Record your conclusion in at least 10 characters.")
    s.add(Signoff(appraisal_id=a.id, version_no=case.version_no, subject=subject, remark=remark.strip(), actor=actor,
                  created_at=now()))
    ledger.record(s, a.id, actor, "ITEM_CONFIRMED", subject=subject, item=item["text"], reason=remark.strip())


def approve(s, a, actor, seen_hash, comment=""):
    case = load(s, a)
    _expect(case, "SUBMITTED")
    if actor in editors(s, case):
        raise LedgerError("You edited this appraisal, so someone else must approve it.")
    if case.decisions[-1].content_hash != content_hash(case):
        raise ledger.StaleVersion("The policy, an output template or the content changed after submission. Return it so it can be re-checked.")
    if seen_hash != case.decisions[-1].content_hash:
        raise ledger.StaleVersion("This is not the version you reviewed. Reload and review it again.")
    if not ledger.chain_intact(case.events):
        raise LedgerError("The audit trail does not verify, so this cannot be approved.")
    if waiting := [i for i in to_sign(s, case) if not i["signed_by"]]:
        raise LedgerError(f"{len(waiting)} items still need your confirmation.")
    _decide(s, case, actor, "APPROVED", comment)
    final = load(s, a)
    for name, data in files(final).items():
        s.add(Artifact(appraisal_id=a.id, version_no=final.version_no, name=name, content=data,
                       sha256=hashlib.sha256(data).hexdigest()))


def reopen(s, a, actor, reason):
    case = load(s, a)
    _expect(case, "APPROVED")
    if len(reason.strip()) < 10:
        raise LedgerError("Say why this is being reopened, in at least 10 characters.")
    _decide(s, case, actor, "REOPENED", reason)


def add_comment(s, a, actor, body):
    if not body.strip():
        raise LedgerError("Write a comment first.")
    s.add(Comment(appraisal_id=a.id, version_no=load(s, a).version_no, body=body.strip(), actor=actor, created_at=now()))
    ledger.record(s, a.id, actor, "COMMENT_ADDED", body=body.strip())


def settle_comment(s, a, actor, comment_id):
    c = s.get(Comment, comment_id)
    if not c or c.appraisal_id != a.id or c.resolved_by:
        raise LedgerError("This comment is not open.")
    c.resolved_by = actor
    ledger.record(s, a.id, actor, "COMMENT_SETTLED", body=c.body)


def files(case: Case) -> dict[str, bytes]:
    head, problems = case.events[-1].hash, exceptions(case)
    word, t = _word(case, head), case.templates.get("WORKING")
    _check_note(case, word) if case.state == "APPROVED" else None
    return {"IPO_Working.xlsx": templates.fill_working(case, t, problems, head) if t else working.build(case, problems, head),
            "IC_Note.docx": word,
            "Exception_Report.xlsx": working.exception_report(case, problems, head)}



def preview(case: Case, t) -> bytes:
    """A template filled with an appraisal, for the person who approves the template."""
    head = case.events[-1].hash
    return (templates.fill_note(case, t, head, preview=True) if t.kind == "NOTE"
            else templates.fill_working(case, t, exceptions(case), head, preview=True))


def stored(s, appraisal_id) -> list[Artifact]:
    return _rows(s, Artifact, appraisal_id, Artifact.version_no)
