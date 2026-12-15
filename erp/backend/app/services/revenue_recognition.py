"""CA-confirmed revenue timing controls and transaction reconciliation."""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
import uuid

from fastapi import HTTPException, status
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import (
    Account,
    AuditLog,
    FiscalYear,
    JournalEntry,
    JournalEntryLine,
    RevenueRecognitionPolicyChange,
    SalesDelivery,
    SalesInvoice,
    SalesInvoiceItem,
    SalesReturn,
    ShopSettings,
    User,
)
from app.schemas.revenue_recognition import (
    RevenuePolicy,
    RevenueRecognitionConfigResponse,
    RevenueRecognitionDeliveryReference,
    RevenueRecognitionInvoiceRow,
    RevenueRecognitionProposalCreate,
    RevenueRecognitionProposalResponse,
    RevenueRecognitionReconciliationResponse,
    RevenueRecognitionReturnReference,
)

_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")
_IST = ZoneInfo("Asia/Kolkata")


def _money(value: Decimal | int | str | None) -> Decimal:
    return Decimal(value or 0).quantize(_CENT, rounding=ROUND_HALF_UP)


def _today() -> date:
    return datetime.now(_IST).date()


def _shop_settings(db: Session, *, lock: bool = False) -> ShopSettings:
    stmt = select(ShopSettings).order_by(ShopSettings.created_at.asc()).limit(1)
    if lock:
        stmt = stmt.with_for_update()
    settings = db.scalar(stmt)
    if settings is None:
        settings = ShopSettings(shop_name="ADINATH AGRO SERVICE")
        db.add(settings)
        db.flush()
    return settings


def _proposal_response(row: RevenueRecognitionPolicyChange) -> RevenueRecognitionProposalResponse:
    return RevenueRecognitionProposalResponse(
        id=row.id,
        policy=row.policy,
        status=row.status,
        effective_date=row.effective_date,
        proposed_by_user_id=row.proposed_by_user_id,
        proposed_at=row.proposed_at,
        approved_by_user_id=row.approved_by_user_id,
        approved_at=row.approved_at,
        ca_confirmation_reference=row.ca_confirmation_reference,
        proposal_note=row.proposal_note,
    )


def get_revenue_policy_for_date(db: Session, invoice_date: date) -> str:
    """Return only an approved effective policy; otherwise preserve pending status."""
    row = db.scalar(
        select(RevenueRecognitionPolicyChange)
        .where(
            RevenueRecognitionPolicyChange.status == "APPROVED",
            RevenueRecognitionPolicyChange.effective_date <= invoice_date,
        )
        .order_by(RevenueRecognitionPolicyChange.effective_date.desc(), RevenueRecognitionPolicyChange.approved_at.desc())
        .limit(1)
    )
    return row.policy if row is not None else "PENDING_CA_CONFIRMATION"


def get_revenue_recognition_config(db: Session) -> RevenueRecognitionConfigResponse:
    settings = _shop_settings(db)
    rows = list(
        db.scalars(
            select(RevenueRecognitionPolicyChange).order_by(
                RevenueRecognitionPolicyChange.effective_date.desc(),
                RevenueRecognitionPolicyChange.proposed_at.desc(),
            )
        )
    )
    pending = next((row for row in rows if row.status == "PENDING"), None)
    return RevenueRecognitionConfigResponse(
        configured_policy=settings.revenue_recognition_policy,
        configured_status=settings.revenue_recognition_policy_status,
        effective_date=settings.revenue_recognition_effective_date,
        ca_confirmation_reference=settings.revenue_recognition_ca_reference,
        approved_by_user_id=settings.revenue_recognition_approved_by_user_id,
        approved_at=settings.revenue_recognition_approved_at,
        effective_policy_today=get_revenue_policy_for_date(db, _today()),
        pending_proposal=_proposal_response(pending) if pending else None,
        history=[_proposal_response(row) for row in rows],
        legacy_posting_note=(
            "Existing and unapproved invoices retain their posted ledger treatment. This workflow never rewrites historical entries. "
            "A policy proposal affects only invoices dated on or after its approved effective date."
        ),
    )


