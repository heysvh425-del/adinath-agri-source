"""Add opening balance governance and private database backup history.

Revision ID: aa48d3c41d9f
Revises: 6b93c8a1f2d0
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "aa48d3c41d9f"
down_revision: Union[str, Sequence[str], None] = "6b93c8a1f2d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SOURCE_TYPES = (
    "'MANUAL', 'GRN', 'BANK', 'PETTY_CASH', 'REVERSAL', 'SALES_DELIVERY', "
    "'CUSTOMER_RECEIPT', 'ADVANCE_ALLOCATION', 'SALES_RETURN', 'SALES_RETURN_COGS', "
    "'CUSTOMER_REFUND', 'EXPENSE', 'EXPENSE_PAYMENT', 'OPENING_STOCK', 'STOCK_ADJUSTMENT', "
    "'SALES_INVOICE', 'SALES_INVOICE_REVERSAL', 'OPENING_BALANCE'"
)


def upgrade() -> None:
    op.add_column("fiscal_years", sa.Column("previous_fiscal_year_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("fiscal_years", sa.Column("opening_balance_journal_entry_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_fiscal_years_previous_fiscal_year_id_fiscal_years",
        "fiscal_years", "fiscal_years", ["previous_fiscal_year_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_fiscal_years_opening_balance_journal",
        "fiscal_years", "journal_entries", ["opening_balance_journal_entry_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_fiscal_years_opening_balance_journal_entry_id",
        "fiscal_years", ["opening_balance_journal_entry_id"],
    )
    op.create_unique_constraint(
        "uq_fiscal_years_previous_fiscal_year_id", "fiscal_years", ["previous_fiscal_year_id"],
    )

    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(
        op.f("ck_journal_entries_valid_source_type"), "journal_entries", f"source_type IN ({_SOURCE_TYPES})",
    )
    op.create_index(
        "uq_journal_entries_opening_balance_fiscal_year",
        "journal_entries", ["source_id"], unique=True,
        postgresql_where=sa.text("source_type = 'OPENING_BALANCE' AND source_id IS NOT NULL"),
    )

    op.create_table(
        "database_backups",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'RUNNING'"), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("database_name", sa.String(length=128), nullable=False),
        sa.Column("server_version", sa.String(length=32), nullable=True),
        sa.Column("schema_revision", sa.String(length=64), nullable=True),
        sa.Column("pg_dump_version", sa.String(length=128), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_operation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_operation_result", sa.String(length=24), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("kind IN ('MANUAL', 'SCHEDULED', 'SAFETY')", name=op.f("ck_database_backups_valid_kind")),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'VALIDATING', 'VALIDATED', 'RESTORING', 'RESTORED', 'RESTORE_FAILED')",
            name=op.f("ck_database_backups_valid_status"),
        ),
        sa.CheckConstraint("file_size_bytes IS NULL OR file_size_bytes >= 0", name=op.f("ck_database_backups_valid_file_size")),
        sa.PrimaryKeyConstraint("id", name="pk_database_backups"),
        sa.UniqueConstraint("filename", name="uq_database_backups_filename"),
    )
    op.create_index("ix_database_backups_started_at", "database_backups", ["started_at"])
    op.create_index("ix_database_backups_status", "database_backups", ["status"])

    op.execute(
        """
        INSERT INTO permissions (module, action, description, is_active) VALUES
          ('financial_year', 'view', 'View financial years and accounting periods', true),
          ('financial_year', 'manage', 'Create financial years and manage opening balances', true),
          ('financial_year', 'close', 'Close a financial year after accounting checks', true),
          ('accounting_period', 'close', 'Close an accounting period after confirmation', true),
          ('accounting_period', 'reopen', 'Reopen a closed period with a recorded reason', true),
          ('database_backups', 'view', 'View private database backup history', true),
          ('database_backups', 'create', 'Create and validate database backups', true),
          ('database_backups', 'restore', 'Restore a backup after explicit confirmation', true)
        ON CONFLICT (module, action) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id
        FROM roles r
        JOIN permissions p ON
          (p.module = 'financial_year' AND p.action = 'view' AND r.name IN ('owner', 'admin', 'accountant')) OR
          (p.module = 'financial_year' AND p.action IN ('manage', 'close') AND r.name IN ('owner', 'admin', 'accountant')) OR
          (p.module = 'accounting_period' AND p.action = 'close' AND r.name IN ('owner', 'admin', 'accountant')) OR
          (p.module = 'accounting_period' AND p.action = 'reopen' AND r.name IN ('owner', 'admin')) OR
          (p.module = 'database_backups' AND p.action IN ('view', 'create', 'restore') AND r.name IN ('owner', 'admin'))
        ON CONFLICT (role_id, permission_id) DO NOTHING
        """
    )

    op.execute(
        """
        CREATE FUNCTION prevent_fiscal_year_history_rewrite() RETURNS trigger AS $$
        BEGIN
          IF (NEW.name IS DISTINCT FROM OLD.name
              OR NEW.start_date IS DISTINCT FROM OLD.start_date
              OR NEW.end_date IS DISTINCT FROM OLD.end_date)
             AND (
               EXISTS (SELECT 1 FROM accounting_periods p WHERE p.fiscal_year_id = OLD.id)
               OR EXISTS (
                 SELECT 1 FROM journal_entries j
                 WHERE j.entry_date BETWEEN OLD.start_date AND OLD.end_date
               )
             ) THEN
            RAISE EXCEPTION 'Fiscal year dates and label cannot change after periods or journals exist';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER trg_fiscal_year_history_immutable
          BEFORE UPDATE OF name, start_date, end_date ON fiscal_years
          FOR EACH ROW EXECUTE FUNCTION prevent_fiscal_year_history_rewrite();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_fiscal_year_history_immutable ON fiscal_years")
    op.execute("DROP FUNCTION IF EXISTS prevent_fiscal_year_history_rewrite()")
    op.drop_index("ix_database_backups_status", table_name="database_backups")
    op.drop_index("ix_database_backups_started_at", table_name="database_backups")
    op.drop_table("database_backups")
    op.drop_index("uq_journal_entries_opening_balance_fiscal_year", table_name="journal_entries")
    op.drop_constraint(op.f("ck_journal_entries_valid_source_type"), "journal_entries", type_="check")
    op.create_check_constraint(
        op.f("ck_journal_entries_valid_source_type"),
        "journal_entries",
        "source_type IN ('MANUAL', 'GRN', 'BANK', 'PETTY_CASH', 'REVERSAL', 'SALES_DELIVERY', "
        "'CUSTOMER_RECEIPT', 'ADVANCE_ALLOCATION', 'SALES_RETURN', 'SALES_RETURN_COGS', "
        "'CUSTOMER_REFUND', 'EXPENSE', 'EXPENSE_PAYMENT', 'OPENING_STOCK', 'STOCK_ADJUSTMENT', "
        "'SALES_INVOICE', 'SALES_INVOICE_REVERSAL')",
    )
    op.drop_constraint("uq_fiscal_years_opening_balance_journal_entry_id", "fiscal_years", type_="unique")
    op.drop_constraint("uq_fiscal_years_previous_fiscal_year_id", "fiscal_years", type_="unique")
    op.drop_constraint("fk_fiscal_years_opening_balance_journal", "fiscal_years", type_="foreignkey")
    op.drop_constraint("fk_fiscal_years_previous_fiscal_year_id_fiscal_years", "fiscal_years", type_="foreignkey")
    op.drop_column("fiscal_years", "opening_balance_journal_entry_id")
    op.drop_column("fiscal_years", "previous_fiscal_year_id")
