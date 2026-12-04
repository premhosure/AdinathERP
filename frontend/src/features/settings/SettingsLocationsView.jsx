import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../../lib/apiClient";

const DOCUMENT_TYPES = [
  "SALES_INVOICE",
  "BILL_OF_SUPPLY",
  "CREDIT_NOTE",
  "DEBIT_NOTE",
  "PURCHASE_INVOICE",
  "PURCHASE_RETURN",
  "PAYMENT_RECEIPT",
  "PAYMENT_PAYOUT",
  "STOCK_TRANSFER",
];

export default function SettingsLocationsView({
  accessToken,
  currentUser,
  onLogout,
}) {
  const canWriteSettings =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("settings:write");
  const canReadSettings = currentUser.permissions?.includes("settings:read");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [businessForm, setBusinessForm] = useState({
    legal_name: "",
    trade_name: "",
    state_code: "",
    gstin: "",
    base_currency: "INR",
  });
  const [locations, setLocations] = useState([]);
  const [financialYears, setFinancialYears] = useState([]);
  const [sequences, setSequences] = useState([]);

  const [newLocation, setNewLocation] = useState({
    code: "",
    name: "",
    location_type: "SHOP",
    address: "",
    is_default: false,
  });

  const [newFy, setNewFy] = useState({
    code: "",
    start_date: "",
    end_date: "",
    is_active: false,
  });

  const [newSeq, setNewSeq] = useState({
    financial_year_id: "",
    location_id: "",
    document_type: "SALES_INVOICE",
    prefix: "AAS/26-27/",
    padding_length: 4,
  });

  const loadWorkspaceData = useCallback(async () => {
    if (!canReadSettings) {
      setLoading(false);
      return;
    }

    setLoading(true);
    setError("");
    try {
      const [bizResult, locList, fyList, seqList] = await Promise.all([
        apiRequest("/api/v1/settings/business", { accessToken }).catch(
          (err) => {
            if (err.status === 404) return null;
            throw err;
          }
        ),
        apiRequest("/api/v1/locations", { accessToken }),
        apiRequest("/api/v1/settings/financial-years", { accessToken }),
        apiRequest("/api/v1/settings/sequences", { accessToken }),
      ]);

      if (bizResult) {
        setBusinessForm({
          legal_name: bizResult.legal_name || "",
          trade_name: bizResult.trade_name || "",
          state_code: bizResult.state_code || "",
          gstin: bizResult.gstin || "",
          base_currency: bizResult.base_currency || "INR",
        });
      }
      setLocations(locList || []);
      setFinancialYears(fyList || []);
      setSequences(seqList || []);
      if (fyList && fyList.length > 0) {
        const active = fyList.find((item) => item.is_active) || fyList[0];
        setNewSeq((prev) => ({
          ...prev,
          financial_year_id: prev.financial_year_id || active.id,
        }));
      }
    } catch (err) {
      setError(err.message || "Failed to load settings and locations.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, canReadSettings]);

  useEffect(() => {
    loadWorkspaceData();
  }, [loadWorkspaceData]);

  async function handleSaveBusiness(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/settings/business", {
        method: "PUT",
        accessToken,
        body: {
          legal_name: businessForm.legal_name,
          trade_name: businessForm.trade_name,
          state_code: businessForm.state_code || null,
          gstin: businessForm.gstin || null,
          base_currency: businessForm.base_currency || "INR",
          settings_json: {},
        },
      });
      setNotice("Business profile saved.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateLocation(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/locations", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          code: newLocation.code,
          name: newLocation.name,
          location_type: newLocation.location_type,
          address: newLocation.address || null,
          is_default: newLocation.is_default,
          is_active: true,
        },
      });
      setNewLocation({
        code: "",
        name: "",
        location_type: "SHOP",
        address: "",
        is_default: false,
      });
      setNotice("Location created.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSetDefaultLocation(locationId) {
    setError("");
    setNotice("");
    try {
      await apiRequest(`/api/v1/locations/${locationId}`, {
        method: "PATCH",
        accessToken,
        body: { is_default: true, is_active: true },
      });
      setNotice("Default location updated.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateFy(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/settings/financial-years", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: newFy,
      });
      setNewFy({ code: "", start_date: "", end_date: "", is_active: false });
      setNotice("Financial year created.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleActivateFy(fyId) {
    setError("");
    setNotice("");
    try {
      await apiRequest(`/api/v1/settings/financial-years/${fyId}/activate`, {
        method: "POST",
        accessToken,
      });
      setNotice("Active financial year updated.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateSequence(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/settings/sequences", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          financial_year_id: newSeq.financial_year_id,
          location_id: newSeq.location_id || null,
          document_type: newSeq.document_type,
          prefix: newSeq.prefix,
          padding_length: Number(newSeq.padding_length),
        },
      });
      setNotice("Document sequence created.");
      await loadWorkspaceData();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="workspace-page">
      <header className="topbar">
        <div>
          <p className="eyebrow">Adinath Agri Services ERP</p>
          <h1>Phase 0 Foundation — Settings &amp; Locations</h1>
        </div>
        <div className="topbar-user">
          <div className="user-meta">
            <strong>{currentUser.full_name}</strong>
            <span>{currentUser.roles.join(", ")}</span>
          </div>
          <button type="button" className="btn-secondary" onClick={onLogout}>
            Log Out
          </button>
        </div>
      </header>

      <main className="workspace-content">
        {error ? (
          <p className="error-banner" role="alert">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="success-banner" role="status">
            {notice}
          </p>
        ) : null}

        {!canReadSettings ? (
          <section className="panel">
            <h2>Restricted Access</h2>
            <p className="subtitle">
              Your role ({currentUser.roles.join(", ")}) does not include{" "}
              <code>settings:read</code> permissions.
            </p>
          </section>
        ) : loading ? (
          <section className="panel">
            <p>Loading business settings and locations...</p>
          </section>
        ) : (
          <div className="panel-grid">
            <section className="panel">
              <h2>Business Profile</h2>
              <form onSubmit={handleSaveBusiness} className="stack-form">
                <label className="field">
                  <span>Legal Name</span>
                  <input
                    type="text"
                    value={businessForm.legal_name}
                    onChange={(e) =>
                      setBusinessForm((prev) => ({
                        ...prev,
                        legal_name: e.target.value,
                      }))
                    }
                    disabled={!canWriteSettings}
                    required
                  />
                </label>
                <label className="field">
                  <span>Trade Name</span>
                  <input
                    type="text"
                    value={businessForm.trade_name}
                    onChange={(e) =>
                      setBusinessForm((prev) => ({
                        ...prev,
                        trade_name: e.target.value,
                      }))
                    }
                    disabled={!canWriteSettings}
                    required
                  />
                </label>
                <div className="two-col">
                  <label className="field">
                    <span>State Code</span>
                    <input
                      type="text"
                      placeholder="e.g. 29"
                      value={businessForm.state_code}
                      onChange={(e) =>
                        setBusinessForm((prev) => ({
                          ...prev,
                          state_code: e.target.value,
                        }))
                      }
                      disabled={!canWriteSettings}
                    />
                  </label>
                  <label className="field">
                    <span>GSTIN (Optional)</span>
                    <input
                      type="text"
                      placeholder="15-char GSTIN"
                      value={businessForm.gstin}
                      onChange={(e) =>
                        setBusinessForm((prev) => ({
                          ...prev,
                          gstin: e.target.value,
                        }))
                      }
                      disabled={!canWriteSettings}
                    />
                  </label>
                </div>
                {canWriteSettings ? (
                  <button type="submit" className="btn-primary">
                    Save Business Profile
                  </button>
                ) : null}
              </form>
            </section>

            <section className="panel">
              <h2>Locations (Shops &amp; Godowns)</h2>
              <ul className="item-list">
                {locations.map((loc) => (
                  <li key={loc.id} className="item-row">
                    <div>
                      <strong>
                        {loc.code} — {loc.name}
                      </strong>
                      <div className="item-meta">
                        <span>{loc.location_type}</span>
                        {loc.is_default ? (
                          <span className="pill pill-green">Default</span>
                        ) : null}
                        <span
                          className={`pill ${loc.is_active ? "pill-green" : "pill-muted"}`}
                        >
                          {loc.is_active ? "Active" : "Inactive"}
                        </span>
                      </div>
                    </div>
                    {canWriteSettings && !loc.is_default ? (
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleSetDefaultLocation(loc.id)}
                      >
                        Set Default
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>

              {canWriteSettings ? (
                <form
                  onSubmit={handleCreateLocation}
                  className="stack-form divider-top"
                >
                  <h3>Add Location</h3>
                  <div className="two-col">
                    <label className="field">
                      <span>Location Code</span>
                      <input
                        type="text"
                        placeholder="e.g. GODOWN-1"
                        value={newLocation.code}
                        onChange={(e) =>
                          setNewLocation((prev) => ({
                            ...prev,
                            code: e.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                    <label className="field">
                      <span>Type</span>
                      <select
                        value={newLocation.location_type}
                        onChange={(e) =>
                          setNewLocation((prev) => ({
                            ...prev,
                            location_type: e.target.value,
                          }))
                        }
                      >
                        <option value="SHOP">SHOP</option>
                        <option value="GODOWN">GODOWN</option>
                        <option value="WAREHOUSE">WAREHOUSE</option>
                      </select>
                    </label>
                  </div>
                  <label className="field">
                    <span>Location Name</span>
                    <input
                      type="text"
                      placeholder="e.g. Main Fertilizer Godown"
                      value={newLocation.name}
                      onChange={(e) =>
                        setNewLocation((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <button type="submit" className="btn-primary">
                    Add Location
                  </button>
                </form>
              ) : null}
            </section>

            <section className="panel">
              <h2>Financial Years</h2>
              <ul className="item-list">
                {financialYears.map((fy) => (
                  <li key={fy.id} className="item-row">
                    <div>
                      <strong>{fy.code}</strong>
                      <div className="item-meta">
                        <span>
                          {fy.start_date} to {fy.end_date}
                        </span>
                        {fy.is_active ? (
                          <span className="pill pill-green">Active</span>
                        ) : null}
                        {fy.is_closed ? (
                          <span className="pill pill-muted">Closed</span>
                        ) : null}
                      </div>
                    </div>
                    {canWriteSettings && !fy.is_active && !fy.is_closed ? (
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleActivateFy(fy.id)}
                      >
                        Activate
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>

              {canWriteSettings ? (
                <form
                  onSubmit={handleCreateFy}
                  className="stack-form divider-top"
                >
                  <h3>Add Financial Year</h3>
                  <div className="three-col">
                    <label className="field">
                      <span>FY Code</span>
                      <input
                        type="text"
                        placeholder="2027-28"
                        value={newFy.code}
                        onChange={(e) =>
                          setNewFy((prev) => ({
                            ...prev,
                            code: e.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                    <label className="field">
                      <span>Start Date</span>
                      <input
                        type="date"
                        value={newFy.start_date}
                        onChange={(e) =>
                          setNewFy((prev) => ({
                            ...prev,
                            start_date: e.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                    <label className="field">
                      <span>End Date</span>
                      <input
                        type="date"
                        value={newFy.end_date}
                        onChange={(e) =>
                          setNewFy((prev) => ({
                            ...prev,
                            end_date: e.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                  </div>
                  <button type="submit" className="btn-primary">
                    Create Financial Year
                  </button>
                </form>
              ) : null}
            </section>

            <section className="panel">
              <h2>Document Sequences</h2>
              <ul className="item-list">
                {sequences.map((seq) => (
                  <li key={seq.id} className="item-row">
                    <div>
                      <strong>
                        {seq.document_type} ({seq.prefix}
                        {String(seq.current_number + 1).padStart(
                          seq.padding_length,
                          "0"
                        )}
                        )
                      </strong>
                      <div className="item-meta">
                        <span>Current: {seq.current_number}</span>
                        <span>
                          {seq.location_id ? "Per-Location" : "Business-Wide"}
                        </span>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>

              {canWriteSettings && financialYears.length > 0 ? (
                <form
                  onSubmit={handleCreateSequence}
                  className="stack-form divider-top"
                >
                  <h3>Configure Sequence</h3>
                  <div className="two-col">
                    <label className="field">
                      <span>Document Type</span>
                      <select
                        value={newSeq.document_type}
                        onChange={(e) =>
                          setNewSeq((prev) => ({
                            ...prev,
                            document_type: e.target.value,
                          }))
                        }
                      >
                        {DOCUMENT_TYPES.map((dt) => (
                          <option key={dt} value={dt}>
                            {dt}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field">
                      <span>Financial Year</span>
                      <select
                        value={newSeq.financial_year_id}
                        onChange={(e) =>
                          setNewSeq((prev) => ({
                            ...prev,
                            financial_year_id: e.target.value,
                          }))
                        }
                        required
                      >
                        {financialYears.map((fy) => (
                          <option key={fy.id} value={fy.id}>
                            {fy.code}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div className="two-col">
                    <label className="field">
                      <span>Prefix</span>
                      <input
                        type="text"
                        value={newSeq.prefix}
                        onChange={(e) =>
                          setNewSeq((prev) => ({
                            ...prev,
                            prefix: e.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                    <label className="field">
                      <span>Location Scope (Optional)</span>
                      <select
                        value={newSeq.location_id}
                        onChange={(e) =>
                          setNewSeq((prev) => ({
                            ...prev,
                            location_id: e.target.value,
                          }))
                        }
                      >
                        <option value="">Business-Wide</option>
                        {locations.map((loc) => (
                          <option key={loc.id} value={loc.id}>
                            {loc.code} — {loc.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <button type="submit" className="btn-primary">
                    Add Sequence
                  </button>
                </form>
              ) : null}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
