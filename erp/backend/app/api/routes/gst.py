"""Internal GST return preparation and GSTR-2B reconciliation endpoints."""

import csv
from datetime import date
import hashlib
import io
import os
import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.db.session import get_db
from app.models.auth import User
from app.models.gst_reconciliation import Gstr2BImport, Gstr2BRecord
from app.services.exports import build_xlsx_workbook
from app.services.gst_import import parse_gstr2b
from app.services.gst_reports import build_gstr1, build_gstr2b_reconciliation, build_gstr3b, parse_period
from app.services.insights import list_selectable_fiscal_years

router = APIRouter(prefix="/gst", tags=["gst-reporting"])
MAX_IMPORT_BYTES = 15 * 1024 * 1024


@router.get("/meta")
def gst_report_meta(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    options = []
    for item in list_selectable_fiscal_years(db):
        if item.end_date < date(2017, 7, 1):
            continue
        start_year = item.start_date.year if item.start_date.month >= 4 else item.start_date.year - 1
        statutory_start = date(start_year, 4, 1)
        statutory_end = date(start_year + 1, 3, 31)
        if item.start_date != statutory_start or item.end_date != statutory_end:
            continue
        options.append({
            "id": item.id,
            "code": f"{start_year}-{str(start_year + 1)[-2:]}",
            "label": item.label,
            "start_date": item.start_date,
            "end_date": item.end_date,
            "source": item.source,
        })
    return {"available_fiscal_years": options}


@router.get("/gstr1")
def gstr1_report(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    period: str = Query(..., description="GST tax period in YYYY-MM format"),
    fy_code: str | None = None,
) -> dict[str, Any]:
    return build_gstr1(db, period, fy_code)


@router.get("/gstr2b")
def gstr2b_reconciliation_report(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    period: str = Query(..., description="GST tax period in YYYY-MM format"),
    fy_code: str | None = None,
) -> dict[str, Any]:
    return build_gstr2b_reconciliation(db, period, fy_code)


@router.post("/gstr2b/import", status_code=status.HTTP_201_CREATED)
async def import_gstr2b_statement(
    current_user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    period: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    start, _end, normalized_period, _fy = parse_period(period)
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=422, detail="Select a GSTR-2B JSON or Excel file to import.")
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="GSTR-2B import file must be 15 MB or smaller.")
    filename = os.path.basename(file.filename or "gstr2b-upload")[:255]
    try:
        rows, recipient_gstin, source_format, source_period = parse_gstr2b(raw, filename)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if source_period and source_period != start.strftime("%Y%m"):
        raise HTTPException(status_code=422, detail=f"The file contains GSTR-2B period {source_period[:4]}-{source_period[4:]}, which does not match the selected period {normalized_period}.")

    file_hash = hashlib.sha256(raw).hexdigest()
    existing = db.scalar(select(Gstr2BImport.id).where(
        Gstr2BImport.tax_period == start.strftime("%Y%m"),
        Gstr2BImport.file_sha256 == file_hash,
    ))
    if existing:
        raise HTTPException(status_code=409, detail="This GSTR-2B file has already been imported for the selected tax period.")
    statement = Gstr2BImport(
        tax_period=start.strftime("%Y%m"),
        recipient_gstin=recipient_gstin,
        source_filename=filename,
        source_format=source_format,
        file_sha256=file_hash,
        row_count=len(rows),
        imported_by_user_id=current_user.id,
    )
    try:
        db.add(statement)
        db.flush()
        for row_number, row in enumerate(rows, start=1):
            db.add(Gstr2BRecord(import_id=statement.id, row_number=row_number, **row))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This GSTR-2B file was imported concurrently for the selected period.") from exc
    db.refresh(statement)
    return build_gstr2b_reconciliation(db, normalized_period)


@router.get("/gstr3b")
def gstr3b_report(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    period: str = Query(..., description="GST tax period in YYYY-MM format"),
    fy_code: str | None = None,
) -> dict[str, Any]:
    return build_gstr3b(db, period, fy_code)


def _export_payload(db: Session, report: str, period: str, fy_code: str | None) -> dict[str, Any]:
    kind = report.strip().lower()
    if kind == "gstr1":
        return build_gstr1(db, period, fy_code)
    if kind == "gstr2b":
        return build_gstr2b_reconciliation(db, period, fy_code)
    if kind == "gstr3b":
        return build_gstr3b(db, period, fy_code)
    raise HTTPException(status_code=422, detail="Report must be gstr1, gstr2b, or gstr3b.")


