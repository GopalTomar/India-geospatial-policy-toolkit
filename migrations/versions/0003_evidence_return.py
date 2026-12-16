"""Evidence returned by a reviewer: who and when

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("evidence") as batch:
        batch.add_column(sa.Column("returned_by", sa.String(64), nullable=True))
        batch.add_column(sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("evidence") as batch:
        batch.drop_column("returned_at")
        batch.drop_column("returned_by")
