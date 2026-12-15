"""Accepted AI-polished wording per policy section

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "polished_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assessment_id", sa.Integer(),
                  sa.ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section_number", sa.Integer(), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("paragraphs", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(100)),
        sa.Column("accepted_by", sa.String(64)),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("assessment_id", "section_number"),
    )
    op.create_index("ix_polished_sections_assessment_id", "polished_sections",
                    ["assessment_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE polished_sections ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("ix_polished_sections_assessment_id", "polished_sections")
    op.drop_table("polished_sections")
