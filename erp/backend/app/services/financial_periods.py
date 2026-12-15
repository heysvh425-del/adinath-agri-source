"""Financial-year creation, month periods, opening balances, and close controls."""

from calendar import monthrange
from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.accounting import Account, JournalEntry
from app.models.auth import User
from app.models.governance import AccountingPeriod, AuditLog, FiscalYear
from app.schemas.accounting import JournalLineInput
from app.schemas.governance import (
    FiscalYearCreate,
    OpeningBalanceCreate,
    PeriodCloseRequest,
    ReopenPeriodRequest,
)
from app.services.accounting import create_journal_internal


def _audit(
    db: Session,
    *,
    user_id: uuid.UUID,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    before: dict | None,
    after: dict | None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before_data=before,
            after_data=after,
        )
    )


def list_fiscal_years(db: Session) -> list[FiscalYear]:
    """Return configured years with their monthly periods for selectors and administration."""
    return list(
        db.scalars(
            select(FiscalYear)
            .options(selectinload(FiscalYear.periods))
            .order_by(FiscalYear.start_date.desc())
        ).all()
    )


def _monthly_periods(start: date, end: date) -> list[AccountingPeriod]:
    periods: list[AccountingPeriod] = []
    cursor = start
    while cursor <= end:
        month_start = cursor.replace(day=1)
        month_end = cursor.replace(day=monthrange(cursor.year, cursor.month)[1])
        period_end = min(month_end, end)
        periods.append(
            AccountingPeriod(
                name=cursor.strftime("%b %Y"),
                start_date=cursor,
                end_date=period_end,
                status="OPEN",
            )
        )
        cursor = period_end.fromordinal(period_end.toordinal() + 1)
    return periods


def create_fiscal_year(
    db: Session,
    *,
    payload: FiscalYearCreate,
    user: User,
    allow_custom_period: bool,
) -> FiscalYear:
    """Create a year and its monthly periods without modifying existing history."""
    if payload.end_date <= payload.start_date:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Financial year end must follow its start date.")

    standard_end = date(payload.start_date.year + 1, 3, 31) if payload.start_date.month == 4 and payload.start_date.day == 1 else None
    standard_indian_year = standard_end == payload.end_date
    if not standard_indian_year and not (payload.custom_period and allow_custom_period):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Use 1 April through 31 March. A custom period requires owner or admin authority and explicit configuration.",
        )
    if payload.custom_period and not allow_custom_period:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner or admin can configure a custom financial year.")

    previous: FiscalYear | None = None
    if payload.previous_fiscal_year_id:
        previous = db.get(FiscalYear, payload.previous_fiscal_year_id)
        if previous is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Previous financial year was not found.")
        if previous.end_date.toordinal() + 1 != payload.start_date.toordinal():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The selected previous year must end the day before this year begins.")

    fy = FiscalYear(
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        previous_fiscal_year_id=previous.id if previous else None,
        status="OPEN",
    )
    fy.periods = _monthly_periods(payload.start_date, payload.end_date)
    db.add(fy)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This financial year overlaps or duplicates an existing year.") from exc
    _audit(
        db,
        user_id=user.id,
        action="CREATE",
        entity_type="FISCAL_YEAR",
        entity_id=fy.id,
        before=None,
        after={"name": fy.name, "start_date": fy.start_date.isoformat(), "end_date": fy.end_date.isoformat(), "period_count": len(fy.periods)},
    )
    db.commit()
    db.refresh(fy)
    return fy


def _period_journal_counts(db: Session, period: AccountingPeriod) -> tuple[int, int]:
    drafts = db.scalar(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.entry_date.between(period.start_date, period.end_date),
            JournalEntry.status == "DRAFT",
        )
    ) or 0
    posted = db.scalar(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.entry_date.between(period.start_date, period.end_date),
            JournalEntry.status.in_(("POSTED", "REVERSED")),
        )
    ) or 0
    return int(drafts), int(posted)


