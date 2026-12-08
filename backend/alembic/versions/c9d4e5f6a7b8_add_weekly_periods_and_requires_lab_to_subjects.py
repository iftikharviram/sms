"""add weekly_periods and requires_lab to subjects

Revision ID: c9d4e5f6a7b8
Revises: a1b2c3d4e5f6
Create Date: 2026-08-04 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "c9d4e5f6a7b8"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subjects", sa.Column("weekly_periods", sa.Integer(), nullable=True))
    op.add_column("subjects", sa.Column("requires_lab", sa.Boolean(), nullable=True))
    op.execute("UPDATE subjects SET weekly_periods = 4 WHERE weekly_periods IS NULL")
    op.execute("UPDATE subjects SET requires_lab = FALSE WHERE requires_lab IS NULL")


def downgrade() -> None:
    op.drop_column("subjects", "requires_lab")
    op.drop_column("subjects", "weekly_periods")
