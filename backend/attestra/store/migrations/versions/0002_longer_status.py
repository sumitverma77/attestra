"""Longer fact status. Databases from early versions have room for 12 characters, and NOT_APPLICABLE needs 14."""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'


def upgrade():
    with op.batch_alter_table('fact_version') as t:
        t.alter_column('status', existing_type=sa.String(length=12), type_=sa.String(length=16), existing_nullable=False)