def period_readiness(db: Session, period_id: uuid.UUID) -> dict:
    period = db.get(AccountingPeriod, period_id)
    if period is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accounting period was not found.")
    drafts, posted = _period_journal_counts(db, period)
    return {
        "period_id": period.id,
        "status": period.status,
        "draft_journal_count": drafts,
        "posted_journal_count": posted,
        "can_close": period.status == "OPEN" and drafts == 0,
        "warnings": ([f"{posted} posted journal entries will remain unchanged and will appear in reports."] if posted else [])
        + ([f"Resolve {drafts} draft journal entries before closing this period."] if drafts else []),
    }


def close_period(
    db: Session,
    *,
    period_id: uuid.UUID,
    payload: PeriodCloseRequest,
    user: User,
) -> AccountingPeriod:
    period = db.scalar(select(AccountingPeriod).where(AccountingPeriod.id == period_id).with_for_update())
    if period is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accounting period was not found.")
    if period.status == "CLOSED":
        raise HTTPException(status.HTTP_409_CONFLICT, "This accounting period is already closed.")
    if not payload.confirm:
        raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED, "Explicit period-close confirmation is required.")
    readiness = period_readiness(db, period.id)
    if not readiness["can_close"]:
        raise HTTPException(status.HTTP_409_CONFLICT, {"message": "Draft entries must be resolved before closing.", **readiness})
    now = datetime.now(timezone.utc)
    period.status = "CLOSED"
    period.closed_at = now
    period.closed_by_user_id = user.id
    _audit(
        db,
        user_id=user.id,
        action="CLOSE",
        entity_type="ACCOUNTING_PERIOD",
        entity_id=period.id,
        before={"status": "OPEN"},
        after={"status": "CLOSED", "closed_at": now.isoformat(), "posted_journals_preserved": readiness["posted_journal_count"]},
    )
    db.commit()
    db.refresh(period)
    return period


def reopen_period(db: Session, *, period_id: uuid.UUID, payload: ReopenPeriodRequest, user: User) -> AccountingPeriod:
    period = db.scalar(select(AccountingPeriod).where(AccountingPeriod.id == period_id).with_for_update())
    if period is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accounting period was not found.")
    if period.status != "CLOSED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a closed accounting period can be reopened.")
    fy = db.get(FiscalYear, period.fiscal_year_id)
    if fy is None or fy.status != "OPEN":
        raise HTTPException(status.HTTP_409_CONFLICT, "Reopen the financial year first; its periods remain independently controlled.")
    before = {"status": period.status, "closed_at": period.closed_at.isoformat() if period.closed_at else None}
    period.status = "OPEN"
    period.closed_at = None
    period.closed_by_user_id = None
    _audit(
        db,
        user_id=user.id,
        action="REOPEN",
        entity_type="ACCOUNTING_PERIOD",
        entity_id=period.id,
        before=before,
        after={"status": "OPEN", "reason": payload.reason.strip()},
    )
    db.commit()
    db.refresh(period)
    return period


def fiscal_year_readiness(db: Session, fiscal_year_id: uuid.UUID) -> dict:
    fy = db.scalar(select(FiscalYear).options(selectinload(FiscalYear.periods)).where(FiscalYear.id == fiscal_year_id))
    if fy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Financial year was not found.")
    drafts = db.scalar(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.entry_date.between(fy.start_date, fy.end_date), JournalEntry.status == "DRAFT"
        )
    ) or 0
    open_periods = sum(1 for period in fy.periods if period.status != "CLOSED")
    posted = db.scalar(
        select(func.count(JournalEntry.id)).where(
            JournalEntry.entry_date.between(fy.start_date, fy.end_date), JournalEntry.status.in_(("POSTED", "REVERSED"))
        )
    ) or 0
    return {
        "fiscal_year_id": fy.id,
        "status": fy.status,
        "period_count": len(fy.periods),
        "open_period_count": open_periods,
        "draft_journal_count": int(drafts),
        "posted_journal_count": int(posted),
        "can_close": fy.status == "OPEN" and bool(fy.periods) and open_periods == 0 and drafts == 0,
        "warnings": [f"{posted} posted journal entries will be retained in the ledger."] if posted else [],
    }


