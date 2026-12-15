import { Fragment, useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronLeft, ChevronRight, RefreshCw, Search } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

const EMPTY_FILTERS = {
  q: "",
  action: "",
  entity_type: "",
  actor: "",
  from_date: "",
  to_date: "",
};

function formatAuditTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "medium",
    timeZone: "Asia/Kolkata",
  }).format(new Date(value));
}

export default function AuditLogPage() {
  const { user } = useAuth();
  const isAdmin = (user?.roles || []).some((role) => ["owner", "admin"].includes(String(role).toLowerCase()));
  const [draft, setDraft] = useState(EMPTY_FILTERS);
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [result, setResult] = useState({ items: [], total: 0, page: 1, page_size: 50 });
  const [details, setDetails] = useState({});
  const [expandedId, setExpandedId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadLogs = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest("/api/audit-logs", {
        params: { ...filters, page, page_size: 50 },
      });
      setResult(data);
    } catch (err) {
      setError(err.message || "Unable to load audit events.");
    } finally {
      setLoading(false);
    }
  }, [filters, isAdmin, page]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  async function toggleDetails(id) {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    if (details[id]) return;
    try {
      const row = await apiRequest(`/api/audit-logs/${id}`);
      setDetails((current) => ({ ...current, [id]: row }));
    } catch (err) {
      setError(err.message || "Unable to load audit event details.");
    }
  }

  function applyFilters(event) {
    event.preventDefault();
    setPage(1);
    setExpandedId(null);
    setDetails({});
    setFilters({ ...draft });
  }

  function resetFilters() {
    setDraft(EMPTY_FILTERS);
    setFilters(EMPTY_FILTERS);
    setPage(1);
    setExpandedId(null);
    setDetails({});
  }

  const totalPages = Math.max(1, Math.ceil(result.total / result.page_size));
  const firstRow = result.total ? (page - 1) * result.page_size + 1 : 0;
  const lastRow = Math.min(page * result.page_size, result.total);

  return (
    <>
      <div className="page-header-row">
        <div>
          <h1 className="page-title">Audit Log</h1>
          <div className="page-breadcrumb">Adinath Agro Service / Administration / Audit Log</div>
          <p className="page-subtitle">Read-only history of security and business changes, ordered by event time.</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={loadLogs} disabled={loading}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      {!isAdmin && <div className="alert alert-error" role="alert">Owner or administrator access is required to view audit records.</div>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}

      {isAdmin && (
        <>
          <form className="card" onSubmit={applyFilters}>
            <div className="card-header"><h2 className="card-title">Search audit history</h2></div>
            <div className="form-grid-3" style={{ padding: 16 }}>
              <div className="field">
                <label htmlFor="audit-search">Search</label>
                <input id="audit-search" className="input" value={draft.q} onChange={(event) => setDraft({ ...draft, q: event.target.value })} maxLength={120} placeholder="Action, entity, actor, or ID" />
              </div>
              <div className="field">
                <label htmlFor="audit-action">Action</label>
                <input id="audit-action" className="input" value={draft.action} onChange={(event) => setDraft({ ...draft, action: event.target.value })} maxLength={64} placeholder="e.g. SALES_INVOICE_POSTED" />
              </div>
              <div className="field">
                <label htmlFor="audit-entity">Record type</label>
                <input id="audit-entity" className="input" value={draft.entity_type} onChange={(event) => setDraft({ ...draft, entity_type: event.target.value })} maxLength={64} placeholder="e.g. sales_invoices" />
              </div>
              <div className="field">
                <label htmlFor="audit-actor">User</label>
                <input id="audit-actor" className="input" value={draft.actor} onChange={(event) => setDraft({ ...draft, actor: event.target.value })} maxLength={120} placeholder="Name or username" />
              </div>
              <div className="field">
                <label htmlFor="audit-from">From date</label>
                <input id="audit-from" className="input" type="date" value={draft.from_date} onChange={(event) => setDraft({ ...draft, from_date: event.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="audit-to">To date</label>
                <input id="audit-to" className="input" type="date" min={draft.from_date || undefined} value={draft.to_date} onChange={(event) => setDraft({ ...draft, to_date: event.target.value })} />
              </div>
            </div>
            <div className="header-actions" style={{ padding: "0 16px 16px" }}>
              <button type="submit" className="btn btn-primary" disabled={loading}><Search size={15} /> Apply filters</button>
              <button type="button" className="btn btn-secondary" onClick={resetFilters}>Clear</button>
            </div>
          </form>

          <section className="card">
            <div className="card-header">
              <h2 className="card-title">Events</h2>
              <span className="muted-text">{result.total.toLocaleString("en-IN")} records</span>
            </div>
            <div className="table-wrap" role="region" aria-label="Audit events" tabIndex={0}>
              <table className="erp-table">
                <thead><tr><th>Time (IST)</th><th>Action</th><th>Record</th><th>User</th><th>Correlation ID</th><th></th></tr></thead>
                <tbody>
                  {result.items.map((row) => {
                    const open = expandedId === row.id;
                    const detail = details[row.id];
                    return (
                      <Fragment key={row.id}>
                        <tr>
                          <td>{formatAuditTime(row.created_at)}</td>
                          <td><strong>{row.action}</strong></td>
                          <td>{row.entity_type}<div className="muted-text">{row.entity_id}</div></td>
                          <td>{row.actor_name || row.actor_username || "System / deleted user"}</td>
                          <td>{row.correlation_id || "—"}</td>
                          <td className="text-right">
                            <button type="button" className="btn btn-secondary btn-sm" aria-expanded={open} onClick={() => toggleDetails(row.id)}>
                              <ChevronDown size={14} /> {open ? "Hide" : "Details"}
                            </button>
                          </td>
                        </tr>
                        {open && (
                          <tr><td colSpan={6}>
                            {detail ? (
                              <div className="form-grid-2">
                                <div><strong>Before</strong><pre className="audit-json">{JSON.stringify(detail.before_data, null, 2) || "—"}</pre></div>
                                <div><strong>After</strong><pre className="audit-json">{JSON.stringify(detail.after_data, null, 2) || "—"}</pre></div>
                                <div className="muted-text">Actor ID: {detail.user_id || "System / deleted user"}</div>
                                <div className="muted-text">Source IP: {detail.ip_address || "—"}</div>
                              </div>
                            ) : <div className="empty-state">Loading event details…</div>}
                          </td></tr>
                        )}
                      </Fragment>
                    );
                  })}
                  {result.items.length === 0 && <tr><td colSpan={6} className="empty-state">{loading ? "Loading audit events…" : "No audit events match these filters."}</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="table-footer">
              <span>Showing {firstRow}–{lastRow} of {result.total.toLocaleString("en-IN")}</span>
              <div className="pagination-group">
                <button type="button" className="page-btn" aria-label="Previous page" disabled={page <= 1 || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}><ChevronLeft size={15} /></button>
                <span className="muted-text">Page {page} of {totalPages}</span>
                <button type="button" className="page-btn" aria-label="Next page" disabled={page >= totalPages || loading} onClick={() => setPage((value) => Math.min(totalPages, value + 1))}><ChevronRight size={15} /></button>
              </div>
            </div>
          </section>
        </>
      )}
    </>
  );
}
