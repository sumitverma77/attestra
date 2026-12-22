"""Database structure: new, old, newer, and failed upgrades."""
import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, String, inspect, text

from attestra.api import create_app
from attestra.store import ledger


HEAD = "0005"


def changes_needed(engine):
    with engine.connect() as c:
        return compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), ledger.Base.metadata)


def version(engine):
    with engine.connect() as c:
        return MigrationContext.configure(c).get_current_revision()


def sign_in(url, path="login", **more):
    client = TestClient(create_app(url))
    assert client.post(f"/api/{path}", json={"name": "admin", "password": "test-password"} | more).status_code in (200, 201)
    return client


def test_migrations_give_the_tables_the_code_expects(url):
    """Fails when a table changes and nobody wrote the migration."""
    engine = ledger.make_engine(url)
    assert changes_needed(engine) == [] and version(engine) == HEAD
    engine.dispose()


def test_a_database_from_before_migrations_keeps_its_data(url, tmp_path):
    engine = ledger.connect(url)
    old = MetaData()
    for table in ledger.Base.metadata.sorted_tables:
        if table.name not in {"output_template", "passage", "passage_version", "place"}:  # came later
            table.to_metadata(old)
    old.tables["fact_version"].c.status.type = String(12)  # became longer later
    old.tables["fact_version"].c.raw.type = old.tables["alternative"].c.raw.type = String(200)
    old.create_all(engine)
    with engine.begin() as c:
        c.execute(text("INSERT INTO appraisal VALUES ('a1', 'Old Limited', 2026, :no, 'maker', '2026-01-01')"), {"no": False})
    upgraded = ledger.make_engine(url)
    assert version(upgraded) == HEAD and changes_needed(upgraded) == []
    with upgraded.connect() as c:
        assert c.execute(text("SELECT company FROM appraisal")).scalar() == "Old Limited"
    if engine.dialect.name == "sqlite":
        copy = sqlite3.connect(tmp_path / "t-before-upgrade-from-unversioned.db")
        assert copy.execute("SELECT company FROM appraisal").fetchall() == [("Old Limited",)]
        copy.close()
    engine.dispose()
    upgraded.dispose()


def test_an_undone_release_can_still_open_a_newer_database(url):
    sign_in(url, "setup")
    engine = ledger.connect(url)
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    sign_in(url)
    assert version(engine) == "9999"
    engine.dispose()


def test_a_failed_migration_changes_nothing(url, monkeypatch):
    real = command.upgrade

    def breaks(config, target):
        real(config, target)
        raise RuntimeError("stopped halfway")

    monkeypatch.setattr(command, "upgrade", breaks)
    with pytest.raises(RuntimeError, match="halfway"):
        ledger.make_engine(url)
    engine = ledger.connect(url)
    assert inspect(engine).get_table_names() == []
    monkeypatch.undo()
    ledger.make_engine(url).dispose()
    assert version(engine) == HEAD
    engine.dispose()
