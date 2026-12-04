import { useState } from "react";
import { apiRequest } from "../../lib/apiClient";

export default function LoginView({ health, appEnv, onLoginSuccess }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const data = await apiRequest("/api/v1/auth/login", {
        method: "POST",
        body: { username, password },
      });
      onLoginSuccess(data.access_token, data.user);
    } catch (err) {
      setError(err.message || "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-backdrop">
      <section className="login-shell">
        <div className="login-brand-panel">
          <p className="brand-tag">ADINATH AGRI SERVICES</p>
          <h1>Run your agri business with clarity.</h1>
          <p className="brand-copy">
            Centralized, auditable ERP for multi-location stock, batch
            traceability, billing, credit control, and financial discipline.
          </p>
          <ul className="brand-highlights">
            <li>Multi-location stock &amp; batch tracking</li>
            <li>Server-enforced RBAC &amp; idempotent operations</li>
            <li>Environment: {appEnv}</li>
          </ul>
          <div className="health-pill-row">
            <span className={`badge badge-${health.status}`}>
              {health.status === "online"
                ? `API & DB Connected (${health.detail?.environment})`
                : health.status === "checking"
                  ? "Checking API..."
                  : "Backend API Unavailable"}
            </span>
          </div>
        </div>

        <div className="login-form-panel">
          <p className="eyebrow">WELCOME BACK</p>
          <h2>Sign in to your workspace</h2>
          <p className="subtitle">
            Use your administrator or staff credentials to continue.
          </p>

          <form onSubmit={handleSubmit} className="stack-form">
            <label className="field">
              <span>Username</span>
              <input
                type="text"
                name="username"
                autoComplete="username"
                placeholder="Enter your username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            </label>

            <label className="field">
              <span>Password</span>
              <div className="password-row">
                <input
                  type={showPassword ? "text" : "password"}
                  name="password"
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>

            {error ? (
              <p className="error-banner" role="alert">
                {error}
              </p>
            ) : null}

            <button
              type="submit"
              className="btn-primary"
              disabled={submitting || !username.trim() || !password}
            >
              {submitting ? "Signing in..." : "Log In"}
            </button>
          </form>
        </div>
      </section>
    </main>
  );
}