def propose_revenue_recognition_policy(
    db: Session,
    *,
    payload: RevenueRecognitionProposalCreate,
    current_user: User,
) -> RevenueRecognitionProposalResponse:
    today = _today()
    if payload.effective_date < today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A revenue recognition policy cannot be made effective retroactively. Choose today or a future date.",
        )
    settings = _shop_settings(db, lock=True)
    pending = db.scalar(
        select(RevenueRecognitionPolicyChange)
        .where(RevenueRecognitionPolicyChange.status == "PENDING")
        .with_for_update()
    )
    if pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A revenue recognition policy proposal is already pending review.",
        )
    last_approved = db.scalar(
        select(RevenueRecognitionPolicyChange)
        .where(RevenueRecognitionPolicyChange.status == "APPROVED")
        .order_by(RevenueRecognitionPolicyChange.effective_date.desc())
        .limit(1)
    )
    if last_approved and payload.effective_date <= last_approved.effective_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The new effective date must be later than the latest approved policy date.",
        )

    row = RevenueRecognitionPolicyChange(
        policy=payload.policy,
        status="PENDING",
        effective_date=payload.effective_date,
        proposed_by_user_id=current_user.id,
        proposal_note=payload.proposal_note.strip() if payload.proposal_note and payload.proposal_note.strip() else None,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="REVENUE_POLICY_PROPOSED",
            entity_type="revenue_recognition_policy_changes",
            entity_id=row.id,
            after_data={"policy": row.policy, "status": row.status, "effective_date": row.effective_date.isoformat()},
        )
    )
    db.commit()
    db.refresh(row)
    return _proposal_response(row)


def approve_revenue_recognition_policy(
    db: Session,
    *,
    proposal_id: uuid.UUID,
    current_user: User,
    ca_confirmation_reference: str,
) -> RevenueRecognitionProposalResponse:
    row = db.scalar(
        select(RevenueRecognitionPolicyChange)
        .where(RevenueRecognitionPolicyChange.id == proposal_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revenue policy proposal not found.")
    if row.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a pending proposal can be approved.")
    if row.effective_date < _today():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The proposal's effective date has passed. Cancel it and create a new future-dated proposal.",
        )
    reference = ca_confirmation_reference.strip()
    if len(reference) < 3:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter the CA confirmation reference.")

    settings = _shop_settings(db, lock=True)
    previous = {
        "policy": settings.revenue_recognition_policy,
        "status": settings.revenue_recognition_policy_status,
        "effective_date": settings.revenue_recognition_effective_date.isoformat()
        if settings.revenue_recognition_effective_date else None,
    }
    now = datetime.now(_IST)
    row.status = "APPROVED"
    row.approved_by_user_id = current_user.id
    row.approved_at = now
    row.ca_confirmation_reference = reference
    settings.revenue_recognition_policy = row.policy
    settings.revenue_recognition_policy_status = "APPROVED"
    settings.revenue_recognition_effective_date = row.effective_date
    settings.revenue_recognition_ca_reference = reference
    settings.revenue_recognition_approved_by_user_id = current_user.id
    settings.revenue_recognition_approved_at = now
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="REVENUE_POLICY_CA_APPROVED",
            entity_type="revenue_recognition_policy_changes",
            entity_id=row.id,
            before_data=previous,
            after_data={
                "policy": row.policy,
                "status": row.status,
                "effective_date": row.effective_date.isoformat(),
                "ca_confirmation_reference": reference,
            },
        )
    )
    db.commit()
    db.refresh(row)
    return _proposal_response(row)


def cancel_revenue_recognition_proposal(
    db: Session,
    *,
    proposal_id: uuid.UUID,
    current_user: User,
) -> RevenueRecognitionProposalResponse:
    row = db.scalar(
        select(RevenueRecognitionPolicyChange)
        .where(RevenueRecognitionPolicyChange.id == proposal_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revenue policy proposal not found.")
    if row.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a pending proposal can be cancelled.")
    row.status = "CANCELLED"
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="REVENUE_POLICY_CANCELLED",
            entity_type="revenue_recognition_policy_changes",
            entity_id=row.id,
            after_data={"policy": row.policy, "status": row.status, "effective_date": row.effective_date.isoformat()},
        )
    )
    db.commit()
    db.refresh(row)
    return _proposal_response(row)


