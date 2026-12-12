"""HTTP API. The X-User header is a stand-in for login: there is no authentication yet."""
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import calc, ledger, policy, sample, working
from .fields import FIELDS, OUTLOOKS, RATING_SCALE, expected_slots, years
from .numbers import SCALES, NumberError, display


class NewAppraisal(BaseModel):
    company: str = Field(min_length=1, max_length=200, pattern=r"\S")
    latest_fy: int = Field(ge=2000, le=2100)


class NewFact(BaseModel):
    code: str
    period: str = "-"
    raw: str = Field(max_length=60)
    scale: str = "UNITS"
    base_version: int = 0
    source: str = Field("", max_length=200)
    page: int | None = Field(None, ge=1, le=100000)
    row_label: str = Field("", max_length=200)
    column_header: str = Field("", max_length=200)
    reason: str = Field("", max_length=2000)


class Decision(BaseModel):
    verified: bool
    reason: str = Field("", max_length=2000)


def analyse(s, a):
    facts = ledger.current(s, a.id)
    values = ledger.eligible(facts)
    results = calc.compute(values, a.latest_fy)
    checks = policy.evaluate(values, results, a.latest_fy)
    return facts, results, checks, policy.headline(checks)


def _fact(v):
    f = FIELDS[v.code]
    return {k: getattr(v, k) for k in ("id", "version_no", "status", "raw", "scale", "source", "page", "row_label",
                                       "column_header", "reason", "actor", "created_at")} | {
        "display": display(Decimal(v.number), f.unit) if v.number is not None else v.raw,
        "missing_citation": ledger.missing_citation(v)}


def view(s, a) -> dict:
    facts, results, checks, head = analyse(s, a)
    events = ledger.audit_events(s, a.id)
    warnings = []
    low, high = facts.get(("PRICE.LOWER", "-")), facts.get(("PRICE.UPPER", "-"))
    if low and high and Decimal(low.number) > Decimal(high.number):
        warnings.append("The lower price is above the upper price.")
    return {
        "id": a.id, "company": a.company, "is_sample": a.is_sample, "years": years(a.latest_fy),
        "facts": [{"code": c, "period": p, "label": FIELDS[c].label, "section": FIELDS[c].section,
                   "unit": FIELDS[c].unit, "current": _fact(facts[(c, p)]) if (c, p) in facts else None}
                  for c, p in expected_slots(a.latest_fy)],
        "results": [{"code": r.code, "label": calc.BY_CODE[r.code].label, "note": calc.BY_CODE[r.code].note,
                     "expr": calc.BY_CODE[r.code].expr, "scope": calc.BY_CODE[r.code].scope, "period": r.period,
                     "case": r.case, "status": r.status, "detail": r.detail, "inputs": r.inputs,
                     "display": display(r.value, calc.BY_CODE[r.code].unit) if r.value is not None else None}
                    for r in results.values()],
        "checks": [vars(c) | {"clause": policy.PACK["rules"][c.rule_id]["clause"]} for c in checks],
        "policy": head | {"pack": f"{policy.PACK['name']} {policy.PACK['version']}", "source": policy.PACK["source"]},
        "audit": {"intact": ledger.chain_intact(events), "events": [
            {k: getattr(e, k) for k in ("seq", "actor", "action", "payload", "created_at", "hash")} for e in events]},
        "warnings": warnings,
    }


def create_app(database_url: str | None = None) -> FastAPI:
    app = FastAPI(title="Attestra")
    engine = ledger.make_engine(database_url)

    def session():
        with Session(engine) as s:
            yield s

    def user(x_user: Annotated[str, Header(min_length=1, max_length=80)]):
        return x_user

    Db, User = Annotated[Session, Depends(session)], Annotated[str, Depends(user)]

    def load(appraisal_id: str, s: Db):
        a = s.get(ledger.Appraisal, appraisal_id)
        if not a:
            raise HTTPException(404, "No such appraisal.")
        return a

    Loaded = Annotated[ledger.Appraisal, Depends(load)]

    @app.exception_handler(ledger.LedgerError)
    @app.exception_handler(NumberError)
    def rule_broken(_: Request, e: ValueError):
        return JSONResponse({"detail": str(e)}, 409 if isinstance(e, ledger.StaleVersion) else 422)

    @app.exception_handler(IntegrityError)
    def raced(_: Request, e: IntegrityError):
        return JSONResponse({"detail": "Someone else changed this at the same time. Reload and try again."}, 409)

    @app.get("/api/meta")
    def meta():
        return {"scales": list(SCALES), "ratings": RATING_SCALE, "outlooks": OUTLOOKS}

    @app.get("/api/appraisals")
    def index(s: Db):
        return [{"id": a.id, "company": a.company, "is_sample": a.is_sample, "latest_fy": a.latest_fy,
                 "created_at": a.created_at}
                for a in s.scalars(select(ledger.Appraisal).order_by(ledger.Appraisal.created_at.desc()))]

    @app.post("/api/appraisals", status_code=201)
    def create(body: NewAppraisal, s: Db, who: User):
        a = ledger.create_appraisal(s, body.company.strip(), body.latest_fy, who)
        s.commit()
        return view(s, a)

    @app.post("/api/sample", status_code=201)
    def create_sample(s: Db, who: User):
        a = sample.load(s, who)
        s.commit()
        return view(s, a)

    @app.get("/api/appraisals/{appraisal_id}")
    def show(a: Loaded, s: Db):
        return view(s, a)

    @app.post("/api/appraisals/{appraisal_id}/facts", status_code=201)
    def propose(a: Loaded, body: NewFact, s: Db, who: User):
        ledger.propose(s, a, who, **body.model_dump())
        s.commit()
        return view(s, a)

    @app.post("/api/appraisals/{appraisal_id}/facts/{version_id}/decision")
    def decide(a: Loaded, version_id: str, body: Decision, s: Db, who: User):
        ledger.decide(s, a, who, version_id, body.verified, body.reason)
        s.commit()
        return view(s, a)

    @app.get("/api/appraisals/{appraisal_id}/working.xlsx")
    def download(a: Loaded, s: Db):
        data = working.build(a, *analyse(s, a), ledger.audit_events(s, a.id)[-1].hash)
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="IPO_Working_DRAFT.xlsx"'})

    ui = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True))
    return app
