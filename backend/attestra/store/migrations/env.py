"""Run by Alembic. The app passes its own connection; the command line opens one to the same database."""
from alembic import context

import attestra.api  # noqa: F401  (loads every table)
from attestra.store import ledger


def run(connection):
    # SQLite cannot change most columns in place, so Alembic copies the table ("batch")
    context.configure(connection=connection, target_metadata=ledger.Base.metadata, render_as_batch=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if given := context.config.attributes.get("connection"):
    run(given)
else:
    with ledger.connect().connect() as opened:
        run(opened)
        opened.commit()
