"""Accounts, passwords and sign-in sessions."""
import hashlib
import hmac
import os
import secrets
import time

from sqlalchemy import Float, String, delete, func, select
from sqlalchemy.orm import Mapped, mapped_column

from .ledger import Base, LedgerError, now

ROLES = ["MAKER", "CHECKER", "COMPLIANCE", "VIEWER", "ADMIN"]
TEST_ACCOUNTS = {"maker": "MAKER", "checker": "CHECKER", "compliance1": "COMPLIANCE", "compliance2": "COMPLIANCE",
                 "viewer": "VIEWER"}
SESSION_SECONDS = 12 * 3600
MAX_FAILURES, LOCK_SECONDS = 5, 300
_failures: dict[str, list[float]] = {}


class User(Base):
    __tablename__ = "app_user"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    role: Mapped[str] = mapped_column(String(12))
    password: Mapped[str] = mapped_column(String(200))  # salt$scrypt hash
    created_at: Mapped[str] = mapped_column(String(40))


class Login(Base):
    __tablename__ = "login_session"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    expires: Mapped[float] = mapped_column(Float)


def _scrypt(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _hashed(password: str) -> str:
    if len(password) < 8:
        raise LedgerError("Use a password of at least 8 characters.")
    salt = secrets.token_hex(16)
    return f"{salt}${_scrypt(password, salt)}"


def set_password(s, name: str, password: str):
    """Also signs the person out everywhere, so an old session cannot outlive the password."""
    user = s.get(User, name)
    if not user:
        raise LedgerError("No such user.")
    user.password = _hashed(password)
    s.execute(delete(Login).where(Login.name == name))
    _failures.pop(name, None)


def add_user(s, name: str, role: str, password: str) -> User:
    name = name.strip().lower()
    if not name.replace(".", "").replace("-", "").isalnum() or len(name) > 40:
        raise LedgerError("A user name may use letters, digits, dots and hyphens, up to 40 characters.")
    if role not in ROLES:
        raise LedgerError(f"Unknown role '{role}'.")
    if s.get(User, name):
        raise LedgerError(f"There is already a user called '{name}'.")
    user = User(name=name, role=role, password=_hashed(password), created_at=now())
    s.add(user)
    s.flush()
    return user


def needs_setup(s) -> bool:
    return s.scalar(select(func.count()).select_from(User)) == 0


def needs_code() -> bool:
    """On a server, the first visitor could be anyone. Only the person who installed it knows the code."""
    return bool(os.environ.get("ATTESTRA_SETUP_CODE") or os.environ.get("ATTESTRA_SERVER"))


def setup(s, name: str, password: str, test_accounts: bool, code: str = "") -> User:
    if not needs_setup(s):
        raise LedgerError("Accounts are already set up.")
    if needs_code():
        expected = os.environ.get("ATTESTRA_SETUP_CODE", "")
        if len(expected) < 16:
            raise LedgerError("Setup is locked. Set ATTESTRA_SETUP_CODE on the server to at least 16 characters and restart it.")
        if not hmac.compare_digest(code.strip().encode(), expected.encode()):
            raise LedgerError("That is not the setup code of this server.")
    admin = add_user(s, name, "ADMIN", password)
    if test_accounts:
        add_test_accounts(s, password)
    return admin


def add_test_accounts(s, password: str):
    """Add the ones that do not exist yet. Existing people keep their role and password."""
    missing = [n for n in TEST_ACCOUNTS if not s.get(User, n)]
    if not missing:
        raise LedgerError("The test accounts already exist.")
    for name in missing:
        add_user(s, name, TEST_ACCOUNTS[name], password)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(s, name: str, password: str) -> tuple[User, str]:
    name = name.strip().lower()
    recent = [t for t in _failures.get(name, []) if time.time() - t < LOCK_SECONDS]
    if len(recent) >= MAX_FAILURES:
        raise LedgerError("Too many failed attempts. Try again in five minutes.")
    user = s.get(User, name)
    salt, expected = user.password.split("$") if user else ("00" * 16, "")
    if not hmac.compare_digest(_scrypt(password, salt), expected):  # hash even for unknown names
        _failures[name] = [*recent, time.time()]
        raise LedgerError("Wrong user name or password.")
    _failures.pop(name, None)
    token = secrets.token_urlsafe(32)
    s.add(Login(token_hash=_digest(token), name=user.name, expires=time.time() + SESSION_SECONDS))
    s.flush()
    return user, token


def who(s, token: str | None) -> User | None:
    login = s.get(Login, _digest(token)) if token else None
    return s.get(User, login.name) if login and login.expires > time.time() else None


def sign_out(s, token: str | None):
    login = s.get(Login, _digest(token)) if token else None
    if login:
        s.delete(login)
