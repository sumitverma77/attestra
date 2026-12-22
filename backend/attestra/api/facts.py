"""Facts, their verification, and second sources."""
from fastapi import APIRouter

from ..store import ledger, packs
from ..workflow import conflicts, proof
from .deps import Db, Draft, Maker, saved
from .models import Cited, FactDecision, NewFact, NotApplicable, Resolve

router = APIRouter()


@router.post("/appraisals/{appraisal_id}/facts", status_code=201)
def propose(a: Draft, body: NewFact, s: Db, who: Maker):
    ledger.propose(s, a, who, **body.model_dump())
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/facts/not-applicable", status_code=201)
def not_applicable(a: Draft, body: NotApplicable, s: Db, who: Maker):
    ledger.not_applicable(s, a, who, **body.model_dump())
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/facts/{version_id}/decision")
def decide(a: Draft, version_id: str, body: FactDecision, s: Db, who: Maker):
    ledger.decide(s, a, who, version_id, body.verified, body.reason)
    proof.settle(s, a)  # another value may follow from this one
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/second-sources", status_code=201)
def second_source(a: Draft, body: Cited, s: Db, who: Maker):
    conflicts.add(s, a, who, **body.model_dump())
    proof.settle(s, a)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/second-sources/{alternative_id}/resolve")
def resolve(a: Draft, alternative_id: str, body: Resolve, s: Db, who: Maker):
    conflicts.resolve(s, a, who, packs.current(s), alternative_id, body.choice, body.rationale, body.fact_id)
    return saved(s, a)
