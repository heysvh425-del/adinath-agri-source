import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Bell,
  BarChart2,
  CalendarDays,
  Check,
  CheckCheck,
  ChevronDown,
  Clock3,
  CircleAlert,
  Coins,
  CreditCard,
  FileSpreadsheet,
  FileText,
  History,
  Home,
  LogOut,
  Menu,
  Package,
  RefreshCw,
  Settings,
  ShoppingCart,
  TriangleAlert,
  UserCircle2,
  X,
} from "lucide-react";
import { apiRequest } from "../api/client";
import SystemConnectionStatus from "./SystemConnectionStatus";
import { useAuth } from "../context/AuthContext";
import {
  buildHeaderNotifications,
  formatHeaderDate,
  formatHeaderNotificationTime,
  formatHeaderTime,
} from "../utils/headerNotifications";

const NAV_GROUPS = [
  {
    label: "Overview",
    items: [{ to: "/", label: "Dashboard", icon: Home, end: true }],
  },
  {
    label: "Operations",
    items: [
      { to: "/inventory", label: "Inventory", icon: Package },
      { to: "/purchase", label: "Purchase", icon: ShoppingCart },
      { to: "/billing", label: "Billing", icon: FileText },
      { to: "/expenses", label: "Expenses", icon: Coins },
    ],
  },
  {
    label: "Performance",
    items: [
      { to: "/insights", label: "Business Insights", icon: BarChart2 },
      { to: "/reports", label: "Reports", icon: FileSpreadsheet },
      { to: "/gst-reports", label: "GST Reports", icon: FileSpreadsheet },
    ],
  },
  {
    label: "Administration",
    items: [
      { to: "/audit-logs", label: "Audit Log", icon: History, permission: "audit_logs" },
      { to: "/settings", label: "Settings", icon: Settings },
      { to: "/financial-admin", label: "Periods & Backups", icon: CalendarDays, permission: "financial_year" },
    ],
  },
];

function loadReadNotifications(storageKey) {
  try {
    const stored = JSON.parse(window.localStorage.getItem(storageKey) || "[]");
    return new Set(Array.isArray(stored) ? stored : []);
  } catch {
    return new Set();
  }
}

function saveReadNotifications(storageKey, readIds) {
  try {
    window.localStorage.setItem(storageKey, JSON.stringify([...readIds].slice(-300)));
  } catch {
    // Keep the current in-memory read state if browser storage is unavailable.
  }
}

function canViewModule(user, module) {
  const roles = (user?.roles || []).map((role) => String(role).toLowerCase());
  return roles.includes("owner") || roles.includes("admin") ||
    (user?.permissions || []).includes(`${module}:view`);
}

function NotificationIcon({ kind }) {
  const Icon = kind === "expiry"
    ? TriangleAlert
    : kind === "payment"
      ? CreditCard
      : kind === "stock"
        ? Package
        : History;
  return <Icon size={16} strokeWidth={1.8} aria-hidden="true" />;
}