def get_revenue_recognition_reconciliation(
    db: Session,
    *,
    from_date: date | None,
    to_date: date | None,
    fiscal_year_id: uuid.UUID | None,
) -> RevenueRecognitionReconciliationResponse:
    fy_name = None
    if fiscal_year_id:
        fy = db.get(FiscalYear, fiscal_year_id)
        if fy is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial year not found.")
        fy_name = fy.name
        from_date = max(from_date, fy.start_date) if from_date else fy.start_date
        to_date = min(to_date, fy.end_date) if to_date else fy.end_date
    if from_date is None or to_date is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Choose a financial year or provide both From and To dates.",
        )
    if from_date > to_date:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="From date must be on or before To date.")

    settings = _shop_settings(db)
    reversal_invoice = aliased(SalesInvoice)
    period_touch = or_(
        SalesInvoice.invoice_date.between(from_date, to_date),
        exists(
            select(SalesDelivery.id).where(
                SalesDelivery.invoice_id == SalesInvoice.id,
                SalesDelivery.delivery_date.between(from_date, to_date),
            )
        ),
        exists(
            select(SalesReturn.id).where(
                SalesReturn.invoice_id == SalesInvoice.id,
                SalesReturn.status == "POSTED",
                SalesReturn.return_date.between(from_date, to_date),
            )
        ),
        exists(
            select(reversal_invoice.id).where(
                reversal_invoice.reversal_of_invoice_id == SalesInvoice.id,
                reversal_invoice.invoice_date.between(from_date, to_date),
            )
        ),
    )
    invoices = list(
        db.scalars(
            select(SalesInvoice)
            .where(
                SalesInvoice.financial_status.in_(("POSTED", "REVERSED")),
                SalesInvoice.reversal_of_invoice_id.is_(None),
                SalesInvoice.invoice_date <= to_date,
                period_touch,
            )
            .order_by(SalesInvoice.invoice_date.asc(), SalesInvoice.invoice_number.asc())
        )
    )
    rows: list[RevenueRecognitionInvoiceRow] = []
    policy_pending_count = 0
    review_count = 0
    invoice_basis_total = _ZERO
    delivery_basis_total = _ZERO
    revenue_ledger_total = _ZERO
    deferred_total = _ZERO

    for invoice in invoices:
        reversal_invoices = list(
            db.scalars(
                select(SalesInvoice).where(
                    SalesInvoice.reversal_of_invoice_id == invoice.id,
                    SalesInvoice.invoice_date <= to_date,
                )
            )
        )
        reversed_as_of_date = bool(reversal_invoices)
        deliveries = list(
            db.scalars(
                select(SalesDelivery)
                .where(SalesDelivery.invoice_id == invoice.id, SalesDelivery.delivery_date <= to_date)
                .order_by(SalesDelivery.delivery_date.asc(), SalesDelivery.delivery_number.asc())
            )
        )
        returns = list(
            db.scalars(
                select(SalesReturn)
                .where(
                    SalesReturn.invoice_id == invoice.id,
                    SalesReturn.status == "POSTED",
                    SalesReturn.return_date <= to_date,
                )
                .order_by(SalesReturn.return_date.asc(), SalesReturn.return_number.asc())
            )
        )
        returned_value_by_return = {
            ret.id: _money(sum((_money(line.taxable_amount) for line in ret.items), _ZERO) + _money(ret.round_off_amount))
            for ret in returns
        }
        returns_total = _money(sum(returned_value_by_return.values(), _ZERO))
        invoice_gross_basis = _money(invoice.taxable_after_discount + invoice.round_off_amount)
        invoice_basis = _ZERO if reversed_as_of_date else max(_ZERO, _money(invoice_gross_basis - returns_total))

        delivered_item_amount = _ZERO
        delivered_quantity_by_line: dict[uuid.UUID, Decimal] = {}
        for delivery in deliveries:
            for delivery_item in delivery.items:
                delivered_quantity_by_line[delivery_item.invoice_item_id] = (
                    delivered_quantity_by_line.get(delivery_item.invoice_item_id, Decimal("0"))
                    + delivery_item.delivered_base_qty
                )
        for line in invoice.items:
            qty = min(delivered_quantity_by_line.get(line.id, Decimal("0")), line.base_quantity)
            if qty >= line.base_quantity:
                delivered_item_amount += _money(line.taxable_amount)
            elif qty > 0:
                delivered_item_amount += _money(_money(line.taxable_amount) * qty / line.base_quantity)
        all_delivered_as_of_date = bool(invoice.items) and all(
            delivered_quantity_by_line.get(line.id, Decimal("0")) >= line.base_quantity for line in invoice.items
        ) and any(delivery.delivery_date <= to_date for delivery in deliveries)
        delivery_gross_basis = _money(delivered_item_amount + (invoice.round_off_amount if all_delivered_as_of_date else _ZERO))
        delivery_basis = _ZERO if reversed_as_of_date else max(_ZERO, _money(delivery_gross_basis - returns_total))

        reversal_invoice_ids = [reversal.id for reversal in reversal_invoices]
        source_ids: set[uuid.UUID] = {invoice.id, *reversal_invoice_ids}
        source_types = {"SALES_INVOICE", "SALES_INVOICE_REVERSAL"}
        source_ids.update(delivery.id for delivery in deliveries)
        source_types.add("SALES_REVENUE_RECOGNITION")
        source_ids.update(ret.id for ret in returns)
        source_types.add("SALES_RETURN")
        journal_entries = list(
            db.scalars(
                select(JournalEntry).where(
                    JournalEntry.source_type.in_(source_types),
                    JournalEntry.source_id.in_(source_ids),
                    JournalEntry.status.in_(("POSTED", "REVERSED")),
                    JournalEntry.entry_date <= to_date,
                )
            )
        ) if source_ids else []
        account_rows = {row.code: row.id for row in db.scalars(select(Account).where(Account.code.in_(("4100", "4110", "2230"))))}
        entry_ids = [entry.id for entry in journal_entries]
        ledger_net = _ZERO
        deferred_balance = _ZERO
        if entry_ids:
            lines = list(
                db.scalars(
                    select(JournalEntryLine).where(
                        JournalEntryLine.journal_entry_id.in_(entry_ids),
                        JournalEntryLine.account_id.in_(account_rows.values()),
                    )
                )
            )
            for line in lines:
                account_code = next((code for code, account_id in account_rows.items() if account_id == line.account_id), None)
                if account_code == "4100":
                    ledger_net += line.credit_amount - line.debit_amount
                elif account_code == "4110":
                    ledger_net -= line.debit_amount - line.credit_amount
                elif account_code == "2230":
                    deferred_balance += line.credit_amount - line.debit_amount
        ledger_net = _money(ledger_net)
        deferred_balance = _money(deferred_balance)

        invoice_entry = next(
            (entry for entry in journal_entries if entry.source_type == "SALES_INVOICE" and entry.source_id == invoice.id),
            None,
        )
        delivery_references = [
            RevenueRecognitionDeliveryReference(
                delivery_id=delivery.id,
                delivery_number=delivery.delivery_number,
                delivery_date=delivery.delivery_date,
                quantity=_money(sum((item.delivered_base_qty for item in delivery.items), Decimal("0"))),
                cogs_value=_money(delivery.total_cogs_value),
                cogs_journal_entry_id=delivery.journal_entry_id,
                cogs_journal_entry_number=delivery.journal_entry.entry_number if delivery.journal_entry else None,
                revenue_journal_entry_id=delivery.revenue_journal_entry_id,
                revenue_journal_entry_number=delivery.revenue_journal_entry.entry_number if delivery.revenue_journal_entry else None,
            )
            for delivery in deliveries
        ]
        return_references = [
            RevenueRecognitionReturnReference(
                sales_return_id=ret.id,
                return_number=ret.return_number,
                credit_note_number=ret.credit_note_number,
                return_date=ret.return_date,
                net_revenue_reduction=returned_value_by_return[ret.id],
                journal_entry_id=ret.return_journal_entry_id,
                journal_entry_number=ret.return_journal_entry.entry_number if ret.return_journal_entry else None,
            )
            for ret in returns
        ]

        policy = invoice.revenue_recognition_policy_snapshot
        if policy in (None, "PENDING_CA_CONFIRMATION"):
            policy_pending_count += 1
            expected = None
            reconciliation_status = "POLICY_PENDING"
            ledger_difference = None
        else:
            expected = invoice_basis if policy == "INVOICE_DATE" else delivery_basis
            ledger_difference = _money(ledger_net - expected)
            reconciliation_status = "MATCHED" if ledger_difference == _ZERO else "REVIEW_REQUIRED"
            if reconciliation_status == "REVIEW_REQUIRED":
                review_count += 1

        invoice_basis_total += invoice_basis
        delivery_basis_total += delivery_basis
        revenue_ledger_total += ledger_net
        deferred_total += deferred_balance
        rows.append(
            RevenueRecognitionInvoiceRow(
                invoice_id=invoice.id,
                invoice_number=invoice.invoice_number,
                invoice_date=invoice.invoice_date,
                posted_at=invoice.posted_at,
                customer_name=invoice.customer_name_snapshot,
                invoice_status=invoice.financial_status,
                payment_status=invoice.payment_status,
                delivery_status=invoice.delivery_status,
                amount_received=_money(invoice.amount_received),
                credit_note_applied=_money(invoice.credit_note_applied),
                outstanding_amount=_money(invoice.outstanding_amount),
                policy_snapshot=policy,
                invoice_basis_net=invoice_basis,
                delivery_basis_net=delivery_basis,
                revenue_ledger_net=ledger_net,
                deferred_revenue_balance=deferred_balance,
                invoice_vs_delivery_difference=_money(invoice_basis - delivery_basis),
                ledger_vs_expected_difference=ledger_difference,
                reconciliation_status=reconciliation_status,
                invoice_journal_entry_id=invoice_entry.id if invoice_entry else None,
                invoice_journal_entry_number=invoice_entry.entry_number if invoice_entry else None,
                reversal_journal_entry_numbers=[
                    entry.entry_number for entry in journal_entries
                    if entry.source_type == "SALES_INVOICE_REVERSAL"
                ],
                delivery_references=delivery_references,
                return_references=return_references,
            )
        )

    warnings: list[str] = []
    if policy_pending_count:
        warnings.append(
            f"{policy_pending_count} invoice(s) have no CA-approved policy snapshot. Their historical ledger treatment is shown as recorded and requires accountant review."
        )
    if review_count:
        warnings.append(f"{review_count} invoice(s) have ledger differences against the approved policy basis.")
    if settings.revenue_recognition_policy_status != "APPROVED":
        warnings.append("Revenue recognition policy is pending CA confirmation; no new approved policy is currently configured.")
    warnings.append("This is an internal reconciliation report; it does not determine the legally correct revenue recognition policy.")
    warnings.append("The period includes invoices dated in range or linked deliveries, returns, or reversals dated in range; balances and recognition bases are shown cumulatively as of the To date.")
    return RevenueRecognitionReconciliationResponse(
        from_date=from_date,
        to_date=to_date,
        fiscal_year_name=fy_name,
        configured_policy_status=settings.revenue_recognition_policy_status,
        configured_policy=settings.revenue_recognition_policy,
        invoice_count=len(rows),
        policy_pending_count=policy_pending_count,
        review_count=review_count,
        invoice_basis_total=_money(invoice_basis_total),
        delivery_basis_total=_money(delivery_basis_total),
        revenue_ledger_total=_money(revenue_ledger_total),
        deferred_revenue_total=_money(deferred_total),
        rows=rows,
        warnings=warnings,
    )
