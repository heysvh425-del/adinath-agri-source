import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Banknote,
  Boxes,
  CalendarDays,
  Clock3,
  CreditCard,
  FileText,
  History,
  Loader2,
  PackagePlus,
  Receipt,
  RefreshCw,
  ShoppingCart,
  TriangleAlert,
  UserPlus,
} from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";
import {
  formatCurrency,
  formatQuantity,
  formatTodayLabel,
} from "../utils/formatters";

const QUICK_ACTIONS = [
  { label: "Create invoice", detail: "Customer billing", to: "/billing", icon: FileText },
  { label: "Add product", detail: "Inventory catalog", to: "/inventory", icon: PackagePlus },
  { label: "Record purchase", detail: "New purchase order", to: "/purchase?newPo=1", icon: ShoppingCart },
  { label: "Add customer", detail: "Customer records", to: "/billing?tab=customers", icon: UserPlus },
  { label: "Record expense", detail: "Expense register", to: "/expenses", icon: Receipt },
];

const PAYMENT_BADGES = {
  UNPAID: "badge-danger",
  PARTIAL: "badge-warn",
  PAID: "badge-success",
  PENDING_VERIFICATION: "badge-warn",
  CONFIRMED: "badge-success",
};

const ACTIVITY_ROUTES = {
  customers: "/billing?tab=customers",
  sales_invoices: "/billing?tab=register",
  sales_deliveries: "/billing?tab=register",
  customer_receipts: "/billing?tab=receipts",
  products: "/inventory",
  stock_adjustments: "/inventory?tab=adjustments",
  suppliers: "/purchase?tab=suppliers",
  purchase_orders: "/purchase?tab=orders",
  goods_receipt_notes: "/purchase?tab=grns",
  expenses: "/expenses",
  expense_payments: "/expenses",
  sales_returns: "/billing?tab=returns",
  customer_refunds: "/billing?tab=returns",
};

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

function formatActivityTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function getGreeting(hour) {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function DashboardMetric({ icon: Icon, label, value, detail, to, tone = "navy" }) {
  const content = (
    <>
      <div className="dashboard-metric-heading">
        <span className={`dashboard-metric-icon dashboard-metric-icon-${tone}`}>
          <Icon size={16} strokeWidth={1.8} aria-hidden="true" />
        </span>
        <span className="dashboard-metric-label">{label}</span>
      </div>
      <div className="dashboard-metric-value num">{value}</div>
      <div className="dashboard-metric-detail">{detail}</div>
    </>
  );

  return to ? (
    <Link className="dashboard-metric dashboard-metric-link" to={to}>
      {content}
    </Link>
  ) : (
    <div className="dashboard-metric">{content}</div>
  );
}

function ActivityCard({ title, icon: Icon, to, emptyMessage, loading, children }) {
  return (
    <section className="card dashboard-panel">
      <div className="card-header dashboard-panel-header">
        <div className="dashboard-panel-title-wrap">
          <Icon size={16} strokeWidth={1.8} aria-hidden="true" />
          <h2 className="card-title">{title}</h2>
        </div>
        {to && (
          <Link to={to} className="dashboard-panel-link">
            Open <ArrowRight size={14} aria-hidden="true" />
          </Link>
        )}
      </div>
      {loading ? (
        <div className="dashboard-empty-state" role="status">
          <Loader2 size={16} className="spin" aria-hidden="true" />
          Loading {title.toLowerCase()}...
        </div>
      ) : children ? (
        <div className="dashboard-record-list">{children}</div>
      ) : (
        <div className="dashboard-empty-state">{emptyMessage}</div>
      )}
    </section>
  );
}

function RecordRow({ primary, secondary, amount, status, statusLabel, meta }) {
  return (
    <div className="dashboard-record-row">
      <div className="dashboard-record-main">
        <span className="dashboard-record-primary">{primary}</span>
        <span className="dashboard-record-secondary">{secondary}</span>
      </div>
      <div className="dashboard-record-end">
        {amount && <span className="dashboard-record-amount num">{amount}</span>}
        {status && (
          <span className={`badge ${PAYMENT_BADGES[status] || "badge-neutral"}`}>
            {statusLabel || status.replaceAll("_", " ")}
          </span>
        )}
        {meta && <span className="dashboard-record-meta">{meta}</span>}
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const { user } = useAuth();
  const [summary, setSummary] = useState(null);
  const [inventoryDashboard, setInventoryDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const roles = user?.roles || [];
  const canViewInventory =
    roles.includes("owner") ||
    roles.includes("admin") ||
    (user?.permissions || []).includes("inventory_catalog:view");

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    const [summaryResult, inventoryResult] = await Promise.allSettled([
      apiRequest("/api/dashboard/summary", { dedupe: true }),
      canViewInventory
        ? apiRequest("/api/inventory/dashboard", { params: { expiry_days: 30 }, dedupe: true })
        : Promise.resolve(null),
    ]);

    if (inventoryResult.status === "fulfilled") {
      setInventoryDashboard(inventoryResult.value);
    } else {
      setInventoryDashboard(null);
    }

    if (summaryResult.status === "fulfilled") {
      setSummary(summaryResult.value);
    } else {
      setSummary(null);
      setError(summaryResult.reason?.message || "Failed to load dashboard summary.");
    }

    setLoading(false);
  }, [canViewInventory]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const firstName = user?.full_name?.trim().split(/\s+/)[0];
  const greeting = getGreeting(new Date().getHours());
  const salesReady = Boolean(summary?.sales_module_available);
  const lowStockCount = summary?.low_stock_count ?? 0;
  const outOfStockCount = summary?.out_of_stock_count ?? 0;
  const expiryCount = (inventoryDashboard?.expired_count ?? 0) + (inventoryDashboard?.near_expiry_count ?? 0);
  const pendingReceipts = (summary?.recent_receipts || [])
    .filter((receipt) => receipt.settlement_status === "PENDING_VERIFICATION")
    .slice(0, 4);

  return (
    <div className="dashboard-page">
      <header className="dashboard-page-header">
        <div className="dashboard-welcome-copy">
          <div className="dashboard-context">ADINATH AGRO SERVICE <span>/</span> DAILY OPERATIONS</div>
          <h1 className="page-title">
            {greeting}{firstName ? `, ${firstName}` : ""}
          </h1>
          <p className="dashboard-welcome-subtitle">Your business at a glance.</p>
        </div>
        <div className="dashboard-header-actions">
          <span className="dashboard-date-chip">
            <CalendarDays size={15} aria-hidden="true" />
            {formatTodayLabel()}
          </span>
          <button
            type="button"
            className="btn btn-secondary dashboard-refresh"
            onClick={loadSummary}
            disabled={loading}
            aria-label="Refresh dashboard summary"
          >
            {loading ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />}
            <span>{loading ? "Refreshing" : "Refresh"}</span>
          </button>
        </div>
      </header>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={16} aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <nav className="dashboard-quick-actions" aria-label="Quick actions">
        {QUICK_ACTIONS.map(({ label, detail, to, icon: Icon }) => (
          <Link className="dashboard-quick-action" key={label} to={to}>
            <span className="dashboard-quick-icon"><Icon size={16} strokeWidth={1.8} aria-hidden="true" /></span>
            <span className="dashboard-quick-copy">
              <span className="dashboard-quick-label">{label}</span>
              <span className="dashboard-quick-detail">{detail}</span>
            </span>
            <ArrowRight size={14} strokeWidth={1.8} className="dashboard-quick-arrow" aria-hidden="true" />
          </Link>
        ))}
      </nav>

      <section aria-labelledby="dashboard-overview-heading">
        <div className="dashboard-section-heading">
          <div>
            <h2 id="dashboard-overview-heading">Business overview</h2>
            <p>Current trading day and open customer balances</p>
          </div>
        </div>
        <div className="dashboard-metric-grid">
          <DashboardMetric
            icon={Banknote}
            label="Today's sales"
            value={loading ? "—" : salesReady ? formatCurrency(summary?.today_sales ?? 0) : "Unavailable"}
            detail="Posted sales invoices"
          />
          <DashboardMetric
            icon={CreditCard}
            label="Collected today"
            value={loading ? "—" : formatCurrency(summary?.today_collections ?? 0)}
            detail="Confirmed customer receipts"
          />
          <DashboardMetric
            icon={Receipt}
            label="Customer receivables"
            value={loading ? "—" : summary?.outstanding_customer_balances != null
              ? formatCurrency(summary.outstanding_customer_balances)
              : "Unavailable"}
            detail="Outstanding on posted invoices"
            to="/billing?tab=register"
          />
          <DashboardMetric
            icon={Boxes}
            label="Stock exceptions"
            value={loading ? "—" : lowStockCount}
            detail={`${outOfStockCount} out of stock · at or below minimum`}
            to="/inventory?tab=low_stock&stock_status=low_stock"
            tone="green"
          />
          {canViewInventory && (
            <DashboardMetric
              icon={TriangleAlert}
              label="Expiry alerts"
              value={loading ? "—" : inventoryDashboard ? expiryCount : "Unavailable"}
              detail={inventoryDashboard
                ? `${inventoryDashboard.expired_count} expired · ${inventoryDashboard.near_expiry_count} due within 30 days`
                : "Batch expiry status"}
              to="/inventory?tab=expiry"
              tone="amber"
            />
          )}
        </div>
      </section>

      <section className="card dashboard-alerts-panel" aria-labelledby="dashboard-alerts-heading">
        <div className="card-header dashboard-panel-header">
          <div className="dashboard-panel-title-wrap">
            <TriangleAlert size={16} aria-hidden="true" />
            <div>
              <h2 id="dashboard-alerts-heading" className="card-title">Needs attention</h2>
              <p className="dashboard-panel-subtitle">Live items to review before they affect operations.</p>
            </div>
          </div>
        </div>
        <div className="dashboard-alert-grid">
          <section className="dashboard-alert-column" aria-labelledby="dashboard-low-stock-heading">
            <div className="dashboard-alert-column-heading">
              <h3 id="dashboard-low-stock-heading">Low stock</h3>
              <span className="dashboard-count-pill">{loading ? "—" : lowStockCount}</span>
            </div>
            {loading ? (
              <div className="dashboard-quiet-state">Checking stock levels...</div>
            ) : summary?.low_stock_items?.length ? (
              <div className="dashboard-alert-list">
                {summary.low_stock_items.slice(0, 5).map((item) => (
                  <Link
                    key={item.product_id}
                    className="dashboard-alert-row"
                    to="/inventory?tab=low_stock&stock_status=low_stock"
                  >
                    <span className="dashboard-alert-product">
                      <strong>{item.name}</strong>
                      <small>{item.sku}</small>
                    </span>
                    <span className="dashboard-alert-quantity num">
                      {formatQuantity(item.quantity_on_hand)} <small>{item.base_uom}</small>
                    </span>
                  </Link>
                ))}
                <Link className="dashboard-alert-footer-link" to="/inventory?tab=low_stock&stock_status=low_stock">
                  Review stock levels <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="dashboard-quiet-state">No products at or below their minimum stock level.</div>
            )}
          </section>

          <section className="dashboard-alert-column" aria-labelledby="dashboard-expiry-heading">
            <div className="dashboard-alert-column-heading">
              <h3 id="dashboard-expiry-heading">Expiry watch</h3>
              <span className="dashboard-count-pill dashboard-count-pill-amber">
                {loading ? "—" : canViewInventory && inventoryDashboard ? expiryCount : "—"}
              </span>
            </div>
            {loading ? (
              <div className="dashboard-quiet-state">Checking tracked batches...</div>
            ) : !canViewInventory ? (
              <div className="dashboard-quiet-state">Inventory permission is required to view batch expiry.</div>
            ) : !inventoryDashboard ? (
              <div className="dashboard-quiet-state">Expiry status is currently unavailable.</div>
            ) : inventoryDashboard.expiring_batches_preview?.length ? (
              <div className="dashboard-alert-list">
                {inventoryDashboard.expiring_batches_preview.slice(0, 5).map((batch) => (
                  <Link key={batch.batch_id} className="dashboard-alert-row" to="/inventory?tab=expiry">
                    <span className="dashboard-alert-product">
                      <strong>{batch.product_name}</strong>
                      <small>Batch {batch.batch_number} · {formatDate(batch.expiry_date)}</small>
                    </span>
                    <span className={`badge ${batch.expiry_status === "EXPIRED" ? "badge-danger" : "badge-warn"}`}>
                      {batch.expiry_status === "EXPIRED" ? "Expired" : `${batch.days_to_expiry}d`}
                    </span>
                  </Link>
                ))}
                <Link className="dashboard-alert-footer-link" to="/inventory?tab=expiry">
                  Review expiry batches <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="dashboard-quiet-state">No expired or near-expiry tracked batches.</div>
            )}
          </section>

          <section className="dashboard-alert-column" aria-labelledby="dashboard-verification-heading">
            <div className="dashboard-alert-column-heading">
              <h3 id="dashboard-verification-heading">Payments to verify</h3>
              <span className="dashboard-count-pill dashboard-count-pill-amber">
                {loading ? "—" : summary?.pending_receipt_count ?? 0}
              </span>
            </div>
            {loading ? (
              <div className="dashboard-quiet-state">Checking receipt verification...</div>
            ) : summary?.pending_receipt_count > 0 ? (
              <div className="dashboard-pending-summary">
                <div className="dashboard-pending-amount num">
                  {formatCurrency(summary.pending_receipt_amount)}
                </div>
                <p>Customer receipts are awaiting settlement verification.</p>
                {pendingReceipts.map((receipt) => (
                  <Link className="dashboard-pending-receipt" key={receipt.receipt_id} to="/billing?tab=receipts">
                    <span><strong>{receipt.receipt_number}</strong> · {receipt.customer_name}</span>
                    <span className="num">{formatCurrency(receipt.total_amount)}</span>
                  </Link>
                ))}
                <Link className="dashboard-alert-footer-link" to="/billing?tab=receipts">
                  Review receipts <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </div>
            ) : (
              <div className="dashboard-quiet-state">No customer receipts awaiting verification.</div>
            )}
          </section>
        </div>
      </section>

      <section aria-labelledby="dashboard-activity-heading">
        <div className="dashboard-section-heading">
          <div>
            <h2 id="dashboard-activity-heading">Business activity</h2>
            <p>Latest posted transactions and operational updates</p>
          </div>
        </div>
        <div className="dashboard-activity-grid">
          <ActivityCard
            title="Recent sales"
            icon={Banknote}
            to="/billing?tab=register"
            loading={loading}
            emptyMessage="No posted sales invoices yet."
          >
            {summary?.recent_sales?.length ? summary.recent_sales.slice(0, 5).map((sale) => (
              <RecordRow
                key={sale.invoice_id}
                primary={sale.invoice_number}
                secondary={`${sale.customer_name} · ${formatDate(sale.invoice_date)}`}
                amount={formatCurrency(sale.grand_total)}
                status={sale.payment_status}
              />
            )) : null}
          </ActivityCard>

          <ActivityCard
            title="Recent purchases"
            icon={ShoppingCart}
            to="/purchase?tab=grns"
            loading={loading}
            emptyMessage="No goods receipts have been posted yet."
          >
            {summary?.recent_purchases?.length ? summary.recent_purchases.slice(0, 5).map((purchase) => (
              <RecordRow
                key={purchase.grn_id}
                primary={purchase.grn_number}
                secondary={`${purchase.supplier_name} · ${formatDate(purchase.receipt_date)}`}
                amount={formatCurrency(purchase.total_amount)}
                meta={purchase.po_number ? `PO ${purchase.po_number}` : undefined}
              />
            )) : null}
          </ActivityCard>

          <ActivityCard
            title="Recent payments"
            icon={CreditCard}
            to="/billing?tab=receipts"
            loading={loading}
            emptyMessage="No customer receipts have been recorded yet."
          >
            {summary?.recent_receipts?.length ? summary.recent_receipts.slice(0, 5).map((receipt) => (
              <RecordRow
                key={receipt.receipt_id}
                primary={receipt.receipt_number}
                secondary={`${receipt.customer_name} · ${formatDate(receipt.receipt_date)}`}
                amount={formatCurrency(receipt.total_amount)}
                status={receipt.settlement_status}
                statusLabel={receipt.settlement_status === "PENDING_VERIFICATION" ? "Awaiting verification" : "Confirmed"}
                meta={receipt.payment_mode}
              />
            )) : null}
          </ActivityCard>

          <ActivityCard
            title="Recent updates"
            icon={History}
            loading={loading}
            emptyMessage="No business updates have been recorded yet."
          >
            {summary?.recent_activity?.length ? summary.recent_activity.slice(0, 6).map((item) => {
              const destination = ACTIVITY_ROUTES[item.entity_type];
              const row = (
                <>
                  <span className="dashboard-update-marker" aria-hidden="true" />
                  <span className="dashboard-update-copy">{item.summary}</span>
                  <span className="dashboard-update-time">
                    <Clock3 size={13} strokeWidth={1.8} aria-hidden="true" />
                    {formatActivityTime(item.created_at)}
                  </span>
                </>
              );
              return destination ? (
                <Link className="dashboard-update-row" key={item.id} to={destination}>
                  {row}
                </Link>
              ) : (
                <div className="dashboard-update-row" key={item.id}>
                  {row}
                </div>
              );
            }) : null}
          </ActivityCard>
        </div>
      </section>
    </div>
  );
}
