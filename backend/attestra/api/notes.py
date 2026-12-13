"""The note text and what-if scenarios."""
from fastapi import APIRouter

from ..ai import claude
from ..outputs import note
from ..workflow import cases, scenario
from .deps import Db, Draft, Loaded, Maker, saved
from .models import NoteText, ScenarioInput

router = APIRouter()


@router.post("/appraisals/{appraisal_id}/note/{section}")
def save_note(a: Draft, section: str, body: NoteText, s: Db, who: Maker):
    note.save(s, cases.load(s, a), who, section, body.body, base_version=body.base_version)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/note/{section}/draft")
def draft_note(a: Draft, section: str, s: Db, who: Maker):
    case = cases.load(s, a)
    base = case.notes[section].version_no if section in case.notes else 0
    request = claude.draft_request(case, section)
    s.commit()
    text = claude.draft(request, a.latest_fy)
    cases.require_draft(s, a)
    note.save(s, cases.load(s, a), who, section, text, origin="AI", base_version=base)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/scenario")
def run_scenario(a: Loaded, body: ScenarioInput, s: Db):
    return scenario.run(cases.load(s, a), body.amount_crore, body.price, body.subscription)
