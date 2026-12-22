"""Longer values. A risk heading or an object of the issue can be longer than 200 characters."""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'


def upgrade():
    for table in ('fact_version', 'alternative'):
        with op.batch_alter_table(table) as t:
            t.alter_column('raw', existing_type=sa.String(length=200), type_=sa.String(length=1000), existing_nullable=False)
