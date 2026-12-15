import assert from "node:assert/strict";
import test from "node:test";
import {
  buildHeaderNotifications,
  formatHeaderDate,
  formatHeaderTime,
} from "../src/utils/headerNotifications.js";

test("header date and live time use the Asia/Kolkata timezone", () => {
  const instant = new Date("2026-12-10T18:30:00.000Z");
  assert.equal(formatHeaderDate(instant), "11 Dec 2026");
  assert.match(formatHeaderTime(instant), /^12:00\s*AM$/i);
});

test("header notifications use real business records and exclude authentication events", () => {
  const notifications = buildHeaderNotifications({
    now: new Date("2026-12-11T06:00:00.000Z"),
    summary: {
      recent_receipts: [{
        receipt_id: "receipt-1",
        receipt_number: "REC-0001",
        customer_name: "Green Farm Store",
        receipt_date: "2026-12-11",
        payment_mode: "UPI",
        settlement_status: "PENDING_VERIFICATION",
        total_amount: 8750,
      }],
      recent_activity: [
        { id: "activity-login", action: "LOGIN_SUCCESS", entity_type: "users", summary: "Login success", created_at: "2026-12-11T06:00:00Z" },
        { id: "activity-invoice", action: "SALES_INVOICE_POSTED", entity_type: "sales_invoices", summary: "Invoice posted · INV-0001", created_at: "2026-12-11T05:00:00Z" },
      ],
    },
    inventoryDashboard: {
      low_stock_preview: [{
        product_id: "product-1",
        name: "Neem Fertilizer",
        base_uom: "bag",
        available_quantity: 3,
        min_stock_level: 10,
      }],
      expiring_batches_preview: [{
        batch_id: "batch-1",
        product_name: "Seed Treatment",
        batch_number: "B-24",
        expiry_date: "2026-12-15",
        expiry_status: "NEAR_EXPIRY",
        quantity_on_hand: 5,
        base_uom: "box",
      }],
    },
    unpaidInvoices: [{
      id: "invoice-1",
      invoice_number: "INV-0002",
      customer_name_snapshot: "Green Farm Store",
      due_date: "2026-12-10",
      outstanding_amount: 125500,
    }],
  });

  assert.ok(notifications.some((item) => item.id === "stock:product-1"));
  assert.ok(notifications.some((item) => item.id === "expiry:batch-1"));
  assert.ok(notifications.some((item) => item.id === "receipt:receipt-1"));
  assert.ok(notifications.some((item) => item.id === "invoice:invoice-1" && item.priority === "critical"));
  assert.ok(notifications.some((item) => item.id === "activity:activity-invoice"));
  assert.ok(!notifications.some((item) => item.id === "activity:activity-login"));
  assert.ok(notifications.some((item) => item.message.includes("₹1,25,500.00")));
});
