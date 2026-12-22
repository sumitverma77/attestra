"""What the screens receive."""
import json
from decimal import Decimal

from ..core import calc
from ..core.fields import FIELDS, PEERS, ZERO_IF_NONE, expected_slots, years
from ..core.numbers import display
from ..documents import pages
from ..outputs import note
from ..store import ledger, passages
from ..workflow import cases, conflicts, proof

def _fact(v, case):
    f, e = FIELDS[v.code], case.evidence.get(v.id)
    warning = (pages.header_warning(v.column_header, v.period) or pages.basis_warning(v.column_header)) if f.yearly and v.column_header else None
    return {k: getattr(v, k) for k in ("id", "version_no", "status", "raw", "scale", "source", "page", "row_label",
                                       "column_header", "reason", "actor", "created_at")} | {
        "display": display(Decimal(v.number), f.unit) if v.number is not None else v.raw or (
            display(Decimal(0), f.unit) if v.code in ZERO_IF_NONE else "Not applicable"),  # shown as it is counted
        "number": float(v.number) if v.number is not None else None,
        "confidence": cases.confidence(case, v),
        "missing_citation": ledger.missing_citation(v), "warning": warning, "automatic": v.actor == proof.NAME,
        "proof": {"confirmed": p.confirmed, "doubts": p.doubts, "once": p.once} if (p := case.proofs.get((v.code, v.period))) else None,
        "scanned": bool(e and (e.document_id, v.page) in case.scanned),
        "evidence": {"document_id": e.document_id, "box": json.loads(e.box) if e.box else None} if e else None}


def _passage(i, case):
    p, v = i.passage, i.version
    return {k: getattr(p, k) for k in ("id", "kind", "number", "text", "document_id", "page")} | {
        "label": passages.KINDS[p.kind], "source": i.source, "box": json.loads(p.box), "scanned": (p.document_id, p.page) in case.scanned,
        "version_no": v.version_no if v else 0, "status": v.status if i.picked else None, "summary": v.summary if i.picked else "",
        "origin": v.origin if i.picked else "", "actor": v.actor if i.picked else ""}


def _slots(case) -> list[tuple[str, str, bool]]:
    """Every field to show. The peer table has one spare column, which does not count as missing."""
    used = {p for _, p in case.facts}
    spare = next((p for p in PEERS if p not in used), None)
    return [(c, p, p == spare) for c, p in expected_slots(case.a.latest_fy) if p not in PEERS or p in used or p == spare]


def summary(case) -> dict:
    """What the appraisal list shows about progress."""
    done = [v for v in case.facts.values() if v.status in {"VERIFIED", "NOT_APPLICABLE"}]
    return {"settled": len(done), "total": sum(not spare for *_, spare in _slots(case)),
            "blocking": sum(e["blocks"] for e in cases.exceptions(case)),
            "passed": sum(c.status == "PASS" for c in case.checks), "checks": len(case.checks),
            "failed": sum(c.status == "FAIL" for c in case.checks), "version_no": case.version_no}


SUMMARISED = 50  # older appraisals are listed without progress, to keep the list quick


def view(s, a) -> dict:
    case = cases.load(s, a)
    pack, facts = case.pack, case.facts
    submitted = case.state == "SUBMITTED"
    return {
        "id": a.id, "company": a.company, "is_sample": a.is_sample, "years": years(a.latest_fy),
        "state": case.state, "version_no": case.version_no,
        "templates": {k: f"v{t.number}" for k, t in case.templates.items()},
        "facts": [{"code": c, "period": p, "label": FIELDS[c].label, "section": FIELDS[c].section,
                   "unit": FIELDS[c].unit, "critical": FIELDS[c].critical,
                   "current": _fact(facts[(c, p)], case) if (c, p) in facts else None, "spare": spare}
                  for c, p, spare in _slots(case)],
        "documents": [{k: getattr(d, k) for k in ("id", "filename", "kind", "page_count", "sha256", "actor", "created_at")}
                      | {"as_of": case.infos[d.id].as_of if d.id in case.infos else None,
                         "owner": case.metas[d.id].owner if d.id in case.metas else "",
                         "edition": case.metas[d.id].edition if d.id in case.metas else "",
                         "confidentiality": ledger.confidentiality(d, case.metas.get(d.id)),
                         "internal": ledger.confidentiality(d, case.metas.get(d.id)) != "PUBLIC"} for d in case.documents],
        "results": [{"code": r.code, "label": calc.BY_CODE[r.code].label, "note": calc.BY_CODE[r.code].note,
                     "expr": calc.BY_CODE[r.code].expr, "scope": calc.BY_CODE[r.code].scope, "period": r.period,
                     "case": r.case, "status": r.status, "detail": r.detail, "inputs": r.inputs, "value": float(r.value) if r.value is not None else None,
                     "display": display(r.value, calc.BY_CODE[r.code].unit) if r.value is not None else None}
                    for r in case.results.values()],
        "checks": [vars(c) | {"clause": pack["rules"][c.rule_id]["clause"]} for c in case.checks],
        "policy": case.head | {"pack": f"{pack['name']} {pack['version']}", "source": pack["source"],
                               "confirmed": pack["confirmed"]},
        "conflicts": [conflicts.as_json(c) for c in case.conflicts],
        "exceptions": cases.exceptions(case),
        "passages": [_passage(i, case) for i in case.passages],
        "note": note.as_json(case),
        "review": {
            "decisions": [{k: getattr(d, k) for k in ("version_no", "action", "comment", "actor", "created_at")}
                          for d in case.decisions],
            "content_hash": case.decisions[-1].content_hash if submitted else None,
            "changed": submitted and case.decisions[-1].content_hash != cases.content_hash(case),
            "to_sign": cases.to_sign(s, case) if submitted else [],
            "editors": sorted(cases.editors(s, case)),
            "comments": [{k: getattr(c, k) for k in ("id", "version_no", "body", "actor", "created_at", "resolved_by")}
                         for c in case.comments]},
        "files": [{"version_no": f.version_no, "name": f.name, "sha256": f.sha256} for f in cases.stored(s, a.id)],
        "audit": {"intact": ledger.chain_intact(case.events), "events": [
            {k: getattr(e, k) for k in ("seq", "actor", "action", "payload", "created_at", "hash")}
            for e in case.events]},
    }
