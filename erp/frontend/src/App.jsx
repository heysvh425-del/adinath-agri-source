import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "./components/AppLayout";
import { AuthProvider, useAuth } from "./context/AuthContext";

const BillingPage = lazy(() => import("./pages/BillingPage"));
const AuditLogPage = lazy(() => import("./pages/AuditLogPage"));
const BusinessInsightsPage = lazy(() => import("./pages/BusinessInsightsPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const ExpensesPage = lazy(() => import("./pages/ExpensesPage"));
const FinancialAdminPage = lazy(() => import("./pages/FinancialAdminPage"));
const InventoryPage = lazy(() => import("./pages/InventoryPage"));
const GstReportsPage = lazy(() => import("./pages/GstReportsPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const PurchasePage = lazy(() => import("./pages/PurchasePage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

function RouteLoadingFallback() {
  return (
    <div className="route-loading" role="status" aria-live="polite">
      Opening workspace…
    </div>
  );
}

function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();
  if (loading) {
    return (
      <div className="empty-state" style={{ paddingTop: 120 }}>
        Loading Adinath Agro Service...
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route
            path="/login"
            element={
              <Suspense fallback={<RouteLoadingFallback />}>
                <LoginPage />
              </Suspense>
            }
          />
          <Route
            element={
              <ProtectedRoute>
                <AppLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/" element={<DashboardPage />} />
            <Route path="/inventory" element={<InventoryPage />} />
            <Route path="/purchase" element={<PurchasePage />} />
            <Route path="/billing" element={<BillingPage />} />
            <Route path="/expenses" element={<ExpensesPage />} />
            <Route path="/insights" element={<BusinessInsightsPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/gst-reports" element={<GstReportsPage />} />
            <Route path="/financial-admin" element={<FinancialAdminPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/audit-logs" element={<AuditLogPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