export default function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [notificationOpen, setNotificationOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [remoteDataChanged, setRemoteDataChanged] = useState(false);
  const [clockNow, setClockNow] = useState(() => new Date());
  const [notifications, setNotifications] = useState([]);
  const [notificationsLoading, setNotificationsLoading] = useState(true);
  const [notificationError, setNotificationError] = useState("");
  const [lastNotificationRefresh, setLastNotificationRefresh] = useState(null);
  const storageKey = `adinath_erp_header_notifications_read:${user?.id || "session"}`;
  const [readNotificationIds, setReadNotificationIds] = useState(() => new Set());
  const menuRef = useRef(null);
  const notificationMenuRef = useRef(null);
  const notificationButtonRef = useRef(null);
  const userButtonRef = useRef(null);
  const userMenuPanelRef = useRef(null);
  const mobileNavButtonRef = useRef(null);
  const mobileNavPanelRef = useRef(null);
  const mobileNavWasOpenRef = useRef(false);

  const loadNotifications = useCallback(async () => {
    setNotificationsLoading(true);
    setNotificationError("");

    const canViewInventory = canViewModule(user, "inventory_catalog");
    const canViewBilling = canViewModule(user, "billing");
    const requests = [
      apiRequest("/api/dashboard/summary", { dedupe: true }),
      canViewInventory
        ? apiRequest("/api/inventory/dashboard", { params: { expiry_days: 30 }, dedupe: true })
        : Promise.resolve(null),
      canViewBilling
        ? apiRequest("/api/billing/invoices", {
            params: { financial_status: "POSTED", payment_status: "UNPAID", page: 1, page_size: 8 },
            dedupe: true,
          })
        : Promise.resolve(null),
      canViewBilling
        ? apiRequest("/api/billing/invoices", {
            params: { financial_status: "POSTED", payment_status: "PARTIAL", page: 1, page_size: 8 },
            dedupe: true,
          })
        : Promise.resolve(null),
    ];

    const [summaryResult, inventoryResult, unpaidResult, partialResult] = await Promise.allSettled(requests);
    const summary = summaryResult.status === "fulfilled" ? summaryResult.value : null;
    const inventoryDashboard = inventoryResult.status === "fulfilled" ? inventoryResult.value : null;
    const unpaidInvoices = unpaidResult.status === "fulfilled" ? unpaidResult.value?.items || [] : [];
    const partialInvoices = partialResult.status === "fulfilled" ? partialResult.value?.items || [] : [];

    const hasAnySource = [summaryResult, inventoryResult, unpaidResult, partialResult].some(
      (result) => result.status === "fulfilled" && result.value !== null,
    );
    if (!hasAnySource) {
      setNotificationError("Business notifications could not be loaded.");
      setNotifications([]);
    } else {
      setNotifications(buildHeaderNotifications({
        summary,
        inventoryDashboard,
        unpaidInvoices,
        partialInvoices,
      }));
      setLastNotificationRefresh(new Date());
    }
    setNotificationsLoading(false);
  }, [user]);

  useEffect(() => {
    setReadNotificationIds(loadReadNotifications(storageKey));
  }, [storageKey]);

  useEffect(() => {
    const timer = window.setInterval(() => setClockNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    loadNotifications();
    const timer = window.setInterval(loadNotifications, 120000);
    return () => window.clearInterval(timer);
  }, [loadNotifications]);

  useEffect(() => {
    function handleOutsideClick(event) {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setMenuOpen(false);
      }
      if (notificationMenuRef.current && !notificationMenuRef.current.contains(event.target)) {
        setNotificationOpen(false);
      }
    }
    function handleEscape(event) {
      if (event.key === "Escape") {
        if (notificationOpen) notificationButtonRef.current?.focus();
        else if (menuOpen) userButtonRef.current?.focus();
        setMenuOpen(false);
        setNotificationOpen(false);
        setMobileNavOpen(false);
        if (document.querySelector(".erp-sidebar.mobile-open")) {
          mobileNavButtonRef.current?.focus();
        }
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [menuOpen, notificationOpen]);

  useEffect(() => {
    setMobileNavOpen(false);
    setMenuOpen(false);
    setNotificationOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const handleRemoteDataChange = () => setRemoteDataChanged(true);
    window.addEventListener("adinath:business-data-changed", handleRemoteDataChange);
    return () => window.removeEventListener("adinath:business-data-changed", handleRemoteDataChange);
  }, []);

  useEffect(() => {
    if (mobileNavOpen) {
      mobileNavPanelRef.current?.querySelector(".nav-item")?.focus();
      mobileNavWasOpenRef.current = true;
    } else if (mobileNavWasOpenRef.current) {
      mobileNavButtonRef.current?.focus();
      mobileNavWasOpenRef.current = false;
    }
  }, [mobileNavOpen]);

  useEffect(() => {
    if (!mobileNavOpen) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [mobileNavOpen]);

  async function handleLogout() {
    setMenuOpen(false);
    setNotificationOpen(false);
    await logout();
    navigate("/login", { replace: true });
  }

  function markNotificationRead(notificationId) {
    setReadNotificationIds((current) => {
      const next = new Set(current);
      next.add(notificationId);
      saveReadNotifications(storageKey, next);
      return next;
    });
  }

  function markAllNotificationsRead() {
    const next = new Set(readNotificationIds);
    notifications.forEach((notification) => next.add(notification.id));
    saveReadNotifications(storageKey, next);
    setReadNotificationIds(next);
  }

  function handleUserMenuKeyDown(event) {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const items = [...(userMenuPanelRef.current?.querySelectorAll('[role="menuitem"]') || [])];
    if (!items.length) return;
    event.preventDefault();
    const currentIndex = items.indexOf(document.activeElement);
    const nextIndex = event.key === "Home"
      ? 0
      : event.key === "End"
        ? items.length - 1
        : event.key === "ArrowDown"
          ? (currentIndex + 1) % items.length
          : (currentIndex <= 0 ? items.length : currentIndex) - 1;
    items[nextIndex]?.focus();
  }

  function handleMobileNavKeyDown(event) {
    if (!mobileNavOpen || event.key !== "Tab") return;
    const links = [...(mobileNavPanelRef.current?.querySelectorAll(".nav-item") || [])];
    if (!links.length) return;
    const firstLink = links[0];
    const lastLink = links[links.length - 1];
    const focusIsOutside = !mobileNavPanelRef.current?.contains(document.activeElement);
    if (event.shiftKey && (document.activeElement === firstLink || focusIsOutside)) {
      event.preventDefault();
      lastLink.focus();
    } else if (!event.shiftKey && (document.activeElement === lastLink || focusIsOutside)) {
      event.preventDefault();
      firstLink.focus();
    }
  }

  const primaryRole = user?.roles?.[0] || "staff";
  const unreadCount = notifications.reduce(
    (count, notification) => count + (readNotificationIds.has(notification.id) ? 0 : 1),
    0,
  );

  return (
    <div className="erp-shell">
      <header className="erp-topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="mobile-menu-toggle"
            ref={mobileNavButtonRef}
            aria-label={mobileNavOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-controls="erp-primary-navigation"
            aria-expanded={mobileNavOpen}
            onClick={() => {
              setMenuOpen(false);
              setNotificationOpen(false);
              setMobileNavOpen((open) => !open);
            }}
          >
            {mobileNavOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
          <div className="topbar-brand-lockup">
            <span className="topbar-logo-badge">
              <img src="/adinath-logo.webp" alt="" />
            </span>
            <span className="topbar-brand-copy">
              <span className="topbar-brand-name">ADINATH AGRO SERVICE</span>
              <span className="topbar-brand-sub">Agricultural Products Shop Management</span>
            </span>
          </div>
          <span className="topbar-divider topbar-brand-divider" aria-hidden="true" />
        </div>

        <div className="topbar-right">
          <SystemConnectionStatus />
          <div
            className="topbar-date-time"
            role="group"
            title="Asia/Kolkata"
            aria-label={`Current date and time in Asia/Kolkata: ${formatHeaderDate(clockNow)}, ${formatHeaderTime(clockNow)}`}
          >
            <span className="topbar-date-part">
              <CalendarDays size={15} strokeWidth={1.8} aria-hidden="true" />
              <time dateTime={clockNow.toISOString()}>{formatHeaderDate(clockNow)}</time>
            </span>
            <span className="topbar-date-time-separator" aria-hidden="true" />
            <span className="topbar-time-part">
              <Clock3 size={15} strokeWidth={1.8} aria-hidden="true" />
              <time dateTime={clockNow.toISOString()}>{formatHeaderTime(clockNow)}</time>
            </span>
          </div>

          <div className="notification-menu-wrap" ref={notificationMenuRef}>
            <button
              type="button"
              className="header-icon-button notification-trigger"
              ref={notificationButtonRef}
              onClick={() => {
                const opening = !notificationOpen;
                setMenuOpen(false);
                setMobileNavOpen(false);
                setNotificationOpen(opening);
                if (opening) loadNotifications();
              }}
              aria-label={unreadCount ? `Notifications, ${unreadCount} unread` : "Notifications"}
              aria-expanded={notificationOpen}
              aria-controls="header-notifications-panel"
              aria-haspopup="dialog"
              title="Notifications"
            >
              <Bell size={18} strokeWidth={1.8} aria-hidden="true" />
              {unreadCount > 0 && (
                <span className="notification-count" aria-hidden="true">
                  {unreadCount > 99 ? "99+" : unreadCount}
                </span>
              )}
            </button>

            {notificationOpen && (
              <section
                id="header-notifications-panel"
                className="notifications-dropdown"
                role="dialog"
                aria-modal="false"
                aria-label="Business notifications"
              >
                <div className="notifications-panel-header">
                  <div>
                    <h2>Notifications</h2>
                    <p>{unreadCount ? `${unreadCount} unread` : "Business updates"}</p>
                  </div>
                  <div className="notifications-panel-actions">
                    <button
                      type="button"
                      className="notification-utility-button"
                      onClick={loadNotifications}
                      aria-label="Refresh notifications"
                      title="Refresh"
                    >
                      <RefreshCw size={15} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="notification-mark-all"
                      onClick={markAllNotificationsRead}
                      disabled={unreadCount === 0}
                    >
                      <CheckCheck size={14} aria-hidden="true" />
                      Mark all read
                    </button>
                  </div>
                </div>

                {notificationError && notifications.length === 0 ? (
                  <div className="notifications-state notifications-error" role="status">
                    <CircleAlert size={18} aria-hidden="true" />
                    <span>{notificationError}</span>
                    <button type="button" onClick={loadNotifications}>Try again</button>
                  </div>
                ) : notificationsLoading && notifications.length === 0 ? (
                  <div className="notifications-state" role="status">Loading business updates…</div>
                ) : notifications.length === 0 ? (
                  <div className="notifications-state notifications-empty">
                    <Bell size={20} strokeWidth={1.7} aria-hidden="true" />
                    <strong>You're all caught up</strong>
                    <span>No current business alerts or recent updates.</span>
                  </div>
                ) : (
                  <ul className="notifications-list">
                    {notifications.map((notification) => {
                      const isRead = readNotificationIds.has(notification.id);
                      const content = (
                        <>
                          <span className={`notification-icon notification-icon-${notification.priority}`}>
                            <NotificationIcon kind={notification.kind} />
                          </span>
                          <span className="notification-copy">
                            <strong>{notification.title}</strong>
                            <span>{notification.message}</span>
                            <small>{notification.meta || formatHeaderNotificationTime(notification.createdAt)}</small>
                          </span>
                        </>
                      );
                      return (
                        <li className={`notification-item${isRead ? " is-read" : " is-unread"}`} key={notification.id}>
                          {notification.to ? (
                            <Link
                              className="notification-item-link"
                              to={notification.to}
                              onClick={() => {
                                markNotificationRead(notification.id);
                                setNotificationOpen(false);
                              }}
                            >
                              {content}
                            </Link>
                          ) : (
                            <div className="notification-item-link">{content}</div>
                          )}
                          {!isRead && (
                            <button
                              type="button"
                              className="notification-mark-one"
                              onClick={() => markNotificationRead(notification.id)}
                              aria-label={`Mark as read: ${notification.title}`}
                              title="Mark as read"
                            >
                              <Check size={15} aria-hidden="true" />
                            </button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
                <div className="notifications-panel-footer">
                  {lastNotificationRefresh
                    ? `Updated ${formatHeaderNotificationTime(lastNotificationRefresh)}`
                    : "Live business data"}
                </div>
              </section>
            )}
          </div>

          <div className="user-menu-wrap" ref={menuRef}>
            <button
              type="button"
              className="user-menu-btn"
              ref={userButtonRef}
              onClick={() => {
                setMobileNavOpen(false);
                setNotificationOpen(false);
                setMenuOpen((open) => !open);
              }}
              aria-expanded={menuOpen}
              aria-controls="user-menu-panel"
              aria-haspopup="menu"
            >
              <UserCircle2 size={19} aria-hidden="true" />
              <span className="topbar-profile-name">{user?.full_name || "User"}</span>
              <span className="topbar-role-pill">{primaryRole}</span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>

            {menuOpen && (
              <div
                id="user-menu-panel"
                className="user-menu-dropdown"
                ref={userMenuPanelRef}
                role="menu"
                aria-label="User menu"
                onKeyDown={handleUserMenuKeyDown}
              >
                <div className="user-menu-meta">
                  <div className="user-menu-name">{user?.full_name || user?.username || "User"}</div>
                  <div className="user-menu-username">{user?.username}</div>
                  <div className="user-menu-role">{primaryRole}</div>
                </div>
                <Link
                  to="/settings"
                  className="user-menu-item user-menu-item-settings"
                  role="menuitem"
                  onClick={() => setMenuOpen(false)}
                >
                  <Settings size={15} aria-hidden="true" />
                  Settings
                </Link>
                <button
                  type="button"
                  className="user-menu-item"
                  role="menuitem"
                  onClick={handleLogout}
                >
                  <LogOut size={15} aria-hidden="true" />
                  Sign out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {remoteDataChanged && (
        <div className="remote-sync-notice" role="status" aria-live="polite">
          <span>Business records have changed on the central ERP.</span>
          <small>Save or discard any open edits before refreshing this view.</small>
          <button type="button" onClick={() => window.location.reload()}>Refresh view</button>
          <button
            type="button"
            className="remote-sync-dismiss"
            aria-label="Dismiss business data update notice"
            onClick={() => setRemoteDataChanged(false)}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="erp-body">
        {mobileNavOpen && (
          <button
            type="button"
            className="mobile-nav-scrim"
            aria-label="Close navigation menu"
            onClick={() => {
              setMobileNavOpen(false);
              mobileNavButtonRef.current?.focus();
            }}
          />
        )}

        <aside
          id="erp-primary-navigation"
          ref={mobileNavPanelRef}
          className={`erp-sidebar${mobileNavOpen ? " mobile-open" : ""}`}
          role="navigation"
          aria-label="Primary navigation"
          onKeyDown={handleMobileNavKeyDown}
        >
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-section-label">{group.label}</div>
              {group.items.filter((item) => !item.permission || canViewModule(user, item.permission)).map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={Boolean(item.end)}
                    onClick={() => setMobileNavOpen(false)}
                    className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
                  >
                    <Icon size={17} aria-hidden="true" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </div>
          ))}
        </aside>

        <main className="erp-main">
          <Suspense fallback={<div className="route-loading route-loading-inline" role="status" aria-live="polite">Opening workspace…</div>}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}
