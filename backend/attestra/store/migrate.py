"""Brings a database to the structure this version of the app needs, keeping what is in it."""
import logging
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect

log = logging.getLogger("uvicorn.error")


def upgrade(engine: Engine) -> None:
    """Applies the missing migrations, all or none. A SQLite file that holds data is copied first."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations").replace("%", "%%"))
    scripts = ScriptDirectory.from_config(config)
    with engine.connect() as c:
        current = MigrationContext.configure(c).get_current_revision()
        used = bool(inspect(c).get_table_names())
        c.rollback()
        if current == scripts.get_current_head():
            return
        if current and current not in {s.revision for s in scripts.walk_revisions()}:
            # After a release is undone. Migrations only add, so this version can still use the database.
            log.warning("The database (%s) is newer than this version of Attestra.", current)
            return
        sqlite = engine.dialect.name == "sqlite"
        if sqlite:
            if used:
                _copy(engine, current)
            c.exec_driver_sql("PRAGMA foreign_keys=OFF")  # or copying a table would break the rows that point at it
            c.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            c.begin()  # otherwise Alembic commits by itself, before the last checks
        try:
            config.attributes["connection"] = c
            command.upgrade(config, "head")
            if sqlite and c.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise RuntimeError("The migration would break links between records. Nothing was changed.")
            c.commit()
        finally:
            c.rollback()
            if sqlite:
                c.exec_driver_sql("PRAGMA foreign_keys=ON")
    log.info("The database structure is now at version %s.", scripts.get_current_head())


def _copy(engine: Engine, current: str | None) -> None:
    file = engine.url.database
    if not file or file == ":memory:":
        return
    path = Path(file)
    target = path.with_name(f"{path.stem}-before-upgrade-from-{current or 'unversioned'}{path.suffix}")
    old, new = sqlite3.connect(file), sqlite3.connect(target)
    try:
        old.backup(new)
    finally:
        old.close()
        new.close()
    log.info("Copied the database to %s before changing its structure.", target)
