import { useEffect, useState } from "react";
import LoginView from "./features/auth/LoginView";
import SettingsLocationsView from "./features/settings/SettingsLocationsView";
import { apiRequest } from "./lib/apiClient";

const APP_ENV = import.meta.env.VITE_APP_ENV || "development";

export default function App() {
  const [health, setHealth] = useState({ status: "checking", detail: null });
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
    <SettingsLocationsView
      accessToken={sessionState.accessToken}
      currentUser={sessionState.user}
      onLogout={handleLogout}
    />
  );
}
