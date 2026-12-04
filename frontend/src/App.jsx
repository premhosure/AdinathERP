import { useEffect, useState } from "react";
import { apiRequest } from "./lib/apiClient";

const APP_ENV = import.meta.env.VITE_APP_ENV || "development";

export default function App() {
  const [health, setHealth] = useState({ status: "checking", detail: null });

  useEffect(() => {
    let cancelled = false;

    apiRequest("/health")
      .then((data) => {
        if (!cancelled) {
          setHealth({ status: "online", detail: data });
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setHealth({ status: "offline", detail: error.message });
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="app-shell">
      <section className="status-card">
        <p className="eyebrow">Adinath Agri Services</p>
        <h1>ERP Platform Baseline</h1>
        <p className="subtitle">
          Phase 0 Sub-Milestone 0.1 — Frontend &amp; API workspace initialized.
        </p>

        <dl className="meta-grid">
          <div>
            <dt>Frontend Environment</dt>
            <dd>{APP_ENV}</dd>
          </div>
          <div>
            <dt>Backend API Health</dt>
            <dd className={`badge badge-${health.status}`}>
              {health.status === "online"
                ? `Connected (${health.detail?.environment})`
                : health.status === "checking"
                  ? "Checking..."
                  : "Backend not running"}
            </dd>
          </div>
        </dl>
      </section>
    </main>
  );
}
