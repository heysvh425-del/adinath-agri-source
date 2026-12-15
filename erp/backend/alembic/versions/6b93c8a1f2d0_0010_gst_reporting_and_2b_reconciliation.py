"""Add purchase invoice identifiers and persisted GSTR-2B imports.

Revision ID: 6b93c8a1f2d0
Revises: 9cd30a6f86bd
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "6b93c8a1f2d0"
down_revision: Union[str, Sequence[str], None] = "9cd30a6f86bd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("expenses", sa.Column("supplier_gstin", sa.String(length=15), nullable=True))
    op.add_column("expenses", sa.Column("supplier_invoice_number", sa.String(length=64), nullable=True))
    op.add_column("expenses", sa.Column("supplier_invoice_date", sa.Date(), nullable=True))
    op.create_index("ix_expenses_supplier_gstin_invoice", "expenses", ["supplier_gstin", "supplier_invoice_number"])

    op.create_table(
        "gstr2b_imports",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tax_period", sa.String(length=6), nullable=False),
        sa.Column("recipient_gstin", sa.String(length=15), nullable=True),
        sa.Column("source_filename", sa.String(length=255), nullable=False),
        sa.Column("source_format", sa.String(length=12), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("row_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("imported_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["imported_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tax_period", "file_sha256", name="uq_gstr2b_period_file_hash"),
    )
    op.create_index("ix_gstr2b_import_period_created", "gstr2b_imports", ["tax_period", "created_at"])

    op.create_table(
        "gstr2b_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("import_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("section", sa.String(length=24), nullable=False),
        sa.Column("supplier_gstin", sa.String(length=15), nullable=True),
        sa.Column("supplier_name", sa.String(length=200), nullable=True),
        sa.Column("document_type", sa.String(length=24), server_default=sa.text("'INVOICE'"), nullable=False),
        sa.Column("document_number", sa.String(length=64), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("invoice_value", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("taxable_value", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("cgst", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("sgst", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("igst", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("cess", sa.Numeric(16, 2), server_default=sa.text("0.00"), nullable=False),
        sa.Column("itc_available", sa.Boolean(), nullable=True),
        sa.Column("raw_record", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.ForeignKeyConstraint(["import_id"], ["gstr2b_imports.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("import_id", "row_number", name="uq_gstr2b_record_row"),
    )
    op.create_index("ix_gstr2b_record_match", "gstr2b_records", ["supplier_gstin", "document_number", "document_date"])


def downgrade() -> None:
    op.drop_index("ix_gstr2b_record_match", table_name="gstr2b_records")
    op.drop_table("gstr2b_records")
    op.drop_index("ix_gstr2b_import_period_created", table_name="gstr2b_imports")
    op.drop_table("gstr2b_imports")
    op.drop_index("ix_expenses_supplier_gstin_invoice", table_name="expenses")
    op.drop_column("expenses", "supplier_invoice_date")
    op.drop_column("expenses", "supplier_invoice_number")
    op.drop_column("expenses", "supplier_gstin")
