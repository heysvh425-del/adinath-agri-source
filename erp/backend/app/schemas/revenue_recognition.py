"""CA-confirmed revenue timing workflow and invoice/delivery reconciliation schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, Field, model_validator


RevenuePolicy = Literal["INVOICE_DATE", "DELIVERY_DATE"]


class RevenueRecognitionProposalCreate(BaseModel):
    policy: RevenuePolicy
    effective_date: date
    proposal_note: str | None = Field(default=None, max_length=500)


class RevenueRecognitionApprovalRequest(BaseModel):
    ca_confirmed: Literal[True]
    ca_confirmation_reference: str = Field(min_length=3, max_length=160)

    @model_validator(mode="after")
    def validate_reference(self) -> "RevenueRecognitionApprovalRequest":
        if not self.ca_confirmation_reference.strip():
            raise ValueError("Enter the CA confirmation reference.")
        self.ca_confirmation_reference = self.ca_confirmation_reference.strip()
        return self


class RevenueRecognitionProposalResponse(BaseModel):
    id: uuid.UUID
    policy: RevenuePolicy
    status: str
    effective_date: date
    proposed_by_user_id: uuid.UUID
    proposed_at: datetime
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    ca_confirmation_reference: str | None
    proposal_note: str | None


class RevenueRecognitionConfigResponse(BaseModel):
    configured_policy: str
    configured_status: str
    effective_date: date | None
    ca_confirmation_reference: str | None
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    effective_policy_today: str
    pending_proposal: RevenueRecognitionProposalResponse | None
    history: list[RevenueRecognitionProposalResponse]
    legacy_posting_note: str


class RevenueRecognitionDeliveryReference(BaseModel):
    delivery_id: uuid.UUID
    delivery_number: str
    delivery_date: date
    quantity: Decimal
    cogs_value: Decimal
    cogs_journal_entry_id: uuid.UUID | None
    cogs_journal_entry_number: str | None
    revenue_journal_entry_id: uuid.UUID | None
    revenue_journal_entry_number: str | None


class RevenueRecognitionReturnReference(BaseModel):
    sales_return_id: uuid.UUID
    return_number: str
    credit_note_number: str | None
    return_date: date
    net_revenue_reduction: Decimal
    journal_entry_id: uuid.UUID | None
    journal_entry_number: str | None


class RevenueRecognitionInvoiceRow(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    invoice_date: date
    posted_at: datetime | None
    customer_name: str
    invoice_status: str
    payment_status: str
    delivery_status: str
    amount_received: Decimal
    credit_note_applied: Decimal
    outstanding_amount: Decimal
    policy_snapshot: str | None
    invoice_basis_net: Decimal
    delivery_basis_net: Decimal
    revenue_ledger_net: Decimal
    deferred_revenue_balance: Decimal
    invoice_vs_delivery_difference: Decimal
    ledger_vs_expected_difference: Decimal | None
    reconciliation_status: str
    invoice_journal_entry_id: uuid.UUID | None
    invoice_journal_entry_number: str | None
    reversal_journal_entry_numbers: list[str]
    delivery_references: list[RevenueRecognitionDeliveryReference]
    return_references: list[RevenueRecognitionReturnReference]


class RevenueRecognitionReconciliationResponse(BaseModel):
    from_date: date
    to_date: date
    fiscal_year_name: str | None
    configured_policy_status: str
    configured_policy: str
    invoice_count: int
    policy_pending_count: int
    review_count: int
    invoice_basis_total: Decimal
    delivery_basis_total: Decimal
    revenue_ledger_total: Decimal
    deferred_revenue_total: Decimal
    rows: list[RevenueRecognitionInvoiceRow]
    warnings: list[str]
