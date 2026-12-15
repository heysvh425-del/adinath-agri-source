"""Add CA-confirmed effective-dated revenue recognition controls.

Revision ID: b013e6e859a1
Revises: 5c89df77ab12
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b013e6e859a1"
down_revision: Union[str, Sequence[str], None] = "5c89df77ab12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SOURCE_TYPES = (
    "'MANUAL', 'GRN', 'BANK', 'PETTY_CASH', 'REVERSAL', 'SALES_DELIVERY', "
    "'SALES_REVENUE_RECOGNITION', 'CUSTOMER_RECEIPT', 'ADVANCE_ALLOCATION', "
    "'SALES_RETURN', 'SALES_RETURN_COGS', 'CUSTOMER_REFUND', 'EXPENSE', "
    "'EXPENSE_PAYMENT', 'OPENING_STOCK', 'STOCK_ADJUSTMENT', 'SALES_INVOICE', "
    "'SALES_INVOICE_REVERSAL', 'OPENING_BALANCE'"
)
_SOURCE_TYPES_PRE_REVENUE = _SOURCE_TYPES.replace("'SALES_REVENUE_RECOGNITION', ", "")


def upgrade() -> None:
    op.add_column("shop_settings", sa.Column("revenue_recognition_policy_status", sa.String(16), server_default=sa.text("'PENDING'"), nullable=False))
    op.add_column("shop_settings", sa.Column("revenue_recognition_effective_date", sa.Date(), nullable=True))
    op.add_column("shop_settings", sa.Column("revenue_recognition_ca_reference", sa.String(160), nullable=True))
    op.add_column("shop_settings", sa.Column("revenue_recognition_approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("shop_settings", sa.Column("revenue_recognition_approved_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_shop_settings_revenue_policy_approver",
        "shop_settings", "users", ["revenue_recognition_approved_by_user_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_shop_settings_valid_revenue_recognition_policy_status"),
        "shop_settings", "revenue_recognition_policy_status IN ('PENDING', 'APPROVED')",
    )
    op.create_check_constraint(
        op.f("ck_shop_settings_valid_revenue_recognition_policy"),
        "shop_settings", "revenue_recognition_policy IN ('PENDING_CA_CONFIRMATION', 'INVOICE_DATE', 'DELIVERY_DATE')",
    )

    op.add_column("sales_invoices", sa.Column("revenue_recognition_policy_snapshot", sa.String(32), nullable=True))
    op.add_column("sales_invoice_items", sa.Column("revenue_recognized_amount", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False))
    op.create_check_constraint(
        op.f("ck_sales_invoice_items_recognized_revenue_non_negative"),
        "sales_invoice_items", "revenue_recognized_amount >= 0",
    )
    op.add_column("sales_deliveries", sa.Column("revenue_journal_entry_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_sales_deliveries_revenue_journal",
        "sales_deliveries", "journal_entries", ["revenue_journal_entry_id"], ["id"], ondelete="RESTRICT",
    )

    op.create_table(
        "revenue_recognition_policy_changes",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("policy", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("proposed_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ca_confirmation_reference", sa.String(160), nullable=True),
        sa.Column("proposal_note", sa.Text(), nullable=True),
        sa.CheckConstraint("policy IN ('INVOICE_DATE', 'DELIVERY_DATE')", name=op.f("ck_revenue_recognition_policy_changes_valid_policy")),
        sa.CheckConstraint("status IN ('PENDING', 'APPROVED', 'CANCELLED')", name=op.f("ck_revenue_recognition_policy_changes_valid_status")),
        sa.CheckConstraint(
            "(status = 'APPROVED' AND approved_at IS NOT NULL AND approved_by_user_id IS NOT NULL AND ca_confirmation_reference IS NOT NULL) OR status <> 'APPROVED'",
            name=op.f("ck_revenue_recognition_policy_changes_approval_has_ca_reference"),
        ),
        sa.ForeignKeyConstraint(["proposed_by_user_id"], ["users.id"], ondelete="RESTRICT", name="fk_rrpc_proposer"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="RESTRICT", name="fk_rrpc_approver"),
        sa.PrimaryKeyConstraint("id", name="pk_revenue_recognition_policy_changes"),
    )
    op.create_index(
        "uq_revenue_recognition_one_pending", "revenue_recognition_policy_changes", ["status"], unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_index("ix_revenue_recognition_effective", "revenue_recognition_policy_changes", ["status", "effective_date"])

    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", f"source_type IN ({_SOURCE_TYPES})")

    # Seed the deferred revenue control account with no opening balance or equity offset.
    op.execute(
        "INSERT INTO accounts (code, name, account_type, normal_balance, is_system, is_active, description) "
        "VALUES ('2230', 'Deferred Revenue - Undelivered Sales', 'LIABILITY', 'CREDIT', true, true, "
        "'Sales consideration deferred until the configured delivery recognition event') "
        "ON CONFLICT (code) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM accounts WHERE code = '2230' AND is_system = true")
    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", f"source_type IN ({_SOURCE_TYPES_PRE_REVENUE})")
    op.drop_index("ix_revenue_recognition_effective", table_name="revenue_recognition_policy_changes")
    op.drop_index("uq_revenue_recognition_one_pending", table_name="revenue_recognition_policy_changes")
    op.drop_table("revenue_recognition_policy_changes")
    op.drop_constraint("fk_sales_deliveries_revenue_journal", "sales_deliveries", type_="foreignkey")
    op.drop_column("sales_deliveries", "revenue_journal_entry_id")
    op.drop_constraint(op.f("ck_sales_invoice_items_recognized_revenue_non_negative"), "sales_invoice_items", type_="check")
    op.drop_column("sales_invoice_items", "revenue_recognized_amount")
    op.drop_column("sales_invoices", "revenue_recognition_policy_snapshot")
    op.drop_constraint(op.f("ck_shop_settings_valid_revenue_recognition_policy"), "shop_settings", type_="check")
    op.drop_constraint(op.f("ck_shop_settings_valid_revenue_recognition_policy_status"), "shop_settings", type_="check")
    op.drop_constraint("fk_shop_settings_revenue_policy_approver", "shop_settings", type_="foreignkey")
    op.drop_column("shop_settings", "revenue_recognition_approved_at")
    op.drop_column("shop_settings", "revenue_recognition_approved_by_user_id")
    op.drop_column("shop_settings", "revenue_recognition_ca_reference")
    op.drop_column("shop_settings", "revenue_recognition_effective_date")
    op.drop_column("shop_settings", "revenue_recognition_policy_status")
