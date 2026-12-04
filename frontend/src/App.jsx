import { useEffect, useState } from "react";
import LoginView from "./features/auth/LoginView";
import CatalogView from "./features/catalog/CatalogView";
import InventoryView from "./features/inventory/InventoryView";
import PartiesView from "./features/parties/PartiesView";
import PurchasesView from "./features/purchases/PurchasesView";
import SettingsLocationsView from "./features/settings/SettingsLocationsView";
import { apiRequest } from "./lib/apiClient";

const APP_ENV = import.meta.env.VITE_APP_ENV || "development";

export default function App() {
  const [health, setHealth] = useState({ status: "checking", detail: null });
  const [activeTab, setActiveTab] = useState("settings");
  const [sessionState, setSessionState] = useState({
    checking: true,
    accessToken: null,
    user: null,
  });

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

    apiRequest("/api/v1/auth/refresh", { method: "POST" })
      .then((data) => {
        if (!cancelled) {
          setSessionState({
            checking: false,
            accessToken: data.access_token,
            user: data.user,
          });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSessionState({
            checking: false,
            accessToken: null,
            user: null,
          });
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  async function handleLogout() {
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
    } finally {
      setSessionState({ checking: false, accessToken: null, user: null });
    }
  }

  if (sessionState.checking) {
    return (
      <main className="app-shell">
        <section className="status-card">
          <p className="eyebrow">Adinath Agri Services</p>
          <h1>Loading Workspace...</h1>
        </section>
      </main>
    );
  }

  if (!sessionState.accessToken || !sessionState.user) {
    return (
      <LoginView
        health={health}
        appEnv={APP_ENV}
        onLoginSuccess={(accessToken, user) =>
          setSessionState({ checking: false, accessToken, user })
        }
      />
    );
  }

  return (
    <div className="workspace-page">
      <nav className="workspace-nav" aria-label="Workspace sections">
        <button
          type="button"
          className={`nav-tab ${activeTab === "settings" ? "nav-tab-active" : ""}`}
          onClick={() => setActiveTab("settings")}
        >
          Settings &amp; Locations
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "catalog" ? "nav-tab-active" : ""}`}
          onClick={() => setActiveTab("catalog")}
        >
          Catalog &amp; Units
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "inventory" ? "nav-tab-active" : ""}`}
          onClick={() => setActiveTab("inventory")}
        >
          Inventory &amp; Batches
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "parties" ? "nav-tab-active" : ""}`}
          onClick={() => setActiveTab("parties")}
        >
          Parties &amp; Ledgers
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "purchases" ? "nav-tab-active" : ""}`}
          onClick={() => setActiveTab("purchases")}
        >
          Purchases &amp; Returns
        </button>
      </nav>
      {activeTab === "settings" ? (
        <SettingsLocationsView
          accessToken={sessionState.accessToken}
          currentUser={sessionState.user}
          onLogout={handleLogout}
        />
      ) : activeTab === "catalog" ? (
        <main className="workspace-content">
          <div className="topbar-sub">
            <h1>Phase 1.1 — Catalog, Units &amp; Multi-Unit Pricing</h1>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleLogout}
            >
              Log Out
            </button>
          </div>
          <CatalogView
            accessToken={sessionState.accessToken}
            currentUser={sessionState.user}
          />
        </main>
      ) : activeTab === "inventory" ? (
        <main className="workspace-content">
          <div className="topbar-sub">
            <h1>Phase 1.2 — Inventory, Batches &amp; Transfers</h1>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleLogout}
            >
              Log Out
            </button>
          </div>
          <InventoryView
            accessToken={sessionState.accessToken}
            currentUser={sessionState.user}
          />
        </main>
      ) : activeTab === "parties" ? (
        <main className="workspace-content">
          <div className="topbar-sub">
            <h1>Phase 2.1 — Customers, Suppliers &amp; Ledgers</h1>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleLogout}
            >
              Log Out
            </button>
          </div>
          <PartiesView
            accessToken={sessionState.accessToken}
            currentUser={sessionState.user}
          />
        </main>
      ) : (
        <main className="workspace-content">
          <div className="topbar-sub">
            <h1>Phase 2.2 — Purchase Bills &amp; Supplier Returns</h1>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleLogout}
            >
              Log Out
            </button>
          </div>
          <PurchasesView
            accessToken={sessionState.accessToken}
            currentUser={sessionState.user}
          />
        </main>
      )}
    </div>
  );
}
