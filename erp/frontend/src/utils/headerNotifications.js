import { formatCurrency, formatQuantity } from "./formatters.js";

export const HEADER_TIME_ZONE = "Asia/Kolkata";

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

const PRIORITY_ORDER = { critical: 0, high: 1, medium: 2, low: 3 };

function dateInKolkata(date, options) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: HEADER_TIME_ZONE,
    ...options,
  }).format(date);
}

export function formatHeaderDate(value = new Date()) {
  return dateInKolkata(value, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatHeaderTime(value = new Date()) {
  return dateInKolkata(value, {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).toUpperCase();
}

export function formatHeaderNotificationTime(value) {
  if (!value) return "Current alert";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Current alert";
  return dateInKolkata(date, {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).toUpperCase();
}

function dueDateLabel(value) {
  if (!value) return "";
  const date = new Date(`${value}T12:00:00Z`);
  return Number.isNaN(date.getTime()) ? value : `Due ${formatHeaderDate(date)}`;
}

function dayInKolkata(value) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: HEADER_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(value);
  const part = Object.fromEntries(parts.map(({ type, value: partValue }) => [type, partValue]));
  return `${part.year}-${part.month}-${part.day}`;
}

function addDaysToIsoDate(value, days) {
  const date = new Date(`${value}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function isAuthenticationActivity(activity) {
  const action = String(activity.action || "").toUpperCase();
  return action.includes("LOGIN") || action.includes("LOGOUT") || action.startsWith("AUTH_");
}

export function buildHeaderNotifications({
  summary,
  inventoryDashboard,
  unpaidInvoices = [],
  partialInvoices = [],
  now = new Date(),
}) {
  const notifications = [];

  for (const product of inventoryDashboard?.low_stock_preview || []) {
    const available = product.available_quantity ?? product.quantity_on_hand ?? 0;
    notifications.push({
      id: `stock:${product.product_id}`,
      kind: "stock",
      priority: "high",
      title: `Low stock: ${product.name}`,
      message: `${formatQuantity(available)} ${product.base_uom} available · minimum ${formatQuantity(product.min_stock_level)}`,
      to: "/inventory?tab=low_stock&stock_status=low_stock",
      createdAt: null,
      sourceType: "live_alert",
    });
  }

  for (const batch of inventoryDashboard?.expiring_batches_preview || []) {
    const expired = batch.expiry_status === "EXPIRED";
    notifications.push({
      id: `expiry:${batch.batch_id}`,
      kind: "expiry",
      priority: expired ? "critical" : "high",
      title: `${expired ? "Expired batch" : "Near expiry"}: ${batch.product_name}`,
      message: `Batch ${batch.batch_number} · ${formatQuantity(batch.quantity_on_hand)} ${batch.base_uom}${batch.expiry_date ? ` · ${dueDateLabel(batch.expiry_date).replace(/^Due /, "Expires ")}` : ""}`,
      to: "/inventory?tab=expiry",
      createdAt: batch.expiry_date ? `${batch.expiry_date}T00:00:00` : null,
      sourceType: "live_alert",
    });
  }

  const today = dayInKolkata(now);
  const dueSoonThrough = addDaysToIsoDate(today, 7);
  for (const invoice of [...unpaidInvoices, ...partialInvoices]) {
    if (Number(invoice.outstanding_amount || 0) <= 0 || !invoice.due_date) continue;
    if (invoice.due_date > dueSoonThrough) continue;
    const overdue = invoice.due_date < today;
    notifications.push({
      id: `invoice:${invoice.id}`,
      kind: "payment",
      priority: overdue ? "critical" : "medium",
      title: `${overdue ? "Overdue payment" : "Payment due soon"}: ${invoice.invoice_number}`,
      message: `${invoice.customer_name_snapshot} · ${formatCurrency(invoice.outstanding_amount)} outstanding`,
      meta: dueDateLabel(invoice.due_date),
      to: "/billing?tab=register",
      createdAt: `${invoice.due_date}T00:00:00Z`,
      sourceType: "live_alert",
    });
  }

  for (const receipt of summary?.recent_receipts || []) {
    if (receipt.settlement_status !== "PENDING_VERIFICATION") continue;
    notifications.push({
      id: `receipt:${receipt.receipt_id}`,
      kind: "payment",
      priority: "high",
      title: `Payment awaiting verification: ${receipt.receipt_number}`,
      message: `${receipt.customer_name} · ${formatCurrency(receipt.total_amount)} · ${receipt.payment_mode}`,
      meta: `Received ${dueDateLabel(receipt.receipt_date).replace(/^Due /, "")}`,
      to: "/billing?tab=receipts",
      createdAt: `${receipt.receipt_date}T00:00:00Z`,
      sourceType: "live_alert",
    });
  }

  for (const activity of summary?.recent_activity || []) {
    if (isAuthenticationActivity(activity)) continue;
    notifications.push({
      id: `activity:${activity.id}`,
      kind: "activity",
      priority: "low",
      title: activity.summary,
      message: "Business activity",
      to: ACTIVITY_ROUTES[activity.entity_type],
      createdAt: activity.created_at,
      sourceType: "business_activity",
    });
  }

  return notifications
    .sort((left, right) => {
      const priorityDiff = PRIORITY_ORDER[left.priority] - PRIORITY_ORDER[right.priority];
      if (priorityDiff) return priorityDiff;
      return new Date(right.createdAt || 0).getTime() - new Date(left.createdAt || 0).getTime();
    })
    .slice(0, 24);
}
