import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle, ArrowRight, Eye, EyeOff, LoaderCircle, Lock, User } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

export default function LoginPage() {
  const { isAuthenticated, login, setupInitialOwner } = useAuth();
  const navigate = useNavigate();

  const [checkingSetup, setCheckingSetup] = useState(true);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [mode, setMode] = useState("login");

  const [usernameOrEmail, setUsernameOrEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [setupForm, setSetupForm] = useState({
    username: "",
    email: "",
    full_name: "",
    phone: "",
    password: "",
  });

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [infoNote, setInfoNote] = useState("");

  useEffect(() => {
    try {
      if (sessionStorage.getItem("adinath_session_expired") === "1") {
        sessionStorage.removeItem("adinath_session_expired");
        setInfoNote("Your session expired. Sign in again to continue.");
      }
    } catch {
      // Session storage is optional; normal sign-in remains available.
    }
  }, []);

  useEffect(() => {
    if (isAuthenticated) {
      navigate("/", { replace: true });
    }
  }, [isAuthenticated, navigate]);

  useEffect(() => {
    let cancelled = false;
    apiRequest("/api/auth/setup-status", { auth: false, dedupe: true })
      .then((res) => {
        if (!cancelled) {
          const setupNeeded = Boolean(res?.needs_setup);
          setNeedsSetup(setupNeeded);
          if (setupNeeded) {
            setMode("setup");
          }
        }
      })
      .catch(() => {
        if (!cancelled) setNeedsSetup(false);
      })
      .finally(() => {
        if (!cancelled) setCheckingSetup(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleLoginSubmit(event) {
    event.preventDefault();
    setError("");
    setInfoNote("");
    setSubmitting(true);
    try {
      await login(usernameOrEmail, password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err.message || "Invalid username or password.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSetupSubmit(event) {
    event.preventDefault();
    setError("");
    setInfoNote("");
    setSubmitting(true);
    try {
      await setupInitialOwner({
        username: setupForm.username.trim(),
        email: setupForm.email.trim(),
        full_name: setupForm.full_name.trim(),
        phone: setupForm.phone.trim() || null,
        password: setupForm.password,
      });
      navigate("/", { replace: true });
    } catch (err) {
      setError(err.message || "Unable to create Owner account.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-split-card" aria-label="Adinath Agro sign in">
        <aside className="auth-logo-panel">
          <div className="auth-brand-topline">
            <span className="auth-brand-mark" aria-hidden="true" />
            BUSINESS MANAGEMENT
          </div>
          <div className="auth-logo-frame">
            <img
              src="/adinath-logo.webp"
              alt="Adinath Agro Service"
              className="auth-logo-img"
            />
          </div>
          <div className="auth-brand-copy">
            <p className="auth-brand-overline">ADINATH AGRO ERP</p>
            <h1>Business operations<br />in one workspace.</h1>
            <p className="auth-brand-description">
              A clear workspace for everyday sales, inventory and accounts.
            </p>
          </div>
          <div className="auth-brand-footer">
            <span><span className="auth-status-dot" aria-hidden="true" /> Daily operations</span>
            <span>Adinath Agro Service</span>
          </div>
        </aside>

        <div className="auth-form-panel">
          {checkingSetup ? (
            <div className="auth-loading" role="status">
              <LoaderCircle size={18} aria-hidden="true" />
              <span>Checking account setup...</span>
            </div>
          ) : mode === "setup" && needsSetup ? (
            <>
              <div className="auth-form-intro">
                <p className="auth-form-eyebrow">FIRST-TIME CONFIGURATION</p>
                <h2>Owner setup</h2>
                <p className="auth-subtitle">
                  Create the initial owner account for Adinath Agro Service.
                </p>
              </div>

              {error && (
                <div id="auth-error-message" className="auth-feedback auth-feedback-error" role="alert">
                  <AlertCircle size={17} aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}

              <form onSubmit={handleSetupSubmit} className="auth-form auth-setup-form">
                <div className="field">
                  <label htmlFor="setup-fullname">Full Name</label>
                  <input
                    id="setup-fullname"
                    className="input"
                    value={setupForm.full_name}
                    onChange={(e) =>
                      setSetupForm((p) => ({ ...p, full_name: e.target.value }))
                    }
                    placeholder="Enter full name"
                    required
                  />
                </div>

                <div className="form-grid-2">
                  <div className="field">
                    <label htmlFor="setup-username">Username</label>
                    <input
                      id="setup-username"
                      className="input"
                      value={setupForm.username}
                      onChange={(e) =>
                        setSetupForm((p) => ({ ...p, username: e.target.value }))
                      }
                      placeholder="Enter username"
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="setup-phone">Phone</label>
                    <input
                      id="setup-phone"
                      className="input"
                      value={setupForm.phone}
                      onChange={(e) =>
                        setSetupForm((p) => ({ ...p, phone: e.target.value }))
                      }
                      placeholder="+91..."
                    />
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="setup-email">Email</label>
                  <input
                    id="setup-email"
                    type="email"
                    className="input"
                    value={setupForm.email}
                    onChange={(e) =>
                      setSetupForm((p) => ({ ...p, email: e.target.value }))
                    }
                    placeholder="owner@adinathagro.com"
                    required
                  />
                </div>

                <div className="field">
                  <label htmlFor="setup-password">Password</label>
                  <input
                    id="setup-password"
                    type="password"
                    minLength={8}
                    className="input"
                    value={setupForm.password}
                    onChange={(e) =>
                      setSetupForm((p) => ({ ...p, password: e.target.value }))
                    }
                    placeholder="Minimum 8 characters"
                    required
                  />
                </div>

                <button
                  type="submit"
                  className="btn btn-primary auth-submit"
                  disabled={submitting}
                  aria-busy={submitting}
                >
                  {submitting ? (
                    <><LoaderCircle size={17} aria-hidden="true" /> Creating account...</>
                  ) : (
                    <>Create owner account <ArrowRight size={17} aria-hidden="true" /></>
                  )}
                </button>
              </form>

              <div className="auth-or-divider"><span>Already have an account?</span></div>
              <button
                type="button"
                className="btn btn-secondary auth-secondary-action"
                onClick={() => {
                  setError("");
                  setMode("login");
                }}
              >
                Sign In
              </button>
            </>
          ) : (
            <>
              <div className="auth-form-intro">
                <p className="auth-form-eyebrow">ADINATH AGRO SERVICE</p>
                <h2>Welcome back</h2>
                <p className="auth-subtitle">
                  Sign in to continue to your business workspace.
                </p>
              </div>

              {error && (
                <div id="auth-error-message" className="auth-feedback auth-feedback-error" role="alert">
                  <AlertCircle size={17} aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}

              {infoNote && (
                <div className="auth-feedback auth-feedback-note" role="status">
                  <span>{infoNote}</span>
                </div>
              )}

              <form onSubmit={handleLoginSubmit} className="auth-form">
                <div className="field">
                  <label htmlFor="login-username">Username or email</label>
                  <div className="input-icon-wrap">
                    <User size={17} className="input-icon-left" aria-hidden="true" />
                    <input
                      id="login-username"
                      className="input input-with-icon"
                      autoComplete="username"
                      aria-invalid={Boolean(error)}
                      aria-describedby={error ? "auth-error-message" : undefined}
                      value={usernameOrEmail}
                      onChange={(e) => setUsernameOrEmail(e.target.value)}
                      placeholder="Enter your username or email"
                      required
                    />
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="login-password">Password</label>
                  <div className="input-icon-wrap">
                    <Lock size={17} className="input-icon-left" aria-hidden="true" />
                    <input
                      id="login-password"
                      type={showPassword ? "text" : "password"}
                      className="input input-with-icon"
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter password"
                      aria-invalid={Boolean(error)}
                      aria-describedby={error ? "auth-error-message" : undefined}
                      required
                    />
                    <button
                      type="button"
                      className="auth-password-toggle"
                      onClick={() => setShowPassword((s) => !s)}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      aria-pressed={showPassword}
                    >
                      {showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
                    </button>
                  </div>
                </div>

                <div className="auth-form-utility">
                  <button
                    type="button"
                    className="auth-text-action"
                    onClick={() => setInfoNote("Password resets are managed by your Store Owner or Admin.")}
                  >
                    Forgot password?
                  </button>
                </div>

                <button type="submit" className="btn btn-primary auth-submit" disabled={submitting} aria-busy={submitting}>
                  {submitting ? (
                    <><LoaderCircle size={17} aria-hidden="true" /> Signing in...</>
                  ) : (
                    <>Sign in <ArrowRight size={17} aria-hidden="true" /></>
                  )}
                </button>
              </form>

              {needsSetup && (
                <>
                  <div className="auth-or-divider"><span>New to this system?</span></div>
                  <button
                    type="button"
                    className="btn btn-secondary auth-secondary-action"
                    onClick={() => {
                      setError("");
                      setMode("setup");
                    }}
                  >
                    Owner Setup
                  </button>
                </>
              )}
            </>
          )}
        </div>
      </section>
    </main>
  );
}
