"""HTTP API. Sign-in uses an HttpOnly cookie, and every route that writes names the role it needs."""
import json
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import ai, auth, calc, conflicts, finder, ledger, note, packs, pages, sample, scenario, suggest, templates, workflow
from .fields import CHOICES, FIELDS, OWN, PEERS, RATING_SCALE, expected_slots, years
from .numbers import SCALES, NumberError, display

MAX_UPLOAD = 80 * 1024 * 1024
COOKIE = "attestra_session"
TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
Box = Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]
Text = Annotated[str, Field(max_length=2000)]


async def upload(request: Request) -> bytes:
    """The raw request body, refused as soon as it passes the limit."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"The file is larger than {MAX_UPLOAD // 1024 // 1024} MB.")
    return bytes(data)


class SignIn(BaseModel):
    name: str = Field(max_length=80)
    password: str = Field(max_length=200)


class Setup(SignIn):
    test_accounts: bool = False
    code: str = Field("", max_length=200)


class NewUser(SignIn):
    role: str


class NewPassword(BaseModel):
    password: str = Field(max_length=200)


class ChangePassword(NewPassword):
    current: str = Field(max_length=200)


class NewAppraisal(BaseModel):
    company: str = Field(min_length=1, max_length=200, pattern=r"\S")
    latest_fy: int = Field(ge=2000, le=2100)


class Cited(BaseModel):
    code: str
    period: str = "-"
    raw: str = Field(max_length=200)
    scale: str = "UNITS"
    source: str = Field("", max_length=200)
    page: int | None = Field(None, ge=1, le=100000)
    row_label: str = Field("", max_length=200)
    column_header: str = Field("", max_length=200)
    document_id: str | None = None
    box: Box | None = None


class NewFact(Cited):
    base_version: int = 0
    reason: Text = ""


class NotApplicable(BaseModel):
    code: str
    period: str = "-"
    base_version: int = 0
    reason: Text = ""


class PickRequest(BaseModel):
    box: Box


class FactDecision(BaseModel):
    verified: bool
    reason: Text = ""


class Resolve(BaseModel):
    choice: str
    rationale: Text
    fact_id: str


class NoteText(BaseModel):
    body: str = Field(max_length=10000)
    base_version: int = 0


class Remark(BaseModel):
    text: Text = ""


class Sign(Remark):
    subject: str


class Approve(Remark):
    content_hash: str


class ScenarioInput(BaseModel):
    amount_crore: str = Field(max_length=30)
    price: str = Field(max_length=30)
    subscription: str = Field(max_length=30)


class NewPack(BaseModel):
    rules: dict[str, dict]
    reason: Text


def _fact(v, case):
    f, e = FIELDS[v.code], case.evidence.get(v.id)
    warning = (pages.header_warning(v.column_header, v.period) or pages.basis_warning(v.column_header)) if f.yearly and v.column_header else None
    return {k: getattr(v, k) for k in ("id", "version_no", "status", "raw", "scale", "source", "page", "row_label",
                                       "column_header", "reason", "actor", "created_at")} | {
        "display": display(Decimal(v.number), f.unit) if v.number is not None else v.raw or "Not applicable",
        "number": float(v.number) if v.number is not None else None,
        "confidence": workflow.confidence(case, v),
        "missing_citation": ledger.missing_citation(v), "warning": warning,
        "scanned": bool(e and (e.document_id, v.page) in case.scanned),
        "evidence": {"document_id": e.document_id, "box": json.loads(e.box) if e.box else None} if e else None}


def _slots(case) -> list[tuple[str, str, bool]]:
    """Every field to show. The peer table has one spare column, which does not count as missing."""
    used = {p for _, p in case.facts}
    spare = next((p for p in PEERS if p not in used), None)
    return [(c, p, p == spare) for c, p in expected_slots(case.a.latest_fy) if p not in PEERS or p in used or p == spare]


def summary(case) -> dict:
    """What the appraisal list shows about progress."""
    done = [v for v in case.facts.values() if v.status in {"VERIFIED", "NOT_APPLICABLE"}]
    return {"settled": len(done), "total": sum(not spare for *_, spare in _slots(case)),
            "blocking": sum(e["blocks"] for e in workflow.exceptions(case)),
            "passed": sum(c.status == "PASS" for c in case.checks), "checks": len(case.checks),
            "failed": sum(c.status == "FAIL" for c in case.checks), "version_no": case.version_no}


SUMMARISED = 50  # older appraisals are listed without progress, to keep the list quick


def view(s, a) -> dict:
    case = workflow.load(s, a)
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
        "exceptions": workflow.exceptions(case),
        "note": note.as_json(case),
        "review": {
            "decisions": [{k: getattr(d, k) for k in ("version_no", "action", "comment", "actor", "created_at")}
                          for d in case.decisions],
            "content_hash": case.decisions[-1].content_hash if submitted else None,
            "changed": submitted and case.decisions[-1].content_hash != workflow.content_hash(case),
            "to_sign": workflow.to_sign(s, case) if submitted else [],
            "editors": sorted(workflow.editors(s, case)),
            "comments": [{k: getattr(c, k) for k in ("id", "version_no", "body", "actor", "created_at", "resolved_by")}
                         for c in case.comments]},
        "files": [{"version_no": f.version_no, "name": f.name, "sha256": f.sha256} for f in workflow.stored(s, a.id)],
        "audit": {"intact": ledger.chain_intact(case.events), "events": [
            {k: getattr(e, k) for k in ("seq", "actor", "action", "payload", "created_at", "hash")}
            for e in case.events]},
    }


def create_app(database_url: str | None = None) -> FastAPI:
    app = FastAPI(title="Attestra", docs_url=None, redoc_url=None, openapi_url=None)
    engine = ledger.make_engine(database_url)

    def session():
        with Session(engine) as s:
            yield s

    Db = Annotated[Session, Depends(session)]

    def signed_in(s: Db, attestra_session: Annotated[str | None, Cookie()] = None) -> auth.User:
        user = auth.who(s, attestra_session)
        if not user:
            raise HTTPException(401, "Sign in first.")
        return user

    def role(*allowed):
        def check(user: Annotated[auth.User, Depends(signed_in)]) -> str:
            if user.role not in allowed:
                raise HTTPException(403, f"This needs the {' or '.join(r.lower() for r in allowed)} role.")
            return user.name
        return Annotated[str, Depends(check)]

    Anyone = Annotated[auth.User, Depends(signed_in)]
    Maker, Checker, Compliance, Admin = (role(r) for r in ("MAKER", "CHECKER", "COMPLIANCE", "ADMIN"))
    Reader = role("MAKER", "CHECKER", "COMPLIANCE", "ADMIN")

    def find(appraisal_id: str, s: Db, _: Reader):
        a = s.get(ledger.Appraisal, appraisal_id)
        if not a:
            raise HTTPException(404, "No such appraisal.")
        return a

    Loaded = Annotated[ledger.Appraisal, Depends(find)]

    def draft(a: Loaded, s: Db):
        workflow.require_draft(s, a)
        return a

    Draft = Annotated[ledger.Appraisal, Depends(draft)]

    def saved(s, a):
        s.commit()
        return view(s, a)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        """Other sites, and other apps on this machine, may not act through the user's cookie."""
        site = request.headers.get("sec-fetch-site", "none")
        if request.method not in {"GET", "HEAD"} and site not in {"same-origin", "none"}:
            return JSONResponse({"detail": "This request came from another site."}, 403)
        return await call_next(request)

    @app.exception_handler(ledger.LedgerError)
    @app.exception_handler(NumberError)
    @app.exception_handler(pages.PageError)
    def rule_broken(_: Request, e: ValueError):
        status = 409 if isinstance(e, ledger.StaleVersion) else 503 if isinstance(e, ai.AiError) else 422
        return JSONResponse({"detail": str(e)}, status)

    @app.exception_handler(IntegrityError)
    def raced(_: Request, e: IntegrityError):
        return JSONResponse({"detail": "Someone else changed this at the same time. Reload and try again."}, 409)

    # Accounts

    def start(s, request, name, password):
        user, token = auth.sign_in(s, name, password)
        s.commit()
        r = JSONResponse({"name": user.name, "role": user.role})
        r.set_cookie(COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict",
                     secure=request.url.scheme == "https")
        return r

    @app.get("/api/me")
    def me(s: Db, attestra_session: Annotated[str | None, Cookie()] = None):
        user = auth.who(s, attestra_session)
        return {"needs_setup": auth.needs_setup(s), "needs_code": auth.needs_code(), "user": {"name": user.name, "role": user.role} if user else None}

    @app.post("/api/setup", status_code=201)
    def setup(body: Setup, s: Db, request: Request):
        admin = auth.setup(s, body.name, body.password, body.test_accounts, body.code)
        return start(s, request, admin.name, body.password)

    @app.post("/api/login")
    def login(body: SignIn, s: Db, request: Request):
        return start(s, request, body.name, body.password)

    @app.post("/api/logout")
    def logout(s: Db, attestra_session: Annotated[str | None, Cookie()] = None):
        auth.sign_out(s, attestra_session)
        s.commit()
        r = JSONResponse({})
        r.delete_cookie(COOKIE)
        return r

    @app.get("/api/users")
    def users(s: Db, _: Admin):
        return [{"name": u.name, "role": u.role} for u in s.scalars(select(auth.User).order_by(auth.User.name))]

    @app.post("/api/users", status_code=201)
    def add_user(body: NewUser, s: Db, who: Admin):
        auth.add_user(s, body.name, body.role, body.password)
        s.commit()
        return users(s, who)

    @app.post("/api/users/test-accounts", status_code=201)
    def add_test_accounts(body: NewPassword, s: Db, who: Admin):
        auth.add_test_accounts(s, body.password)
        s.commit()
        return users(s, who)

    @app.post("/api/password")
    def change_password(body: ChangePassword, s: Db, user: Anyone, request: Request):
        auth.sign_in(s, user.name, body.current)  # refuses, and counts, a wrong current password
        auth.set_password(s, user.name, body.password)
        return start(s, request, user.name, body.password)

    @app.post("/api/users/{name}/password")
    def reset_password(name: str, body: NewPassword, s: Db, who: Admin):
        if name == who:
            raise ledger.LedgerError("Use Change password for your own account.")
        auth.set_password(s, name, body.password)
        s.commit()
        return users(s, who)

    @app.get("/api/meta")
    def meta(_: Anyone):
        return {"scales": list(SCALES), "ratings": RATING_SCALE, "choices": CHOICES, "own": sorted(OWN), "kinds": ledger.KINDS,
                "dated_kinds": sorted(ledger.DATED_KINDS),
                "internal_kinds": sorted(ledger.INTERNAL_KINDS), "levels": ledger.CONFIDENTIALITY, "roles": auth.ROLES}

    # Policy versions

    @app.get("/api/policy")
    def policy_versions(s: Db, _: Reader):
        return {"current": packs.current(s), "versions": packs.history(s)}

    @app.post("/api/policy", status_code=201)
    def propose_policy(body: NewPack, s: Db, who: Compliance):
        packs.propose(s, who, body.rules, body.reason)
        s.commit()
        return policy_versions(s, who)

    @app.post("/api/policy/{pack_id}/approve")
    def approve_policy(pack_id: str, s: Db, who: Compliance):
        packs.approve(s, who, pack_id)
        s.commit()
        return policy_versions(s, who)

    # Output templates

    def office(data, kind, stem):
        ext = templates.KINDS[kind][1]
        return Response(data, media_type=TYPES[ext], headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'})

    @app.get("/api/templates")
    def template_versions(s: Db, _: Reader):
        return templates.as_json(s)

    @app.post("/api/templates", status_code=201)
    def propose_template(s: Db, who: Compliance, data: Annotated[bytes, Depends(upload)], kind: str,
                         filename: Annotated[str, Query(min_length=1, max_length=200)],
                         reason: Annotated[str, Query(max_length=2000)]):
        templates.propose(s, who, kind, filename, data, reason)
        s.commit()
        return templates.as_json(s)

    @app.get("/api/templates/starter/{kind}")
    def starter_template(kind: str, _: Reader):
        return office(templates.starter(kind), kind, f"Starter_{kind.title()}")

    @app.post("/api/templates/{template_id}/approve")
    def approve_template(template_id: str, s: Db, who: Compliance):
        templates.approve(s, who, template_id)
        s.commit()
        return templates.as_json(s)

    @app.post("/api/templates/{template_id}/stop")
    def stop_template(template_id: str, s: Db, who: Compliance):
        templates.stop(s, who, template_id)
        s.commit()
        return templates.as_json(s)

    @app.get("/api/templates/{template_id}/file")
    def template_file(template_id: str, s: Db, _: Reader):
        t = templates.find(s, template_id)
        return office(t.content, t.kind, f"Template_{t.kind.title()}_v{t.number}")

    @app.get("/api/templates/{template_id}/preview")
    def preview_template(template_id: str, appraisal: str, s: Db, who: Reader):
        t = templates.find(s, template_id)
        return office(workflow.preview(workflow.load(s, find(appraisal, s, who)), t), t.kind,
                      f"Preview_{t.kind.title()}_v{t.number}")

    # Appraisals

    @app.get("/api/appraisals")
    def index(s: Db, user: Anyone):
        out = []
        for a in s.scalars(select(ledger.Appraisal).order_by(ledger.Appraisal.created_at.desc())):
            approved = any(d.action == "APPROVED" for d in workflow.decisions(s, a.id))
            if user.role != "VIEWER" or approved:
                out.append({"id": a.id, "company": a.company, "is_sample": a.is_sample, "latest_fy": a.latest_fy,
                            "created_at": a.created_at, "state": workflow.load_state(s, a), "approved": approved}
                           | (summary(workflow.load(s, a)) if user.role != "VIEWER" and len(out) < SUMMARISED else {}))
        return out

    @app.post("/api/appraisals", status_code=201)
    def create(body: NewAppraisal, s: Db, who: Maker):
        return saved(s, ledger.create_appraisal(s, body.company.strip(), body.latest_fy, who))

    @app.post("/api/sample", status_code=201)
    def create_sample(s: Db, who: Maker):
        return saved(s, sample.load(s, who))

    @app.get("/api/appraisals/{appraisal_id}")
    def show(a: Loaded, s: Db):
        return view(s, a)

    @app.get("/api/appraisals/{appraisal_id}/files/{name}")
    def download(appraisal_id: str, name: str, s: Db, user: Anyone, version: int | None = None):
        """Approved files come from storage. Drafts are built on request. Viewers get approved notes only."""
        viewer = user.role == "VIEWER"
        if viewer and name != "IC_Note.docx":
            raise HTTPException(403, "Viewers can open approved notes only.")
        a = find(appraisal_id, s, user.name)
        kept = [f for f in workflow.stored(s, a.id) if f.name == name and version in (None, f.version_no)]
        if kept and (viewer or version or workflow.load_state(s, a) == "APPROVED"):
            data, label = kept[-1].content, f"v{kept[-1].version_no}"
        elif viewer or version:
            raise HTTPException(404, "There is no approved file.")
        else:
            case = workflow.load(s, a)
            data, label = workflow.files(case).get(name), f"v{case.version_no}_DRAFT"
            if data is None:
                raise HTTPException(404, "No such file.")
        stem, ext = name.rsplit(".", 1)
        return Response(data, media_type=TYPES[ext],
                        headers={"Content-Disposition": f'attachment; filename="{stem}_{label}.{ext}"'})

    # Documents

    @app.post("/api/appraisals/{appraisal_id}/documents", status_code=201)
    def add_document(a: Draft, s: Db, who: Maker, data: Annotated[bytes, Depends(upload)],
                     filename: Annotated[str, Query(min_length=1, max_length=200)], kind: str,
                     as_of: Annotated[str | None, Query(max_length=40)] = None,
                     owner: Annotated[str, Query(max_length=200)] = "",
                     edition: Annotated[str, Query(max_length=100)] = "", level: str | None = None):
        ledger.add_document(s, a, who, filename, kind, data, as_of, owner, edition, level)
        return saved(s, a)

    def document(a: Loaded, document_id: str, s: Db):
        return ledger.find_document(s, a, document_id)

    Doc = Annotated[ledger.Document, Depends(document)]
    DOC = "/api/appraisals/{appraisal_id}/documents/{document_id}"

    @app.get(DOC + "/search")
    def search(doc: Doc, s: Db, q: Annotated[str, Query(max_length=200)]):
        return ledger.open_document(s, doc).search(q)

    @app.get(DOC + "/pages/{number}")
    def words(doc: Doc, s: Db, number: int):
        return [[round(v, 5) for v in w[:4]] for w in ledger.page_words(s, doc, number)]

    @app.get(DOC + "/pages/{number}/image")
    def image(doc: Doc, s: Db, number: int):
        return Response(ledger.open_document(s, doc).png(number), media_type="image/png",
                        headers={"Cache-Control": "private, no-store"})

    @app.post(DOC + "/pages/{number}/pick")
    def pick(doc: Doc, s: Db, number: int, body: PickRequest):
        return pages.pick(ledger.page_words(s, doc, number), body.box)

    @app.post(DOC + "/pages/{number}/ocr")
    def ocr(a: Draft, doc: Doc, s: Db, who: Maker, number: int):
        ledger.read_scan(s, a, who, doc, number)
        return saved(s, a)

    @app.post(DOC + "/extract")
    def extract(a: Draft, doc: Doc, s: Db, who: Maker):
        requests = ai.gather(s, a, doc)
        s.commit()  # nothing stays open while the AI service works
        found = ai.search(requests)
        workflow.require_draft(s, a)
        summary = suggest.store(s, a, who, doc, found, f"AI ({ai.model()})")
        return {"summary": summary, "appraisal": saved(s, a)}

    @app.post(DOC + "/find")
    def find_in_tables(a: Draft, doc: Doc, s: Db, who: Maker):
        found, notes = finder.find(s, a, doc)
        summary = suggest.store(s, a, who, doc, found, finder.NAME, internal=doc.kind == "Exposure summary")
        return {"summary": summary | {"skipped": summary["skipped"] + notes}, "appraisal": saved(s, a)}

    # Facts and conflicts

    @app.post("/api/appraisals/{appraisal_id}/facts", status_code=201)
    def propose(a: Draft, body: NewFact, s: Db, who: Maker):
        ledger.propose(s, a, who, **body.model_dump())
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/facts/not-applicable", status_code=201)
    def not_applicable(a: Draft, body: NotApplicable, s: Db, who: Maker):
        ledger.not_applicable(s, a, who, **body.model_dump())
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/facts/{version_id}/decision")
    def decide(a: Draft, version_id: str, body: FactDecision, s: Db, who: Maker):
        ledger.decide(s, a, who, version_id, body.verified, body.reason)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/second-sources", status_code=201)
    def second_source(a: Draft, body: Cited, s: Db, who: Maker):
        conflicts.add(s, a, who, **body.model_dump())
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/second-sources/{alternative_id}/resolve")
    def resolve(a: Draft, alternative_id: str, body: Resolve, s: Db, who: Maker):
        conflicts.resolve(s, a, who, packs.current(s), alternative_id, body.choice, body.rationale, body.fact_id)
        return saved(s, a)

    # Note and scenarios

    @app.post("/api/appraisals/{appraisal_id}/note/{section}")
    def save_note(a: Draft, section: str, body: NoteText, s: Db, who: Maker):
        note.save(s, workflow.load(s, a), who, section, body.body, base_version=body.base_version)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/note/{section}/draft")
    def draft_note(a: Draft, section: str, s: Db, who: Maker):
        case = workflow.load(s, a)
        base = case.notes[section].version_no if section in case.notes else 0
        request = ai.draft_request(case, section)
        s.commit()
        text = ai.draft(request, a.latest_fy)
        workflow.require_draft(s, a)
        note.save(s, workflow.load(s, a), who, section, text, origin="AI", base_version=base)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/scenario")
    def run_scenario(a: Loaded, body: ScenarioInput, s: Db):
        return scenario.run(workflow.load(s, a), body.amount_crore, body.price, body.subscription)

    # Review

    @app.post("/api/appraisals/{appraisal_id}/submit")
    def submit(a: Loaded, body: Remark, s: Db, who: Maker):
        workflow.submit(s, a, who, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/return")
    def send_back(a: Loaded, body: Remark, s: Db, who: Checker):
        workflow.send_back(s, a, who, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/confirm")
    def confirm(a: Loaded, body: Sign, s: Db, who: Checker):
        workflow.sign(s, a, who, body.subject, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/approve")
    def approve(a: Loaded, body: Approve, s: Db, who: Checker):
        workflow.approve(s, a, who, body.content_hash, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/reopen")
    def reopen(a: Loaded, body: Remark, s: Db, who: Checker):
        workflow.reopen(s, a, who, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/comments", status_code=201)
    def comment(a: Loaded, body: Remark, s: Db, who: Checker):
        workflow.add_comment(s, a, who, body.text)
        return saved(s, a)

    @app.post("/api/appraisals/{appraisal_id}/comments/{comment_id}/settle")
    def settle(a: Draft, comment_id: str, s: Db, who: Maker):
        workflow.settle_comment(s, a, who, comment_id)
        return saved(s, a)

    ui = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True))
    return app
