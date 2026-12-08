"""add parent workplace and whatsapp fields to students

Revision ID: a1b2c3d4e5f6
Revises: 72590220bc7a
Create Date: 2026-07-31 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '72590220bc7a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("students", sa.Column("father_whatsapp", sa.String(20), nullable=True))
    op.add_column("students", sa.Column("father_workplace", sa.String(255), nullable=True))
    op.add_column("students", sa.Column("mother_whatsapp", sa.String(20), nullable=True))
    op.add_column("students", sa.Column("mother_workplace", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("students", "mother_workplace")
    op.drop_column("students", "mother_whatsapp")
    op.drop_column("students", "father_workplace")
    op.drop_column("students", "father_whatsapp")