def _export_sheets(report: dict[str, Any]) -> list[tuple[str, list[list[object]], set[int] | None]]:
    summary_rows: list[list[object]] = [
        [report["report_name"], report["report_scope"]],
        ["Tax period", report["tax_period"], "Financial year", report["financial_year"]],
        ["Period from", report["period_start"], "Period to", report["period_end"]],
        ["Validation warnings"],
    ]
    summary_rows.extend([[warning] for warning in report.get("validation_warnings", [])])
    detail_rows: list[list[object]] = []
    if report["report_name"] == "GSTR-1":
        summary_rows.extend([[], ["GSTR-1 table", "Documents", "Taxable value", "CGST", "SGST", "IGST", "Cess", "Tax", "Invoice value"]])
        for row in report["summary"]:
            summary_rows.append([row["gstr1_table"], row["document_count"], row["taxable_value"], row["cgst"], row["sgst"], row["igst"], row["cess"], row["tax_total"], row["invoice_value"]])
        detail_rows = [["Source ID", "Source", "GSTR-1 table", "Type", "Document number", "Date", "Recipient", "Recipient GSTIN", "Place of supply", "Supply type", "Tax rates", "Taxable value", "CGST", "SGST", "IGST", "Tax", "Invoice value"]]
        for row in report["documents"]:
            detail_rows.append([row["source_id"], row["source_type"], row["gstr1_table"], row["document_type"], row["document_number"], row["document_date"], row["recipient_name"], row["recipient_gstin"], row["place_of_supply"], row["supply_type"], row["tax_rates"], row["taxable_value"], row["cgst"], row["sgst"], row["igst"], row["tax_total"], row["invoice_value"]])
    elif report["report_name"] == "GSTR-2B Reconciliation":
        summary_rows.extend([[], ["Reconciliation metric", "Count"], *[[key, value] for key, value in report["summary"].items()]])
        detail_rows = [["Status", "Source", "2B section", "Document type", "Document number", "Document date", "Supplier", "Supplier GSTIN", "Taxable value", "CGST", "SGST", "IGST", "Cess", "ITC available", "ERP expense", "ERP supplier GSTIN", "Reason"]]
        for row in report["records"]:
            detail_rows.append([row["status"], row["source"], row["section"], row["document_type"], row["document_number"], row["document_date"], row["supplier_name"], row["supplier_gstin"], row["taxable_value"], row["cgst"], row["sgst"], row["igst"], row["cess"], row["itc_available"], row["erp_expense_number"], row["erp_supplier_gstin"], row["reason"]])
    else:
        outward = report["outward_supplies"]
        summary_rows.extend([[], ["Section", "Taxable value", "CGST", "SGST", "IGST"]])
        row = outward["3.1(a) taxable_outward_supplies"]
        summary_rows.append(["3.1(a) taxable outward supplies", row["taxable_value"], row["cgst"], row["sgst"], row["igst"]])
        summary_rows.extend([[name, "Unavailable", item["reason"]] for name, item in outward.items() if isinstance(item, dict) and item.get("available") is False])
        summary_rows.extend([[name, "Unavailable", item["reason"]] for name, item in report["eligible_itc"].items() if isinstance(item, dict) and item.get("available") is False])
        summary_rows.extend([["Eligible ITC", report["eligible_itc"]["4A(5) other_itc"]], ["Outward tax liability", report["tax_liability"]["outward_tax"]], ["Indicative balance after matched ITC", report["tax_liability"]["indicative_after_matched_itc"]], ["Cash tax payment entries", report["tax_payments"]["cash_ledger_payment"]], ["Payment source note", report["tax_payments"]["reason"]]])
        detail_rows = [["Source ID", "Source", "Table", "Type", "Document number", "Date", "Recipient", "Recipient GSTIN", "Place of supply", "Supply type", "Taxable value", "CGST", "SGST", "IGST", "Tax", "Invoice value"]]
        for row in report["invoice_details"]:
            detail_rows.append([row["source_id"], row["source_type"], row["gstr1_table"], row["document_type"], row["document_number"], row["document_date"], row["recipient_name"], row["recipient_gstin"], row["place_of_supply"], row["supply_type"], row["taxable_value"], row["cgst"], row["sgst"], row["igst"], row["tax_total"], row["invoice_value"]])
        detail_rows.extend([[], ["Matched eligible ITC supporting transactions"], ["Expense number", "Invoice number", "Supplier GSTIN", "CGST", "SGST", "IGST", "Total ITC"]])
        for row in report["eligible_itc"]["details"]:
            detail_rows.append([row["expense_number"], row["document_number"], row["supplier_gstin"], row["cgst"], row["sgst"], row["igst"], row["itc"]])
        detail_rows.extend([[], ["Posted bank withdrawals against output GST liabilities"], ["Date", "Reference", "Bank account", "Tax head", "Amount", "Journal entry"]])
        for row in report["tax_payments"]["entries"]:
            detail_rows.append([row["transaction_date"], row["reference_number"], row["bank_account"], row["tax_head"], row["amount"], row["journal_entry_number"]])
    if not detail_rows:
        detail_rows = [["No source detail rows for this period."]]
    return [("Summary", summary_rows, {1, 2}), ("Document details", detail_rows, {1})]


@router.get("/export/csv")
def export_gst_csv(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    report: str,
    period: str,
    fy_code: str | None = None,
) -> Response:
    payload = _export_payload(db, report, period, fy_code)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    for sheet_name, rows, _bold in _export_sheets(payload):
        writer.writerow([sheet_name])
        for row in rows:
            safe_row = [
                ("'" + value if isinstance(value, str) and re.match(r"^[\s]*[=+@-]", value) else value)
                for value in row
            ]
            writer.writerow(safe_row)
        writer.writerow([])
    filename = f"{report.lower()}-{payload['tax_period']}.csv"
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export/xlsx")
def export_gst_xlsx(
    _user: Annotated[User, Depends(require_permission("reports", "view"))],
    db: Annotated[Session, Depends(get_db)],
    report: str,
    period: str,
    fy_code: str | None = None,
) -> Response:
    payload = _export_payload(db, report, period, fy_code)
    content = build_xlsx_workbook(_export_sheets(payload))
    filename = f"{report.lower()}-{payload['tax_period']}.xlsx"
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
