"""Shared by every route: the database session, who is signed in, and what their role allows."""
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..store import auth, ledger
from ..workflow import cases
from .views import view

MAX_UPLOAD = 80 * 1024 * 1024


async def upload(request: Request) -> bytes:
    """The raw request body, refused as soon as it passes the limit."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"The file is larger than {MAX_UPLOAD // 1024 // 1024} MB.")
    return bytes(data)


def session(request: Request):
    with Session(request.app.state.engine) as s:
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
    cases.require_draft(s, a)
    return a


Draft = Annotated[ledger.Appraisal, Depends(draft)]


def saved(s, a):
    s.commit()
    return view(s, a)
