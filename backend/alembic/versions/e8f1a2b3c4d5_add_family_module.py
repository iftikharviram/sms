"""add family module (families, guardians, policies, sibling discounts)

Revision ID: e8f1a2b3c4d5
Revises: d7f0a1b2c3e4
Create Date: 2026-08-08 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e8f1a2b3c4d5'
down_revision: Union[str, Sequence[str], None] = 'd7f0a1b2c3e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "families",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("family_code", sa.String(30), nullable=False),
        sa.Column("family_name", sa.String(200), nullable=False),
        sa.Column("primary_contact", sa.String(20), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("family_code", "school_id", name="uq_family_code_school"),
    )
    op.create_index("ix_families_family_code", "families", ["family_code"])

    op.create_table(
        "family_wallets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("balance", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("family_id", sa.Integer(), sa.ForeignKey("families.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("family_id", name="uq_family_wallet_family"),
    )

    op.create_table(
        "family_wallet_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("transaction_type", sa.String(20), nullable=False),
        sa.Column("method", sa.String(30), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("family_id", sa.Integer(), sa.ForeignKey("families.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "concession_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("concession_type", sa.String(10), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.Column("min_child_position", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("applies_to_fee_head_id", sa.Integer(), sa.ForeignKey("fee_heads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("academic_year_id", sa.Integer(), sa.ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "family_fee_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sibling_discount_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("family_id", sa.Integer(), sa.ForeignKey("families.id", ondelete="CASCADE"), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), sa.ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False),
        sa.Column("school_id", sa.Integer(), sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("family_id", "academic_year_id", name="uq_family_profile_family_session"),
    )

    op.add_column("students", sa.Column("family_id", sa.Integer(), sa.ForeignKey("families.id", ondelete="SET NULL"), nullable=True))
    op.add_column("parents", sa.Column("family_id", sa.Integer(), sa.ForeignKey("families.id", ondelete="SET NULL"), nullable=True))
    op.add_column("parents", sa.Column("relationship", sa.String(50), nullable=True))
    op.add_column("parents", sa.Column("cnic", sa.String(20), nullable=True))
    op.add_column("parents", sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("fee_invoices", sa.Column("base_amount", sa.Float(), nullable=False, server_default="0"))
    op.add_column("fee_invoices", sa.Column("discount_amount", sa.Float(), nullable=False, server_default="0"))
    op.create_index("ix_students_family_id", "students", ["family_id"])
    op.create_index("ix_parents_family_id", "parents", ["family_id"])


def downgrade() -> None:
    op.drop_index("ix_parents_family_id", table_name="parents")
    op.drop_index("ix_students_family_id", table_name="students")
    op.drop_column("fee_invoices", "discount_amount")
    op.drop_column("fee_invoices", "base_amount")
    op.drop_column("parents", "is_primary")
    op.drop_column("parents", "cnic")
    op.drop_column("parents", "relationship")
    op.drop_column("parents", "family_id")
    op.drop_column("students", "family_id")
    op.drop_table("family_fee_profiles")
    op.drop_table("concession_policies")
    op.drop_table("family_wallet_transactions")
    op.drop_table("family_wallets")
    op.drop_table("families")