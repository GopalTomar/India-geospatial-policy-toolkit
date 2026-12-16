"""Record which answers a reviewer's dispute resolution was made against

A resolution holds while the disputed answers are unchanged. Comparing timestamps was
unreliable where the clock is coarse (two writes in the same tick); a fingerprint of the
answers at resolution is exact.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("disputes") as b:
        b.add_column(sa.Column("resolution_fingerprint", sa.String(64), nullable=True))


def downgrade():
    with op.batch_alter_table("disputes") as b:
        b.drop_column("resolution_fingerprint")
