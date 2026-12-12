import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from attestra import ledger
from attestra.api import create_app


@pytest.fixture
def url(tmp_path):
    """SQLite by default. CI also sets TEST_DATABASE_URL to run everything on PostgreSQL.

    The database named there is wiped, so it must be a throwaway one.
    """
    if pg := os.environ.get("TEST_DATABASE_URL"):
        engine = ledger.make_engine(pg)
        ledger.Base.metadata.drop_all(engine)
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
def client(url):
    return TestClient(create_app(url), headers={"X-User": "analyst.a"})
