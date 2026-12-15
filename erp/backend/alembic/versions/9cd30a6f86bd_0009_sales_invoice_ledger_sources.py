"""Allow dedicated sales invoice journal source types.

Revision ID: 9cd30a6f86bd
Revises: 1b8d3e385f98
Create Date: 2026-12-11

"""
from typing import Sequence, Union

from alembic import op


revision: str = "9cd30a6f86bd"
down_revision: Union[str, Sequence[str], None] = "1b8d3e385f98"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SOURCE_TYPES = (
    "'MANUAL', 'GRN', 'BANK', 'PETTY_CASH', 'REVERSAL', 'SALES_DELIVERY', "
    "'CUSTOMER_RECEIPT', 'ADVANCE_ALLOCATION', 'SALES_RETURN', 'SALES_RETURN_COGS', "
    "'CUSTOMER_REFUND', 'EXPENSE', 'EXPENSE_PAYMENT', 'OPENING_STOCK', 'STOCK_ADJUSTMENT', "
    "'SALES_INVOICE', 'SALES_INVOICE_REVERSAL'"
)
_PREVIOUS_SOURCE_TYPES = (
    "'MANUAL', 'GRN', 'BANK', 'PETTY_CASH', 'REVERSAL', 'SALES_DELIVERY', "
    "'CUSTOMER_RECEIPT', 'ADVANCE_ALLOCATION', 'SALES_RETURN', 'SALES_RETURN_COGS', "
    "'CUSTOMER_REFUND', 'EXPENSE', 'EXPENSE_PAYMENT', 'OPENING_STOCK', 'STOCK_ADJUSTMENT'"
)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(
        op.f("ck_journal_entries_valid_source_type"),
        "journal_entries",
        f"source_type IN ({_SOURCE_TYPES})",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(
        op.f("ck_journal_entries_valid_source_type"),
        "journal_entries",
        f"source_type IN ({_PREVIOUS_SOURCE_TYPES})",
    )
