"""Internal GSTR report preparation from posted ERP documents and imported GSTN data."""

from calendar import monthrange
from datetime import date
from decimal import Decimal
import re
import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.accounting import Account, BankTransaction
from app.models.billing import SalesInvoice, SalesReturn, ShopSettings
from app.models.expense import Expense
from app.models.gst_reconciliation import Gstr2BImport, Gstr2BRecord
from app.services.gst_rules import rules_for_period


ZERO = Decimal("0.00")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def q2(value: Decimal | int | float | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def parse_period(period: str, fy_code: str | None = None) -> tuple[date, date, str, str]:
    raw = period.strip().replace("-", "")
    if not re.fullmatch(r"\d{6}", raw):
        raise HTTPException(status_code=422, detail="Tax period must use YYYY-MM format.")
    year, month = int(raw[:4]), int(raw[4:])
    if month < 1 or month > 12:
        raise HTTPException(status_code=422, detail="Tax period month must be between 01 and 12.")
    if year < 2017 or (year == 2017 and month < 7):
        raise HTTPException(status_code=422, detail="GST return periods begin in July 2017.")
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    computed_fy = f"{year if month >= 4 else year - 1}-{str((year if month >= 4 else year - 1) + 1)[-2:]}"
    if fy_code and fy_code.strip() != computed_fy:
        raise HTTPException(status_code=422, detail="Selected tax period does not fall within the selected financial year.")
    return start, end, f"{year:04d}-{month:02d}", computed_fy


def _line_rate_label(items) -> str:
    rates = sorted({q2(item.gst_rate) for item in items})
    labels = [format(rate, "f").rstrip("0").rstrip(".") for rate in rates]
    return ", ".join(f"{rate}%" for rate in labels) if labels else ""


def _posted_outward_rows(db: Session, start: date, end: date) -> tuple[list[dict], list[str], list[dict]]:
    rules = rules_for_period(start)
    issues: list[str] = []
    invoices = list(db.scalars(
        select(SalesInvoice)
        .options(selectinload(SalesInvoice.items))
        .where(SalesInvoice.invoice_date >= start, SalesInvoice.invoice_date <= end, SalesInvoice.financial_status == "POSTED")
        .order_by(SalesInvoice.invoice_date, SalesInvoice.invoice_number)
    ).all())
    returns = list(db.scalars(
        select(SalesReturn)
        .where(SalesReturn.return_date >= start, SalesReturn.return_date <= end, SalesReturn.status == "POSTED")
        .order_by(SalesReturn.return_date, SalesReturn.return_number)
    ).all())
    rows: list[dict] = []
    for invoice in invoices:
        gstin = (invoice.customer_gstin_snapshot or "").strip().upper() or None
        registered = bool(gstin and GSTIN_RE.fullmatch(gstin))
        invalid_gstin = bool(gstin and not registered)
        if invalid_gstin:
            issues.append(f"Invoice {invoice.invoice_number} has a malformed customer GSTIN; verify the recipient classification.")
        interstate_large = (
            not registered
            and invoice.supply_type == "INTER_STATE"
            and q2(invoice.grand_total) > rules.b2cl_interstate_threshold
        )
        table = "REVIEW - INVALID GSTIN" if invalid_gstin else ("4A - B2B" if registered else ("5 - B2CL" if interstate_large else "7 - B2CS"))
        rate_taxable = sum((q2(item.taxable_amount) for item in invoice.items if q2(item.gst_rate) > ZERO), ZERO)
        zero_rate_taxable = sum((q2(item.taxable_amount) for item in invoice.items if q2(item.gst_rate) == ZERO), ZERO)
        rows.append({
            "source_id": invoice.id,
            "source_type": "SALES_INVOICE",
            "document_type": "INVOICE",
            "document_number": invoice.invoice_number,
            "document_date": invoice.invoice_date,
            "original_document_number": None,
            "original_document_date": None,
            "recipient_name": invoice.customer_name_snapshot,
            "recipient_gstin": gstin,
            "place_of_supply": invoice.place_of_supply_state_code,
            "supply_type": invoice.supply_type,
            "gstr1_table": table,
            "taxable_value": q2(invoice.taxable_after_discount),
            "net_taxable_value": q2(invoice.taxable_after_discount),
            "gstr3b_taxable_value": rate_taxable,
            "unclassified_zero_rate_value": zero_rate_taxable,
            "cgst": q2(invoice.cgst_total),
            "sgst": q2(invoice.sgst_total),
            "igst": q2(invoice.igst_total),
            "net_cgst": q2(invoice.cgst_total),
            "net_sgst": q2(invoice.sgst_total),
            "net_igst": q2(invoice.igst_total),
            "cess": ZERO,
            "tax_total": q2(invoice.tax_total),
            "invoice_value": q2(invoice.grand_total),
            "tax_rates": _line_rate_label(invoice.items),
        })
    for credit_note in returns:
        if credit_note.gst_credit_note_treatment != "APPLICABLE":
            continue
        gstin = (credit_note.customer_gstin_snapshot or "").strip().upper() or None
        registered = bool(gstin and GSTIN_RE.fullmatch(gstin))
        if gstin and not registered:
            issues.append(f"Credit note {credit_note.credit_note_number or credit_note.return_number} has a malformed customer GSTIN; verify the recipient classification.")
        table = "REVIEW - INVALID GSTIN" if gstin and not registered else ("9B - CDNR" if registered else "9B - CDNUR")
        number = credit_note.credit_note_number or credit_note.return_number
        rate_taxable = sum((q2(item.taxable_amount) for item in credit_note.items if q2(item.gst_rate_snapshot) > ZERO), ZERO)
        zero_rate_taxable = sum((q2(item.taxable_amount) for item in credit_note.items if q2(item.gst_rate_snapshot) == ZERO), ZERO)
        if not credit_note.credit_note_number:
            issues.append(f"Sales return {credit_note.return_number} has no assigned GST credit note number; verify document numbering before filing.")
        rows.append({
            "source_id": credit_note.id,
            "source_type": "SALES_RETURN",
            "document_type": "CREDIT_NOTE",
            "document_number": number,
            "document_date": credit_note.return_date,
            "original_document_number": credit_note.original_invoice_number,
            "original_document_date": credit_note.original_invoice_date,
            "recipient_name": credit_note.customer_name_snapshot,
            "recipient_gstin": gstin,
            "place_of_supply": credit_note.customer_state_code_snapshot,
            "supply_type": credit_note.supply_type,
            "gstr1_table": table,
            "taxable_value": q2(credit_note.subtotal_taxable),
            "net_taxable_value": -q2(credit_note.subtotal_taxable),
            "gstr3b_taxable_value": -rate_taxable,
            "unclassified_zero_rate_value": -zero_rate_taxable,
            "cgst": q2(credit_note.cgst_total),
            "sgst": q2(credit_note.sgst_total),
            "igst": q2(credit_note.igst_total),
            "net_cgst": -q2(credit_note.cgst_total),
            "net_sgst": -q2(credit_note.sgst_total),
            "net_igst": -q2(credit_note.igst_total),
            "cess": ZERO,
            "tax_total": q2(credit_note.tax_total),
            "invoice_value": q2(credit_note.total_return_amount),
            "net_tax_total": -q2(credit_note.tax_total),
            "net_invoice_value": -q2(credit_note.total_return_amount),
            "tax_rates": "",
        })
    issues.extend([
        "Debit notes, export/zero-rated classifications, exempt/nil/non-GST supplies, e-commerce supplies, and amendments are not separately captured by this ERP report.",
        "This internal GSTR-1 preparation report is based on posted ERP invoices and applicable posted sales returns; reconcile it with GST portal records before filing.",
    ])
    if not invoices and not returns:
        issues.append("No posted sales invoices or applicable posted credit notes were found for this period; no source values were invented.")
    summary: dict[str, dict] = {}
    for row in rows:
        key = row["gstr1_table"]
        bucket = summary.setdefault(key, {"gstr1_table": key, "document_count": 0, "taxable_value": ZERO, "cgst": ZERO, "sgst": ZERO, "igst": ZERO, "cess": ZERO, "tax_total": ZERO, "invoice_value": ZERO})
        bucket["document_count"] += 1
        for field in ("taxable_value", "cgst", "sgst", "igst", "cess", "tax_total", "invoice_value"):
            bucket[field] += row[field]
    return rows, issues + [], list(summary.values())


def build_gstr1(db: Session, period: str, fy_code: str | None = None) -> dict:
    start, end, label, fy = parse_period(period, fy_code)
    rows, issues, summary = _posted_outward_rows(db, start, end)
    return {
        "report_name": "GSTR-1",
        "report_scope": "INTERNAL ERP REPORT - NOT A GST PORTAL FILING",
        "tax_period": label,
        "period_start": start,
        "period_end": end,
        "financial_year": fy,
        "as_of": date.today(),
        "rules_effective_from": rules_for_period(start).effective_from,
        "b2cl_interstate_threshold": rules_for_period(start).b2cl_interstate_threshold,
        "summary": summary,
        "documents": rows,
        "validation_warnings": list(dict.fromkeys(issues)),
    }


def _norm_doc(value: str | None) -> str:
    return re.sub(r"\s+", "", (value or "").strip().upper())


def _expense_tax_values(expense: Expense) -> dict[str, Decimal]:
    return {
        "taxable_value": q2(expense.taxable_amount),
        "cgst": q2(expense.cgst_amount),
        "sgst": q2(expense.sgst_amount),
        "igst": q2(expense.igst_amount),
        "cess": ZERO,
    }


def _eligible_expense_tax_values(expense: Expense) -> dict[str, Decimal]:
    eligible_items = [item for item in expense.items if item.is_itc_eligible]
    return {
        "cgst": sum((q2(item.cgst_amount) for item in eligible_items), ZERO),
        "sgst": sum((q2(item.sgst_amount) for item in eligible_items), ZERO),
        "igst": sum((q2(item.igst_amount) for item in eligible_items), ZERO),
        "cess": ZERO,
    }


def _expense_label(expense: Expense) -> str:
    return expense.supplier_invoice_number or ""


def build_gstr2b_reconciliation(db: Session, period: str, fy_code: str | None = None) -> dict:
    start, end, label, fy = parse_period(period, fy_code)
    statement = db.scalar(
        select(Gstr2BImport)
        .options(selectinload(Gstr2BImport.records))
        .where(Gstr2BImport.tax_period == start.strftime("%Y%m"))
        .order_by(Gstr2BImport.created_at.desc())
        .limit(1)
    )
    if statement is None:
        return {
            "report_name": "GSTR-2B Reconciliation",
            "report_scope": "INTERNAL RECONCILIATION - NOT A GST PORTAL FILING",
            "tax_period": label,
            "period_start": start,
            "period_end": end,
            "financial_year": fy,
            "import": None,
            "summary": {"gstr2b_records": 0, "matched": 0, "missing_in_erp": 0, "missing_in_2b": 0, "duplicates": 0, "mismatches": 0},
            "records": [],
            "validation_warnings": ["No official GSTR-2B download has been imported for this tax period. No GSTR-2B data has been fabricated."] ,
        }

    expenses = list(db.scalars(
        select(Expense)
        .options(selectinload(Expense.items))
        .where(
            Expense.status == "POSTED",
            or_(
                Expense.expense_date.between(start, end),
                Expense.supplier_invoice_date.between(start, end),
            ),
        )
        .order_by(Expense.expense_date, Expense.expense_number)
    ).all())
    source_rows = list(statement.records)
    rules = rules_for_period(start)
    records: list[dict] = []
    used_expense_ids: set[uuid.UUID] = set()
    expenses_by_number: dict[str, list[Expense]] = {}
    for expense in expenses:
        normalized_number = _norm_doc(_expense_label(expense))
        if normalized_number:
            expenses_by_number.setdefault(normalized_number, []).append(expense)
    duplicates_seen: set[tuple[str, str, str, str]] = set()
    for row in source_rows:
        gstin = (row.supplier_gstin or "").strip().upper()
        doc_no = row.document_number or ""
        key = (gstin, _norm_doc(doc_no), row.document_type, row.section)
        duplicate = key in duplicates_seen
        duplicates_seen.add(key)
        is_amendment = row.section.upper() in {"B2BA", "CDNRA", "ISDA", "ECOB2BA", "ECOA"}
        is_invoice = row.document_type == "INVOICE"
        same_number = expenses_by_number.get(_norm_doc(doc_no), []) if is_invoice and not is_amendment else []
        exact_supplier = [expense for expense in same_number if expense.supplier_gstin and expense.supplier_gstin.strip().upper() == gstin]
        matched_expense: Expense | None = next((expense for expense in exact_supplier if expense.id not in used_expense_ids), None)
        status_text = "MISSING_IN_ERP"
        reason = "The supplier document is present in GSTR-2B but no posted ERP expense uses this invoice number."
        differences: dict[str, Decimal] = {}
        erp_values = None
        erp_eligible_tax = None
        if duplicate:
            status_text = "DUPLICATE_IN_2B"
            reason = "This supplier GSTIN, document number, and document type occur more than once in the imported statement."
        elif is_amendment:
            status_text = "AMENDMENT_REVIEW"
            reason = "This is an amended GSTR-2B document section. Amendment handling is not captured in the ERP purchase register and needs review."
        elif not is_invoice:
            status_text = "SUPPLIER_NOTE_REVIEW"
            reason = "Supplier credit/debit notes are retained from GSTR-2B, but the ERP does not have a supplier note register to reconcile them."
        elif not gstin:
            status_text = "MISSING_SUPPLIER_GSTIN"
            reason = "The imported document does not contain a supplier GSTIN and cannot be matched safely."
        elif not GSTIN_RE.fullmatch(gstin):
            status_text = "INVALID_SUPPLIER_GSTIN"
            reason = "The imported supplier GSTIN is malformed and cannot be matched safely."
        elif matched_expense is None and same_number:
            matched_expense = next((expense for expense in same_number if expense.id not in used_expense_ids), same_number[0])
            used_expense_ids.add(matched_expense.id)
            erp_values = _expense_tax_values(matched_expense)
            erp_eligible_tax = _eligible_expense_tax_values(matched_expense)
            if not matched_expense.supplier_gstin:
                status_text = "ERP_SUPPLIER_GSTIN_MISSING"
                reason = "An ERP expense has this invoice number, but it has no supplier GSTIN on record."
            else:
                status_text = "SUPPLIER_GSTIN_MISMATCH"
                reason = "The invoice number exists in the ERP under a different supplier GSTIN."
        elif matched_expense is not None:
            used_expense_ids.add(matched_expense.id)
            erp_values = _expense_tax_values(matched_expense)
            erp_eligible_tax = _eligible_expense_tax_values(matched_expense)
            expense_date = matched_expense.supplier_invoice_date or matched_expense.expense_date
            if row.document_date and expense_date and abs((row.document_date - expense_date).days) > rules.document_date_tolerance_days:
                status_text = "DOCUMENT_DATE_MISMATCH"
                reason = "Supplier GSTIN and invoice number match, but invoice dates differ."
            else:
                for field in ("taxable_value", "cgst", "sgst", "igst", "cess"):
                    erp_amount = erp_values[field]
                    source_amount = q2(getattr(row, field if field != "taxable_value" else "taxable_value"))
                    differences[field] = erp_amount - source_amount
                if any(abs(difference) > (rules.taxable_value_tolerance if field == "taxable_value" else rules.tax_component_tolerance) for field, difference in differences.items()):
                    status_text = "VALUE_OR_TAX_MISMATCH"
                    reason = "Supplier GSTIN and invoice number match, but taxable value or a GST component exceeds the configured tolerance."
                else:
                    status_text = "MATCHED"
                    reason = "Supplier GSTIN, invoice number, date, taxable value, and tax components match within configured tolerances."
        records.append({
            "gstr2b_record_id": row.id,
            "source": "GSTR-2B",
            "section": row.section,
            "document_type": row.document_type,
            "document_number": doc_no,
            "document_date": row.document_date,
            "supplier_name": row.supplier_name,
            "supplier_gstin": gstin or None,
            "taxable_value": q2(row.taxable_value),
            "cgst": q2(row.cgst), "sgst": q2(row.sgst), "igst": q2(row.igst), "cess": q2(row.cess),
            "itc_available": row.itc_available,
            "erp_expense_id": matched_expense.id if matched_expense else None,
            "erp_expense_number": matched_expense.expense_number if matched_expense else None,
            "erp_document_number": _expense_label(matched_expense) if matched_expense else None,
            "erp_supplier_gstin": matched_expense.supplier_gstin if matched_expense else None,
            "erp_values": erp_values,
            "erp_eligible_tax": erp_eligible_tax,
            "differences": differences,
            "erp_itc_marked_eligible": bool(erp_eligible_tax and sum(erp_eligible_tax.values(), ZERO) > ZERO),
            "status": status_text,
            "reason": reason,
            "duplicate": duplicate,
        })
    for expense in expenses:
        if expense.id in used_expense_ids:
            continue
        doc_no = _expense_label(expense)
        enough_identifiers = bool(expense.supplier_gstin and doc_no)
        records.append({
            "gstr2b_record_id": None,
            "source": "ERP",
            "section": "PURCHASE REGISTER",
            "document_type": "INVOICE",
            "document_number": doc_no,
            "document_date": expense.supplier_invoice_date or expense.expense_date,
            "supplier_name": expense.paid_to,
            "supplier_gstin": expense.supplier_gstin,
            "taxable_value": _expense_tax_values(expense)["taxable_value"],
            "cgst": _expense_tax_values(expense)["cgst"],
            "sgst": _expense_tax_values(expense)["sgst"],
            "igst": _expense_tax_values(expense)["igst"],
            "cess": ZERO,
            "itc_available": None,
            "erp_expense_id": expense.id,
            "erp_expense_number": expense.expense_number,
            "erp_document_number": doc_no or None,
            "erp_supplier_gstin": expense.supplier_gstin,
            "erp_values": _expense_tax_values(expense),
            "erp_eligible_tax": _eligible_expense_tax_values(expense),
            "differences": {},
            "erp_itc_marked_eligible": sum(_eligible_expense_tax_values(expense).values(), ZERO) > ZERO,
            "status": "MISSING_IN_2B" if enough_identifiers else "ERP_IDENTIFIERS_INCOMPLETE",
            "reason": "A posted ERP purchase record has supplier identifiers but is not in this GSTR-2B import." if enough_identifiers else "A posted ERP expense is missing supplier GSTIN or invoice number, so it cannot be reconciled.",
            "duplicate": False,
        })

    matched_count = sum(1 for record in records if record["status"] == "MATCHED")
    missing_in_erp = sum(1 for record in records if record["status"] == "MISSING_IN_ERP")
    missing_in_2b = sum(1 for record in records if record["status"] == "MISSING_IN_2B")
    duplicate_count = sum(1 for record in records if record["status"] == "DUPLICATE_IN_2B")
    mismatch_count = sum(1 for record in records if record["status"] in {"SUPPLIER_GSTIN_MISMATCH", "ERP_SUPPLIER_GSTIN_MISSING", "INVALID_SUPPLIER_GSTIN", "DOCUMENT_DATE_MISMATCH", "VALUE_OR_TAX_MISMATCH"})
    warnings: list[str] = []
    if any(record["status"] == "ERP_IDENTIFIERS_INCOMPLETE" for record in records):
        warnings.append("Some posted ERP expenses lack a supplier GSTIN or invoice number and could not be matched.")
    if missing_in_erp:
        warnings.append(f"{missing_in_erp} GSTR-2B document(s) are missing from posted ERP expenses.")
    if missing_in_2b:
        warnings.append(f"{missing_in_2b} posted ERP purchase record(s) were not found in this GSTR-2B import.")
    if mismatch_count:
        warnings.append(f"{mismatch_count} invoice(s) have supplier, date, taxable-value, or tax mismatches requiring review.")
    if duplicate_count:
        warnings.append(f"{duplicate_count} duplicate GSTR-2B record(s) were retained and flagged.")
    if any(record["status"] == "AMENDMENT_REVIEW" for record in records):
        warnings.append("GSTR-2B amendment documents are present; the ERP purchase register does not track amendment history.")
    if any(record["status"] == "SUPPLIER_NOTE_REVIEW" for record in records):
        warnings.append("Supplier credit/debit notes are present; the ERP has no supplier note register to compare their accounting impact.")
    if not source_rows:
        warnings.append("The official statement contains no document rows for reconciliation.")
    warnings.append("Purchase orders and GRNs do not include supplier invoice tax breakdowns in the ERP; only posted expense vouchers with supplier invoice identifiers are compared.")
    shop = db.scalar(select(ShopSettings).limit(1))
    if statement.recipient_gstin and shop and shop.gstin and statement.recipient_gstin.strip().upper() != shop.gstin.strip().upper():
        warnings.append("The imported GSTR-2B recipient GSTIN does not match the GSTIN configured in ERP shop settings; verify the selected GST registration.")
    elif not statement.recipient_gstin:
        warnings.append("Recipient GSTIN was not present in the imported statement metadata; verify the GST registration and selected tax period.")
    return {
        "report_name": "GSTR-2B Reconciliation",
        "report_scope": "INTERNAL RECONCILIATION - NOT A GST PORTAL FILING",
        "tax_period": label,
        "period_start": start,
        "period_end": end,
        "financial_year": fy,
        "import": {
            "id": statement.id,
            "source_filename": statement.source_filename,
            "source_format": statement.source_format,
            "recipient_gstin": statement.recipient_gstin,
            "imported_at": statement.created_at,
            "record_count": statement.row_count,
        },
        "summary": {
            "gstr2b_records": len(source_rows),
            "matched": matched_count,
            "missing_in_erp": missing_in_erp,
            "missing_in_2b": missing_in_2b,
            "duplicates": duplicate_count,
            "mismatches": mismatch_count,
            "itc_eligible_matched": sum(1 for record in records if record["status"] == "MATCHED" and record["itc_available"] is True and record["erp_itc_marked_eligible"]),
        },
        "records": records,
        "validation_warnings": warnings,
    }


def build_gstr3b(db: Session, period: str, fy_code: str | None = None) -> dict:
    start, end, label, fy = parse_period(period, fy_code)
    gstr1 = build_gstr1(db, period, fy)
    outward = gstr1["documents"]
    reconciliation = build_gstr2b_reconciliation(db, period, fy)
    taxable = sum((row["gstr3b_taxable_value"] for row in outward), ZERO)
    unclassified_zero_taxable = sum((row["unclassified_zero_rate_value"] for row in outward), ZERO)
    cgst = sum((row["net_cgst"] for row in outward), ZERO)
    sgst = sum((row["net_sgst"] for row in outward), ZERO)
    igst = sum((row["net_igst"] for row in outward), ZERO)
    interstate_unregistered: dict[str, dict] = {}
    for row in outward:
        if not row["recipient_gstin"] and row["supply_type"] == "INTER_STATE":
            pos = row["place_of_supply"] or "UNKNOWN"
            bucket = interstate_unregistered.setdefault(pos, {"place_of_supply": pos, "taxable_value": ZERO, "igst": ZERO, "invoice_count": 0})
            bucket["taxable_value"] += row["gstr3b_taxable_value"]
            bucket["igst"] += row["net_igst"]
            bucket["invoice_count"] += 1

    gst_payments = list(db.scalars(
        select(BankTransaction)
        .options(
            joinedload(BankTransaction.counter_account),
            joinedload(BankTransaction.bank_account),
            joinedload(BankTransaction.journal_entry),
        )
        .where(
            BankTransaction.transaction_date >= start,
            BankTransaction.transaction_date <= end,
            BankTransaction.transaction_type == "WITHDRAWAL",
            BankTransaction.counter_account.has(Account.code.in_(("2310", "2320", "2330"))),
            BankTransaction.journal_entry_id.is_not(None),
        )
        .order_by(BankTransaction.transaction_date, BankTransaction.created_at)
    ).all())
    gst_payments = [payment for payment in gst_payments if payment.journal_entry and payment.journal_entry.status == "POSTED"]
    payment_rows = [{
        "payment_id": payment.id,
        "transaction_date": payment.transaction_date,
        "reference_number": payment.reference_number,
        "description": payment.description,
        "bank_account": payment.bank_account.account_name if payment.bank_account else None,
        "journal_entry_number": payment.journal_entry.entry_number if payment.journal_entry else None,
        "tax_head_code": payment.counter_account.code,
        "tax_head": payment.counter_account.name,
        "amount": q2(payment.amount),
    } for payment in gst_payments]
    cash_tax_payment_total = sum((row["amount"] for row in payment_rows), ZERO)
    payment_by_head: dict[str, Decimal] = {}
    for row in payment_rows:
        code = row["tax_head_code"]
        payment_by_head[code] = payment_by_head.get(code, ZERO) + row["amount"]

    has_2b_import = reconciliation["import"] is not None
    eligible_itc: Decimal | None = ZERO if has_2b_import else None
    itc_details: list[dict] = []
    for row in reconciliation["records"]:
        if row["status"] == "MATCHED" and row["itc_available"] is True and row["erp_itc_marked_eligible"]:
            values = row["erp_eligible_tax"] or {}
            value = sum((q2(values.get(field)) for field in ("cgst", "sgst", "igst", "cess")), ZERO)
            eligible_itc = (eligible_itc or ZERO) + value
            itc_details.append({"expense_id": row["erp_expense_id"], "expense_number": row["erp_expense_number"], "supplier_gstin": row["supplier_gstin"], "document_number": row["document_number"], "cgst": values.get("cgst", ZERO), "sgst": values.get("sgst", ZERO), "igst": values.get("igst", ZERO), "cess": values.get("cess", ZERO), "itc": value})
    warnings = list(gstr1["validation_warnings"])
    warnings.extend(reconciliation["validation_warnings"])
    warnings.extend([
        "Reverse-charge liabilities and related ITC are not separately recorded in the ERP and are shown as unavailable, not assumed to be zero.",
        "Purchase-order and GRN receipt records lack supplier invoice tax breakdowns; their ITC is excluded until recorded through a posted expense with supplier invoice identifiers.",
        "Matched ITC is limited to posted ERP expenses marked eligible and marked available in the imported GSTR-2B; other statutory eligibility checks and reversals still require review.",
        "This is an internal preparation estimate. Confirm all sections and portal auto-populated data before filing; no return is filed or approved by this report.",
    ])
    if payment_rows:
        warnings.append("Cash tax payment summary includes only posted bank withdrawals directly coded to output GST liability accounts; GST portal challan and credit-ledger offsets are not recorded.")
    else:
        warnings.append("No posted bank withdrawal against an output GST liability account was found; GST portal challan and credit-ledger payment offsets are not recorded.")
    return {
        "report_name": "GSTR-3B",
        "report_scope": "INTERNAL ERP PREPARATION - NOT A GST PORTAL FILING",
        "tax_period": label,
        "period_start": start,
        "period_end": end,
        "financial_year": fy,
        "outward_supplies": {
        "3.1(a) taxable_outward_supplies": {"taxable_value": taxable, "cgst": cgst, "sgst": sgst, "igst": igst},
            "3.1(b) zero_rated_supplies": {"available": False, "unclassified_zero_taxable_value": unclassified_zero_taxable, "reason": "The ERP stores zero-rate sales but does not distinguish zero-rated/export supplies from nil-rated or exempt supplies."},
            "3.1(c) nil_exempt_supplies": {"available": False, "reason": "Nil/exempt supplies are not separately classified."},
            "3.1(d) reverse_charge_inward_liability": {"available": False, "reason": "Reverse-charge transactions are not captured."},
            "3.1(e) non_gst_outward_supplies": {"available": False, "reason": "Non-GST supplies are not separately classified."},
            "3.2 inter_state_unregistered": list(interstate_unregistered.values()),
        },
        "eligible_itc": {
            "4A(1) import_goods": {"available": False, "reason": "Import-of-goods ITC is not captured in an ERP supplier invoice register."},
            "4A(3) reverse_charge": {"available": False, "reason": "Reverse-charge purchases and ITC are not captured."},
            "4A(4) input_service_distributor": {"available": False, "reason": "ISD documents are not captured."},
            "4A(5) other_itc": eligible_itc,
            "4B(2) reversals": {"available": False, "reason": "ITC reversals are not separately recorded."},
            "4D(2) ineligible_or_restricted": {"available": False, "reason": "Section 16(4), place-of-supply restrictions, and other ineligible ITC categories are not separately recorded."},
            "record_count": len(itc_details),
            "details": itc_details,
        },
        "tax_liability": {"outward_tax": q2(cgst + sgst + igst), "reverse_charge": None, "indicative_after_matched_itc": q2(cgst + sgst + igst - eligible_itc) if eligible_itc is not None else None},
        "tax_payments": {
            "available": bool(payment_rows),
            "cash_ledger_payment": cash_tax_payment_total if payment_rows else None,
            "cash_payment_by_tax_head": payment_by_head,
            "itc_offset": None,
            "entries": payment_rows,
            "reason": "Cash payments include only posted bank withdrawals directly posted against output CGST/SGST/IGST accounts. GST portal challan and credit-ledger offsets are not separately recorded." if payment_rows else "No posted bank withdrawals were found against output GST liability accounts for this period; GST portal challan and credit-ledger offsets are not separately recorded.",
        },
        "invoice_details": outward,
        "validation_warnings": list(dict.fromkeys(warnings)),
    }
