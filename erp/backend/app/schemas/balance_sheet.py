"""API schemas for date-based balance sheet and general-ledger drill-down."""

from datetime import date
from decimal import Decimal
import uuid

from pydantic import BaseModel

from app.schemas.insights import FiscalYearFilterOption


class BalanceSheetLine(BaseModel):
    """A balance-sheet account or calculated retained-earnings line."""

    account_id: uuid.UUID | None = None
    account_code: str
    account_name: str
    code: str
    name: str
    source: str
    opening_balance: Decimal
    period_debit: Decimal
    period_credit: Decimal
    period_change: Decimal
    closing_balance: Decimal
    is_calculated: bool = False


class BalanceSheetSection(BaseModel):
    """Opening and closing totals for one accounting equation section."""

    section: str
    label: str
    opening_total: Decimal
    closing_total: Decimal
    lines: list[BalanceSheetLine]


class BalanceSheetResponse(BaseModel):
    """Reconciled statement of financial position for a selected financial year/date."""

    as_of_date: date
    financial_year_id: uuid.UUID | None
    financial_year_code: str
    financial_year_label: str
    financial_year_start: date
    opening_date: date
    period_start: date
    available_financial_years: list[FiscalYearFilterOption]
    sections: list[BalanceSheetSection]
    opening_assets: Decimal
    opening_liabilities: Decimal
    opening_equity: Decimal
    closing_assets: Decimal
    closing_liabilities: Decimal
    closing_equity: Decimal
    opening_difference: Decimal
    closing_difference: Decimal
    opening_balanced: bool
    closing_balanced: bool
    basis: str
    status: str
    issues: list[str]
    assets: list[BalanceSheetLine]
    liabilities: list[BalanceSheetLine]
    equity: list[BalanceSheetLine]
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    current_period_profit: Decimal
    inventory_subledger_difference: Decimal | None = None


class BalanceSheetLedgerLine(BaseModel):
    """A posted journal line supporting a balance-sheet account balance."""

    journal_entry_id: uuid.UUID
    id: uuid.UUID
    entry_number: str
    entry_date: date
    status: str
    source_type: str
    source_id: uuid.UUID | None
    reference_number: str | None
    description: str
    line_description: str | None
    debit_amount: Decimal
    credit_amount: Decimal
    running_balance: Decimal


class BalanceSheetLedgerResponse(BaseModel):
    """Paginated journal history for a selected balance-sheet account."""

    account_id: uuid.UUID
    account_code: str
    account_name: str
    as_of_date: date
    period_start: date
    opening_balance: Decimal
    closing_balance: Decimal
    page: int
    page_size: int
    total: int
    items: list[BalanceSheetLedgerLine]


# Retain the accounting API terminology used by the Reports workspace.
AccountLedgerResponse = BalanceSheetLedgerResponse
