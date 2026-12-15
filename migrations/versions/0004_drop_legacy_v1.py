"""Drop the temporary v1 self-assessment table (v1 readiness flow retired in WS-G)

v1 assessments were self-rated and are not migrated to v2 (recorded in PROGRESS.md).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_table("legacy_v1_assessments")


def downgrade():
    op.create_table(
        "legacy_v1_assessments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_code", sa.String(16), nullable=False, index=True),
        sa.Column("state_name", sa.String(200), nullable=False),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("tier", sa.String(32), nullable=False),
        sa.Column("dimension_scores", sa.JSON(), nullable=False),
        sa.Column("responses", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
