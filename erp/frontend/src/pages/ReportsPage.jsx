import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, BookOpen, Download, Printer, RefreshCw, X } from "lucide-react";
import { apiDownload, apiRequest } from "../api/client";
import DataTable from "../components/DataTable";
import { formatCurrency, formatPrice, formatQuantity } from "../utils/formatters";

function optionValue(option) {
  return option.id ? `id:${option.id}` : `code:${option.code}`;
}

function selectionParams(value) {
  if (!value) return {};
  const [kind, ...rest] = value.split(":");
  return kind === "id" ? { fiscal_year_id: rest.join(":") } : { fy_code: rest.join(":") };
}

function csvCell(value) {
  const clean = value == null ? "" : String(value);
  return `"${clean.replaceAll('"', '""')}"`;
}

function saveBalanceSheetCsv(report) {
  if (!report) return;
  const rows = [
    ["Adinath Agro Service", "Balance Sheet"],
    ["Financial year", report.financial_year_label],
    ["As of", report.as_of_date],
    ["Report status", report.status],
    ["Assets", report.total_assets],
    ["Liabilities", report.total_liabilities],
    ["Equity", report.total_equity],
    ["Current-period profit / (loss)", report.current_period_profit],
    ["Closing difference", report.closing_difference],
    ...(report.inventory_subledger_difference == null
      ? []
      : [["Inventory GL less WAC subledger", report.inventory_subledger_difference]]),
    ...report.issues.map((issue) => ["Report issue", issue]),
    [],
    ["Section", "Account code", "Account", "Opening balance", "Period debit", "Period credit", "Period change", "Closing balance"],
    ...[
      ["Assets", report.assets],
      ["Liabilities", report.liabilities],
      ["Equity", report.equity],
    ].flatMap(([section, lines]) => lines.map((line) => [
      section,
      line.code,
      line.name,
      line.opening_balance,
      line.period_debit,
      line.period_credit,
      line.period_change,
      line.closing_balance,
    ])),
  ];
  const csv = `\uFEFF${rows.map((row) => row.map(csvCell).join(",")).join("\r\n")}`;
  const blobUrl = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `balance-sheet-${report.as_of_date}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(blobUrl);
}

export default function ReportsPage() {
  const [tab, setTab] = useState("balance_sheet");
  const [accounts, setAccounts] = useState([]);
  const [products, setProducts] = useState([]);
  const [grns, setGrns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [balanceLoading, setBalanceLoading] = useState(false);
  const [error, setError] = useState("");
  const [balanceSheet, setBalanceSheet] = useState(null);
  const [fiscalYearValue, setFiscalYearValue] = useState("");
  const [asOfDate, setAsOfDate] = useState("");
  const [ledgerAccount, setLedgerAccount] = useState(null);
  const [ledger, setLedger] = useState(null);
  const [ledgerPage, setLedgerPage] = useState(1);
  const [ledgerLoading, setLedgerLoading] = useState(false);
  const [exporting, setExporting] = useState("");

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [accRes, prodRes, grnRes, balanceRes] = await Promise.all([
        apiRequest("/api/accounting/accounts"),
        apiRequest("/api/inventory/products", { params: { page: 1, page_size: 100 } }),
        apiRequest("/api/purchasing/grns", { params: { page: 1, page_size: 50 } }),
        apiRequest("/api/accounting/balance-sheet"),
      ]);
      setAccounts(accRes || []);
      setProducts(prodRes?.items || []);
      setGrns(grnRes?.items || []);
      setBalanceSheet(balanceRes);
      setFiscalYearValue(
        balanceRes.financial_year_id
          ? `id:${balanceRes.financial_year_id}`
          : `code:${balanceRes.financial_year_code}`
      );
      setAsOfDate(balanceRes.as_of_date);
    } catch (err) {
      setError(err.message || "Unable to load live report data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const selectedFinancialYear = useMemo(
    () => balanceSheet?.available_financial_years?.find((option) => optionValue(option) === fiscalYearValue),
    [balanceSheet, fiscalYearValue]
  );

  async function applyBalanceSheetFilters(event) {
    event.preventDefault();
    setBalanceLoading(true);
    setError("");
    try {
      const report = await apiRequest("/api/accounting/balance-sheet", {
        params: { ...selectionParams(fiscalYearValue), as_of_date: asOfDate },
      });
      setBalanceSheet(report);
      setFiscalYearValue(report.financial_year_id ? `id:${report.financial_year_id}` : `code:${report.financial_year_code}`);
      setAsOfDate(report.as_of_date);
    } catch (err) {
      setError(err.message || "Unable to load the balance sheet for this date.");
    } finally {
      setBalanceLoading(false);
    }
  }

  async function exportBalanceSheet(kind) {
    setExporting(kind);
    setError("");
    try {
      await apiDownload(`/api/reports/balance-sheet/export/${kind}`, {
        params: { ...selectionParams(fiscalYearValue), as_of_date: asOfDate },
        defaultFilename: `adinath-balance-sheet.${kind}`,
      });
    } catch (err) {
      setError(err.message || `Unable to export the Balance Sheet as ${kind.toUpperCase()}.`);
    } finally {
      setExporting("");
    }
  }

  async function loadLedger(account, page = 1) {
    if (!balanceSheet || !account?.account_id) return;
    setLedgerAccount(account);
    setLedger(null);
    setLedgerLoading(true);
    setLedgerPage(page);
    try {
      const result = await apiRequest(`/api/accounting/accounts/${account.account_id}/ledger`, {
        params: {
          from_date: balanceSheet.period_start,
          to_date: balanceSheet.as_of_date,
          page,
          page_size: 25,
        },
      });
      setLedger(result);
    } catch (err) {
      setError(err.message || "Unable to load supporting ledger entries.");
      setLedgerAccount(null);
    } finally {
      setLedgerLoading(false);
    }
  }

  const statusText = balanceSheet?.status === "RECONCILED"
    ? "Reconciled"
    : balanceSheet?.status === "OUT_OF_BALANCE"
      ? "Out of balance"
      : "Incomplete ledger sources";

  function renderBalanceLines(title, lines, total, sectionKey) {
    return (
      <section className="card balance-sheet-section" aria-labelledby={`balance-${sectionKey}-title`}>
        <div className="card-header">
          <h2 className="card-title" id={`balance-${sectionKey}-title`}>{title}</h2>
          <strong className="num">{formatCurrency(total)}</strong>
        </div>
        <div className="table-wrap balance-sheet-table-wrap">
          <table className="erp-table balance-sheet-table">
            <thead>
              <tr>
                <th scope="col">Account</th>
                <th scope="col" className="text-right">Opening</th>
                <th scope="col" className="text-right">Debit</th>
                <th scope="col" className="text-right">Credit</th>
                <th scope="col" className="text-right">Change</th>
                <th scope="col" className="text-right">Closing</th>
              </tr>
            </thead>
            <tbody>
              {lines.length ? lines.map((line) => (
                <tr key={`${sectionKey}-${line.code}`}>
                  <td>
                    {line.account_id ? (
                      <button type="button" className="balance-sheet-account-link" onClick={() => loadLedger(line)}>
                        <span className="num">{line.code}</span> {line.name}
                        <BookOpen size={13} aria-hidden="true" />
                      </button>
                    ) : (
                      <span><span className="num">{line.code}</span> {line.name}</span>
                    )}
                  </td>
                  <td className="text-right num">{formatCurrency(line.opening_balance)}</td>
                  <td className="text-right num">{formatCurrency(line.period_debit)}</td>
                  <td className="text-right num">{formatCurrency(line.period_credit)}</td>
                  <td className="text-right num">{formatCurrency(line.period_change)}</td>
                  <td className="text-right num"><strong>{formatCurrency(line.closing_balance)}</strong></td>
                </tr>
              )) : (
                <tr><td colSpan={6} className="empty-state">No posted balances in this section.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    );
  }

  return (
    <>
      <div className="page-header-row balance-sheet-no-print">
        <div>
          <h1 className="page-title">Reports</h1>
          <div className="page-breadcrumb">Adinath Agro Service / Reports</div>
          <p className="page-subtitle">
            General ledger balance sheet, trial balance, inventory valuation, and purchase receipt registers
          </p>
        </div>

        <button type="button" className="btn btn-secondary" onClick={loadReports} disabled={loading}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <div className="tab-strip balance-sheet-no-print">
        <button
          type="button"
          className={`tab-btn${tab === "balance_sheet" ? " active" : ""}`}
          onClick={() => setTab("balance_sheet")}
        >
          Balance Sheet
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "trial_balance" ? " active" : ""}`}
          onClick={() => setTab("trial_balance")}
        >
          Trial Balance
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "inventory_val" ? " active" : ""}`}
          onClick={() => setTab("inventory_val")}
        >
          Inventory Valuation
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "grn_register" ? " active" : ""}`}
          onClick={() => setTab("grn_register")}
        >
          Goods Receipt Register
        </button>
      </div>

      {error && (
        <div className="alert alert-error balance-sheet-no-print">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {tab === "balance_sheet" && balanceSheet && (
        <>
          <div className="card balance-sheet-controls balance-sheet-no-print">
            <form className="balance-sheet-filter-form" onSubmit={applyBalanceSheetFilters}>
              <div className="field">
                <label htmlFor="balance-sheet-fy">Financial year</label>
                <select
                  id="balance-sheet-fy"
                  className="select"
                  value={fiscalYearValue}
                  onChange={(event) => {
                    const option = balanceSheet.available_financial_years.find((item) => optionValue(item) === event.target.value);
                    setFiscalYearValue(event.target.value);
                    if (option && !(option.start_date <= asOfDate && asOfDate <= option.end_date)) {
                      setAsOfDate(option.end_date);
                    }
                  }}
                >
                  {balanceSheet.available_financial_years.map((option) => (
                    <option key={optionValue(option)} value={optionValue(option)}>{option.label}</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="balance-sheet-date">Balance sheet date</label>
                <input
                  id="balance-sheet-date"
                  type="date"
                  className="input"
                  value={asOfDate}
                  min={selectedFinancialYear?.start_date}
                  max={selectedFinancialYear?.end_date}
                  onChange={(event) => setAsOfDate(event.target.value)}
                  required
                />
              </div>
              <div className="balance-sheet-filter-actions">
                <button type="submit" className="btn btn-primary" disabled={balanceLoading || loading}>
                  {balanceLoading ? "Loading..." : "Apply"}
                </button>
              </div>
            </form>
          </div>

          <div className="balance-sheet-print-area">
            <header className="balance-sheet-print-header">
              <div className="balance-sheet-print-brand">ADINATH AGRO SERVICE</div>
              <h2>Balance Sheet</h2>
              <p>As of {balanceSheet.as_of_date} · {balanceSheet.financial_year_label}</p>
            </header>

            <div className="balance-sheet-summary-grid">
              <div className="kpi-card">
                <div className="kpi-label">Total assets</div>
                <div className="kpi-value num">{formatCurrency(balanceSheet.total_assets)}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Total liabilities</div>
                <div className="kpi-value num">{formatCurrency(balanceSheet.total_liabilities)}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Total equity</div>
                <div className="kpi-value num">{formatCurrency(balanceSheet.total_equity)}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Current-period profit / (loss)</div>
                <div className="kpi-value num">{formatCurrency(balanceSheet.current_period_profit)}</div>
              </div>
            </div>

            <div className="balance-sheet-opening-grid">
              <div><span>Opening assets</span><strong className="num">{formatCurrency(balanceSheet.opening_assets)}</strong></div>
              <div><span>Opening liabilities</span><strong className="num">{formatCurrency(balanceSheet.opening_liabilities)}</strong></div>
              <div><span>Opening equity</span><strong className="num">{formatCurrency(balanceSheet.opening_equity)}</strong></div>
            </div>

            <div className={`balance-sheet-reconciliation ${balanceSheet.status.toLowerCase()}`} role="status">
              <div>
                <strong>{statusText}</strong>
                <span>Opening balance difference {formatCurrency(balanceSheet.opening_difference)}</span>
                <span>Assets {formatCurrency(balanceSheet.total_assets)} = liabilities + equity {formatCurrency(Number(balanceSheet.total_liabilities || 0) + Number(balanceSheet.total_equity || 0))}</span>
              </div>
              <strong>Difference {formatCurrency(balanceSheet.closing_difference)}</strong>
            </div>

            {balanceSheet.issues.length > 0 && (
              <div className="alert alert-error balance-sheet-issues">
                <AlertCircle size={16} />
                <div>
                  <strong>This report is not marked complete.</strong>
                  <ul>{balanceSheet.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
                </div>
              </div>
            )}

            <div className="balance-sheet-section-grid">
              {renderBalanceLines("Assets", balanceSheet.assets, balanceSheet.total_assets, "assets")}
              {renderBalanceLines("Liabilities", balanceSheet.liabilities, balanceSheet.total_liabilities, "liabilities")}
              {renderBalanceLines("Equity", balanceSheet.equity, balanceSheet.total_equity, "equity")}
            </div>

            <footer className="balance-sheet-report-notes">
              Opening balances come from posted general ledger entries before {balanceSheet.period_start}. Closing balances include posted entries through {balanceSheet.as_of_date}.
              Retained earnings and current-period profit are calculated from posted revenue and expense accounts.
            </footer>
          </div>

          <div className="header-actions balance-sheet-report-actions balance-sheet-no-print">
            <button type="button" className="btn btn-secondary" onClick={() => saveBalanceSheetCsv(balanceSheet)}>
              <Download size={15} /> Export CSV
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => exportBalanceSheet("xlsx")} disabled={Boolean(exporting)}>
              <Download size={15} /> {exporting === "xlsx" ? "Exporting..." : "Export Excel"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => exportBalanceSheet("pdf")} disabled={Boolean(exporting)}>
              <Download size={15} /> {exporting === "pdf" ? "Exporting..." : "Export PDF"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
              <Printer size={15} /> Print balance sheet
            </button>
          </div>
        </>
      )}

      {tab === "trial_balance" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">General Ledger Trial Balance</h2>
          </div>
          <DataTable
            columns={[
              { key: "code", label: "Code", cellClassName: "num", render: (a) => <strong>{a.code}</strong> },
              { key: "name", label: "Account", render: (a) => a.name },
              { key: "type", label: "Type", render: (a) => a.account_type },
              { key: "debit", label: "Total Debit (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (a) => formatPrice(a.total_debit) },
              { key: "credit", label: "Total Credit (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (a) => formatPrice(a.total_credit) },
              { key: "net", label: "Net Balance (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (a) => <strong>{formatPrice(a.net_balance)}</strong> },
            ]}
            rows={accounts}
            rowKey={(a) => a.id}
            loading={loading}
          />
        </div>
      )}

      {tab === "inventory_val" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Inventory WAC Valuation Report</h2>
          </div>
          <DataTable
            columns={[
              { key: "sku", label: "SKU", cellClassName: "num", render: (p) => p.sku },
              { key: "name", label: "Product", render: (p) => p.name },
              { key: "uom", label: "Unit", render: (p) => p.base_uom },
              { key: "qty", label: "Qty on Hand", headerClassName: "text-right", cellClassName: "text-right num", render: (p) => formatQuantity(p.quantity_on_hand) },
              { key: "wac", label: "WAC (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (p) => formatPrice(p.weighted_avg_cost) },
              { key: "val", label: "Total Value (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (p) => <strong>{formatPrice(p.total_inventory_value)}</strong> },
            ]}
            rows={products}
            rowKey={(p) => p.id}
            loading={loading}
            emptyMessage="No products in inventory yet."
          />
        </div>
      )}

      {tab === "grn_register" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Posted Goods Receipt Register</h2>
          </div>
          <DataTable
            columns={[
              { key: "grn", label: "GRN No.", cellClassName: "num", render: (g) => <strong>{g.grn_number}</strong> },
              { key: "po", label: "PO No.", cellClassName: "num", render: (g) => g.po_number },
              { key: "sup", label: "Supplier", render: (g) => g.supplier_name },
              { key: "date", label: "Receipt Date", render: (g) => g.receipt_date },
              { key: "je", label: "Journal", cellClassName: "num", render: (g) => g.journal_entry_number || "—" },
              { key: "val", label: "Value (₹)", headerClassName: "text-right", cellClassName: "text-right num", render: (g) => formatPrice(g.total_received_value) },
            ]}
            rows={grns}
            rowKey={(g) => g.id}
            loading={loading}
            emptyMessage="No posted Goods Receipt Notes yet."
          />
        </div>
      )}

      {ledgerAccount && (
        <div className="modal-backdrop balance-sheet-no-print" role="dialog" aria-modal="true" aria-labelledby="account-ledger-title">
          <div className="modal-panel balance-sheet-ledger-modal">
            <div className="modal-header">
              <div>
                <h3 id="account-ledger-title">Ledger detail · {ledgerAccount.code} {ledgerAccount.name}</h3>
                <p className="page-subtitle">{balanceSheet.period_start} through {balanceSheet.as_of_date}</p>
              </div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setLedgerAccount(null); setLedger(null); }} aria-label="Close ledger detail">
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              {ledger && (
                <div className="balance-sheet-ledger-summary">
                  <span>Opening {formatCurrency(ledger.opening_balance)}</span>
                  <strong>Closing {formatCurrency(ledger.closing_balance)}</strong>
                </div>
              )}
              <div className="table-wrap balance-sheet-table-wrap">
                <table className="erp-table">
                  <thead>
                    <tr><th>Date</th><th>Journal / source</th><th>Description</th><th className="text-right">Debit</th><th className="text-right">Credit</th><th className="text-right">Balance</th></tr>
                  </thead>
                  <tbody>
                    {ledgerLoading ? (
                      <tr><td colSpan={6} className="empty-state">Loading ledger entries...</td></tr>
                    ) : ledger?.items.length ? ledger.items.map((line) => (
                      <tr key={line.id}>
                        <td>{line.entry_date}</td>
                        <td><strong className="num">{line.entry_number}</strong><div className="text-muted">{line.source_type}{line.reference_number ? ` · ${line.reference_number}` : ""}</div></td>
                        <td>{line.line_description || line.description}</td>
                        <td className="text-right num">{formatCurrency(line.debit_amount)}</td>
                        <td className="text-right num">{formatCurrency(line.credit_amount)}</td>
                        <td className="text-right num">{formatCurrency(line.running_balance)}</td>
                      </tr>
                    )) : (
                      <tr><td colSpan={6} className="empty-state">No posted journal lines in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
              {ledger && ledger.total > ledger.page_size && (
                <div className="table-footer">
                  <span>{ledger.total} supporting journal lines</span>
                  <div className="pagination-group">
                    <button type="button" className="page-btn" disabled={ledgerPage <= 1 || ledgerLoading} onClick={() => loadLedger(ledgerAccount, ledgerPage - 1)}>&lt;</button>
                    <span>Page {ledgerPage} of {Math.ceil(ledger.total / ledger.page_size)}</span>
                    <button type="button" className="page-btn" disabled={ledgerPage >= Math.ceil(ledger.total / ledger.page_size) || ledgerLoading} onClick={() => loadLedger(ledgerAccount, ledgerPage + 1)}>&gt;</button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
