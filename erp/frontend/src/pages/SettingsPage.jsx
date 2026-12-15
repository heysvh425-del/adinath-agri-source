import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Eye, Plus, RotateCcw, Save, X, Mail, MessageSquare, RefreshCw } from "lucide-react";
import { apiRequest } from "../api/client";
import ConfirmDialog from "../components/ConfirmDialog";
import DataTable from "../components/DataTable";
import { formatPrice, getLocalDateInputValue } from "../utils/formatters";

const istToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

export default function SettingsPage() {
  const [tab, setTab] = useState("accounts");
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  const [accounts, setAccounts] = useState([]);
  const [journals, setJournals] = useState([]);
  const [journalTotal, setJournalTotal] = useState(0);
  const [journalPage, setJournalPage] = useState(1);
  const [bankAccounts, setBankAccounts] = useState([]);
  const [bankTxns, setBankTxns] = useState([]);
  const [funds, setFunds] = useState([]);
  const [pcTxns, setPcTxns] = useState([]);
  const [shopSettings, setShopSettings] = useState(null);
  const [shopForm, setShopForm] = useState({
    shop_name: "ADINATH AGRO SERVICE",
    business_type: "Agricultural Products Shop Management",
    owner_name: "",
    phone: "",
    email: "",
    gstin: "",
    state_code: "",
    address: "",
    financial_year_label: "April to March",
    invoice_prefix: "INV",
    next_invoice_number: "1",
    print_size: "A4",
    print_format: "Standard A4",
    enable_round_off: true,
    authorized_signatory_name: "",
    invoice_footer_note: "Thank you for your business!",
  });
  const [savingShop, setSavingShop] = useState(false);
  const [loading, setLoading] = useState(true);
  const [providerStatus, setProviderStatus] = useState(null);
  const [notificationTemplates, setNotificationTemplates] = useState([]);
  const [notificationDeliveries, setNotificationDeliveries] = useState([]);
  const [selectedTemplateKey, setSelectedTemplateKey] = useState("");
  const [templateDraft, setTemplateDraft] = useState({ name: "", subject: "", body: "", is_active: true });
  const [testingProvider, setTestingProvider] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(false);
  const [notificationBusy, setNotificationBusy] = useState(false);
  const [providerTestResult, setProviderTestResult] = useState(null);
  const [revenueConfig, setRevenueConfig] = useState(null);
  const [revenuePolicyForm, setRevenuePolicyForm] = useState({ policy: "DELIVERY_DATE", effective_date: istToday(), proposal_note: "" });
  const [revenueCaReference, setRevenueCaReference] = useState("");
  const [revenueCaConfirmed, setRevenueCaConfirmed] = useState(false);
  const [revenueFiscalYears, setRevenueFiscalYears] = useState([]);
  const [revenueFiscalYearId, setRevenueFiscalYearId] = useState("");
  const [revenueFromDate, setRevenueFromDate] = useState(istToday());
  const [revenueToDate, setRevenueToDate] = useState(istToday());
  const [revenueReport, setRevenueReport] = useState(null);
  const [revenueBusy, setRevenueBusy] = useState(false);

  const [viewingJournal, setViewingJournal] = useState(null);
  const [reverseTarget, setReverseTarget] = useState(null);
  const [reversing, setReversing] = useState(false);

  // Add account state
  const [accModal, setAccModal] = useState(false);
  const [accForm, setAccForm] = useState({
    code: "",
    name: "",
    account_type: "EXPENSE",
    description: "",
  });

  // Manual journal state
  const [jeModal, setJeModal] = useState(false);
  const [jeForm, setJeForm] = useState({
    entry_date: getLocalDateInputValue(),
    reference_number: "",
    description: "",
    debit_account_id: "",
    credit_account_id: "",
    amount: "0.00",
  });

  // Bank & Petty cash forms
  const [bankModal, setBankModal] = useState(false);
  const [bankForm, setBankForm] = useState({
    account_name: "",
    bank_name: "",
    masked_account_number: "",
    ifsc_code: "",
    opening_balance: "0.00",
    opening_balance_date: getLocalDateInputValue(),
    opening_balance_offset_account_id: "",
  });
  const [bankTxnModal, setBankTxnModal] = useState(false);
  const [bankTxnForm, setBankTxnForm] = useState({
    bank_account_id: "",
    transaction_date: getLocalDateInputValue(),
    transaction_type: "DEPOSIT",
    amount: "0.00",
    counter_account_id: "",
    description: "",
  });

  const [pcModal, setPcModal] = useState(false);
  const [pcForm, setPcForm] = useState({ name: "", float_limit: "5000.00" });
  const [pcTxnModal, setPcTxnModal] = useState(false);
  const [pcTxnForm, setPcTxnForm] = useState({
    fund_id: "",
    transaction_date: getLocalDateInputValue(),
    transaction_type: "REPLENISHMENT",
    amount: "0.00",
    counter_account_id: "",
    description: "",
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [accRes, jeRes, bRes, btRes, pfRes, ptRes, shopRes] = await Promise.all([
        apiRequest("/api/accounting/accounts"),
        apiRequest("/api/accounting/journals", { params: { page: journalPage, page_size: 20 } }),
        apiRequest("/api/accounting/bank-accounts"),
        apiRequest("/api/accounting/bank-transactions"),
        apiRequest("/api/accounting/petty-cash-funds"),
        apiRequest("/api/accounting/petty-cash-transactions"),
        apiRequest("/api/billing/shop-settings").catch(() => null),
      ]);
      setAccounts(accRes || []);
      setJournals(jeRes?.items || []);
      setJournalTotal(jeRes?.total || 0);
      setBankAccounts(bRes || []);
      setBankTxns(btRes || []);
      setFunds(pfRes || []);
      setPcTxns(ptRes || []);
      if (shopRes) {
        setShopSettings(shopRes);
        setShopForm({
          shop_name: shopRes.shop_name || "ADINATH AGRO SERVICE",
          business_type: shopRes.business_type || "",
          owner_name: shopRes.owner_name || "",
          phone: shopRes.phone || "",
          email: shopRes.email || "",
          gstin: shopRes.gstin || "",
          state_code: shopRes.state_code || "",
          address: shopRes.address || "",
          financial_year_label: shopRes.financial_year_label || "April to March",
          invoice_prefix: shopRes.invoice_prefix || "INV",
          next_invoice_number: String(shopRes.next_invoice_number ?? 1),
          print_size: shopRes.print_size || "A4",
          print_format: shopRes.print_format || "Standard A4",
          enable_round_off: Boolean(shopRes.enable_round_off),
          authorized_signatory_name: shopRes.authorized_signatory_name || "",
          invoice_footer_note: shopRes.invoice_footer_note || "",
        });
      }
    } catch (err) {
      setError(err.message || "Unable to load accounting ledger data.");
    } finally {
      setLoading(false);
    }
  }, [journalPage]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const loadNotificationAdmin = useCallback(async () => {
    setNotificationBusy(true);
    try {
      const [providers, templates, deliveries] = await Promise.all([
        apiRequest("/api/notifications/providers"),
        apiRequest("/api/notifications/templates"),
        apiRequest("/api/notifications/deliveries", { params: { limit: 100 } }),
      ]);
      setProviderStatus(providers);
      setNotificationTemplates(templates || []);
      setNotificationDeliveries(deliveries || []);
      setSelectedTemplateKey((current) => current || templates?.[0]?.template_key || "");
    } catch (err) {
      setError(err.message || "Unable to load notification configuration.");
    } finally {
      setNotificationBusy(false);
    }
  }, []);

  useEffect(() => {
    if (tab === "notifications") loadNotificationAdmin();
  }, [tab, loadNotificationAdmin]);

  const loadRevenueRecognition = useCallback(async () => {
    setRevenueBusy(true);
    setError("");
    try {
      const [config, fiscalYears] = await Promise.all([
        apiRequest("/api/accounting/revenue-recognition/config"),
        apiRequest("/api/financial-years"),
      ]);
      setRevenueConfig(config);
      setRevenueFiscalYears(fiscalYears || []);
    } catch (err) {
      setError(err.message || "Unable to load revenue recognition controls.");
    } finally {
      setRevenueBusy(false);
    }
  }, []);

  useEffect(() => {
    if (tab === "revenue") loadRevenueRecognition();
  }, [tab, loadRevenueRecognition]);

  async function proposeRevenuePolicy(event) {
    event.preventDefault();
    setError("");
    setRevenueBusy(true);
    try {
      await apiRequest("/api/accounting/revenue-recognition/proposals", {
        method: "POST",
        body: revenuePolicyForm,
      });
      setSuccessMsg("Policy proposal saved as pending CA confirmation. No ledger history was changed.");
      await loadRevenueRecognition();
    } catch (err) {
      setError(err.message || "Unable to save the policy proposal.");
    } finally {
      setRevenueBusy(false);
    }
  }

  async function approveRevenuePolicy(proposalId) {
    setError("");
    if (!revenueCaConfirmed || !revenueCaReference.trim()) {
      setError("Confirm the CA-approved policy and enter its reference before approval.");
      return;
    }
    setRevenueBusy(true);
    try {
      await apiRequest(`/api/accounting/revenue-recognition/proposals/${proposalId}/approve`, {
        method: "POST",
        body: { ca_confirmed: true, ca_confirmation_reference: revenueCaReference.trim() },
      });
      setRevenueCaConfirmed(false);
      setRevenueCaReference("");
      setSuccessMsg("CA confirmation recorded. The approved policy applies from its effective date; historical entries remain unchanged.");
      await loadRevenueRecognition();
    } catch (err) {
      setError(err.message || "Unable to record CA approval.");
    } finally {
      setRevenueBusy(false);
    }
  }

  async function cancelRevenuePolicy(proposalId) {
    setError("");
    setRevenueBusy(true);
    try {
      await apiRequest(`/api/accounting/revenue-recognition/proposals/${proposalId}/cancel`, { method: "POST" });
      setSuccessMsg("Pending proposal cancelled.");
      await loadRevenueRecognition();
    } catch (err) {
      setError(err.message || "Unable to cancel the policy proposal.");
    } finally {
      setRevenueBusy(false);
    }
  }

  async function runRevenueReconciliation(event) {
    event?.preventDefault();
    setError("");
    setRevenueBusy(true);
    try {
      const params = revenueFiscalYearId
        ? { fiscal_year_id: revenueFiscalYearId }
        : { from_date: revenueFromDate, to_date: revenueToDate };
      const result = await apiRequest("/api/accounting/revenue-recognition/reconciliation", { params });
      setRevenueReport(result);
    } catch (err) {
      setError(err.message || "Unable to build the reconciliation report.");
    } finally {
      setRevenueBusy(false);
    }
  }

  function exportRevenueReconciliation() {
    if (!revenueReport) return;
    const headings = ["Invoice", "Invoice date", "Customer", "Policy snapshot", "Amount received", "Credit notes", "Outstanding receivable", "Invoice basis net", "Delivered basis net", "Revenue ledger net", "Deferred balance", "Difference", "Status", "Invoice journal", "Reversals", "Deliveries", "Returns / credit notes"];
    const rows = revenueReport.rows.map((row) => [
      row.invoice_number,
      row.invoice_date,
      row.customer_name,
      row.policy_snapshot || "PENDING_CA_CONFIRMATION",
      row.amount_received,
      row.credit_note_applied,
      row.outstanding_amount,
      row.invoice_basis_net,
      row.delivery_basis_net,
      row.revenue_ledger_net,
      row.deferred_revenue_balance,
      row.ledger_vs_expected_difference ?? "",
      row.reconciliation_status,
      row.invoice_journal_entry_number || "",
      (row.reversal_journal_entry_numbers || []).join("; "),
      row.delivery_references.map((item) => `${item.delivery_number} ${item.delivery_date} COGS:${item.cogs_journal_entry_number || "—"} Revenue:${item.revenue_journal_entry_number || "—"}`).join("; "),
      row.return_references.map((item) => `${item.return_number}${item.credit_note_number ? ` / ${item.credit_note_number}` : ""} ${item.return_date} JE:${item.journal_entry_number || "—"}`).join("; "),
    ]);
    const escape = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
    const csv = [headings, ...rows].map((row) => row.map(escape).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `revenue-recognition-${revenueReport.from_date}-to-${revenueReport.to_date}.csv`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  useEffect(() => {
    const selected = notificationTemplates.find((item) => item.template_key === selectedTemplateKey);
    if (selected) {
      setTemplateDraft({
        name: selected.name,
        subject: selected.subject || "",
        body: selected.body,
        is_active: selected.is_active,
      });
    }
  }, [notificationTemplates, selectedTemplateKey]);

  async function testNotificationProvider(channel) {
    setTestingProvider(channel);
    setProviderTestResult(null);
    setError("");
    try {
      const result = await apiRequest(`/api/notifications/providers/${channel}/test`, { method: "POST" });
      setProviderTestResult(result);
    } catch (err) {
      setError(err.message || "Provider connection check failed.");
    } finally {
      setTestingProvider("");
    }
  }

  async function saveNotificationTemplate(e) {
    e.preventDefault();
    setSavingTemplate(true);
    setError("");
    setSuccessMsg("");
    try {
      const updated = await apiRequest(`/api/notifications/templates/${selectedTemplateKey}`, {
        method: "PUT",
        body: templateDraft,
      });
      setNotificationTemplates((items) => items.map((item) => item.template_key === updated.template_key ? updated : item));
      setSuccessMsg("Notification template saved.");
    } catch (err) {
      setError(err.message || "Unable to save notification template.");
    } finally {
      setSavingTemplate(false);
    }
  }

  async function retryNotificationDelivery(deliveryId) {
    setError("");
    try {
      await apiRequest(`/api/notifications/deliveries/${deliveryId}/retry`, { method: "POST" });
      setSuccessMsg("Delivery queued for retry. The notification worker will process it.");
      await loadNotificationAdmin();
    } catch (err) {
      setError(err.message || "Unable to retry delivery.");
    }
  }

  async function handleCreateAccount(e) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest("/api/accounting/accounts", {
        method: "POST",
        body: {
          code: accForm.code.trim(),
          name: accForm.name.trim(),
          account_type: accForm.account_type,
          description: accForm.description.trim() || null,
        },
      });
      setAccModal(false);
      setAccForm({ code: "", name: "", account_type: "EXPENSE", description: "" });
      setSuccessMsg("Ledger account created.");
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to create account.");
    }
  }

  async function handleCreateJournal(e) {
    e.preventDefault();
    setError("");
    const amt = Number(jeForm.amount || 0);
    if (!jeForm.debit_account_id || !jeForm.credit_account_id || amt <= 0) {
      setError("Select distinct debit/credit accounts and a positive amount.");
      return;
    }
    try {
      const created = await apiRequest("/api/accounting/journals", {
        method: "POST",
        body: {
          entry_date: jeForm.entry_date,
          reference_number: jeForm.reference_number.trim() || null,
          description: jeForm.description.trim(),
          auto_post: true,
          lines: [
            { account_id: jeForm.debit_account_id, debit_amount: String(amt) },
            { account_id: jeForm.credit_account_id, credit_amount: String(amt) },
          ],
        },
      });
      setJeModal(false);
      setSuccessMsg(`Posted ${created.entry_number}.`);
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to post journal entry.");
    }
  }

  async function handleReverseJournal(reason) {
    if (!reverseTarget) return;
    setReversing(true);
    setError("");
    try {
      const rev = await apiRequest(`/api/accounting/journals/${reverseTarget.id}/reverse`, {
        method: "POST",
        body: { reason },
      });
      setReverseTarget(null);
      setSuccessMsg(`Posted reversal ${rev.entry_number} for ${reverseTarget.entry_number}.`);
      await loadAll();
    } catch (err) {
      setError(err.message || "Reversal failed.");
      setReverseTarget(null);
    } finally {
      setReversing(false);
    }
  }

  async function handleCreateBank(e) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest("/api/accounting/bank-accounts", {
        method: "POST",
        body: {
          ...bankForm,
          opening_balance_date: Number(bankForm.opening_balance) > 0 ? bankForm.opening_balance_date : null,
          opening_balance_offset_account_id: bankForm.opening_balance_offset_account_id || null,
        },
      });
      setBankModal(false);
      setBankForm({
        account_name: "",
        bank_name: "",
        masked_account_number: "",
        ifsc_code: "",
        opening_balance: "0.00",
        opening_balance_date: getLocalDateInputValue(),
        opening_balance_offset_account_id: "",
      });
      setSuccessMsg("Bank account created.");
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to create bank account.");
    }
  }

  async function handleCreateBankTxn(e) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest(
        `/api/accounting/bank-accounts/${bankTxnForm.bank_account_id}/transactions`,
        {
          method: "POST",
          body: {
            transaction_date: bankTxnForm.transaction_date,
            transaction_type: bankTxnForm.transaction_type,
            amount: bankTxnForm.amount,
            counter_account_id: bankTxnForm.counter_account_id,
            description: bankTxnForm.description,
          },
        }
      );
      setBankTxnModal(false);
      setSuccessMsg("Bank transaction recorded and GL journal posted.");
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to record bank transaction.");
    }
  }

  async function handleCreateFund(e) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest("/api/accounting/petty-cash-funds", {
        method: "POST",
        body: pcForm,
      });
      setPcModal(false);
      setPcForm({ name: "", float_limit: "5000.00" });
      setSuccessMsg("Petty cash fund created.");
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to create petty cash fund.");
    }
  }

  async function handleCreatePcTxn(e) {
    e.preventDefault();
    setError("");
    try {
      await apiRequest(
        `/api/accounting/petty-cash-funds/${pcTxnForm.fund_id}/transactions`,
        {
          method: "POST",
          body: {
            transaction_date: pcTxnForm.transaction_date,
            transaction_type: pcTxnForm.transaction_type,
            amount: pcTxnForm.amount,
            counter_account_id: pcTxnForm.counter_account_id,
            description: pcTxnForm.description,
          },
        }
      );
      setPcTxnModal(false);
      setSuccessMsg("Petty cash transaction recorded and GL journal posted.");
      await loadAll();
    } catch (err) {
      setError(err.message || "Unable to record petty cash transaction.");
    }
  }

  async function handleSaveShopSettings(e) {
    e.preventDefault();
    setError("");
    setSuccessMsg("");
    setSavingShop(true);
    try {
      const updated = await apiRequest("/api/billing/shop-settings", {
        method: "PUT",
        body: {
          shop_name: shopForm.shop_name.trim(),
          business_type: shopForm.business_type.trim() || null,
          owner_name: shopForm.owner_name.trim() || null,
          phone: shopForm.phone.trim() || null,
          email: shopForm.email.trim() || null,
          gstin: shopForm.gstin.trim() ? shopForm.gstin.trim().toUpperCase() : null,
          state_code: shopForm.state_code.trim() || null,
          address: shopForm.address.trim() || null,
          financial_year_label: shopForm.financial_year_label.trim() || "April to March",
          invoice_prefix: shopForm.invoice_prefix.trim().toUpperCase(),
          next_invoice_number: Number(shopForm.next_invoice_number || 1),
          print_size: shopForm.print_size,
          print_format: shopForm.print_format,
          enable_round_off: Boolean(shopForm.enable_round_off),
          authorized_signatory_name: shopForm.authorized_signatory_name.trim() || null,
          invoice_footer_note: shopForm.invoice_footer_note.trim() || null,
        },
      });
      setShopSettings(updated);
      setSuccessMsg("Shop profile & invoice preferences saved.");
    } catch (err) {
      setError(err.message || "Unable to save shop settings.");
    } finally {
      setSavingShop(false);
    }
  }

  return (
    <>
      <div className="page-header-row">
        <div>
          <h1 className="page-title">Settings &amp; Accounting Setup</h1>
          <div className="page-breadcrumb">Adinath Agro Service / Settings / Accounting</div>
          <p className="page-subtitle">
            Chart of Accounts, double-entry journal ledger, bank accounts, and petty cash controls
          </p>
        </div>

        <div className="header-actions">
          <button type="button" className="btn btn-secondary" onClick={() => setAccModal(true)}>
            <Plus size={15} /> Add Account
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              setJeForm((f) => ({
                ...f,
                debit_account_id: accounts[0]?.id || "",
                credit_account_id: accounts[1]?.id || "",
              }));
              setJeModal(true);
            }}
          >
            <Plus size={15} /> Manual Journal
          </button>
        </div>
      </div>

      <div className="tab-strip">
        <button
          type="button"
          className={`tab-btn${tab === "accounts" ? " active" : ""}`}
          onClick={() => setTab("accounts")}
        >
          Chart of Accounts
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "shop" ? " active" : ""}`}
          onClick={() => setTab("shop")}
        >
          Shop &amp; Invoice Settings
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "journals" ? " active" : ""}`}
          onClick={() => setTab("journals")}
        >
          Journal Entries ({journalTotal})
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "bank" ? " active" : ""}`}
          onClick={() => setTab("bank")}
        >
          Bank Accounts ({bankAccounts.length})
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "petty" ? " active" : ""}`}
          onClick={() => setTab("petty")}
        >
          Petty Cash ({funds.length})
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "notifications" ? " active" : ""}`}
          onClick={() => setTab("notifications")}
        >
          Notifications
        </button>
        <button
          type="button"
          className={`tab-btn${tab === "revenue" ? " active" : ""}`}
          onClick={() => setTab("revenue")}
        >
          Revenue Recognition
        </button>
      </div>

      {error && (
        <div className="alert alert-error">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}
      {successMsg && (
        <div className="alert alert-success">
          <CheckCircle2 size={16} />
          <span>{successMsg}</span>
        </div>
      )}

      {tab === "shop" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Invoice Settings &amp; Store Identity</h2>
          </div>
          {shopSettings?.gst_configuration_warnings?.length > 0 && (
            <div className="alert alert-warning" role="status" style={{ margin: "0 16px 14px" }}>
              <AlertCircle size={16} />
              <span>
                GST registration details need verification against the business certificate: {shopSettings.gst_configuration_warnings.join(" ")}
              </span>
            </div>
          )}
          {shopSettings?.state_name && (
            <div className="muted-text" style={{ padding: "0 16px 12px" }}>
              State name derived from configured GST state code: <strong>{shopSettings.state_name}</strong>
            </div>
          )}
          <form onSubmit={handleSaveShopSettings} className="modal-body">
            <div className="form-grid-2">
              <div className="field">
                <label>Shop Name *</label>
                <input
                  className="input"
                  value={shopForm.shop_name}
                  onChange={(e) => setShopForm((f) => ({ ...f, shop_name: e.target.value }))}
                  required
                />
              </div>
              <div className="field">
                <label>Business Type</label>
                <input
                  className="input"
                  value={shopForm.business_type}
                  onChange={(e) => setShopForm((f) => ({ ...f, business_type: e.target.value }))}
                />
              </div>
              <div className="field">
                <label>Owner Name</label>
                <input
                  className="input"
                  value={shopForm.owner_name}
                  onChange={(e) => setShopForm((f) => ({ ...f, owner_name: e.target.value }))}
                  placeholder="Enter proprietor name"
                />
              </div>
              <div className="field">
                <label>Phone Number</label>
                <input
                  className="input"
                  value={shopForm.phone}
                  onChange={(e) => setShopForm((f) => ({ ...f, phone: e.target.value }))}
                  placeholder="Configured store contact number"
                />
              </div>
              <div className="field">
                <label>Email</label>
                <input
                  type="email"
                  className="input"
                  value={shopForm.email}
                  onChange={(e) => setShopForm((f) => ({ ...f, email: e.target.value }))}
                  placeholder="Configured store email"
                />
              </div>
              <div className="form-grid-2">
                <div className="field">
                  <label>GSTIN</label>
                  <input
                    className="input"
                    maxLength={15}
                    value={shopForm.gstin}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, gstin: e.target.value.toUpperCase() }))
                    }
                    placeholder="Enter the registered GSTIN from the certificate"
                  />
                </div>
                <div className="field">
                  <label>Registered GST State Code</label>
                  <input
                    className="input num"
                    maxLength={2}
                    value={shopForm.state_code}
                    onChange={(e) => setShopForm((f) => ({ ...f, state_code: e.target.value }))}
                    placeholder="Confirm against GSTIN prefix and registered address"
                  />
                </div>
              </div>
            </div>

            <div className="field">
              <label>Address</label>
              <input
                className="input"
                value={shopForm.address}
                onChange={(e) => setShopForm((f) => ({ ...f, address: e.target.value }))}
                placeholder="Enter the registered business address from official records"
              />
            </div>

            <div className="form-grid-2">
              <div className="field">
                <label>Default Currency</label>
                <input className="input" value="INR - Indian Rupee (₹)" readOnly />
              </div>
              <div className="field">
                <label>Financial Year</label>
                <select
                  className="select"
                  value={shopForm.financial_year_label}
                  onChange={(e) =>
                    setShopForm((f) => ({ ...f, financial_year_label: e.target.value }))
                  }
                >
                  <option value="April to March">April to March</option>
                  <option value="January to December">January to December</option>
                </select>
              </div>
            </div>

            <div className="card" style={{ padding: 14, background: "var(--bg-subtle)" }}>
              <div className="card-title" style={{ marginBottom: 10 }}>
                Invoice Preferences &amp; Printing
              </div>
              <div className="form-grid-3">
                <div className="field">
                  <label>Invoice Prefix *</label>
                  <input
                    className="input"
                    maxLength={16}
                    value={shopForm.invoice_prefix}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, invoice_prefix: e.target.value.toUpperCase() }))
                    }
                    required
                  />
                </div>
                <div className="field">
                  <label>Next Number *</label>
                  <input
                    type="number"
                    min={1}
                    className="input num"
                    value={shopForm.next_invoice_number}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, next_invoice_number: e.target.value }))
                    }
                    required
                  />
                </div>
                <div className="field">
                  <label>Print Size</label>
                  <select
                    className="select"
                    value={shopForm.print_size}
                    onChange={(e) => setShopForm((f) => ({ ...f, print_size: e.target.value }))}
                  >
                    <option value="A4">A4</option>
                    <option value="A5">A5</option>
                  </select>
                </div>
                <div className="field">
                  <label>Authorized Signatory Label</label>
                  <input
                    className="input"
                    value={shopForm.authorized_signatory_name}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, authorized_signatory_name: e.target.value }))
                    }
                    placeholder="Optional signatory name"
                  />
                </div>
                <div className="field" style={{ gridColumn: "span 2" }}>
                  <label>Invoice Footer Note</label>
                  <input
                    className="input"
                    value={shopForm.invoice_footer_note}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, invoice_footer_note: e.target.value }))
                    }
                  />
                </div>
              </div>

              <div className="checkbox-row" style={{ marginTop: 10 }}>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={shopForm.enable_round_off}
                    onChange={(e) =>
                      setShopForm((f) => ({ ...f, enable_round_off: e.target.checked }))
                    }
                  />
                  <span>Enable automatic round-off on invoices</span>
                </label>
              </div>
            </div>

            {shopSettings && (
              <div className="alert" style={{ background: "var(--brand-soft)", color: "var(--brand-soft-text)" }}>
                <span>
                  Policy Status — Revenue Recognition:{" "}
                  <strong>{shopSettings.revenue_recognition_policy}</strong> · GST Time of Supply:{" "}
                  <strong>{shopSettings.gst_time_of_supply_policy}</strong>
                </span>
              </div>
            )}

            <div className="modal-footer" style={{ padding: "12px 0 0", background: "transparent" }}>
              <button type="submit" className="btn btn-primary" disabled={savingShop}>
                <Save size={15} /> {savingShop ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        </div>
      )}

      {tab === "revenue" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="alert" style={{ background: "var(--brand-soft)", color: "var(--brand-soft-text)" }}>
            <AlertCircle size={17} />
            <span>
              Revenue timing needs the business Chartered Accountant's confirmation. A proposal stays pending until an authorized accountant records the CA reference. Approved settings apply only from their effective date; historical invoices and ledger entries are not rewritten.
            </span>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Revenue policy status</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>Internal control and reconciliation view. It does not determine the legally correct accounting treatment.</p>
              </div>
              <button type="button" className="btn btn-secondary" onClick={loadRevenueRecognition} disabled={revenueBusy}>
                <RefreshCw size={15} /> Refresh
              </button>
            </div>
            {revenueConfig ? (
              <div style={{ padding: 16, display: "grid", gap: 12 }}>
                <div className="gst-summary-cards">
                  <div className="gst-summary-card"><span>Configured policy</span><strong>{revenueConfig.configured_policy}</strong></div>
                  <div className="gst-summary-card"><span>Approval status</span><strong>{revenueConfig.configured_status}</strong></div>
                  <div className="gst-summary-card"><span>Effective date</span><strong>{revenueConfig.effective_date || "Not approved"}</strong></div>
                  <div className="gst-summary-card"><span>Effective for today</span><strong>{revenueConfig.effective_policy_today}</strong></div>
                </div>
                {revenueConfig.ca_confirmation_reference && (
                  <p className="muted-text" style={{ margin: 0 }}>CA confirmation reference: <strong>{revenueConfig.ca_confirmation_reference}</strong></p>
                )}
                <p className="muted-text" style={{ margin: 0 }}>{revenueConfig.legacy_posting_note}</p>
              </div>
            ) : <p className="muted-text" style={{ padding: 16 }}>{revenueBusy ? "Loading revenue policy..." : "Revenue policy details are unavailable."}</p>}
          </div>

          {revenueConfig?.pending_proposal && (
            <div className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Pending CA confirmation</h2>
                  <p className="muted-text" style={{ margin: "6px 0 0" }}>
                    Proposed {revenueConfig.pending_proposal.policy} effective {revenueConfig.pending_proposal.effective_date}
                    {revenueConfig.pending_proposal.proposal_note ? ` · ${revenueConfig.pending_proposal.proposal_note}` : ""}
                  </p>
                </div>
                <button type="button" className="btn btn-secondary" onClick={() => cancelRevenuePolicy(revenueConfig.pending_proposal.id)} disabled={revenueBusy}>Cancel proposal</button>
              </div>
              <div className="form-grid-2" style={{ padding: 16 }}>
                <div className="field">
                  <label htmlFor="revenue-ca-reference">CA confirmation reference</label>
                  <input id="revenue-ca-reference" className="input" value={revenueCaReference} onChange={(event) => setRevenueCaReference(event.target.value)} placeholder="Reference, letter, or engagement note" maxLength={160} />
                </div>
                <div className="field" style={{ justifyContent: "end" }}>
                  <label className="checkbox-label" style={{ marginTop: 24 }}>
                    <input type="checkbox" checked={revenueCaConfirmed} onChange={(event) => setRevenueCaConfirmed(event.target.checked)} />
                    <span>I confirm the Chartered Accountant has approved this policy</span>
                  </label>
                </div>
                <div className="form-actions" style={{ gridColumn: "1 / -1" }}>
                  <button type="button" className="btn btn-primary" onClick={() => approveRevenuePolicy(revenueConfig.pending_proposal.id)} disabled={revenueBusy || !revenueCaConfirmed || revenueCaReference.trim().length < 3}>
                    {revenueBusy ? "Saving..." : "Record CA approval"}
                  </button>
                </div>
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Propose a future policy</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>The proposal does not change posting behavior until CA approval is recorded.</p>
              </div>
            </div>
            <form onSubmit={proposeRevenuePolicy} className="form-grid-2" style={{ padding: 16 }}>
              <div className="field">
                <label htmlFor="revenue-policy">Recognition timing to review</label>
                <select id="revenue-policy" className="input" value={revenuePolicyForm.policy} onChange={(event) => setRevenuePolicyForm((form) => ({ ...form, policy: event.target.value }))}>
                  <option value="INVOICE_DATE">Invoice date</option>
                  <option value="DELIVERY_DATE">Delivery date</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="revenue-effective-date">Future effective date</label>
                <input id="revenue-effective-date" className="input" type="date" min={istToday()} required value={revenuePolicyForm.effective_date} onChange={(event) => setRevenuePolicyForm((form) => ({ ...form, effective_date: event.target.value }))} />
              </div>
              <div className="field" style={{ gridColumn: "1 / -1" }}>
                <label htmlFor="revenue-proposal-note">Proposal note</label>
                <textarea id="revenue-proposal-note" className="input" rows={2} maxLength={500} value={revenuePolicyForm.proposal_note} onChange={(event) => setRevenuePolicyForm((form) => ({ ...form, proposal_note: event.target.value }))} placeholder="Optional context for the accountant" />
              </div>
              <div className="form-actions" style={{ gridColumn: "1 / -1" }}>
                <button type="submit" className="btn btn-primary" disabled={revenueBusy || Boolean(revenueConfig?.pending_proposal)}>
                  {revenueBusy ? "Saving..." : "Submit for CA review"}
                </button>
                {revenueConfig?.pending_proposal && <span className="muted-text">Cancel the current proposal before creating another.</span>}
              </div>
            </form>
          </div>

          <div className="card" id="revenue-reconciliation-print">
            <div className="card-header">
              <div>
                <h2 className="card-title">Invoice versus delivery reconciliation</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>Compare posted invoice values, deliveries, returns or credit notes, and revenue ledger entries.</p>
              </div>
              {revenueReport && <div className="no-print" style={{ display: "flex", gap: 8 }}>
                <button type="button" className="btn btn-secondary" onClick={exportRevenueReconciliation}>Export CSV</button>
                <button type="button" className="btn btn-secondary" onClick={() => window.print()}>Print</button>
              </div>}
            </div>
            <form onSubmit={runRevenueReconciliation} className="form-grid-2 no-print" style={{ padding: 16, alignItems: "end" }}>
              <div className="field">
                <label htmlFor="revenue-fy">Financial year</label>
                <select id="revenue-fy" className="input" value={revenueFiscalYearId} onChange={(event) => setRevenueFiscalYearId(event.target.value)}>
                  <option value="">Custom date range</option>
                  {revenueFiscalYears.map((year) => <option key={year.id} value={year.id}>{year.name} · {year.status}</option>)}
                </select>
              </div>
              {!revenueFiscalYearId && <>
                <div className="field">
                  <label htmlFor="revenue-from-date">From date</label>
                  <input id="revenue-from-date" className="input" type="date" required value={revenueFromDate} onChange={(event) => setRevenueFromDate(event.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="revenue-to-date">To date</label>
                  <input id="revenue-to-date" className="input" type="date" required value={revenueToDate} onChange={(event) => setRevenueToDate(event.target.value)} />
                </div>
              </>}
              <div className="form-actions">
                <button type="submit" className="btn btn-primary" disabled={revenueBusy}>{revenueBusy ? "Building..." : "Run reconciliation"}</button>
              </div>
            </form>
            {revenueReport && (
              <div style={{ padding: 16, display: "grid", gap: 14 }}>
                <div className="gst-summary-cards">
                  <div className="gst-summary-card"><span>Invoices</span><strong>{revenueReport.invoice_count}</strong></div>
                  <div className="gst-summary-card"><span>Invoice basis</span><strong>{formatPrice(revenueReport.invoice_basis_total)}</strong></div>
                  <div className="gst-summary-card"><span>Delivered basis</span><strong>{formatPrice(revenueReport.delivery_basis_total)}</strong></div>
                  <div className="gst-summary-card"><span>Revenue ledger</span><strong>{formatPrice(revenueReport.revenue_ledger_total)}</strong></div>
                  <div className="gst-summary-card"><span>Deferred balance</span><strong>{formatPrice(revenueReport.deferred_revenue_total)}</strong></div>
                </div>
                {revenueReport.warnings.map((warning, index) => <div className="alert" key={`${index}-${warning}`}><AlertCircle size={16} /><span>{warning}</span></div>)}
                <div style={{ overflowX: "auto" }}>
                  <table className="data-table" style={{ minWidth: 1250 }}>
                    <thead><tr><th>Invoice / customer</th><th>Policy</th><th>Invoice basis</th><th>Delivery basis</th><th>Revenue ledger</th><th>Deferred</th><th>Difference</th><th>Status</th><th>Supporting transactions</th></tr></thead>
                    <tbody>
                      {revenueReport.rows.map((row) => (
                        <tr key={row.invoice_id}>
                          <td><strong>{row.invoice_number}</strong><br /><span className="muted-text">{row.invoice_date} · {row.customer_name}<br />Received {formatPrice(row.amount_received)} · Credits {formatPrice(row.credit_note_applied)} · Open receivable {formatPrice(row.outstanding_amount)}</span></td>
                          <td>{row.policy_snapshot || "PENDING"}</td>
                          <td>{formatPrice(row.invoice_basis_net)}</td>
                          <td>{formatPrice(row.delivery_basis_net)}</td>
                          <td>{formatPrice(row.revenue_ledger_net)}</td>
                          <td>{formatPrice(row.deferred_revenue_balance)}</td>
                          <td>{row.ledger_vs_expected_difference == null ? "—" : formatPrice(row.ledger_vs_expected_difference)}</td>
                          <td><span className={`status-badge ${row.reconciliation_status === "MATCHED" ? "status-success" : row.reconciliation_status === "POLICY_PENDING" ? "status-muted" : "status-danger"}`}>{row.reconciliation_status}</span></td>
                          <td>
                            <div style={{ display: "grid", gap: 5, minWidth: 250 }}>
                              {row.invoice_journal_entry_id && <button type="button" className="btn btn-secondary btn-sm" onClick={async () => { try { setViewingJournal(await apiRequest(`/api/accounting/journals/${row.invoice_journal_entry_id}`)); } catch (err) { setError(err.message); } }}>Invoice journal {row.invoice_journal_entry_number}</button>}
                              {row.reversal_journal_entry_numbers?.length > 0 && <span>Reversals: {row.reversal_journal_entry_numbers.join(", ")}</span>}
                              {row.delivery_references.map((item) => <div key={item.delivery_id}>
                                <strong>{item.delivery_number}</strong> {item.delivery_date} · Qty {item.quantity} · COGS {formatPrice(item.cogs_value)}
                                <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                                  {item.cogs_journal_entry_id && <button type="button" className="btn btn-secondary btn-sm" onClick={async () => { try { setViewingJournal(await apiRequest(`/api/accounting/journals/${item.cogs_journal_entry_id}`)); } catch (err) { setError(err.message); } }}>COGS {item.cogs_journal_entry_number}</button>}
                                  {item.revenue_journal_entry_id && <button type="button" className="btn btn-secondary btn-sm" onClick={async () => { try { setViewingJournal(await apiRequest(`/api/accounting/journals/${item.revenue_journal_entry_id}`)); } catch (err) { setError(err.message); } }}>Revenue {item.revenue_journal_entry_number}</button>}
                                </div>
                              </div>)}
                              {row.return_references.map((item) => <div key={item.sales_return_id}>
                                <strong>{item.return_number}</strong>{item.credit_note_number ? ` / CN ${item.credit_note_number}` : ""} · {item.return_date} · {formatPrice(item.net_revenue_reduction)}
                                {item.journal_entry_id && <button type="button" className="btn btn-secondary btn-sm" onClick={async () => { try { setViewingJournal(await apiRequest(`/api/accounting/journals/${item.journal_entry_id}`)); } catch (err) { setError(err.message); } }}>Credit note journal {item.journal_entry_number}</button>}
                              </div>)}
                              {!row.invoice_journal_entry_id && !row.delivery_references.length && !row.return_references.length && <span className="muted-text">No linked posting references.</span>}
                            </div>
                          </td>
                        </tr>
                      ))}
                      {revenueReport.rows.length === 0 && <tr><td colSpan={9} className="muted-text">No posted sales invoices match this period.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>

          {revenueConfig?.history?.length > 0 && (
            <div className="card">
              <div className="card-header"><h2 className="card-title">Policy proposal and approval history</h2></div>
              <div style={{ overflowX: "auto", padding: 16 }}>
                <table className="data-table"><thead><tr><th>Policy</th><th>Effective date</th><th>Status</th><th>Proposed</th><th>Approved</th><th>CA reference</th></tr></thead>
                  <tbody>{revenueConfig.history.map((item) => <tr key={item.id}><td>{item.policy}</td><td>{item.effective_date}</td><td>{item.status}</td><td>{item.proposed_at ? new Date(item.proposed_at).toLocaleString() : "—"}</td><td>{item.approved_at ? new Date(item.approved_at).toLocaleString() : "—"}</td><td>{item.ca_confirmation_reference || "—"}</td></tr>)}</tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {tab === "notifications" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Notification Providers</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>
                  Credentials are loaded by the backend from its environment or secret manager. This page never displays or stores API keys.
                </p>
              </div>
              <button type="button" className="btn btn-secondary" onClick={loadNotificationAdmin} disabled={notificationBusy}>
                <RefreshCw size={15} /> Refresh
              </button>
            </div>
            <div className="form-grid-2" style={{ padding: 16 }}>
              {["email", "sms"].map((channel) => {
                const provider = providerStatus?.[channel];
                const Icon = channel === "email" ? Mail : MessageSquare;
                return (
                  <div className="card" key={channel} style={{ padding: 16, background: "var(--bg-subtle)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center" }}>
                      <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8, margin: 0 }}>
                        <Icon size={17} /> {channel === "email" ? "Email" : "SMS"}
                      </h3>
                      <span className={`status-badge ${provider?.ready ? "status-success" : "status-muted"}`}>
                        {provider?.ready ? "Configured" : "Not configured"}
                      </span>
                    </div>
                    <p className="muted-text" style={{ minHeight: 38 }}>{provider?.detail || "Loading provider status…"}</p>
                    <p className="muted-text">Provider: <strong>{provider?.provider || "—"}</strong> · Source: backend environment/secret manager</p>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={!provider?.ready || testingProvider === channel.toUpperCase()}
                      onClick={() => testNotificationProvider(channel.toUpperCase())}
                    >
                      {testingProvider === channel.toUpperCase() ? "Checking…" : "Test connection"}
                    </button>
                  </div>
                );
              })}
            </div>
            {providerTestResult && (
              <div className={`alert ${providerTestResult.succeeded ? "alert-success" : "alert-warning"}`} style={{ margin: "0 16px 16px" }} role="status">
                {providerTestResult.succeeded ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
                <span>{providerTestResult.detail} {providerTestResult.message_sent ? "" : "No message was sent."}</span>
              </div>
            )}
            <div style={{ padding: "0 16px 16px" }}>
              <p className="muted-text" style={{ margin: 0 }}>
                Production delivery needs the owner’s SMTP or Twilio credentials in the backend secret store and configured recipient addresses. Scheduling is {providerStatus?.scheduling_enabled ? "enabled" : "disabled"}; enabling credentials alone does not start scheduled reminders.
              </p>
              <p className="muted-text" style={{ margin: "8px 0 0" }}>
                Email settings: <code>NOTIFICATION_EMAIL_PROVIDER=smtp</code>, <code>SMTP_HOST</code>, <code>SMTP_PORT</code>, <code>SMTP_FROM</code>, and optional paired <code>SMTP_USERNAME</code>/<code>SMTP_PASSWORD</code>. SMS settings: <code>NOTIFICATION_SMS_PROVIDER=twilio</code>, <code>TWILIO_ACCOUNT_SID</code>, <code>TWILIO_AUTH_TOKEN</code>, and a sender number or messaging service SID.
              </p>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Notification Templates</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>Templates use simple named placeholders; they do not evaluate code.</p>
              </div>
            </div>
            <form className="modal-body" onSubmit={saveNotificationTemplate}>
              <div className="field">
                <label>Template</label>
                <select className="select" value={selectedTemplateKey} onChange={(event) => setSelectedTemplateKey(event.target.value)}>
                  {notificationTemplates.map((item) => (
                    <option key={item.template_key} value={item.template_key}>{item.name} · {item.channel}</option>
                  ))}
                </select>
              </div>
              {selectedTemplateKey && (
                <>
                  <div className="form-grid-2">
                    <div className="field">
                      <label>Template name</label>
                      <input className="input" value={templateDraft.name} onChange={(event) => setTemplateDraft((draft) => ({ ...draft, name: event.target.value }))} required />
                    </div>
                    {notificationTemplates.find((item) => item.template_key === selectedTemplateKey)?.channel === "EMAIL" && (
                      <div className="field">
                        <label>Email subject</label>
                        <input className="input" value={templateDraft.subject} onChange={(event) => setTemplateDraft((draft) => ({ ...draft, subject: event.target.value }))} />
                      </div>
                    )}
                  </div>
                  <div className="field">
                    <label>Message body</label>
                    <textarea className="input" rows={5} maxLength={10000} value={templateDraft.body} onChange={(event) => setTemplateDraft((draft) => ({ ...draft, body: event.target.value }))} required />
                    <small className="muted-text">Available values include {"{customer_name}"}, {"{invoice_number}"}, {"{amount_due}"}, {"{due_date}"}, {"{product_name}"}, {"{sku}"}, {"{quantity}"}, {"{minimum}"}, {"{batch_number}"}, {"{expiry_date}"}, {"{title}"}, and {"{message}"}.</small>
                  </div>
                  <label className="checkbox-label">
                    <input type="checkbox" checked={templateDraft.is_active} onChange={(event) => setTemplateDraft((draft) => ({ ...draft, is_active: event.target.checked }))} />
                    Active
                  </label>
                  <div className="form-actions">
                    <button type="submit" className="btn btn-primary" disabled={savingTemplate}>
                      <Save size={15} /> {savingTemplate ? "Saving…" : "Save template"}
                    </button>
                  </div>
                </>
              )}
            </form>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Delivery History</h2>
                <p className="muted-text" style={{ margin: "6px 0 0" }}>SMTP acceptance is shown as accepted; SMS is marked delivered only after Twilio reports delivery.</p>
              </div>
              <button type="button" className="btn btn-secondary" onClick={loadNotificationAdmin} disabled={notificationBusy}><RefreshCw size={15} /> Refresh</button>
            </div>
            <div className="table-wrap">
              <table className="erp-table">
                <thead><tr><th>Created</th><th>Template</th><th>Channel</th><th>Recipient</th><th>Status</th><th>Attempts</th><th>Error</th><th></th></tr></thead>
                <tbody>
                  {notificationDeliveries.map((delivery) => (
                    <tr key={delivery.id}>
                      <td>{delivery.created_at ? new Date(delivery.created_at).toLocaleString("en-IN") : "—"}</td>
                      <td>{delivery.template_key}</td>
                      <td>{delivery.channel}</td>
                      <td>{delivery.recipient_masked}</td>
                      <td><span className={`status-badge ${["DELIVERED", "ACCEPTED"].includes(delivery.status) ? "status-success" : ["FAILED", "BLOCKED"].includes(delivery.status) ? "status-danger" : "status-muted"}`}>{delivery.status}{delivery.provider_status ? ` · ${delivery.provider_status}` : ""}</span></td>
                      <td>{delivery.attempts}</td>
                      <td title={delivery.last_error_summary || ""}>{delivery.last_error_code || "—"}</td>
                      <td>{["BLOCKED", "FAILED"].includes(delivery.status) && <button type="button" className="btn btn-secondary btn-sm" onClick={() => retryNotificationDelivery(delivery.id)}>Retry</button>}</td>
                    </tr>
                  ))}
                  {notificationDeliveries.length === 0 && <tr><td colSpan={8} className="empty-state">{notificationBusy ? "Loading delivery history…" : "No notification deliveries yet."}</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === "accounts" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Chart of Accounts</h2>
          </div>
          <DataTable
            columns={[
              { key: "code", label: "Code", cellClassName: "num", render: (a) => <strong>{a.code}</strong> },
              { key: "name", label: "Account Name", render: (a) => a.name },
              { key: "type", label: "Type", render: (a) => a.account_type },
              { key: "normal", label: "Normal", render: (a) => a.normal_balance },
              {
                key: "debit",
                label: "Debit (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (a) => formatPrice(a.total_debit),
              },
              {
                key: "credit",
                label: "Credit (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (a) => formatPrice(a.total_credit),
              },
              {
                key: "balance",
                label: "Net Balance (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (a) => <strong>{formatPrice(a.net_balance)}</strong>,
              },
            ]}
            rows={accounts}
            rowKey={(a) => a.id}
            loading={loading}
          />
        </div>
      )}

      {tab === "journals" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Double-Entry Journals</h2>
          </div>
          <DataTable
            columns={[
              { key: "num", label: "Entry No.", cellClassName: "num", render: (j) => <strong>{j.entry_number}</strong> },
              { key: "date", label: "Date", render: (j) => j.entry_date },
              { key: "src", label: "Source", render: (j) => j.source_type },
              { key: "desc", label: "Description", render: (j) => j.description },
              {
                key: "amt",
                label: "Amount (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (j) => formatPrice(j.total_debit),
              },
              {
                key: "status",
                label: "Status",
                render: (j) => (
                  <span
                    className={`badge ${
                      j.status === "POSTED"
                        ? "badge-success"
                        : j.status === "REVERSED"
                          ? "badge-warn"
                          : "badge-neutral"
                    }`}
                  >
                    {j.status}
                  </span>
                ),
              },
              {
                key: "actions",
                label: "Actions",
                headerClassName: "text-center",
                cellClassName: "text-center",
                render: (j) => (
                  <div className="table-actions-cell">
                    <button
                      type="button"
                      className="icon-btn"
                      title={`View ${j.entry_number}`}
                      onClick={() => setViewingJournal(j)}
                    >
                      <Eye size={14} />
                    </button>
                    {j.status === "POSTED" && (
                      <button
                        type="button"
                        className="icon-btn icon-btn-danger"
                        title={`Reverse ${j.entry_number}`}
                        onClick={() => setReverseTarget(j)}
                      >
                        <RotateCcw size={14} />
                      </button>
                    )}
                  </div>
                ),
              },
            ]}
            rows={journals}
            rowKey={(j) => j.id}
            loading={loading}
            emptyMessage="No journal entries posted yet."
            pagination={{
              page: journalPage,
              pageSize: 20,
              total: journalTotal,
              onPageChange: setJournalPage,
            }}
          />
        </div>
      )}

      {tab === "bank" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Bank Accounts &amp; Transactions</h2>
            <div className="header-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setBankTxnForm((f) => ({
                    ...f,
                    bank_account_id: bankAccounts[0]?.id || "",
                    counter_account_id: accounts[0]?.id || "",
                  }));
                  setBankTxnModal(true);
                }}
                disabled={bankAccounts.length === 0}
              >
                Record Transaction
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setBankModal(true)}>
                <Plus size={14} /> Add Bank Account
              </button>
            </div>
          </div>
          <DataTable
            columns={[
              { key: "name", label: "Account Name", render: (b) => <strong>{b.account_name}</strong> },
              { key: "bank", label: "Bank", render: (b) => b.bank_name },
              { key: "acct", label: "Account No.", cellClassName: "num", render: (b) => b.masked_account_number || "—" },
              { key: "ifsc", label: "IFSC", cellClassName: "num", render: (b) => b.ifsc_code || "—" },
              {
                key: "bal",
                label: "Current Balance (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (b) => <strong>{formatPrice(b.current_balance)}</strong>,
              },
            ]}
            rows={bankAccounts}
            rowKey={(b) => b.id}
            emptyMessage="No bank accounts added yet."
          />
          {bankTxns.length > 0 && (
            <div style={{ padding: 16, borderTop: "1px solid var(--border-subtle)" }}>
              <h4 style={{ margin: "0 0 10px", fontSize: "0.9rem" }}>Recent Bank Transactions</h4>
              <DataTable
                columns={[
                  { key: "date", label: "Date", render: (t) => t.transaction_date },
                  { key: "acct", label: "Bank Account", render: (t) => t.bank_account_name },
                  { key: "type", label: "Type", render: (t) => t.transaction_type },
                  { key: "desc", label: "Description", render: (t) => t.description },
                  {
                    key: "amt",
                    label: "Amount (₹)",
                    headerClassName: "text-right",
                    cellClassName: "text-right num",
                    render: (t) => formatPrice(t.amount),
                  },
                ]}
                rows={bankTxns}
                rowKey={(t) => t.id}
              />
            </div>
          )}
        </div>
      )}

      {tab === "petty" && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Petty Cash Funds</h2>
            <div className="header-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setPcTxnForm((f) => ({
                    ...f,
                    fund_id: funds[0]?.id || "",
                    counter_account_id: accounts[0]?.id || "",
                  }));
                  setPcTxnModal(true);
                }}
                disabled={funds.length === 0}
              >
                Record Entry
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setPcModal(true)}>
                <Plus size={14} /> Add Fund
              </button>
            </div>
          </div>
          <DataTable
            columns={[
              { key: "name", label: "Fund Name", render: (f) => <strong>{f.name}</strong> },
              {
                key: "limit",
                label: "Float Limit (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (f) => formatPrice(f.float_limit),
              },
              {
                key: "bal",
                label: "Available Balance (₹)",
                headerClassName: "text-right",
                cellClassName: "text-right num",
                render: (f) => <strong>{formatPrice(f.current_balance)}</strong>,
              },
            ]}
            rows={funds}
            rowKey={(f) => f.id}
            emptyMessage="No petty cash funds created yet."
          />
          {pcTxns.length > 0 && (
            <div style={{ padding: 16, borderTop: "1px solid var(--border-subtle)" }}>
              <h4 style={{ margin: "0 0 10px", fontSize: "0.9rem" }}>Recent Petty Cash Entries</h4>
              <DataTable
                columns={[
                  { key: "date", label: "Date", render: (t) => t.transaction_date },
                  { key: "fund", label: "Fund", render: (t) => t.fund_name },
                  { key: "type", label: "Type", render: (t) => t.transaction_type },
                  { key: "desc", label: "Description", render: (t) => t.description },
                  {
                    key: "amt",
                    label: "Amount (₹)",
                    headerClassName: "text-right",
                    cellClassName: "text-right num",
                    render: (t) => formatPrice(t.amount),
                  },
                ]}
                rows={pcTxns}
                rowKey={(t) => t.id}
              />
            </div>
          )}
        </div>
      )}

      {viewingJournal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 680 }}>
            <div className="modal-header">
              <h3>{viewingJournal.entry_number} — {viewingJournal.status}</h3>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setViewingJournal(null)}
              >
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              <p style={{ margin: 0, fontSize: "0.88rem" }}>
                <strong>Date:</strong> {viewingJournal.entry_date} | <strong>Source:</strong> {viewingJournal.source_type}
              </p>
              <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--text-secondary)" }}>
                {viewingJournal.description}
              </p>
              <table className="erp-table">
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Account</th>
                    <th className="text-right">Debit (₹)</th>
                    <th className="text-right">Credit (₹)</th>
                  </tr>
                </thead>
                <tbody>
                  {viewingJournal.lines.map((l) => (
                    <tr key={l.id}>
                      <td className="num">{l.account_code}</td>
                      <td>{l.account_name}</td>
                      <td className="text-right num">{formatPrice(l.debit_amount)}</td>
                      <td className="text-right num">{formatPrice(l.credit_amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={() => setViewingJournal(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={Boolean(reverseTarget)}
        title={`Reverse Journal ${reverseTarget?.entry_number}?`}
        message="Posted journals are immutable. Reversing creates an offsetting reversal journal entry."
        confirmLabel="Post Reversal"
        confirmVariant="danger"
        requireReason
        reasonLabel="Reversal Reason"
        busy={reversing}
        onCancel={() => setReverseTarget(null)}
        onConfirm={handleReverseJournal}
      />

      {accModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h3>New Ledger Account</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setAccModal(false)}>
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleCreateAccount}>
              <div className="modal-body">
                <div className="form-grid-2">
                  <div className="field">
                    <label>Account Code *</label>
                    <input className="input num" value={accForm.code} onChange={(e) => setAccForm((f) => ({ ...f, code: e.target.value }))} required />
                  </div>
                  <div className="field">
                    <label>Account Type *</label>
                    <select className="select" value={accForm.account_type} onChange={(e) => setAccForm((f) => ({ ...f, account_type: e.target.value }))}>
                      <option value="ASSET">Asset</option>
                      <option value="LIABILITY">Liability</option>
                      <option value="EQUITY">Equity</option>
                      <option value="REVENUE">Revenue</option>
                      <option value="EXPENSE">Expense</option>
                    </select>
                  </div>
                </div>
                <div className="field">
                  <label>Account Name *</label>
                  <input className="input" value={accForm.name} onChange={(e) => setAccForm((f) => ({ ...f, name: e.target.value }))} required />
                </div>
                <div className="field">
                  <label>Description</label>
                  <input className="input" value={accForm.description} onChange={(e) => setAccForm((f) => ({ ...f, description: e.target.value }))} />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setAccModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Account</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {jeModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 540 }}>
            <div className="modal-header">
              <h3>Post Manual Journal Entry</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setJeModal(false)}>
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleCreateJournal}>
              <div className="modal-body">
                <div className="form-grid-2">
                  <div className="field">
                    <label>Date *</label>
                    <input type="date" className="input" value={jeForm.entry_date} onChange={(e) => setJeForm((f) => ({ ...f, entry_date: e.target.value }))} required />
                  </div>
                  <div className="field">
                    <label>Amount (₹) *</label>
                    <input type="number" step="0.01" min="0.01" className="input num" value={jeForm.amount} onChange={(e) => setJeForm((f) => ({ ...f, amount: e.target.value }))} required />
                  </div>
                </div>
                <div className="form-grid-2">
                  <div className="field">
                    <label>Debit Account *</label>
                    <select className="select" value={jeForm.debit_account_id} onChange={(e) => setJeForm((f) => ({ ...f, debit_account_id: e.target.value }))}>
                      {accounts.map((a) => (
                        <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
                      ))}
                    </select>
                  </div>
                  <div className="field">
                    <label>Credit Account *</label>
                    <select className="select" value={jeForm.credit_account_id} onChange={(e) => setJeForm((f) => ({ ...f, credit_account_id: e.target.value }))}>
                      {accounts.map((a) => (
                        <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="field">
                  <label>Description *</label>
                  <input className="input" value={jeForm.description} onChange={(e) => setJeForm((f) => ({ ...f, description: e.target.value }))} required />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setJeModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Post Journal</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {bankModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h3>Add Bank Account</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setBankModal(false)}><X size={16} /></button>
            </div>
            <form onSubmit={handleCreateBank}>
              <div className="modal-body">
                <div className="field">
                  <label>Account Label *</label>
                  <input className="input" value={bankForm.account_name} onChange={(e) => setBankForm((f) => ({ ...f, account_name: e.target.value }))} placeholder="e.g. SBI Current Account" required />
                </div>
                <div className="field">
                  <label>Bank Name *</label>
                  <input className="input" value={bankForm.bank_name} onChange={(e) => setBankForm((f) => ({ ...f, bank_name: e.target.value }))} placeholder="State Bank of India" required />
                </div>
                <div className="form-grid-2">
                  <div className="field">
                    <label>Last 4 / Masked No.</label>
                    <input className="input num" value={bankForm.masked_account_number} onChange={(e) => setBankForm((f) => ({ ...f, masked_account_number: e.target.value }))} placeholder="XXXX4321" />
                  </div>
                  <div className="field">
                    <label>IFSC</label>
                    <input className="input num" value={bankForm.ifsc_code} onChange={(e) => setBankForm((f) => ({ ...f, ifsc_code: e.target.value }))} placeholder="SBIN0001234" />
                  </div>
                  <div className="field">
                    <label>Opening Balance (₹)</label>
                    <input type="number" step="0.01" min="0" className="input num" value={bankForm.opening_balance} onChange={(e) => setBankForm((f) => ({ ...f, opening_balance: e.target.value }))} />
                  </div>
                  <div className="field">
                    <label>Opening Balance Date{Number(bankForm.opening_balance) > 0 ? " *" : ""}</label>
                    <input type="date" className="input" value={bankForm.opening_balance_date} onChange={(e) => setBankForm((f) => ({ ...f, opening_balance_date: e.target.value }))} required={Number(bankForm.opening_balance) > 0} />
                  </div>
                  <div className="field" style={{ gridColumn: "1 / -1" }}>
                    <label>Offset Ledger Account{Number(bankForm.opening_balance) > 0 ? " *" : ""}</label>
                    <select className="select" value={bankForm.opening_balance_offset_account_id} onChange={(e) => setBankForm((f) => ({ ...f, opening_balance_offset_account_id: e.target.value }))} required={Number(bankForm.opening_balance) > 0}>
                      <option value="">Select the verified opening balance offset</option>
                      {accounts.filter((account) => account.is_active).map((account) => (
                        <option key={account.id} value={account.id}>{account.code} — {account.name}</option>
                      ))}
                    </select>
                    <small className="form-hint">This opening entry uses the selected ledger account. Owner capital is not assumed.</small>
                  </div>
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setBankModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Bank Account</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {bankTxnModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h3>Record Bank Transaction</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setBankTxnModal(false)}><X size={16} /></button>
            </div>
            <form onSubmit={handleCreateBankTxn}>
              <div className="modal-body">
                <div className="form-grid-2">
                  <div className="field">
                    <label>Bank Account *</label>
                    <select className="select" value={bankTxnForm.bank_account_id} onChange={(e) => setBankTxnForm((f) => ({ ...f, bank_account_id: e.target.value }))}>
                      {bankAccounts.map((b) => <option key={b.id} value={b.id}>{b.account_name}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label>Type *</label>
                    <select className="select" value={bankTxnForm.transaction_type} onChange={(e) => setBankTxnForm((f) => ({ ...f, transaction_type: e.target.value }))}>
                      <option value="DEPOSIT">Deposit</option>
                      <option value="WITHDRAWAL">Withdrawal</option>
                      <option value="FEE">Bank Fee</option>
                    </select>
                  </div>
                </div>
                <div className="form-grid-2">
                  <div className="field">
                    <label>Date *</label>
                    <input type="date" className="input" value={bankTxnForm.transaction_date} onChange={(e) => setBankTxnForm((f) => ({ ...f, transaction_date: e.target.value }))} required />
                  </div>
                  <div className="field">
                    <label>Amount (₹) *</label>
                    <input type="number" step="0.01" min="0.01" className="input num" value={bankTxnForm.amount} onChange={(e) => setBankTxnForm((f) => ({ ...f, amount: e.target.value }))} required />
                  </div>
                </div>
                <div className="field">
                  <label>Counter GL Account *</label>
                  <select className="select" value={bankTxnForm.counter_account_id} onChange={(e) => setBankTxnForm((f) => ({ ...f, counter_account_id: e.target.value }))}>
                    {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label>Description *</label>
                  <input className="input" value={bankTxnForm.description} onChange={(e) => setBankTxnForm((f) => ({ ...f, description: e.target.value }))} required />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setBankTxnModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Record &amp; Post</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {pcModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 420 }}>
            <div className="modal-header">
              <h3>Add Petty Cash Fund</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setPcModal(false)}><X size={16} /></button>
            </div>
            <form onSubmit={handleCreateFund}>
              <div className="modal-body">
                <div className="field">
                  <label>Fund Name *</label>
                  <input className="input" value={pcForm.name} onChange={(e) => setPcForm((f) => ({ ...f, name: e.target.value }))} placeholder="Counter Petty Cash" required />
                </div>
                <div className="field">
                  <label>Float Limit (₹)</label>
                  <input type="number" step="0.01" min="0" className="input num" value={pcForm.float_limit} onChange={(e) => setPcForm((f) => ({ ...f, float_limit: e.target.value }))} />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setPcModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Create Fund</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {pcTxnModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-panel" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h3>Record Petty Cash Entry</h3>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setPcTxnModal(false)}><X size={16} /></button>
            </div>
            <form onSubmit={handleCreatePcTxn}>
              <div className="modal-body">
                <div className="form-grid-2">
                  <div className="field">
                    <label>Fund *</label>
                    <select className="select" value={pcTxnForm.fund_id} onChange={(e) => setPcTxnForm((f) => ({ ...f, fund_id: e.target.value }))}>
                      {funds.map((pf) => <option key={pf.id} value={pf.id}>{pf.name}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label>Type *</label>
                    <select className="select" value={pcTxnForm.transaction_type} onChange={(e) => setPcTxnForm((f) => ({ ...f, transaction_type: e.target.value }))}>
                      <option value="REPLENISHMENT">Replenishment</option>
                      <option value="DISBURSEMENT">Disbursement</option>
                    </select>
                  </div>
                </div>
                <div className="form-grid-2">
                  <div className="field">
                    <label>Date *</label>
                    <input type="date" className="input" value={pcTxnForm.transaction_date} onChange={(e) => setPcTxnForm((f) => ({ ...f, transaction_date: e.target.value }))} required />
                  </div>
                  <div className="field">
                    <label>Amount (₹) *</label>
                    <input type="number" step="0.01" min="0.01" className="input num" value={pcTxnForm.amount} onChange={(e) => setPcTxnForm((f) => ({ ...f, amount: e.target.value }))} required />
                  </div>
                </div>
                <div className="field">
                  <label>Counter GL Account *</label>
                  <select className="select" value={pcTxnForm.counter_account_id} onChange={(e) => setPcTxnForm((f) => ({ ...f, counter_account_id: e.target.value }))}>
                    {accounts.map((a) => <option key={a.id} value={a.id}>{a.code} — {a.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label>Description *</label>
                  <input className="input" value={pcTxnForm.description} onChange={(e) => setPcTxnForm((f) => ({ ...f, description: e.target.value }))} required />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setPcTxnModal(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Record &amp; Post</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
