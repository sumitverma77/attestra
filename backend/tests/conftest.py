import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from attestra.store import ledger
from attestra.api import create_app

PASSWORD = "test-password"


@pytest.fixture
def url(tmp_path):
    """SQLite by default. CI also sets TEST_DATABASE_URL to run everything on PostgreSQL.

    The database named there is wiped, so it must be a throwaway one.
    """
    if pg := os.environ.get("TEST_DATABASE_URL"):
        engine = ledger.connect(pg)
        ledger.Base.metadata.drop_all(engine)
        with engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS alembic_version"))
        engine.dispose()
        return pg
    return f"sqlite:///{(tmp_path / 't.db').as_posix()}"


@pytest.fixture
def s(url):
    engine = ledger.make_engine(url)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def people(url):
    """One signed-in client per role, created on first use."""
    app, clients = create_app(url), {}
    admin = TestClient(app)
    admin.post("/api/setup", json={"name": "admin", "password": PASSWORD, "test_accounts": True})

    def person(name):
        if name == "admin":
            return admin
        if name == "nobody":
            return TestClient(app)
        if name not in clients:
            clients[name] = TestClient(app)
            assert clients[name].post("/api/login", json={"name": name, "password": PASSWORD}).status_code == 200
        return clients[name]

    return person


@pytest.fixture
def client(people):
    return people("maker")
