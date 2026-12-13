"""The bank's own Word and Excel layouts."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ..outputs import templates
from ..workflow import cases
from .deps import Compliance, Db, Reader, find, upload
from .files import office

router = APIRouter()


def named(data: bytes, kind: str, stem: str):
    return office(data, f"{stem}.{templates.KINDS[kind][1]}")


@router.get("/templates")
def template_versions(s: Db, _: Reader):
    return templates.as_json(s)


@router.post("/templates", status_code=201)
def propose_template(s: Db, who: Compliance, data: Annotated[bytes, Depends(upload)], kind: str,
                     filename: Annotated[str, Query(min_length=1, max_length=200)],
                     reason: Annotated[str, Query(max_length=2000)]):
    templates.propose(s, who, kind, filename, data, reason)
    s.commit()
    return templates.as_json(s)


@router.get("/templates/starter/{kind}")
def starter_template(kind: str, _: Reader):
    return named(templates.starter(kind), kind, f"Starter_{kind.title()}")


@router.post("/templates/{template_id}/approve")
def approve_template(template_id: str, s: Db, who: Compliance):
    templates.approve(s, who, template_id)
    s.commit()
    return templates.as_json(s)


@router.post("/templates/{template_id}/stop")
def stop_template(template_id: str, s: Db, who: Compliance):
    templates.stop(s, who, template_id)
    s.commit()
    return templates.as_json(s)


@router.get("/templates/{template_id}/file")
def template_file(template_id: str, s: Db, _: Reader):
    t = templates.find(s, template_id)
    return named(t.content, t.kind, f"Template_{t.kind.title()}_v{t.number}")


@router.get("/templates/{template_id}/preview")
def preview_template(template_id: str, appraisal: str, s: Db, who: Reader):
    t = templates.find(s, template_id)
    return named(cases.preview(cases.load(s, find(appraisal, s, who)), t), t.kind,
                  f"Preview_{t.kind.title()}_v{t.number}")
