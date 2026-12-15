"""Build an as-of Balance Sheet exclusively from posted double-entry ledger records."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import uuid

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.accounting import Account, JournalEntry, JournalEntryLine
from app.schemas.balance_sheet import (
    BalanceSheetLedgerLine,
    BalanceSheetLedgerResponse,
    BalanceSheetLine,
    BalanceSheetResponse,
    BalanceSheetSection,
)
from app.schemas.insights import FiscalYearFilterOption
from app.services.insights import _indian_fy_for_date, list_selectable_fiscal_years

_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")


def _q2(value: Decimal | int | None) -> Decimal:
    return Decimal(value or 0).quantize(_CENT, rounding=ROUND_HALF_UP)


def _resolve_balance_sheet_period(
    db: Session,
    *,
    as_of_date: date | None,
    fiscal_year_id: uuid.UUID | None,
    fiscal_year_code: str | None,
) -> tuple[list[FiscalYearFilterOption], FiscalYearFilterOption, date]:
    options = list_selectable_fiscal_years(db)
    selected: FiscalYearFilterOption | None = None
    if fiscal_year_id is not None:
        selected = next((item for item in options if item.id == str(fiscal_year_id)), None)
        if selected is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial year was not found.")
    elif fiscal_year_code:
        code = fiscal_year_code.strip().lower()
        selected = next((item for item in options if item.code.lower() == code), None)
        if selected is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial year was not found.")

    report_date = as_of_date or date.today()
    if selected is None:
        selected = next((item for item in options if item.start_date <= report_date <= item.end_date), None)
        if selected is None:
            code, start, end = _indian_fy_for_date(report_date)
            selected = FiscalYearFilterOption(
                id=None,
                code=code,
                label=f"FY {code} (Apr {start.year} – Mar {end.year})",
                start_date=start,
                end_date=end,
                source="calendar_fy",
            )
            options.append(selected)
            options.sort(key=lambda item: item.start_date, reverse=True)
    elif as_of_date is None:
        today = date.today()
        report_date = min(max(today, selected.start_date), selected.end_date)

    if not selected.start_date <= report_date <= selected.end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The report date must fall within the selected financial year.",
        )
    return options, selected, report_date


def _account_period_totals(
    db: Session,
    *,
    period_start: date,
    as_of_date: date,
) -> dict[uuid.UUID, tuple[Decimal, Decimal, Decimal, Decimal]]:
    """Return opening debit/credit and in-period debit/credit for every account."""
    opening_debit = func.coalesce(
        func.sum(case((JournalEntry.entry_date < period_start, JournalEntryLine.debit_amount), else_=0)), 0
    )
    opening_credit = func.coalesce(
        func.sum(case((JournalEntry.entry_date < period_start, JournalEntryLine.credit_amount), else_=0)), 0
    )
    period_debit = func.coalesce(
        func.sum(
            case(
                (
                    JournalEntry.entry_date.between(period_start, as_of_date),
                    JournalEntryLine.debit_amount,
                ),
                else_=0,
            )
        ),
        0,
    )
    period_credit = func.coalesce(
        func.sum(
            case(
                (
                    JournalEntry.entry_date.between(period_start, as_of_date),
                    JournalEntryLine.credit_amount,
                ),
                else_=0,
            )
        ),
        0,
    )
    rows = db.execute(
        select(
            JournalEntryLine.account_id,
            opening_debit,
            opening_credit,
            period_debit,
            period_credit,
        )
        .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
        .where(
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date <= as_of_date,
        )
        .group_by(JournalEntryLine.account_id)
    ).all()
    return {
        row.account_id: (_q2(row[1]), _q2(row[2]), _q2(row[3]), _q2(row[4]))
        for row in rows
    }


def _normal_balance(account: Account, debit: Decimal, credit: Decimal) -> Decimal:
    return _q2(debit - credit if account.normal_balance == "DEBIT" else credit - debit)


def _profit_effect(account: Account, debit: Decimal, credit: Decimal) -> Decimal:
    """Revenue credits increase profit; expense debits reduce it."""
    if account.account_type == "REVENUE":
        return _q2(credit - debit)
    if account.account_type == "EXPENSE":
        return _q2(credit - debit)
    return _ZERO


def get_balance_sheet(
    db: Session,
    *,
    as_of_date: date | None = None,
    fiscal_year_id: uuid.UUID | None = None,
    fiscal_year_code: str | None = None,
    fy_code: str | None = None,
) -> BalanceSheetResponse:
    """Calculate opening and closing balances, carrying historical net earnings into equity."""
    available, fy, report_date = _resolve_balance_sheet_period(
        db,
        as_of_date=as_of_date,
        fiscal_year_id=fiscal_year_id,
        fiscal_year_code=fiscal_year_code or fy_code,
    )
    totals = _account_period_totals(db, period_start=fy.start_date, as_of_date=report_date)
    # Historical reports must retain balances from accounts that have since been disabled.
    accounts = list(db.scalars(select(Account).order_by(Account.code)).all())

    section_labels = {
        "ASSET": "Assets",
        "LIABILITY": "Liabilities",
        "EQUITY": "Equity",
    }
    section_lines: dict[str, list[BalanceSheetLine]] = {key: [] for key in section_labels}
    opening_totals = {key: _ZERO for key in section_labels}
    closing_totals = {key: _ZERO for key in section_labels}
    current_period_profit = _ZERO
    current_period_debits = _ZERO
    current_period_credits = _ZERO
    prior_retained_earnings = _ZERO

    for account in accounts:
        opening_debit, opening_credit, period_debit, period_credit = totals.get(
            account.id, (_ZERO, _ZERO, _ZERO, _ZERO)
        )
        opening = _normal_balance(account, opening_debit, opening_credit)
        movement = _normal_balance(account, period_debit, period_credit)
        closing = _q2(opening + movement)

        if account.account_type in {"REVENUE", "EXPENSE"}:
            # Prior-year P&L balances are carried into retained earnings. Current-year
            # P&L is shown as its own equity line, since the ERP does not post closing JEs.
            prior_retained_earnings = _q2(
                prior_retained_earnings + _profit_effect(account, opening_debit, opening_credit)
            )
            current_period_profit = _q2(
                current_period_profit + _profit_effect(account, period_debit, period_credit)
            )
            current_period_debits = _q2(current_period_debits + period_debit)
            current_period_credits = _q2(current_period_credits + period_credit)
            continue

        if account.account_type not in section_lines:
            continue
        if opening == _ZERO and closing == _ZERO:
            continue
        section_lines[account.account_type].append(
            BalanceSheetLine(
                account_id=account.id,
                account_code=account.code,
                account_name=account.name,
                code=account.code,
                name=account.name,
                source="POSTED_GENERAL_LEDGER",
                opening_balance=opening,
                period_debit=period_debit,
                period_credit=period_credit,
                period_change=movement,
                closing_balance=closing,
            )
        )
        opening_totals[account.account_type] = _q2(opening_totals[account.account_type] + opening)
        closing_totals[account.account_type] = _q2(closing_totals[account.account_type] + closing)

    for code, label, amount, period_debit, period_credit in (
        ("RETAINED-EARNINGS", "Retained earnings brought forward", prior_retained_earnings, _ZERO, _ZERO),
        (
            "CURRENT-PERIOD-PROFIT",
            "Current-period profit / (loss)",
            current_period_profit,
            current_period_debits,
            current_period_credits,
        ),
    ):
        if amount == _ZERO:
            continue
        opening_amount = amount if code == "RETAINED-EARNINGS" else _ZERO
        closing_amount = amount
        section_lines["EQUITY"].append(
            BalanceSheetLine(
                account_code=code,
                account_name=label,
                code=code,
                name=label,
                source="DERIVED_FROM_POSTED_REVENUE_AND_EXPENSE_JOURNALS",
                opening_balance=opening_amount,
                period_debit=period_debit,
                period_credit=period_credit,
                period_change=closing_amount - opening_amount,
                closing_balance=closing_amount,
                is_calculated=True,
            )
        )
        opening_totals["EQUITY"] = _q2(opening_totals["EQUITY"] + opening_amount)
        closing_totals["EQUITY"] = _q2(closing_totals["EQUITY"] + closing_amount)

    sections = [
        BalanceSheetSection(
            section=key,
            label=section_labels[key],
            opening_total=opening_totals[key],
            closing_total=closing_totals[key],
            lines=section_lines[key],
        )
        for key in section_labels
    ]
    opening_difference = _q2(
        opening_totals["ASSET"] - opening_totals["LIABILITY"] - opening_totals["EQUITY"]
    )
    closing_difference = _q2(
        closing_totals["ASSET"] - closing_totals["LIABILITY"] - closing_totals["EQUITY"]
    )
    posted_entry_count = db.scalar(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date <= report_date,
        )
    ) or 0
    issues = [
        message
        for message, difference in (
            (f"Opening ledger does not balance by {_q2(opening_difference)}.", opening_difference),
            (f"Closing ledger does not balance by {_q2(closing_difference)}.", closing_difference),
        )
        if difference != _ZERO
    ]
    if posted_entry_count == 0:
        issues.append(
            "No posted accounting entries exist by this date. Balances are zero because the ledger has no recorded history."
        )
    report_status = (
        "OUT_OF_BALANCE"
        if opening_difference != _ZERO or closing_difference != _ZERO
        else "INCOMPLETE"
        if posted_entry_count == 0
        else "RECONCILED"
    )
    return BalanceSheetResponse(
        as_of_date=report_date,
        financial_year_id=uuid.UUID(fy.id) if fy.id else None,
        financial_year_code=fy.code,
        financial_year_label=fy.label,
        financial_year_start=fy.start_date,
        opening_date=fy.start_date - timedelta(days=1),
        period_start=fy.start_date,
        available_financial_years=available,
        sections=sections,
        opening_assets=opening_totals["ASSET"],
        opening_liabilities=opening_totals["LIABILITY"],
        opening_equity=opening_totals["EQUITY"],
        closing_assets=closing_totals["ASSET"],
        closing_liabilities=closing_totals["LIABILITY"],
        closing_equity=closing_totals["EQUITY"],
        opening_difference=opening_difference,
        closing_difference=closing_difference,
        opening_balanced=opening_difference == _ZERO,
        closing_balanced=closing_difference == _ZERO,
        basis=(
            "Posted and reversed double-entry journal lines through the report date. Drafts are excluded. "
            "Prior-period revenue/expense balances are carried as retained earnings; current-period net "
            "profit or loss is derived from posted revenue and expense ledgers."
        ),
        status=report_status,
        issues=issues,
        assets=section_lines["ASSET"],
        liabilities=section_lines["LIABILITY"],
        equity=section_lines["EQUITY"],
        total_assets=closing_totals["ASSET"],
        total_liabilities=closing_totals["LIABILITY"],
        total_equity=closing_totals["EQUITY"],
        current_period_profit=current_period_profit,
        inventory_subledger_difference=None,
    )


def get_balance_sheet_account_ledger(
    db: Session,
    *,
    account_id: uuid.UUID,
    as_of_date: date,
    from_date: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> BalanceSheetLedgerResponse:
    """Return journal lines supporting an account balance up to and including the report date."""
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ledger account was not found.")
    start_date = from_date or date.min
    if start_date > as_of_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Ledger start date cannot be later than its end date.",
        )
    opening_row = db.execute(
        select(
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
        .where(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date < start_date,
        )
    ).one()
    opening = _normal_balance(account, _q2(opening_row[0]), _q2(opening_row[1]))
    signed_amount = (
        JournalEntryLine.debit_amount - JournalEntryLine.credit_amount
        if account.normal_balance == "DEBIT"
        else JournalEntryLine.credit_amount - JournalEntryLine.debit_amount
    )
    order = (JournalEntry.entry_date.asc(), JournalEntry.entry_number.asc(), JournalEntryLine.line_number.asc())
    running_balance = opening + func.sum(signed_amount).over(order_by=order, rows=(None, 0))
    base = (
        select(JournalEntry, JournalEntryLine)
        .join(JournalEntryLine, JournalEntryLine.journal_entry_id == JournalEntry.id)
        .where(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date >= start_date,
            JournalEntry.entry_date <= as_of_date,
        )
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(
        select(JournalEntry, JournalEntryLine, running_balance)
        .join(JournalEntryLine, JournalEntryLine.journal_entry_id == JournalEntry.id)
        .where(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date >= start_date,
            JournalEntry.entry_date <= as_of_date,
        )
        .order_by(JournalEntry.entry_date.desc(), JournalEntry.entry_number.desc(), JournalEntryLine.line_number.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    period_row = db.execute(
        select(
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
        .where(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status.in_(("POSTED", "REVERSED")),
            JournalEntry.entry_date >= start_date,
            JournalEntry.entry_date <= as_of_date,
        )
    ).one()
    closing = _q2(opening + (period_row[0] - period_row[1] if account.normal_balance == "DEBIT" else period_row[1] - period_row[0]))
    return BalanceSheetLedgerResponse(
        account_id=account.id,
        account_code=account.code,
        account_name=account.name,
        as_of_date=as_of_date,
        period_start=start_date,
        opening_balance=opening,
        closing_balance=closing,
        page=page,
        page_size=page_size,
        total=total,
        items=[
            BalanceSheetLedgerLine(
                journal_entry_id=entry.id,
                id=line.id,
                entry_number=entry.entry_number,
                entry_date=entry.entry_date,
                status=entry.status,
                source_type=entry.source_type,
                source_id=entry.source_id,
                reference_number=entry.reference_number,
                description=entry.description,
                line_description=line.description,
                debit_amount=line.debit_amount,
                credit_amount=line.credit_amount,
                running_balance=_q2(balance),
            )
            for entry, line, balance in rows
        ],
    )


def get_account_ledger(
    db: Session,
    *,
    account_id: uuid.UUID,
    from_date: date,
    to_date: date,
    page: int = 1,
    page_size: int = 50,
) -> BalanceSheetLedgerResponse:
    """Compatibility entry point for the accounting module's ledger drill-down route."""
    return get_balance_sheet_account_ledger(
        db,
        account_id=account_id,
        as_of_date=to_date,
        from_date=from_date,
        page=page,
        page_size=page_size,
    )
