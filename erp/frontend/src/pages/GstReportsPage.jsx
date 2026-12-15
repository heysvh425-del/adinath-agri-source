import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Download, FileText, Printer, RefreshCw, Upload } from "lucide-react";
import { apiDownload, apiRequest } from "../api/client";
import InvoicePrintModal from "../components/billing/InvoicePrintModal";
import SalesReturnDetailModal from "../components/billing/SalesReturnDetailModal";
import { formatCurrency } from "../utils/formatters";

const REPORTS = [
  { id: "gstr1", label: "GSTR-1" },
  { id: "gstr2b", label: "GSTR-2B Reconciliation" },
  { id: "gstr3b", label: "GSTR-3B" },
];

function fyCodeFor(dateValue) {
  const date = new Date(`${dateValue}T00:00:00`);
  const start = date.getMonth() >= 3 ? date.getFullYear() : date.getFullYear() - 1;
  return `${start}-${String(start + 1).slice(-2)}`;
}

function fyStartYear(code) {
  const value = Number(String(code || "").slice(0, 4));
  return Number.isFinite(value) ? value : new Date().getFullYear();
}

function monthsForFy(code) {
  const startYear = fyStartYear(code);
  return Array.from({ length: 12 }, (_, index) => {
    const monthDate = new Date(startYear, 3 + index, 1);
    const year = monthDate.getFullYear();
    const month = String(monthDate.getMonth() + 1).padStart(2, "0");
    return { value: `${year}-${month}`, label: monthDate.toLocaleDateString("en-IN", { month: "long", year: "numeric" }) };
  }).filter((item) => item.value >= "2017-07");
}

