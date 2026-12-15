import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Download, Plus, RefreshCw, ShieldCheck } from "lucide-react";
import { apiDownload, apiRequest } from "../api/client";
import ConfirmDialog from "../components/ConfirmDialog";
import { useAuth } from "../context/AuthContext";

function hasPermission(user, key) {
  const roles = (user?.roles || []).map((role) => String(role).toLowerCase());
  return roles.includes("owner") || roles.includes("admin") || (user?.permissions || []).includes(key);
}

function indianYearDates() {
  const today = new Date();
  const startYear = today.getMonth() >= 3 ? today.getFullYear() : today.getFullYear() - 1;
  return { start_date: `${startYear}-04-01`, end_date: `${startYear + 1}-03-31` };
}

function formatBytes(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatMoney(value) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(Number(value || 0));
}

function newYearForm() {
  return { name: "", ...indianYearDates(), previous_fiscal_year_id: "", custom_period: false };
}

function newBalanceLine() {
  return { account_id: "", side: "debit", amount: "" };
}

export default function FinancialAdminPage() {
  const { user } = useAuth();
  const canViewYears = hasPermission(user, "financial_year:view");
  const canManageYears = hasPermission(user, "financial_year:manage");
  const canCloseYears = hasPermission(user, "financial_year:close");
  const canClosePeriods = hasPermission(user, "accounting_period:close");
  const canReopen = hasPermission(user, "accounting_period:reopen");
  const canViewBackups = hasPermission(user, "database_backups:view");
  const canCreateBackups = hasPermission(user, "database_backups:create");
  const canRestore = hasPermission(user, "database_backups:restore");

  const [years, setYears] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [backups, setBackups] = useState([]);
  const [capabilities, setCapabilities] = useState(null);
  const [recoveryLog, setRecoveryLog] = useState([]);
  const [yearForm, setYearForm] = useState(newYearForm);
  const [balanceFiscalYear, setBalanceFiscalYear] = useState("");
  const [balanceDescription, setBalanceDescription] = useState("Verified opening balances");
  const [balanceReference, setBalanceReference] = useState("");
  const [balanceLines, setBalanceLines] = useState([newBalanceLine(), newBalanceLine()]);
  const [actionTarget, setActionTarget] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const yearNames = useMemo(() => new Map(years.map((year) => [year.id, year.name])), [years]);

  const loadPeriods = useCallback(async () => {
    if (!canViewYears) return;
    const result = await apiRequest("/api/financial-years");
    setYears(result || []);
  }, [canViewYears]);

  const loadBackups = useCallback(async () => {
    if (!canViewBackups) return;
    const [rows, caps, events] = await Promise.all([
      apiRequest("/api/database-backups"),
      apiRequest("/api/database-backups/capabilities"),
      apiRequest("/api/database-backups/recovery-log"),
    ]);
    setBackups(rows || []);
    setCapabilities(caps || null);
    setRecoveryLog(events || []);
  }, [canViewBackups]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    const jobs = [];
    if (canViewYears) jobs.push(loadPeriods());
    if (canManageYears) jobs.push(apiRequest("/api/accounting/accounts").then((rows) => setAccounts(rows || [])));
    if (canViewBackups) jobs.push(loadBackups());
    const results = await Promise.allSettled(jobs);
    const failed = results.find((result) => result.status === "rejected");
    if (failed) setError(failed.reason?.message || "Some financial administration data could not be loaded.");
    setLoading(false);
  }, [canManageYears, canViewBackups, canViewYears, loadBackups, loadPeriods]);

  useEffect(() => { loadAll(); }, [loadAll]);

  useEffect(() => {
    if (!restoring) return undefined;
    const timer = window.setInterval(() => {
      Promise.allSettled([loadBackups(), loadPeriods()]);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [restoring, loadBackups, loadPeriods]);

  async function submitYear(event) {
    event.preventDefault();
    setError("");
    setSuccess("");
    setBusy("year");
    try {
      const created = await apiRequest("/api/financial-years", {
        method: "POST",
        body: {
          ...yearForm,
          previous_fiscal_year_id: yearForm.previous_fiscal_year_id || null,
        },
      });
      setSuccess(`${created.name} created with ${created.periods?.length || 0} monthly periods.`);
      setYearForm(newYearForm());
      await loadPeriods();
    } catch (err) {
      setError(err.message || "Financial year could not be created.");
    } finally {
      setBusy("");
    }
  }

  async function requestClosePeriod(period) {
    setError("");
    try {
      const readiness = await apiRequest(`/api/financial-years/periods/${period.id}/closing-readiness`);
      if (!readiness.can_close) {
        setError(readiness.warnings?.join(" ") || "This period is not ready to close.");
        return;
      }
      setActionTarget({
        type: "close_period",
        period,
        title: `Close ${period.name}?`,
        message: `Closing blocks new postings dated in this period. ${readiness.warnings?.join(" ") || "No draft journals are pending."} Historical posted journals will remain unchanged.`,
        confirmLabel: "Close period",
      });
    } catch (err) {
      setError(err.message || "Unable to check period close readiness.");
    }
  }

  async function requestCloseYear(year) {
    setError("");
    try {
      const readiness = await apiRequest(`/api/financial-years/${year.id}/closing-readiness`);
      if (!readiness.can_close) {
        setError(`Close all ${readiness.period_count} monthly periods and resolve draft journals before closing ${year.name}.`);
        return;
      }
      setActionTarget({
        type: "close_year",
        year,
        title: `Close ${year.name}?`,
        message: `This closes posting for the entire year. ${readiness.warnings?.join(" ") || "All monthly periods are closed."} No closing balances or retained earnings will be invented; all ledger transactions stay in place.`,
        confirmLabel: "Close financial year",
      });
    } catch (err) {
      setError(err.message || "Unable to check year-end close readiness.");
    }
  }

  async function submitOpeningBalances(event) {
    event.preventDefault();
    if (!balanceFiscalYear) return;
    setError("");
    setSuccess("");
    setBusy("opening");
    try {
      const lines = balanceLines.map((line) => ({
        account_id: line.account_id,
        debit_amount: line.side === "debit" ? line.amount || "0.00" : "0.00",
        credit_amount: line.side === "credit" ? line.amount || "0.00" : "0.00",
      }));
      const result = await apiRequest(`/api/financial-years/${balanceFiscalYear}/opening-balances`, {
        method: "POST",
        body: { reference_number: balanceReference || null, description: balanceDescription, lines },
      });
      setSuccess(`Opening balance journal ${result.journal_entry_number} posted for ${formatMoney(result.total_debit)}.`);
      setBalanceLines([newBalanceLine(), newBalanceLine()]);
      setBalanceReference("");
      await loadPeriods();
    } catch (err) {
      setError(err.message || "Opening balances could not be posted.");
    } finally {
      setBusy("");
    }
  }

  async function createManualBackup() {
    setBusy("backup");
    setError("");
    setSuccess("");
    try {
      const backup = await apiRequest("/api/database-backups", { method: "POST" });
      setSuccess(`Full backup ${backup.filename} completed (${formatBytes(backup.file_size_bytes)}).`);
      await loadBackups();
    } catch (err) {
      setError(err.message || "Database backup failed.");
    } finally {
      setBusy("");
    }
  }

  async function validateBackup(backup) {
    setBusy(`validate:${backup.id}`);
    setError("");
    try {
      const result = await apiRequest(`/api/database-backups/${backup.id}/validate`);
      setSuccess(result.message);
      await loadBackups();
    } catch (err) {
      setError(err.message || "Backup validation failed.");
    } finally {
      setBusy("");
    }
  }

  async function confirmAction(reason) {
    if (!actionTarget) return;
    const action = actionTarget;
    setActionBusy(true);
    setError("");
    setSuccess("");
    const isRestore = action.type === "restore" || action.type === "test_restore";
    if (isRestore) setRestoring(true);
    try {
      if (action.type === "close_period") {
        await apiRequest(`/api/financial-years/periods/${action.period.id}/close`, { method: "POST", body: { confirm: true } });
        setSuccess(`${action.period.name} closed.`);
      } else if (action.type === "close_year") {
        await apiRequest(`/api/financial-years/${action.year.id}/close`, { method: "POST", body: { confirm: true } });
        setSuccess(`${action.year.name} closed. Ledger history was preserved.`);
      } else if (action.type === "reopen_period") {
        await apiRequest(`/api/financial-years/periods/${action.period.id}/reopen`, { method: "POST", body: { reason } });
        setSuccess(`${action.period.name} reopened; the change was recorded in the audit log.`);
      } else if (action.type === "reopen_year") {
        await apiRequest(`/api/financial-years/${action.year.id}/reopen`, { method: "POST", body: { reason } });
        setSuccess(`${action.year.name} reopened. Its periods remain individually locked.`);
      } else if (action.type === "restore") {
        const result = await apiRequest(`/api/database-backups/${action.backup.id}/restore`, { method: "POST", body: { confirmation: reason } });
        setSuccess(result.message);
      } else if (action.type === "test_restore") {
        const result = await apiRequest(`/api/database-backups/${action.backup.id}/test-restore`, { method: "POST", body: { confirmation: reason } });
        setSuccess(result.message);
      }
      setActionTarget(null);
      await loadAll();
    } catch (err) {
      setError(err.message || "The requested administrative operation failed.");
    } finally {
      setActionBusy(false);
      setRestoring(false);
    }
  }

  if (!canViewYears && !canViewBackups && !canCreateBackups) {
    return <div className="page-container"><div className="alert alert-error">You do not have permission to view financial period or backup administration.</div></div>;
  }

  return (
    <div className="page-container">
      <div className="page-header-row">
        <div>
          <h1 className="page-title">Financial Periods &amp; Recovery</h1>
          <div className="page-breadcrumb">Adinath Agro Service / Administration / Periods &amp; Backups</div>
        </div>
        <div className="header-actions">
          <button type="button" className="btn btn-secondary" onClick={loadAll} disabled={loading || Boolean(busy)}>
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error" role="alert"><AlertCircle size={16} /><span>{error}</span></div>}
      {success && <div className="alert alert-success" role="status"><CheckCircle2 size={16} /><span>{success}</span></div>}
      {restoring && <div className="alert alert-warning" role="status"><RefreshCw size={16} />Restore in progress. The pre-restore safety backup has been created.</div>}

      {canViewYears && (
        <>
          {canManageYears && (
            <section className="card">
              <div className="card-header"><h2 className="card-title">Create financial year</h2><span className="muted-text">Indian default: 1 April to 31 March</span></div>
              <form className="modal-body" onSubmit={submitYear}>
                <div className="form-grid-3">
                  <div className="field"><label htmlFor="fy-name">Financial year name</label><input id="fy-name" className="input" required value={yearForm.name} placeholder="FY 2026-27" onChange={(event) => setYearForm({ ...yearForm, name: event.target.value })} /></div>
                  <div className="field"><label htmlFor="fy-start">Start date</label><input id="fy-start" className="input" type="date" required value={yearForm.start_date} onChange={(event) => setYearForm({ ...yearForm, start_date: event.target.value })} /></div>
                  <div className="field"><label htmlFor="fy-end">End date</label><input id="fy-end" className="input" type="date" required min={yearForm.start_date} value={yearForm.end_date} onChange={(event) => setYearForm({ ...yearForm, end_date: event.target.value })} /></div>
                </div>
                <div className="form-grid-2" style={{ marginTop: 12 }}>
                  <div className="field"><label htmlFor="fy-previous">Previous financial year</label><select id="fy-previous" className="input" value={yearForm.previous_fiscal_year_id} onChange={(event) => setYearForm({ ...yearForm, previous_fiscal_year_id: event.target.value })}><option value="">No previous year reference</option>{years.filter((year) => year.end_date < yearForm.start_date).map((year) => <option key={year.id} value={year.id}>{year.name} · {year.status}</option>)}</select></div>
                  {(user?.roles || []).some((role) => ["owner", "admin"].includes(String(role).toLowerCase())) && <label className="checkbox-label"><input type="checkbox" checked={yearForm.custom_period} onChange={(event) => setYearForm({ ...yearForm, custom_period: event.target.checked })} />Authorized custom financial period</label>}
                </div>
                <p className="muted-text" style={{ margin: "10px 0 0" }}>Creating a year generates calendar-month periods. Existing financial years and posted transactions are never shifted.</p>
                <div className="header-actions" style={{ marginTop: 14 }}><button className="btn btn-primary" type="submit" disabled={busy === "year"}><Plus size={15} />{busy === "year" ? "Creating…" : "Create year and periods"}</button></div>
              </form>
            </section>
          )}

          <section className="card">
            <div className="card-header"><h2 className="card-title">Financial years and accounting periods</h2><span className="muted-text">{years.length} year{years.length === 1 ? "" : "s"}</span></div>
            {loading ? <div className="empty-state">Loading financial periods…</div> : years.length === 0 ? <div className="empty-state">No financial years are configured. Create one to enable controlled posting dates.</div> : years.map((year) => (
              <div key={year.id} style={{ padding: 16, borderTop: "1px solid var(--border-subtle)" }}>
                <div className="card-header" style={{ padding: 0, border: 0 }}>
                  <div><h3 style={{ margin: 0 }}>{year.name} <span className={`status-badge ${year.status === "OPEN" ? "status-success" : "status-muted"}`}>{year.status}</span></h3><p className="muted-text" style={{ margin: "5px 0 0" }}>{year.start_date} to {year.end_date}{year.previous_fiscal_year_id ? ` · Previous: ${yearNames.get(year.previous_fiscal_year_id) || "linked year"}` : " · No previous year linked"}</p>{year.opening_balance_journal_entry_id && <p className="muted-text" style={{ margin: "5px 0 0" }}>Opening balances posted from verified journal {year.opening_balance_journal_entry_id}.</p>}</div>
                  <div className="header-actions">
                    {year.status === "OPEN" && canCloseYears && <button type="button" className="btn btn-secondary btn-sm" onClick={() => requestCloseYear(year)}>Year-end close</button>}
                    {year.status === "CLOSED" && canReopen && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActionTarget({ type: "reopen_year", year, title: `Reopen ${year.name}?`, message: "Reopening is restricted to authorized administrators and requires a reason. Monthly periods remain independently closed.", confirmLabel: "Reopen year", requireReason: true })}>Reopen year</button>}
                  </div>
                </div>
                <div className="table-wrap" style={{ marginTop: 12 }}><table className="erp-table"><thead><tr><th>Period</th><th>From</th><th>Through</th><th>Status</th><th className="text-right">Actions</th></tr></thead><tbody>{(year.periods || []).map((period) => <tr key={period.id}><td><strong>{period.name}</strong></td><td>{period.start_date}</td><td>{period.end_date}</td><td><span className={`status-badge ${period.status === "OPEN" ? "status-success" : "status-muted"}`}>{period.status}</span></td><td className="text-right">{period.status === "OPEN" && canClosePeriods && <button className="btn btn-secondary btn-sm" type="button" onClick={() => requestClosePeriod(period)}>Close period</button>}{period.status === "CLOSED" && canReopen && <button className="btn btn-secondary btn-sm" type="button" onClick={() => setActionTarget({ type: "reopen_period", period, title: `Reopen ${period.name}?`, message: "Reopening requires a recorded business reason. Historical posted transactions remain unchanged.", confirmLabel: "Reopen period", requireReason: true })}>Reopen</button>}</td></tr>)}</tbody></table></div>
              </div>
            ))}
          </section>

          {canManageYears && (
            <section className="card">
              <div className="card-header"><div><h2 className="card-title">Opening balances</h2><p className="muted-text" style={{ margin: "5px 0 0" }}>Enter verified balances from actual books. No values are prefilled or inferred.</p></div></div>
              <form className="modal-body" onSubmit={submitOpeningBalances}>
                <div className="form-grid-3">
                  <div className="field"><label htmlFor="opening-year">Financial year</label><select id="opening-year" className="input" required value={balanceFiscalYear} onChange={(event) => setBalanceFiscalYear(event.target.value)}><option value="">Select an open year</option>{years.filter((year) => year.status === "OPEN" && !year.opening_balance_journal_entry_id).map((year) => <option key={year.id} value={year.id}>{year.name}</option>)}</select></div>
                  <div className="field"><label htmlFor="opening-reference">Reference</label><input id="opening-reference" className="input" value={balanceReference} onChange={(event) => setBalanceReference(event.target.value)} maxLength={64} /></div>
                  <div className="field"><label htmlFor="opening-description">Description</label><input id="opening-description" className="input" required value={balanceDescription} onChange={(event) => setBalanceDescription(event.target.value)} maxLength={500} /></div>
                </div>
                <div className="table-wrap" style={{ marginTop: 12 }}><table className="erp-table"><thead><tr><th>Ledger account</th><th>Balance side</th><th>Verified amount (₹)</th><th></th></tr></thead><tbody>{balanceLines.map((line, index) => <tr key={index}><td><select className="input" required value={line.account_id} onChange={(event) => setBalanceLines(balanceLines.map((item, idx) => idx === index ? { ...item, account_id: event.target.value } : item))}><option value="">Select account</option>{accounts.filter((account) => account.is_active && (!balanceLines.some((other, idx) => idx !== index && other.account_id === account.id))).map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}</select></td><td><select className="input" value={line.side} onChange={(event) => setBalanceLines(balanceLines.map((item, idx) => idx === index ? { ...item, side: event.target.value } : item))}><option value="debit">Debit</option><option value="credit">Credit</option></select></td><td><input className="input" type="number" min="0.01" step="0.01" required value={line.amount} onChange={(event) => setBalanceLines(balanceLines.map((item, idx) => idx === index ? { ...item, amount: event.target.value } : item))} placeholder="0.00" /></td><td><button type="button" className="btn btn-secondary btn-sm" disabled={balanceLines.length <= 2} onClick={() => setBalanceLines(balanceLines.filter((_, idx) => idx !== index))}>Remove</button></td></tr>)}</tbody></table></div>
                <div className="header-actions" style={{ marginTop: 12 }}><button type="button" className="btn btn-secondary" onClick={() => setBalanceLines([...balanceLines, newBalanceLine()])}>Add account</button><button type="submit" className="btn btn-primary" disabled={!balanceFiscalYear || busy === "opening"}>{busy === "opening" ? "Posting…" : "Post verified opening balances"}</button></div>
                <p className="muted-text">Debits and credits must balance. Each year accepts one opening-balance journal, so review the verified amounts before posting.</p>
              </form>
            </section>
          )}
        </>
      )}

      {(canViewBackups || canCreateBackups) && (
        <>
          <section className="card">
            <div className="card-header"><div><h2 className="card-title">Database backups</h2><p className="muted-text" style={{ margin: "5px 0 0" }}>Full PostgreSQL custom-format archives are stored in private server storage and checked with SHA-256.</p></div>{canCreateBackups && <button type="button" className="btn btn-primary" onClick={createManualBackup} disabled={busy === "backup"}><ShieldCheck size={15} />{busy === "backup" ? "Creating full backup…" : "Create full backup"}</button>}</div>
            <div className="card-body" style={{ borderBottom: "1px solid var(--border-subtle)" }}>
              <strong>Scheduled backups</strong><p className="muted-text" style={{ margin: "5px 0 0" }}>Configure the host scheduler to run <code>{capabilities?.schedule_command || "python -m app.services.database_backups --scheduled"}</code>. The server uses <code>DATABASE_BACKUP_DIR</code> for private backup storage. See backend/README.md for Task Scheduler and cron setup.</p>
            </div>
            {restoring && <div className="alert alert-warning" style={{ margin: 12 }}>Restore status is being monitored. Restore runs after the safety archive has completed.</div>}
            <div className="table-wrap"><table className="erp-table"><thead><tr><th>Created</th><th>Kind</th><th>Backup file</th><th>Database / version</th><th>Size</th><th>Status</th><th className="text-right">Actions</th></tr></thead><tbody>{backups.map((backup) => <tr key={backup.id}><td>{backup.started_at ? new Date(backup.started_at).toLocaleString("en-IN") : "—"}</td><td>{backup.kind}</td><td><strong>{backup.filename}</strong><div className="muted-text">ID {backup.id}</div></td><td>{backup.database_name}<div className="muted-text">PostgreSQL {backup.server_version || "—"} · schema {backup.schema_revision || "—"}</div></td><td>{formatBytes(backup.file_size_bytes)}</td><td><span className={`status-badge ${["SUCCEEDED", "VALIDATED", "RESTORED"].includes(backup.status) ? "status-success" : backup.status === "FAILED" || backup.status === "RESTORE_FAILED" ? "status-danger" : "status-muted"}`}>{backup.status}</span>{backup.last_operation_result && <div className="muted-text">{backup.last_operation_result}</div>}{backup.error_summary && <div className="muted-text" title={backup.error_summary}>{backup.error_summary.slice(0, 80)}</div>}</td><td className="text-right"><div className="header-actions" style={{ justifyContent: "flex-end" }}>{canViewBackups && <button type="button" title="Download backup archive" className="btn btn-secondary btn-sm" onClick={() => apiDownload(`/api/database-backups/${backup.id}/download`, { defaultFilename: backup.filename }).catch((err) => setError(err.message))}><Download size={14} /></button>}{canCreateBackups && <button type="button" className="btn btn-secondary btn-sm" disabled={busy === `validate:${backup.id}`} onClick={() => validateBackup(backup)}>{busy === `validate:${backup.id}` ? "Checking…" : "Validate"}</button>}{canRestore && capabilities?.test_restore_available && <button type="button" className="btn btn-secondary btn-sm" disabled={!(["SUCCEEDED", "VALIDATED", "RESTORED", "RESTORE_FAILED"].includes(backup.status))} onClick={() => setActionTarget({ type: "test_restore", backup, title: "Run isolated recovery test?", message: `This will replace the configured test database only, after creating a safety backup. Type exactly TEST RESTORE ${backup.id} to continue.`, confirmLabel: "Test restore", requireReason: true })}>Test restore</button>}{canRestore && <button type="button" className="btn btn-danger btn-sm" disabled={!(["SUCCEEDED", "VALIDATED", "RESTORED", "RESTORE_FAILED"].includes(backup.status))} onClick={() => setActionTarget({ type: "restore", backup, title: "Restore this database backup?", message: `This replaces the configured application database. A full safety backup is created first, and the operation will stop if that backup or compatibility checks fail. Type exactly RESTORE ${backup.id} to continue.`, confirmLabel: "Restore database", requireReason: true, confirmVariant: "danger" })}>Restore</button>}</div></td></tr>)}</tbody></table></div>
            {backups.length === 0 && <div className="empty-state">No backups have been created through this system.</div>}
          </section>

          {canViewBackups && <section className="card"><div className="card-header"><h2 className="card-title">Recovery log</h2><span className="muted-text">Latest {recoveryLog.length} operations</span></div><div className="table-wrap"><table className="erp-table"><thead><tr><th>Time (UTC)</th><th>Operation</th><th>Backup ID</th><th>Result</th><th>Details</th></tr></thead><tbody>{recoveryLog.slice().reverse().map((entry, index) => <tr key={`${entry.at}-${index}`}><td>{entry.at}</td><td>{entry.action}</td><td>{entry.backup_id || "—"}</td><td>{entry.result}</td><td>{entry.detail || "—"}</td></tr>)}</tbody></table></div>{recoveryLog.length === 0 && <div className="empty-state">Backup and recovery operations will be recorded here.</div>}</section>}
        </>
      )}

      <ConfirmDialog
        isOpen={Boolean(actionTarget)}
        title={actionTarget?.title || "Confirm"}
        message={actionTarget?.message || ""}
        confirmLabel={actionTarget?.confirmLabel || "Confirm"}
        confirmVariant={actionTarget?.confirmVariant || (actionTarget?.type === "restore" ? "danger" : "primary")}
        requireReason={Boolean(actionTarget?.requireReason)}
        reasonLabel={actionTarget?.type === "restore" ? "Exact restore confirmation" : actionTarget?.type === "test_restore" ? "Exact test-restore confirmation" : "Reason"}
        busy={actionBusy}
        onCancel={() => setActionTarget(null)}
        onConfirm={confirmAction}
      />
    </div>
  );
}
