"""Sign-in, people and the choices the screens offer."""
from typing import Annotated

from fastapi import APIRouter, Cookie, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from ..core.fields import CHOICES, OWN, RATING_SCALE
from ..core.numbers import SCALES
from ..store import auth, ledger
from .deps import Admin, Anyone, Db
from .models import ChangePassword, NewPassword, NewUser, Setup, SignIn

COOKIE = "attestra_session"
router = APIRouter()


def start(s, request, name, password):
    user, token = auth.sign_in(s, name, password)
    s.commit()
    r = JSONResponse({"name": user.name, "role": user.role})
    r.set_cookie(COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict",
                 secure=request.url.scheme == "https")
    return r


@router.get("/me")
def me(s: Db, attestra_session: Annotated[str | None, Cookie()] = None):
    user = auth.who(s, attestra_session)
    return {"needs_setup": auth.needs_setup(s), "needs_code": auth.needs_code(), "user": {"name": user.name, "role": user.role} if user else None}


@router.post("/setup", status_code=201)
def setup(body: Setup, s: Db, request: Request):
    admin = auth.setup(s, body.name, body.password, body.test_accounts, body.code)
    return start(s, request, admin.name, body.password)


@router.post("/login")
def login(body: SignIn, s: Db, request: Request):
    return start(s, request, body.name, body.password)


@router.post("/logout")
def logout(s: Db, attestra_session: Annotated[str | None, Cookie()] = None):
    auth.sign_out(s, attestra_session)
    s.commit()
    r = JSONResponse({})
    r.delete_cookie(COOKIE)
    return r


@router.get("/users")
def users(s: Db, _: Admin):
    return [{"name": u.name, "role": u.role} for u in s.scalars(select(auth.User).order_by(auth.User.name))]


@router.post("/users", status_code=201)
def add_user(body: NewUser, s: Db, who: Admin):
    auth.add_user(s, body.name, body.role, body.password)
    s.commit()
    return users(s, who)


@router.post("/users/test-accounts", status_code=201)
def add_test_accounts(body: NewPassword, s: Db, who: Admin):
    auth.add_test_accounts(s, body.password)
    s.commit()
    return users(s, who)


@router.post("/password")
def change_password(body: ChangePassword, s: Db, user: Anyone, request: Request):
    auth.sign_in(s, user.name, body.current)  # refuses, and counts, a wrong current password
    auth.set_password(s, user.name, body.password)
    return start(s, request, user.name, body.password)


@router.post("/users/{name}/password")
def reset_password(name: str, body: NewPassword, s: Db, who: Admin):
    if name == who:
        raise ledger.LedgerError("Use Change password for your own account.")
    auth.set_password(s, name, body.password)
    s.commit()
    return users(s, who)


@router.get("/meta")
def meta(_: Anyone):
    return {"scales": list(SCALES), "ratings": RATING_SCALE, "choices": CHOICES, "own": sorted(OWN), "kinds": ledger.KINDS,
            "dated_kinds": sorted(ledger.DATED_KINDS),
            "internal_kinds": sorted(ledger.INTERNAL_KINDS), "levels": ledger.CONFIDENTIALITY, "roles": auth.ROLES}
