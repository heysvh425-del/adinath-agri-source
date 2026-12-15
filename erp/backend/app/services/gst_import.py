"""Readers for GSTN GSTR-2B download JSON and Excel workbooks."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
from typing import Any
import zipfile
from xml.etree import ElementTree as ET


_GSTIN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_SECTION_KEYS = {
    "b2b", "b2ba", "cdnr", "cdnra", "isd", "isda", "impg", "impgsez",
    "ecob2b", "ecob2ba", "eco", "ecoa", "b2bur", "b2bura", "itcavail", "itcunavail",
}
_GSTIN_KEYS = {"ctin", "suppliergstin", "gstinofsupplier", "supplier_gstin"}
_DOC_KEYS = {"inum", "ntnum", "documentnumber", "invoicenumber", "documentno", "invoiceno", "note_number"}
_DATE_KEYS = {"idt", "ntdt", "documentdate", "invoicedate", "docdate", "note_date"}
_TAXABLE_KEYS = {"txval", "taxablevalue", "taxable_value", "taxableamount", "assessablevalue"}
_CGST_KEYS = {"camt", "cgst", "centraltax", "central_tax"}
_SGST_KEYS = {"samt", "sgst", "statetax", "state_tax", "utgst", "ut_tax"}
_IGST_KEYS = {"iamt", "igst", "integratedtax", "integrated_tax"}
_CESS_KEYS = {"csamt", "cess", "cessamount", "cess_amount"}
_INVOICE_VALUE_KEYS = {"val", "invoicevalue", "invoice_value", "documentvalue", "document_value"}


def _norm_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _first(mapping: dict[str, Any], keys: set[str]) -> Any:
    normalized_keys = {_norm_key(key) for key in keys}
    for key, value in mapping.items():
        if _norm_key(key) in normalized_keys and value not in (None, ""):
            return value
    return None


def _recursive_first(value: Any, keys: set[str]) -> Any:
    if isinstance(value, dict):
        found = _first(value, keys)
        if found is not None:
            return found
        for child in value.values():
            nested = _recursive_first(child, keys)
            if nested is not None:
                return nested
    elif isinstance(value, list):
        for child in value:
            nested = _recursive_first(child, keys)
            if nested is not None:
                return nested
    return None


def _money(value: Any) -> Decimal:
    if value in (None, "", "-"):
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"))
    if isinstance(value, (int, float)):
        return Decimal(str(value)).quantize(Decimal("0.01"))
    clean = str(value).replace(",", "").replace("₹", "").strip()
    try:
        return Decimal(clean or "0").quantize(Decimal("0.01"))
    except InvalidOperation:
        return Decimal("0.00")


def _parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).date()
        except (OverflowError, ValueError):
            return None
    raw = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(raw))).date()
        except (OverflowError, ValueError):
            pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d/%b/%Y", "%d-%b-%y", "%Y%m%d", "%d%m%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _itc_flag(value: Any) -> bool | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    if raw in {"y", "yes", "true", "eligible", "available", "itc available", "a"}:
        return True
    if raw in {"n", "no", "false", "ineligible", "not available", "unavailable", "na"}:
        return False
    return None


def _section_for(value: object) -> str | None:
    normalized = _norm_key(value)
    if normalized in _SECTION_KEYS:
        return normalized.upper()
    for section in sorted(_SECTION_KEYS, key=len, reverse=True):
        if normalized.startswith(section):
            return section.upper()
    return None


def _record_from_json(doc: dict[str, Any], supplier: str | None, section: str) -> dict[str, Any] | None:
    number = _first(doc, _DOC_KEYS)
    if not number:
        return None
    supplier_here = _first(doc, _GSTIN_KEYS) or supplier
    supplier_here = str(supplier_here).strip().upper() if supplier_here else None
    item_rows = doc.get("itms") or doc.get("items") or []
    details: list[dict[str, Any]] = []
    if isinstance(item_rows, list):
        for item in item_rows:
            if not isinstance(item, dict):
                continue
            detail = item.get("itm_det") or item.get("item_detail") or item
            if isinstance(detail, dict):
                details.append(detail)
    if details:
        taxable = sum((_money(_first(item, _TAXABLE_KEYS)) for item in details), Decimal("0.00"))
        cgst = sum((_money(_first(item, _CGST_KEYS)) for item in details), Decimal("0.00"))
        sgst = sum((_money(_first(item, _SGST_KEYS)) for item in details), Decimal("0.00"))
        igst = sum((_money(_first(item, _IGST_KEYS)) for item in details), Decimal("0.00"))
        cess = sum((_money(_first(item, _CESS_KEYS)) for item in details), Decimal("0.00"))
    else:
        taxable = _money(_first(doc, _TAXABLE_KEYS))
        cgst = _money(_first(doc, _CGST_KEYS))
        sgst = _money(_first(doc, _SGST_KEYS))
        igst = _money(_first(doc, _IGST_KEYS))
        cess = _money(_first(doc, _CESS_KEYS))
    note_type = str(_first(doc, {"ntty", "notetype", "documenttype"}) or "").strip().upper()
    section_upper = section.upper()
    doc_type = "CREDIT_NOTE" if section_upper.startswith("CDN") and note_type not in {"D", "DEBIT", "DEBIT NOTE"} else "INVOICE"
    if note_type in {"C", "CREDIT", "CREDIT NOTE"}:
        doc_type = "CREDIT_NOTE"
    elif note_type in {"D", "DEBIT", "DEBIT NOTE"}:
        doc_type = "DEBIT_NOTE"
    return {
        "section": section_upper,
        "supplier_gstin": supplier_here,
        "supplier_name": _first(doc, {"trdnm", "suppliername", "trade_name", "tradeName"}),
        "document_type": doc_type,
        "document_number": str(number).strip(),
        "document_date": _parse_date(_first(doc, _DATE_KEYS)),
        "invoice_value": _money(_first(doc, _INVOICE_VALUE_KEYS)),
        "taxable_value": taxable,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "cess": cess,
        "itc_available": _itc_flag(_first(doc, {"itcavl", "itcavailable", "itc_availability", "eligibility"})),
        "raw_record": doc,
    }


def _parse_json(data: bytes) -> tuple[list[dict[str, Any]], str | None, str | None]:
    import json

    try:
        root = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("The uploaded JSON is not a readable GST portal statement.") from exc
    if not isinstance(root, dict):
        raise ValueError("The uploaded JSON must contain a GSTR-2B statement object.")
    recipient = _first(root, {"gstin", "recipientgstin", "gstinofrecipient"})
    recipient_gstin = str(recipient).strip().upper() if recipient else None
    raw_period = _recursive_first(root, {"rtnprd", "returnperiod", "taxperiod"})
    source_period = None
    if raw_period:
        digits = re.sub(r"\D", "", str(raw_period))
        if len(digits) == 6:
            source_period = digits if int(digits[:4]) >= 2000 else f"{digits[2:]}{digits[:2]}"
    records: list[dict[str, Any]] = []
    seen_objects: set[int] = set()

    def visit(value: Any, supplier: str | None = None, section: str = "OTHER") -> None:
        if isinstance(value, list):
            for child in value:
                visit(child, supplier, section)
            return
        if not isinstance(value, dict):
            return
        local_section = next((_section_for(key) for key in value.keys() if _section_for(key)), section)
        local_supplier = _first(value, _GSTIN_KEYS) or supplier
        local_supplier = str(local_supplier).strip().upper() if local_supplier else None
        rec = _record_from_json(value, local_supplier, local_section)
        if rec and id(value) not in seen_objects:
            seen_objects.add(id(value))
            records.append(rec)
        for key, child in value.items():
            child_section = _section_for(key) or local_section
            visit(child, local_supplier, child_section)

    visit(root)
    return records, recipient_gstin, source_period


_HEADERS = {
    "supplier_gstin": {"gstin", "ctin", "suppliergstin", "gstinofsupplier", "gstinofthesupplier"},
    "supplier_name": {"suppliername", "tradelegalname", "legalname", "trade name", "trade_name"},
    "document_number": {"invoicenumber", "invoiceno", "documentnumber", "documentno", "notenumber", "noteno"},
    "document_date": {"invoicedate", "documentdate", "docdate", "notedate"},
    "invoice_value": {"invoicevalue", "documentvalue", "totalinvoicevalue", "totalvalue"},
    "taxable_value": {"taxablevalue", "taxableamount", "assessablevalue"},
    "cgst": {"cgst", "centraltax", "central tax"},
    "sgst": {"sgst", "statetax", "stateut tax", "utgst", "state/ut tax"},
    "igst": {"igst", "integratedtax", "integrated tax"},
    "cess": {"cess", "cessamount"},
    "itc_available": {"itcavailability", "itcavailable", "itcstatus", "eligibility"},
    "document_type": {"documenttype", "notetype", "invoicetype"},
}


def _xlsx_cells(data: bytes) -> list[tuple[str, list[list[str]]]]:
    try:
        archive = zipfile.ZipFile(__import__("io").BytesIO(data))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("The uploaded Excel file is not a valid .xlsx workbook.") from exc
    with archive:
        names = set(archive.namelist())
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships", "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in root.findall("m:si", ns)]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.attrib["Id"]: item.attrib["Target"] for item in rels.findall("rel:Relationship", ns)}
        sheets: list[tuple[str, list[list[str]]]] = []
        for sheet in workbook.findall("m:sheets/m:sheet", ns):
            target = targets.get(sheet.attrib.get(f"{{{ns['r']}}}id", ""))
            if not target:
                continue
            path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            path = path.replace("xl/xl/", "xl/")
            if path not in names:
                continue
            sheet_root = ET.fromstring(archive.read(path))
            rows: list[list[str]] = []
            for row in sheet_root.findall(".//m:sheetData/m:row", ns):
                cells: list[str] = []
                for cell in row.findall("m:c", ns):
                    ref = cell.attrib.get("r", "A1")
                    col_letters = re.match(r"[A-Z]+", ref)
                    col = 0
                    if col_letters:
                        for char in col_letters.group(0):
                            col = col * 26 + ord(char) - 64
                        col -= 1
                    while len(cells) <= col:
                        cells.append("")
                    cell_type = cell.attrib.get("t")
                    if cell_type == "inlineStr":
                        val = "".join(cell.find("m:is", ns).itertext()) if cell.find("m:is", ns) is not None else ""
                    else:
                        raw = cell.findtext("m:v", default="", namespaces=ns)
                        if cell_type == "s" and raw:
                            try:
                                val = shared[int(raw)]
                            except (ValueError, IndexError):
                                val = raw
                        else:
                            val = raw
                    cells[col] = val
                rows.append(cells)
            sheets.append((sheet.attrib.get("name", ""), rows))
        return sheets


def _parse_excel(data: bytes) -> tuple[list[dict[str, Any]], str | None, str | None]:
    records: list[dict[str, Any]] = []
    for sheet_name, rows in _xlsx_cells(data):
        headers: dict[str, int] | None = None
        header_row_index = 0
        for idx, row in enumerate(rows[:25]):
            candidate: dict[str, int] = {}
            for col, value in enumerate(row):
                key = _norm_key(value)
                for field, aliases in _HEADERS.items():
                    if key in {_norm_key(alias) for alias in aliases}:
                        candidate[field] = col
            if "supplier_gstin" in candidate and "document_number" in candidate and "taxable_value" in candidate:
                headers = candidate
                header_row_index = idx
                break
        if not headers:
            continue
        section = _section_for(sheet_name) or "OTHER"
        for row in rows[header_row_index + 1:]:
            def cell(field: str) -> str:
                col = headers.get(field)
                return row[col].strip() if col is not None and col < len(row) and row[col] is not None else ""

            number = cell("document_number")
            if not number:
                continue
            gstin = cell("supplier_gstin").upper() or None
            if not gstin or not _GSTIN.fullmatch(gstin):
                # Keep document rows with malformed/missing supplier identifiers for review.
                gstin = gstin or None
            doc_type_raw = cell("document_type").upper()
            if "CDN" in section or "CREDIT" in doc_type_raw:
                document_type = "CREDIT_NOTE"
            elif "DEBIT" in doc_type_raw or doc_type_raw in {"D", "DN"}:
                document_type = "DEBIT_NOTE"
            else:
                document_type = "INVOICE"
            records.append({
                "section": section,
                "supplier_gstin": gstin,
                "supplier_name": cell("supplier_name") or None,
                "document_type": document_type,
                "document_number": number,
                "document_date": _parse_date(cell("document_date")),
                "invoice_value": _money(cell("invoice_value")),
                "taxable_value": _money(cell("taxable_value")),
                "cgst": _money(cell("cgst")),
                "sgst": _money(cell("sgst")),
                "igst": _money(cell("igst")),
                "cess": _money(cell("cess")),
                "itc_available": _itc_flag(cell("itc_available")),
                "raw_record": {"sheet": sheet_name, "values": row, "headers": headers},
            })
    return records, None, None


def parse_gstr2b(data: bytes, filename: str) -> tuple[list[dict[str, Any]], str | None, str, str | None]:
    """Parse official portal JSON or Excel exports; return source rows, recipient GSTIN, format."""
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix == "json":
        rows, recipient, source_period = _parse_json(data)
        source_format = "JSON"
    elif suffix == "xlsx":
        rows, recipient, source_period = _parse_excel(data)
        source_format = "XLSX"
    else:
        raise ValueError("Upload the GST portal GSTR-2B JSON or Excel (.xlsx) download.")
    if not rows:
        raise ValueError("No invoice or note rows were found. Upload the GSTR-2B document-details JSON or Excel download.")
    return rows, recipient, source_format, source_period
