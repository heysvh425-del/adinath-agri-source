"""Financial-year, accounting-period, and opening-balance controls."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.db.session import get_db
from app.models.auth import User
from app.schemas.governance import (
    FiscalYearCloseRequest,
    FiscalYearCreate,
    FiscalYearView,
    OpeningBalanceCreate,
    OpeningBalanceResponse,
    PeriodCloseRequest,
    ReopenPeriodRequest,
)
from app.services.auth import get_user_roles
from app.services.financial_periods import (
    close_fiscal_year,
    close_period,
    create_fiscal_year,
    create_opening_balance,
    fiscal_year_readiness,
    list_fiscal_years,
    period_readiness,
    reopen_fiscal_year,
    reopen_period,
)

router = APIRouter(prefix="/financial-years", tags=["financial years and periods"])


@router.get("", response_model=list[FiscalYearView], summary="List financial years and monthly accounting periods")
def read_fiscal_years(
    _user: Annotated[User, Depends(require_permission("financial_year", "view"))],
    db: Annotated[Session, Depends(get_db)],
) -> list:
    return list_fiscal_years(db)


@router.post("", response_model=FiscalYearView, status_code=status.HTTP_201_CREATED, summary="Create an Indian financial year and its monthly periods")
def add_fiscal_year(
    payload: FiscalYearCreate,
    current_user: Annotated[User, Depends(require_permission("financial_year", "manage"))],
    db: Annotated[Session, Depends(get_db)],
) -> object:
    roles = set(get_user_roles(db, current_user.id))
    return create_fiscal_year(
        db,
        payload=payload,
        user=current_user,
        allow_custom_period=bool(roles & {"owner", "admin"}),
    )


@router.get("/{fiscal_year_id}/closing-readiness", summary="Check financial-year close blockers")
def read_fiscal_year_readiness(
    fiscal_year_id: uuid.UUID,
    _user: Annotated[User, Depends(require_permission("financial_year", "view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return fiscal_year_readiness(db, fiscal_year_id)


@router.post("/{fiscal_year_id}/close", response_model=FiscalYearView, summary="Close a financial year after period and ledger checks")
def close_year(
    fiscal_year_id: uuid.UUID,
    payload: FiscalYearCloseRequest,
    current_user: Annotated[User, Depends(require_permission("financial_year", "close"))],
    db: Annotated[Session, Depends(get_db)],
) -> object:
    return close_fiscal_year(db, fiscal_year_id=fiscal_year_id, confirm=payload.confirm, user=current_user)


@router.post("/{fiscal_year_id}/reopen", response_model=FiscalYearView, summary="Reopen a closed financial year with a recorded reason")
def reopen_year(
    fiscal_year_id: uuid.UUID,
    payload: ReopenPeriodRequest,
    current_user: Annotated[User, Depends(require_permission("accounting_period", "reopen"))],
    db: Annotated[Session, Depends(get_db)],
) -> object:
    return reopen_fiscal_year(db, fiscal_year_id=fiscal_year_id, payload=payload, user=current_user)


@router.get("/periods/{period_id}/closing-readiness", summary="Review warnings before closing an accounting period")
def read_period_readiness(
    period_id: uuid.UUID,
    _user: Annotated[User, Depends(require_permission("financial_year", "view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return period_readiness(db, period_id)


@router.post("/periods/{period_id}/close", summary="Close an accounting period after explicit confirmation")
def close_accounting_period(
    period_id: uuid.UUID,
    payload: PeriodCloseRequest,
    current_user: Annotated[User, Depends(require_permission("accounting_period", "close"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    period = close_period(db, period_id=period_id, payload=payload, user=current_user)
    return {"id": period.id, "status": period.status, "closed_at": period.closed_at}


@router.post("/periods/{period_id}/reopen", summary="Reopen an accounting period with an audit reason")
def reopen_accounting_period(
    period_id: uuid.UUID,
    payload: ReopenPeriodRequest,
    current_user: Annotated[User, Depends(require_permission("accounting_period", "reopen"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    period = reopen_period(db, period_id=period_id, payload=payload, user=current_user)
    return {"id": period.id, "status": period.status, "closed_at": period.closed_at}


@router.post("/{fiscal_year_id}/opening-balances", response_model=OpeningBalanceResponse, status_code=status.HTTP_201_CREATED, summary="Post verified opening balances once for a financial year")
def add_opening_balance(
    fiscal_year_id: uuid.UUID,
    payload: OpeningBalanceCreate,
    current_user: Annotated[User, Depends(require_permission("financial_year", "manage"))],
    db: Annotated[Session, Depends(get_db)],
) -> OpeningBalanceResponse:
    fy, journal = create_opening_balance(db, fiscal_year_id=fiscal_year_id, payload=payload, user=current_user)
    return OpeningBalanceResponse(
        fiscal_year_id=fy.id,
        journal_entry_id=journal.id,
        journal_entry_number=journal.entry_number,
        entry_date=journal.entry_date,
        total_debit=journal.total_debit,
        total_credit=journal.total_credit,
    )
