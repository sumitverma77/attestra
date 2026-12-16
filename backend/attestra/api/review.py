"""Maker-checker: submit, confirm, return, approve and reopen."""
from typing import Annotated

from fastapi import APIRouter, Depends

from ..workflow import cases, compare
from .deps import Checker, Db, Draft, Loaded, Maker, Reader, saved, upload
from .models import Approve, Remark, Sign

router = APIRouter()


@router.post("/appraisals/{appraisal_id}/submit")
def submit(a: Loaded, body: Remark, s: Db, who: Maker):
    cases.submit(s, a, who, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/return")
def send_back(a: Loaded, body: Remark, s: Db, who: Checker):
    cases.send_back(s, a, who, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/confirm")
def confirm(a: Loaded, body: Sign, s: Db, who: Checker):
    cases.sign(s, a, who, body.subject, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/approve")
def approve(a: Loaded, body: Approve, s: Db, who: Checker):
    cases.approve(s, a, who, body.content_hash, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/reopen")
def reopen(a: Loaded, body: Remark, s: Db, who: Checker):
    cases.reopen(s, a, who, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/comments", status_code=201)
def comment(a: Loaded, body: Remark, s: Db, who: Checker):
    cases.add_comment(s, a, who, body.text)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/comments/{comment_id}/settle")
def settle(a: Draft, comment_id: str, s: Db, who: Maker):
    cases.settle_comment(s, a, who, comment_id)
    return saved(s, a)


@router.post("/appraisals/{appraisal_id}/compare")
def compare_working(a: Loaded, data: Annotated[bytes, Depends(upload)], s: Db, who: Reader, filename: str = "working.xlsx"):
    """Attestra's figures next to the bank's validated working, for a person to review. The file is not kept."""
    out = compare.compare(s, cases.load(s, a), who, filename, data)
    s.commit()
    return out
