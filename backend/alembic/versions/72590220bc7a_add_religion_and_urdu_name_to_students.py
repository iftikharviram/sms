"""add religion and urdu_name to students

Revision ID: 72590220bc7a
Revises: 
Create Date: 2026-07-05 06:58:43.020235

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '72590220bc7a'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("students", sa.Column("religion", sa.String(50), nullable=True))
    op.add_column("students", sa.Column("urdu_name", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("students", "urdu_name")
    op.drop_column("students", "religion")