function periodLabel(value) {
  if (!value) return "";
  const [year, month] = value.split("-").map(Number);
  return new Date(year, month - 1, 1).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

function money(value) {
  if (value == null) return "Unavailable";
  return formatCurrency(Number(value));
}

function downloadParams(report, period, fyCode) {
  return { report, period, fy_code: fyCode };
}

export default function GstReportsPage() {
  const now = new Date();
  const currentDate = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01`;
  const [activeReport, setActiveReport] = useState("gstr1");
  const [fiscalYears, setFiscalYears] = useState([]);
  const [fyCode, setFyCode] = useState(fyCodeFor(currentDate));
  const [period, setPeriod] = useState(currentDate.slice(0, 7));
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [metaLoading, setMetaLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [invoiceDrillId, setInvoiceDrillId] = useState(null);
  const [returnDrill, setReturnDrill] = useState(null);
  const months = useMemo(() => monthsForFy(fyCode), [fyCode]);

  useEffect(() => {
    let active = true;
    apiRequest("/api/gst/meta")
      .then((data) => {
        if (!active) return;
        const options = data?.available_fiscal_years || [];
        setFiscalYears(options);
        if (options.length && !options.some((item) => item.code === fyCode)) {
          const selected = options[0];
          setFyCode(selected.code);
          setPeriod(monthsForFy(selected.code)[0]?.value || selected.start_date.slice(0, 7));
        }
      })
      .catch((err) => setError(err.message || "Unable to load financial-year options."))
      .finally(() => active && setMetaLoading(false));
    return () => { active = false; };
  }, []);

  const loadReport = useCallback(async () => {
    if (!period || !fyCode) return;
    setLoading(true);
    setError("");
    try {
      const endpoint = activeReport === "gstr1" ? "gstr1" : activeReport === "gstr2b" ? "gstr2b" : "gstr3b";
      const data = await apiRequest(`/api/gst/${endpoint}`, { params: { period, fy_code: fyCode } });
      setReport(data);
    } catch (err) {
      setReport(null);
      setError(err.message || "Unable to load GST report.");
    } finally {
      setLoading(false);
    }
  }, [activeReport, fyCode, period]);

  useEffect(() => {
    if (!metaLoading) loadReport();
  }, [metaLoading, loadReport]);

  async function handleImport(event) {
    event.preventDefault();
    if (!file) {
      setError("Choose the GSTR-2B JSON or Excel download first.");
      return;
    }
    setUploading(true);
    setError("");
    setNotice("");
    try {
      const body = new FormData();
      body.append("period", period);
      body.append("file", file);
      const imported = await apiRequest("/api/gst/gstr2b/import", { method: "POST", body });
      setFile(null);
      const input = document.getElementById("gstr2b-import-file");
      if (input) input.value = "";
      setReport(imported);
      setNotice(`Imported ${imported?.import?.record_count || 0} source document rows from the selected GSTN file.`);
    } catch (err) {
      setError(err.message || "Unable to import the GSTR-2B file.");
    } finally {
      setUploading(false);
    }
  }

  async function download(format) {
    if (!period) return;
    setError("");
    try {
      await apiDownload(`/api/gst/export/${format}`, {
        params: downloadParams(activeReport, period, fyCode),
        defaultFilename: `${activeReport}-${period}.${format === "xlsx" ? "xlsx" : "csv"}`,
      });
    } catch (err) {
      setError(err.message || "Unable to export this GST report.");
    }
  }

  async function openOutwardSource(row) {
    if (row.source_type === "SALES_INVOICE") {
      setInvoiceDrillId(row.source_id);
      return;
    }
    try {
      const detail = await apiRequest(`/api/billing/returns/${row.source_id}`);
      setReturnDrill(detail);
    } catch (err) {
      setError(err.message || "Unable to load the supporting credit note transaction.");
    }
  }

  function changeFinancialYear(value) {
    setFyCode(value);
    const first = monthsForFy(value)[0]?.value;
    const available = monthsForFy(value).some((item) => item.value === period);
    if (!available && first) setPeriod(first);
  }

  const reconciliationRows = useMemo(() => {
    const rows = report?.records || [];
    return statusFilter === "ALL" ? rows : rows.filter((row) => row.status === statusFilter);
  }, [report, statusFilter]);

  return (
    <main className="gst-report-page">
      <style>{`
        @media print {
          body:has(.gst-report-page) { background: white !important; }
          body * { visibility: hidden !important; }
          .gst-report-page, .gst-report-page * { visibility: visible !important; }
          .gst-report-no-print, .erp-sidebar, .app-topbar, .page-header-row { display: none !important; }
          .gst-report-page { position: fixed !important; inset: 0 !important; margin: 0 !important; padding: 12mm !important; max-width: none !important; color: #111 !important; background: white !important; overflow: visible !important; }
          .gst-report-page .card { box-shadow: none !important; break-inside: avoid; border: 1px solid #bbb !important; }
          .gst-report-page .table-wrap { overflow: visible !important; }
          .gst-report-page table { min-width: 0 !important; font-size: 9pt !important; }
          .gst-report-page th { background: #e9eef4 !important; color: #111 !important; }
          .gst-report-page .gst-print-header { display: block !important; }
        }
        .gst-print-header { display: none; }
      `}</style>

      <header className="page-header-row gst-report-no-print">
        <div>
          <h1 className="page-title">GST Reporting</h1>
          <div className="page-breadcrumb">Adinath Agro Service / Reports / GST</div>
          <p className="page-subtitle">Internal GST return preparation, source-document reconciliation, and validation</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={loadReport} disabled={loading}>
          <RefreshCw size={15} /> Refresh
        </button>
      </header>

      <section className="card gst-report-controls gst-report-no-print">
        <div className="gst-report-toolbar">
          <div className="field">
            <label htmlFor="gst-fy">Financial year</label>
            <select id="gst-fy" className="select" value={fyCode} onChange={(event) => changeFinancialYear(event.target.value)} disabled={metaLoading}>
              {fiscalYears.map((item) => <option key={item.code} value={item.code}>{item.label}</option>)}
              {!fiscalYears.some((item) => item.code === fyCode) && <option value={fyCode}>FY {fyCode}</option>}
            </select>
          </div>
          <div className="field">
            <label htmlFor="gst-period">GST period</label>
            <select id="gst-period" className="select" value={period} onChange={(event) => setPeriod(event.target.value)}>
              {months.map((month) => <option key={month.value} value={month.value}>{month.label}</option>)}
            </select>
          </div>
          <div className="gst-report-actions">
            <button type="button" className="btn btn-secondary" onClick={() => download("csv")} disabled={!report}><Download size={15} /> CSV</button>
            <button type="button" className="btn btn-secondary" onClick={() => download("xlsx")} disabled={!report}><Download size={15} /> Excel</button>
            <button type="button" className="btn btn-primary" onClick={() => window.print()} disabled={!report}><Printer size={15} /> Print</button>
          </div>
        </div>
        <div className="tab-strip gst-report-tabs">
          {REPORTS.map((item) => (
            <button key={item.id} type="button" className={`tab-btn${activeReport === item.id ? " active" : ""}`} onClick={() => setActiveReport(item.id)}>{item.label}</button>
          ))}
        </div>
      </section>

      <section className="gst-print-header">
        <h1>Adinath Agro Service</h1>
        <h2>{REPORTS.find((item) => item.id === activeReport)?.label}</h2>
        <p>Tax period: {periodLabel(period)} · Financial year: {fyCode} · Generated: {new Date().toLocaleDateString("en-IN")}</p>
        <strong>Internal ERP report — not a GST portal filing or approval</strong>
      </section>

      {error && <div className="alert alert-error gst-report-no-print"><AlertCircle size={16} /><span>{error}</span></div>}
      {notice && <div className="alert alert-success gst-report-no-print"><CheckCircle2 size={16} /><span>{notice}</span></div>}

      {activeReport === "gstr2b" && (
        <form className="card gst-2b-import gst-report-no-print" onSubmit={handleImport}>
          <div>
            <h2 className="card-title"><Upload size={17} /> Import official GSTR-2B download</h2>
            <p className="muted-text">Use the JSON or Excel (.xlsx) file downloaded from the GST portal for {periodLabel(period)}. Imported supplier data is retained for reconciliation.</p>
          </div>
          <div className="gst-report-toolbar">
            <div className="field gst-import-file">
              <label htmlFor="gstr2b-import-file">GST portal file</label>
              <input id="gstr2b-import-file" className="input" type="file" accept=".json,.xlsx,application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={(event) => setFile(event.target.files?.[0] || null)} />
            </div>
            <button type="submit" className="btn btn-primary" disabled={uploading || !file || loading}><Upload size={15} /> {uploading ? "Importing…" : "Import & reconcile"}</button>
          </div>
          {report?.import && <div className="gst-import-meta">Latest import: <strong>{report.import.source_filename}</strong> · {report.import.source_format} · {report.import.record_count} rows · {report.import.imported_at ? new Date(report.import.imported_at).toLocaleString("en-IN") : ""}</div>}
        </form>
      )}

      {loading && <div className="card empty-state"><RefreshCw size={17} /> Loading verified GST source records…</div>}

      {!loading && report && (
        <div className="gst-report-content">
          <div className="card gst-report-summary">
            <div className="gst-report-title-row">
              <div>
                <div className="page-breadcrumb">{report.report_scope}</div>
                <h2>{report.report_name} · {periodLabel(period)}</h2>
                <p className="muted-text">Financial year {report.financial_year} · Source data through {report.period_end}</p>
              </div>
              <FileText className="gst-report-doc-icon" size={25} />
            </div>
            {activeReport === "gstr1" && <Gstr1Summary report={report} />}
            {activeReport === "gstr2b" && <Gstr2BSummary summary={report.summary} />}
            {activeReport === "gstr3b" && <Gstr3BSummary report={report} />}
          </div>

          {report.validation_warnings?.length > 0 && (
            <section className="card gst-validation-card">
              <h3><AlertCircle size={17} /> Validation warnings</h3>
              <ul>{report.validation_warnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}</ul>
            </section>
          )}

          {activeReport === "gstr1" && <Gstr1Details rows={report.documents || []} onOpen={openOutwardSource} />}
          {activeReport === "gstr2b" && (
            <section className="card">
              <div className="gst-table-heading">
                <div><h3>Invoice reconciliation</h3><p className="muted-text">{report.summary?.gstr2b_records || 0} imported GSTN source rows; ERP purchase records are matched by supplier GSTIN and invoice identity.</p></div>
                <div className="field gst-report-no-print"><label htmlFor="gst-match-filter">Show status</label><select id="gst-match-filter" className="select" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="ALL">All statuses</option>{[...new Set((report.records || []).map((row) => row.status))].sort().map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}</select></div>
              </div>
              <Gstr2BDetails rows={reconciliationRows} />
            </section>
          )}
          {activeReport === "gstr3b" && <Gstr3BDetails report={report} onOpen={openOutwardSource} />}
        </div>
      )}
      {invoiceDrillId && <InvoicePrintModal invoiceId={invoiceDrillId} onClose={() => setInvoiceDrillId(null)} />}
      {returnDrill && <SalesReturnDetailModal salesReturn={returnDrill} onClose={() => setReturnDrill(null)} />}
    </main>
  );
}

function SummaryCards({ items }) {
  return <div className="gst-summary-cards">{items.map((item) => <div key={item.label} className="gst-summary-card"><span>{item.label}</span><strong>{item.value}</strong></div>)}</div>;
}

function Gstr1Summary({ report }) {
  const docs = report.documents || [];
  const taxable = docs.reduce((sum, row) => sum + Number(row.taxable_value || 0), 0);
  const taxes = docs.reduce((sum, row) => sum + Number(row.net_tax_total ?? row.tax_total ?? 0), 0);
  return <>
    <SummaryCards items={[
      { label: "Documents", value: docs.length },
      { label: "Taxable value", value: money(taxable) },
      { label: "Net GST", value: money(taxes) },
      { label: "B2B invoices", value: docs.filter((row) => row.gstr1_table.includes("B2B")).length },
      { label: "B2C documents", value: docs.filter((row) => row.gstr1_table.includes("B2C")).length },
      { label: "Credit notes", value: docs.filter((row) => row.document_type === "CREDIT_NOTE").length },
    ]} />
    <div className="table-wrap gst-summary-table"><table className="erp-table"><thead><tr><th>GSTR-1 table</th><th>Documents</th><th>Taxable value</th><th>CGST</th><th>SGST</th><th>IGST</th><th>GST total</th></tr></thead><tbody>{(report.summary || []).map((row) => <tr key={row.gstr1_table}><td>{row.gstr1_table}</td><td>{row.document_count}</td><td>{money(row.taxable_value)}</td><td>{money(row.cgst)}</td><td>{money(row.sgst)}</td><td>{money(row.igst)}</td><td>{money(row.tax_total)}</td></tr>)}</tbody></table></div>
  </>;
}

function Gstr2BSummary({ summary = {} }) {
  return <SummaryCards items={[
    { label: "Imported 2B records", value: summary.gstr2b_records || 0 },
    { label: "Matched", value: summary.matched || 0 },
    { label: "Missing in ERP", value: summary.missing_in_erp || 0 },
    { label: "Missing in 2B", value: summary.missing_in_2b || 0 },
    { label: "Duplicates", value: summary.duplicates || 0 },
    { label: "Mismatches", value: summary.mismatches || 0 },
  ]} />;
}

function Gstr3BSummary({ report }) {
  const outward = report.outward_supplies?.["3.1(a) taxable_outward_supplies"] || {};
  return <>
    <SummaryCards items={[
      { label: "Outward taxable value", value: money(outward.taxable_value) },
      { label: "Output CGST", value: money(outward.cgst) },
      { label: "Output SGST", value: money(outward.sgst) },
      { label: "Output IGST", value: money(outward.igst) },
      { label: "Matched eligible ITC", value: money(report.eligible_itc?.["4A(5) other_itc"]) },
      { label: "Indicative balance", value: money(report.tax_liability?.indicative_after_matched_itc) },
    ]} />
    <p className="gst-report-disclaimer">Cash tax payments recorded to output GST liability accounts: {report.tax_payments?.available ? money(report.tax_payments.cash_ledger_payment) : "Unavailable"}. GST portal challan and credit-ledger offsets are not separately recorded.</p>
  </>;
}

function Gstr1Details({ rows, onOpen }) {
  return <section className="card"><div className="gst-table-heading"><div><h3>Invoice-level outward supplies</h3><p className="muted-text">Open a document number to inspect the posted invoice or credit note transaction.</p></div></div><div className="table-wrap"><table className="erp-table gst-outward-table"><thead><tr><th>Table</th><th>Document</th><th>Date</th><th>Recipient</th><th>GSTIN</th><th>Place of supply</th><th>Taxable value</th><th>CGST</th><th>SGST</th><th>IGST</th><th>Invoice value</th></tr></thead><tbody>{rows.length ? rows.map((row) => <tr key={`${row.source_type}-${row.source_id}`}><td>{row.gstr1_table}</td><td><button type="button" className="gst-doc-link" onClick={() => onOpen(row)}><strong>{row.document_number}</strong></button><small className="gst-subcell">{row.document_type}{row.original_document_number ? ` · against ${row.original_document_number}` : ""}</small></td><td>{row.document_date}</td><td>{row.recipient_name}</td><td>{row.recipient_gstin || "Unregistered"}</td><td>{row.place_of_supply || "—"}</td><td>{money(row.taxable_value)}</td><td>{money(row.cgst)}</td><td>{money(row.sgst)}</td><td>{money(row.igst)}</td><td>{money(row.invoice_value)}</td></tr>) : <tr><td colSpan="11" className="empty-state">No posted outward GST documents for this period.</td></tr>}</tbody></table></div></section>;
}

function Gstr2BDetails({ rows }) {
  return <div className="table-wrap"><table className="erp-table gst-reconciliation-table"><thead><tr><th>Status</th><th>Document</th><th>Date</th><th>Supplier</th><th>Supplier GSTIN</th><th>Taxable</th><th>CGST</th><th>SGST</th><th>IGST</th><th>2B ITC</th><th>ERP expense</th><th>Review</th></tr></thead><tbody>{rows.length ? rows.map((row, index) => <tr key={row.gstr2b_record_id || row.erp_expense_id || index}><td><span className={`gst-status gst-status-${row.status.toLowerCase()}`}>{row.status.replaceAll("_", " ")}</span></td><td><strong>{row.document_number || "No invoice number"}</strong><small className="gst-subcell">{row.document_type} · {row.section}</small></td><td>{row.document_date || "—"}</td><td>{row.supplier_name || "—"}</td><td>{row.supplier_gstin || "Missing"}</td><td>{money(row.taxable_value)}</td><td>{money(row.cgst)}</td><td>{money(row.sgst)}</td><td>{money(row.igst)}</td><td>{row.itc_available == null ? "Not stated" : row.itc_available ? "Available" : "Unavailable"}</td><td>{row.erp_expense_number ? <a href="/expenses" title={`Expense ${row.erp_expense_number}`}>{row.erp_expense_number} · open register</a> : "—"}</td><td>{row.reason}</td></tr>) : <tr><td colSpan="12" className="empty-state">No reconciliation rows in this view. Import the GST portal's statement for this period.</td></tr>}</tbody></table></div>;
}

function Gstr3BDetails({ report, onOpen }) {
  const outward = report.outward_supplies || {};
  return <>
    <section className="card"><h3>GSTR-3B section summary</h3><div className="table-wrap"><table className="erp-table gst-section-table"><thead><tr><th>Section</th><th>Taxable value</th><th>CGST</th><th>SGST</th><th>IGST</th><th>Availability</th></tr></thead><tbody><tr><td>3.1(a) Outward taxable supplies</td><td>{money(outward["3.1(a) taxable_outward_supplies"]?.taxable_value)}</td><td>{money(outward["3.1(a) taxable_outward_supplies"]?.cgst)}</td><td>{money(outward["3.1(a) taxable_outward_supplies"]?.sgst)}</td><td>{money(outward["3.1(a) taxable_outward_supplies"]?.igst)}</td><td>ERP posted sales</td></tr>{["3.1(b) zero_rated_supplies", "3.1(c) nil_exempt_supplies", "3.1(d) reverse_charge_inward_liability", "3.1(e) non_gst_outward_supplies"].map((key) => <tr key={key}><td>{key.replaceAll("_", " ")}</td><td colSpan="4">{outward[key]?.reason}{outward[key]?.unclassified_zero_taxable_value != null ? ` Unclassified zero-rate value: ${money(outward[key].unclassified_zero_taxable_value)}.` : ""}</td><td>Unavailable</td></tr>)}</tbody></table></div></section>
    <section className="card"><h3>Eligible input tax credit</h3><p className="muted-text">4A(5): only posted ERP expenses marked ITC eligible and matched to an imported GSTR-2B document that indicates availability.</p><div className="table-wrap"><table className="erp-table gst-itc-table"><thead><tr><th>Expense</th><th>Supplier invoice</th><th>Supplier GSTIN</th><th>CGST</th><th>SGST</th><th>IGST</th><th>Eligible ITC</th></tr></thead><tbody>{report.eligible_itc?.details?.length ? report.eligible_itc.details.map((row) => <tr key={row.expense_id}><td><a href="/expenses">{row.expense_number}</a></td><td>{row.document_number}</td><td>{row.supplier_gstin}</td><td>{money(row.cgst)}</td><td>{money(row.sgst)}</td><td>{money(row.igst)}</td><td>{money(row.itc)}</td></tr>) : <tr><td colSpan="7" className="empty-state">No expense was both marked eligible and matched to available GSTR-2B ITC.</td></tr>}</tbody></table></div></section>
    <section className="card"><h3>Other ITC sections</h3><div className="table-wrap"><table className="erp-table gst-other-itc-table"><thead><tr><th>GSTR-3B section</th><th>Availability</th><th>Note</th></tr></thead><tbody>{[["4A(1) Import of goods", "4A(1) import_goods"], ["4A(3) Reverse charge", "4A(3) reverse_charge"], ["4A(4) ISD", "4A(4) input_service_distributor"], ["4B(2) ITC reversals", "4B(2) reversals"], ["4D(2) Ineligible or restricted ITC", "4D(2) ineligible_or_restricted"]].map(([label, key]) => <tr key={key}><td>{label}</td><td>Unavailable</td><td>{report.eligible_itc?.[key]?.reason}</td></tr>)}</tbody></table></div></section>
    <section className="card"><h3>3.2 Inter-State supplies to unregistered persons</h3><div className="table-wrap"><table className="erp-table gst-place-table"><thead><tr><th>Place of supply</th><th>Invoices / notes</th><th>Taxable value</th><th>IGST</th></tr></thead><tbody>{outward["3.2 inter_state_unregistered"]?.length ? outward["3.2 inter_state_unregistered"].map((row) => <tr key={row.place_of_supply}><td>{row.place_of_supply}</td><td>{row.invoice_count}</td><td>{money(row.taxable_value)}</td><td>{money(row.igst)}</td></tr>) : <tr><td colSpan="4" className="empty-state">No inter-State unregistered supply records.</td></tr>}</tbody></table></div></section>
    <section className="card"><h3>Tax payment summary</h3><p className="muted-text">{report.tax_payments?.reason}</p><div className="table-wrap"><table className="erp-table gst-tax-payment-table"><thead><tr><th>Date</th><th>Reference</th><th>Bank account</th><th>Tax head</th><th>Amount</th><th>Journal</th></tr></thead><tbody>{report.tax_payments?.entries?.length ? report.tax_payments.entries.map((row) => <tr key={row.payment_id}><td>{row.transaction_date}</td><td>{row.reference_number || "—"}</td><td>{row.bank_account || "—"}</td><td>{row.tax_head}</td><td>{money(row.amount)}</td><td>{row.journal_entry_number || "—"}</td></tr>) : <tr><td colSpan="6" className="empty-state">No verified bank withdrawal entries against output GST liability accounts.</td></tr>}</tbody></table></div></section>
    <div><h3>Invoice-level outward detail</h3><Gstr1Details rows={report.invoice_details || []} onOpen={onOpen} /></div>
  </>;
}
