"""The list of appraisals, one appraisal, and its output files."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..store import ledger
from ..workflow import cases, sample
from .deps import Anyone, Db, Loaded, Maker, find, saved
from .files import office
from .models import NewAppraisal
from .views import SUMMARISED, summary, view

router = APIRouter()


@router.get("/appraisals")
def index(s: Db, user: Anyone):
    out = []
    for a in s.scalars(select(ledger.Appraisal).order_by(ledger.Appraisal.created_at.desc())):
        approved = any(d.action == "APPROVED" for d in cases.decisions(s, a.id))
        if user.role != "VIEWER" or approved:
            out.append({"id": a.id, "company": a.company, "is_sample": a.is_sample, "latest_fy": a.latest_fy,
                        "created_at": a.created_at, "state": cases.load_state(s, a), "approved": approved}
                       | (summary(cases.load(s, a)) if user.role != "VIEWER" and len(out) < SUMMARISED else {}))
    return out


@router.post("/appraisals", status_code=201)
def create(body: NewAppraisal, s: Db, who: Maker):
    a = ledger.create_appraisal(s, body.company.strip(), body.latest_fy, who)
    ledger.carry_bank_figures(s, a, who)
    return saved(s, a)


@router.post("/sample", status_code=201)
def create_sample(s: Db, who: Maker):
    return saved(s, sample.load(s, who))


@router.get("/appraisals/{appraisal_id}")
def show(a: Loaded, s: Db):
    return view(s, a)


@router.get("/appraisals/{appraisal_id}/files/{name}")
def download(appraisal_id: str, name: str, s: Db, user: Anyone, version: int | None = None):
    """Approved files come from storage. Drafts are built on request. Viewers get approved notes only."""
    viewer = user.role == "VIEWER"
    if viewer and name != "IC_Note.docx":
        raise HTTPException(403, "Viewers can open approved notes only.")
    a = find(appraisal_id, s, user.name)
    kept = [f for f in cases.stored(s, a.id) if f.name == name and version in (None, f.version_no)]
    if kept and (viewer or version or cases.load_state(s, a) == "APPROVED"):
        data, label = kept[-1].content, f"v{kept[-1].version_no}"
    elif viewer or version:
        raise HTTPException(404, "There is no approved file.")
    else:
        case = cases.load(s, a)
        data, label = cases.files(case).get(name), f"v{case.version_no}_DRAFT"
        if data is None:
            raise HTTPException(404, "No such file.")
    stem, ext = name.rsplit(".", 1)
    return office(data, f"{stem}_{label}.{ext}")
