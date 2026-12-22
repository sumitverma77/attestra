"""Business, strategies and risks: picking, short versions and verification."""
from fastapi import APIRouter

from ..ai import claude
from ..store import ledger, passages
from ..store.ledger import LedgerError
from ..workflow import cases
from .deps import Db, Draft, Maker, saved
from .models import NewPassage, PassageDecision, PassageDraft

router = APIRouter()


@router.post("/appraisals/{appraisal_id}/passages", status_code=201)
def add(a: Draft, body: NewPassage, s: Db, who: Maker):
    passages.add(s, a, who, **body.model_dump())
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/passages/{passage_id}")
def save(a: Draft, passage_id: str, body: PassageDecision, s: Db, who: Maker):
    passages.save(s, a, who, passage_id, **body.model_dump())
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/passages/{passage_id}/draft")
def draft(a: Draft, passage_id: str, body: PassageDraft, s: Db, who: Maker):
    """A short version by the AI, from the exact text alone. It stays unverified until a person accepts it."""
    item = passages.find(s, a, passage_id)
    doc = ledger.find_document(s, a, item.passage.document_id)
    if ledger.confidentiality(doc, s.get(ledger.DocumentMeta, doc.id)) != "PUBLIC":
        raise LedgerError("Internal documents are not sent to an AI service.")
    exact = item.passage.text
    s.commit()  # nothing stays open while the AI service works
    text = claude.shorten(exact)
    cases.require_draft(s, a)
    passages.save(s, a, who, passage_id, "PROPOSED", text, body.base_version, origin="AI")
    return saved(s, a)