def close_fiscal_year(db: Session, *, fiscal_year_id: uuid.UUID, confirm: bool, user: User) -> FiscalYear:
    fy = db.scalar(select(FiscalYear).where(FiscalYear.id == fiscal_year_id).with_for_update())
    if fy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Financial year was not found.")
    if fy.status == "CLOSED":
        raise HTTPException(status.HTTP_409_CONFLICT, "This financial year is already closed.")
    if not confirm:
        raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED, "Explicit financial-year close confirmation is required.")
    readiness = fiscal_year_readiness(db, fy.id)
    if not readiness["can_close"]:
        raise HTTPException(status.HTTP_409_CONFLICT, {"message": "Close all periods and resolve draft journals before year-end close.", **readiness})
    now = datetime.now(timezone.utc)
    fy.status = "CLOSED"
    fy.closed_at = now
    fy.closed_by_user_id = user.id
    _audit(
        db,
        user_id=user.id,
        action="CLOSE",
        entity_type="FISCAL_YEAR",
        entity_id=fy.id,
        before={"status": "OPEN"},
        after={"status": "CLOSED", "closed_at": now.isoformat(), "posted_journals_preserved": readiness["posted_journal_count"]},
    )
    db.commit()
    db.refresh(fy)
    return fy


def reopen_fiscal_year(db: Session, *, fiscal_year_id: uuid.UUID, payload: ReopenPeriodRequest, user: User) -> FiscalYear:
    fy = db.scalar(select(FiscalYear).where(FiscalYear.id == fiscal_year_id).with_for_update())
    if fy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Financial year was not found.")
    if fy.status != "CLOSED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a closed financial year can be reopened.")
    before = {"status": fy.status, "closed_at": fy.closed_at.isoformat() if fy.closed_at else None}
    fy.status = "OPEN"
    fy.closed_at = None
    fy.closed_by_user_id = None
    _audit(
        db,
        user_id=user.id,
        action="REOPEN",
        entity_type="FISCAL_YEAR",
        entity_id=fy.id,
        before=before,
        after={"status": "OPEN", "reason": payload.reason.strip()},
    )
    db.commit()
    db.refresh(fy)
    return fy


def create_opening_balance(
    db: Session,
    *,
    fiscal_year_id: uuid.UUID,
    payload: OpeningBalanceCreate,
    user: User,
):
    """Post explicitly supplied, balanced opening balances once for a financial year."""
    fy = db.scalar(select(FiscalYear).where(FiscalYear.id == fiscal_year_id).with_for_update())
    if fy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Financial year was not found.")
    if fy.status != "OPEN":
        raise HTTPException(status.HTTP_409_CONFLICT, "Opening balances can only be posted to an open financial year.")
    if fy.opening_balance_journal_entry_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "An opening balance journal already exists for this financial year.")

    total_debit = sum((line.debit_amount for line in payload.lines), Decimal("0.00"))
    total_credit = sum((line.credit_amount for line in payload.lines), Decimal("0.00"))
    if total_debit <= 0 or total_debit != total_credit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Opening balance debits and credits must be equal and greater than zero.")

    account_ids = [line.account_id for line in payload.lines]
    opening_accounts = list(db.scalars(select(Account).where(Account.id.in_(account_ids))).all())
    if len(opening_accounts) != len(account_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "An opening balance references an account that does not exist.")
    if any(account.account_type not in {"ASSET", "LIABILITY", "EQUITY"} for account in opening_accounts):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Opening balances can only be posted to asset, liability, or equity accounts.")

    lines = [
        JournalLineInput(
            account_id=line.account_id,
            debit_amount=line.debit_amount,
            credit_amount=line.credit_amount,
        )
        for line in payload.lines
    ]
    try:
        journal = create_journal_internal(
            db,
            entry_date=fy.start_date,
            description=payload.description.strip(),
            source_type="OPENING_BALANCE",
            source_id=fy.id,
            reference_number=payload.reference_number,
            lines=lines,
            user_id=user.id,
            post_immediately=True,
        )
        fy.opening_balance_journal_entry_id = journal.id
        _audit(
            db,
            user_id=user.id,
            action="CREATE_OPENING_BALANCE",
            entity_type="FISCAL_YEAR",
            entity_id=fy.id,
            before=None,
            after={"journal_entry_id": str(journal.id), "journal_entry_number": journal.entry_number, "total_debit": str(journal.total_debit), "total_credit": str(journal.total_credit)},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An opening balance already exists for this financial year.") from exc
    db.refresh(fy)
    return fy, journal
