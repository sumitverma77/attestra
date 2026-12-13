"""Rules that matter once other people can reach the app."""
import pytest
from fastapi.testclient import TestClient

from attestra.store import ledger
from attestra.api import create_app

CODE = "a-long-setup-code-123"


def attempt(client, code=None):
    body = {"name": "admin", "password": "long-enough"} | ({"code": code} if code is not None else {})
    return client.post("/api/setup", json=body)


def test_first_setup_needs_the_code(url, monkeypatch):
    monkeypatch.setenv("ATTESTRA_SETUP_CODE", CODE)
    client = TestClient(create_app(url))
    assert client.get("/api/me").json()["needs_code"]
    for wrong in (None, "", CODE[:-1], "\u0905"):
        assert attempt(client, wrong).status_code == 422
    assert client.get("/api/me").json()["needs_setup"]
    assert attempt(client, CODE).status_code == 200


@pytest.mark.parametrize("code", ["", "short"])
def test_a_server_without_a_proper_code_stays_locked(url, monkeypatch, code):
    monkeypatch.setenv("ATTESTRA_SERVER", "1")
    monkeypatch.setenv("ATTESTRA_SETUP_CODE", code)
    r = attempt(TestClient(create_app(url)), code)
    assert r.status_code == 422 and "locked" in r.json()["detail"]


def test_no_code_on_your_own_computer(url, monkeypatch):
    monkeypatch.delenv("ATTESTRA_SERVER", raising=False)
    monkeypatch.delenv("ATTESTRA_SETUP_CODE", raising=False)
    client = TestClient(create_app(url))
    assert not client.get("/api/me").json()["needs_code"]
    assert attempt(client).status_code == 200


@pytest.mark.parametrize("given", ["postgres://u:p@h/d", "postgresql://u:p@h/d", "postgresql+psycopg://u:p@h/d"])
def test_database_addresses_as_hosts_give_them(monkeypatch, given):
    seen = []
    monkeypatch.setattr(ledger, "create_engine", lambda url, **_: seen.append(url) or (_ for _ in ()).throw(StopIteration))
    with pytest.raises(StopIteration):
        ledger.make_engine(given)
    assert seen == ["postgresql+psycopg://u:p@h/d"]
