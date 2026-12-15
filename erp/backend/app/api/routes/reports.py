"""Financial report endpoints backed by posted general-ledger data."""

from datetime import date
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.db.session import get_db
from app.models.auth import User
from app.repositories.billing import BillingRepository
from app.schemas.balance_sheet import BalanceSheetResponse
from app.services.balance_sheet import get_balance_sheet
from app.services.exports import build_balance_sheet_excel, build_balance_sheet_pdf

router = APIRouter(prefix="/reports", tags=["financial-reports"])


def _report(
    db: Session,
    *,
    as_of_date: date | None,
    fiscal_year_id: uuid.UUID | None,
    fy_code: str | None,
) -> BalanceSheetResponse:
    return get_balance_sheet(
        db,
        as_of_date=as_of_date,
        fiscal_year_id=fiscal_year_id,
        fiscal_year_code=fy_code,
    )


@router.get("/balance-sheet/export/xlsx")
def export_balance_sheet_xlsx(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    as_of_date: date | None = None,
    fiscal_year_id: uuid.UUID | None = None,
    fy_code: str | None = None,
) -> Response:
    """Download the selected Balance Sheet as an Excel workbook."""
    report = _report(
        db,
        as_of_date=as_of_date,
        fiscal_year_id=fiscal_year_id,
        fy_code=fy_code,
    )
    content = build_balance_sheet_excel(report, BillingRepository.get_shop_settings(db))
    filename = f"adinath-balance-sheet-as-of-{report.as_of_date.isoformat()}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/balance-sheet/export/pdf")
def export_balance_sheet_pdf(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    as_of_date: date | None = None,
    fiscal_year_id: uuid.UUID | None = None,
    fy_code: str | None = None,
) -> Response:
    """Download a paginated, printable PDF Balance Sheet."""
    report = _report(
        db,
        as_of_date=as_of_date,
        fiscal_year_id=fiscal_year_id,
        fy_code=fy_code,
    )
    content = build_balance_sheet_pdf(report, BillingRepository.get_shop_settings(db))
    filename = f"adinath-balance-sheet-as-of-{report.as_of_date.isoformat()}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
