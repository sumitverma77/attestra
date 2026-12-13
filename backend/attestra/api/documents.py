"""Uploading, reading and searching documents."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from ..ai import claude
from ..documents import finder, pages, suggest
from ..store import ledger
from ..workflow import cases
from .deps import Db, Draft, Loaded, Maker, saved, upload
from .models import PickRequest

router = APIRouter()


@router.post("/appraisals/{appraisal_id}/documents", status_code=201)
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
DOC = "/appraisals/{appraisal_id}/documents/{document_id}"


@router.get(DOC + "/search")
def search(doc: Doc, s: Db, q: Annotated[str, Query(max_length=200)]):
    return ledger.open_document(s, doc).search(q)


@router.get(DOC + "/pages/{number}")
def words(doc: Doc, s: Db, number: int):
    return [[round(v, 5) for v in w[:4]] for w in ledger.page_words(s, doc, number)]


@router.get(DOC + "/pages/{number}/image")
def image(doc: Doc, s: Db, number: int):
    return Response(ledger.open_document(s, doc).png(number), media_type="image/png",
                    headers={"Cache-Control": "private, no-store"})


@router.post(DOC + "/pages/{number}/pick")
def pick(doc: Doc, s: Db, number: int, body: PickRequest):
    return pages.pick(ledger.page_words(s, doc, number), body.box)


@router.post(DOC + "/pages/{number}/ocr")
def ocr(a: Draft, doc: Doc, s: Db, who: Maker, number: int):
    ledger.read_scan(s, a, who, doc, number)
    return saved(s, a)


@router.post(DOC + "/extract")
def extract(a: Draft, doc: Doc, s: Db, who: Maker):
    requests = claude.gather(s, a, doc)
    s.commit()  # nothing stays open while the AI service works
    found = claude.search(requests)
    cases.require_draft(s, a)
    summary = suggest.store(s, a, who, doc, found, f"AI ({claude.model()})")
    return {"summary": summary, "appraisal": saved(s, a)}


@router.post(DOC + "/find")
def find_in_tables(a: Draft, doc: Doc, s: Db, who: Maker):
    found, notes = finder.find(s, a, doc)
    summary = suggest.store(s, a, who, doc, found, finder.NAME, internal=doc.kind == "Exposure summary")
    return {"summary": summary | {"skipped": summary["skipped"] + notes}, "appraisal": saved(s, a)}
