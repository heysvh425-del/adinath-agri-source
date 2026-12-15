"""Input and output schemas for financial-year, period, and backup workflows."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AccountingPeriodView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fiscal_year_id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    status: Literal["OPEN", "CLOSED"]
    closed_at: datetime | None = None
    closed_by_user_id: uuid.UUID | None = None


class FiscalYearCreate(BaseModel):
    name: str = Field(min_length=4, max_length=64)
    start_date: date
    end_date: date
    previous_fiscal_year_id: uuid.UUID | None = None
    custom_period: bool = False

    @model_validator(mode="after")
    def validate_range(self) -> "FiscalYearCreate":
        if self.end_date <= self.start_date:
            raise ValueError("End date must be after start date.")
        return self


class FiscalYearView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    status: Literal["OPEN", "CLOSED"]
    previous_fiscal_year_id: uuid.UUID | None = None
    opening_balance_journal_entry_id: uuid.UUID | None = None
    closed_at: datetime | None = None
    closed_by_user_id: uuid.UUID | None = None
    periods: list[AccountingPeriodView] = Field(default_factory=list)


class PeriodCloseRequest(BaseModel):
    confirm: bool


class ReopenPeriodRequest(BaseModel):
    reason: str = Field(min_length=8, max_length=500)


class FiscalYearCloseRequest(BaseModel):
    confirm: bool


class OpeningBalanceLine(BaseModel):
    account_id: uuid.UUID
    debit_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), max_digits=16, decimal_places=2)
    credit_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), max_digits=16, decimal_places=2)

    @model_validator(mode="after")
    def one_positive_side(self) -> "OpeningBalanceLine":
        if self.debit_amount < 0 or self.credit_amount < 0:
            raise ValueError("Opening balances cannot be negative; use the correct debit or credit side.")
        if (self.debit_amount > 0) == (self.credit_amount > 0):
            raise ValueError("Each opening balance line must have exactly one positive side.")
        return self


class OpeningBalanceCreate(BaseModel):
    reference_number: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=5, max_length=500)
    lines: list[OpeningBalanceLine] = Field(min_length=2, max_length=500)

    @model_validator(mode="after")
    def unique_accounts(self) -> "OpeningBalanceCreate":
        ids = [line.account_id for line in self.lines]
        if len(ids) != len(set(ids)):
            raise ValueError("Each account can appear only once in an opening balance entry.")
        return self


class OpeningBalanceResponse(BaseModel):
    fiscal_year_id: uuid.UUID
    journal_entry_id: uuid.UUID
    journal_entry_number: str
    entry_date: date
    total_debit: Decimal
    total_credit: Decimal


class DatabaseBackupView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    kind: Literal["MANUAL", "SCHEDULED", "SAFETY"]
    status: str
    sha256: str | None = None
    file_size_bytes: int | None = None
    database_name: str
    server_version: str | None = None
    schema_revision: str | None = None
    pg_dump_version: str | None = None
    created_by_user_id: uuid.UUID | None = None
    started_at: datetime
    completed_at: datetime | None = None
    last_operation_at: datetime | None = None
    last_operation_result: str | None = None
    error_summary: str | None = None


class BackupValidationView(BaseModel):
    backup_id: uuid.UUID
    valid: bool
    compatible: bool
    message: str
    archive_entries: int | None = None


class RestoreRequest(BaseModel):
    confirmation: str = Field(min_length=1, max_length=120)


class BackupCapabilitiesView(BaseModel):
    schedule_command: str
    test_restore_available: bool


class TestRestoreRequest(BaseModel):
    confirmation: str = Field(min_length=1, max_length=120)
