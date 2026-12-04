import { useCallback, useEffect, useMemo, useState } from "react";
import { apiRequest } from "../../lib/apiClient";

const STOCK_STATUSES = ["SELLABLE", "QUARANTINE", "DAMAGED", "EXPIRED"];
const ADJUSTMENT_TYPES = [
  "OPENING_STOCK",
  "PURCHASE_IN",
  "ADJUSTMENT_IN",
  "ADJUSTMENT_OUT",
  "EXPIRED_WRITE_OFF",
  "DAMAGED_WRITE_OFF",
];

export default function InventoryView({ accessToken, currentUser }) {
  const canReadInventory = currentUser.permissions?.includes("inventory:read");
  const canWriteInventory =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("inventory:write");
  const canAdjustInventory =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("inventory:adjust");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [locations, setLocations] = useState([]);
  const [products, setProducts] = useState([]);
  const [units, setUnits] = useState([]);
  const [batches, setBatches] = useState([]);
  const [balances, setBalances] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [reconciliation, setReconciliation] = useState(null);

  const [batchForm, setBatchForm] = useState({
    product_id: "",
    batch_number: "",
    mfg_date: "",
    expiry_date: "",
    purchase_cost_per_base_unit: "0.0000",
    mrp: "",
  });

  const [adjustForm, setAdjustForm] = useState({
    location_id: "",
    product_id: "",
    batch_id: "",
    stock_status: "SELLABLE",
    adjustment_type: "OPENING_STOCK",
    unit_id: "",
    quantity: "",
    reason: "",
  });

  const [statusForm, setStatusForm] = useState({
    location_id: "",
    product_id: "",
    batch_id: "",
    from_status: "SELLABLE",
    to_status: "QUARANTINE",
    unit_id: "",
    quantity: "",
    reason: "",
  });

  const [transferForm, setTransferForm] = useState({
    from_location_id: "",
    to_location_id: "",
    product_id: "",
    batch_id: "",
    stock_status: "SELLABLE",
    unit_id: "",
    quantity: "",
    auto_receive: true,
    notes: "",
  });

  const locationMap = useMemo(
    () => Object.fromEntries(locations.map((loc) => [loc.id, loc])),
    [locations]
  );
  const productMap = useMemo(
    () => Object.fromEntries(products.map((prod) => [prod.id, prod])),
    [products]
  );
  const batchMap = useMemo(
    () => Object.fromEntries(batches.map((batch) => [batch.id, batch])),
    [batches]
  );
  const unitMap = useMemo(
    () => Object.fromEntries(units.map((unit) => [unit.id, unit])),
    [units]
  );

  const loadInventory = useCallback(async () => {
    if (!canReadInventory) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [
        locList,
        prodList,
        unitList,
        batchList,
        balanceList,
        alertList,
        transferList,
        reconReport,
      ] = await Promise.all([
        apiRequest("/api/v1/locations", { accessToken }),
        apiRequest("/api/v1/catalog/products", { accessToken }),
        apiRequest("/api/v1/catalog/units", { accessToken }),
        apiRequest("/api/v1/inventory/batches", { accessToken }),
        apiRequest("/api/v1/inventory/balances", { accessToken }),
        apiRequest("/api/v1/inventory/alerts/near-expiry", { accessToken }),
        apiRequest("/api/v1/inventory/transfers", { accessToken }),
        apiRequest("/api/v1/inventory/reconciliation", { accessToken }),
      ]);

      setLocations(locList || []);
      setProducts(prodList || []);
      setUnits(unitList || []);
      setBatches(batchList || []);
      setBalances(balanceList || []);
      setAlerts(alertList || []);
      setTransfers(transferList || []);
      setReconciliation(reconReport || null);

      const firstLoc = locList?.[0]?.id || "";
      const secondLoc = locList?.[1]?.id || firstLoc;
      const firstProd = prodList?.[0]?.id || "";
      const firstUnit = prodList?.[0]?.base_unit_id || unitList?.[0]?.id || "";

      setBatchForm((prev) => ({
        ...prev,
        product_id: prev.product_id || firstProd,
      }));
      setAdjustForm((prev) => ({
        ...prev,
        location_id: prev.location_id || firstLoc,
        product_id: prev.product_id || firstProd,
        unit_id: prev.unit_id || firstUnit,
      }));
      setStatusForm((prev) => ({
        ...prev,
        location_id: prev.location_id || firstLoc,
        product_id: prev.product_id || firstProd,
        unit_id: prev.unit_id || firstUnit,
      }));
      setTransferForm((prev) => ({
        ...prev,
        from_location_id: prev.from_location_id || firstLoc,
        to_location_id: prev.to_location_id || secondLoc,
        product_id: prev.product_id || firstProd,
        unit_id: prev.unit_id || firstUnit,
      }));
    } catch (err) {
      setError(err.message || "Failed to load inventory workspace.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, canReadInventory]);

  useEffect(() => {
    loadInventory();
  }, [loadInventory]);

  async function handleCreateBatch(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/inventory/batches", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          product_id: batchForm.product_id,
          batch_number: batchForm.batch_number,
          mfg_date: batchForm.mfg_date || null,
          expiry_date: batchForm.expiry_date || null,
          purchase_cost_per_base_unit:
            batchForm.purchase_cost_per_base_unit || "0.0000",
          mrp: batchForm.mrp || null,
        },
      });
      setBatchForm((prev) => ({
        ...prev,
        batch_number: "",
        mfg_date: "",
        expiry_date: "",
        mrp: "",
      }));
      setNotice("Batch registered successfully.");
      await loadInventory();
    } catch (err) {
      setError(err.message || "Failed to create batch.");
    }
  }

  async function handleRecordAdjustment(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/inventory/adjustments", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          location_id: adjustForm.location_id,
          product_id: adjustForm.product_id,
          batch_id: adjustForm.batch_id || null,
          stock_status: adjustForm.stock_status,
          adjustment_type: adjustForm.adjustment_type,
          unit_id: adjustForm.unit_id,
          quantity: adjustForm.quantity,
          reason: adjustForm.reason,
        },
      });
      setAdjustForm((prev) => ({ ...prev, quantity: "", reason: "" }));
      setNotice("Stock adjustment recorded cleanly.");
      await loadInventory();
    } catch (err) {
      setError(err.message || "Failed to record adjustment.");
    }
  }

  async function handleStatusTransfer(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/inventory/status-transfers", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          location_id: statusForm.location_id,
          product_id: statusForm.product_id,
          batch_id: statusForm.batch_id || null,
          from_status: statusForm.from_status,
          to_status: statusForm.to_status,
          unit_id: statusForm.unit_id,
          quantity: statusForm.quantity,
          reason: statusForm.reason,
        },
      });
      setStatusForm((prev) => ({ ...prev, quantity: "", reason: "" }));
      setNotice("Stock status transfer completed.");
      await loadInventory();
    } catch (err) {
      setError(err.message || "Failed to transfer stock status.");
    }
  }

  async function handleCreateTransfer(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/inventory/transfers", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          from_location_id: transferForm.from_location_id,
          to_location_id: transferForm.to_location_id,
          auto_receive: transferForm.auto_receive,
          notes: transferForm.notes || null,
          items: [
            {
              product_id: transferForm.product_id,
              batch_id: transferForm.batch_id || null,
              stock_status: transferForm.stock_status,
              unit_id: transferForm.unit_id,
              quantity: transferForm.quantity,
            },
          ],
        },
      });
      setTransferForm((prev) => ({ ...prev, quantity: "", notes: "" }));
      setNotice("Inter-location stock transfer posted.");
      await loadInventory();
    } catch (err) {
      setError(err.message || "Failed to post stock transfer.");
    }
  }

  async function handleReceiveTransfer(transferId) {
    setError("");
    setNotice("");
    try {
      await apiRequest(`/api/v1/inventory/transfers/${transferId}/receive`, {
        method: "POST",
        accessToken,
      });
      setNotice("In-transit stock transfer received at destination.");
      await loadInventory();
    } catch (err) {
      setError(err.message || "Failed to receive stock transfer.");
    }
  }

  if (!canReadInventory) {
    return (
      <main className="dashboard-page">
        <section className="panel">
          <div className="alert alert-error">
            Your role does not have permission to view inventory balances.
          </div>
        </section>
      </main>
    );
  }

  return (
    <main className="dashboard-page">
      <div className="topbar topbar-sub">
        <div>
          <p className="eyebrow">Inventory &amp; Batches — Phase 1.2</p>
          <h1>Batches, Stock Balances &amp; Near-Expiry Control</h1>
        </div>
        <div className="topbar-actions">
          {reconciliation ? (
            <span className="badge">
              {reconciliation.is_reconciled
                ? "Stock Ledger Reconciled"
                : `Mismatches: ${reconciliation.balance_mismatches}`}
            </span>
          ) : null}
        </div>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}
      {notice ? <div className="alert alert-success">{notice}</div> : null}

      {loading ? (
        <section className="panel">
          Loading batches and stock balances...
        </section>
      ) : (
        <div className="panel-grid">
          <section className="panel">
            <h2>Near-Expiry &amp; Expired Alerts ({alerts.length})</h2>
            <p className="panel-sub">
              Batches expiring within 90 days or already expired (Q4 sales
              blocked automatically).
            </p>
            <ul className="item-list">
              {alerts.length === 0 ? (
                <li className="item-row">
                  <span>No batches expiring within 90 days.</span>
                </li>
              ) : (
                alerts.map((alert) => (
                  <li
                    key={`${alert.location_id}-${alert.batch_id}-${alert.stock_status}`}
                    className="item-row"
                  >
                    <div>
                      <strong>
                        {alert.sku} · {alert.batch_number}
                      </strong>
                      <div className="item-meta">
                        <span>{alert.location_code}</span>
                        <span>Status: {alert.stock_status}</span>
                        <span>Expiry: {alert.expiry_date}</span>
                        <span>Qty: {alert.quantity_on_hand}</span>
                      </div>
                    </div>
                    <span className="badge">{alert.alert_bucket}</span>
                  </li>
                ))
              )}
            </ul>
          </section>

          <section className="panel">
            <h2>Current Batch Balances ({balances.length})</h2>
            <ul className="item-list">
              {balances.map((bal) => {
                const prod = productMap[bal.product_id];
                const loc = locationMap[bal.location_id];
                const batch = bal.batch_id ? batchMap[bal.batch_id] : null;
                const baseUnit = prod ? unitMap[prod.base_unit_id] : null;
                return (
                  <li key={bal.id} className="item-row">
                    <div>
                      <strong>
                        {prod?.sku || bal.product_id} —{" "}
                        {loc?.code || bal.location_id}
                      </strong>
                      <div className="item-meta">
                        <span>
                          Batch: {batch ? batch.batch_number : "Unbatched"}
                        </span>
                        <span>Status: {bal.stock_status}</span>
                      </div>
                    </div>
                    <span className="badge">
                      {bal.quantity_on_hand} {baseUnit?.code || "BASE"}
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>

          <section className="panel">
            <h2>Product Batches ({batches.length})</h2>
            <ul className="item-list">
              {batches.map((batch) => {
                const prod = productMap[batch.product_id];
                return (
                  <li key={batch.id} className="item-row">
                    <div>
                      <strong>
                        {prod?.sku || batch.product_id} · {batch.batch_number}
                      </strong>
                      <div className="item-meta">
                        <span>Exp: {batch.expiry_date || "None"}</span>
                        <span>
                          Cost/base: ₹{batch.purchase_cost_per_base_unit}
                        </span>
                        {batch.mrp ? <span>MRP: ₹{batch.mrp}</span> : null}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>

            {canWriteInventory ? (
              <form
                onSubmit={handleCreateBatch}
                className="stack-form divider-top"
              >
                <h3>Register Batch</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Product</span>
                    <select
                      value={batchForm.product_id}
                      onChange={(e) =>
                        setBatchForm((prev) => ({
                          ...prev,
                          product_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku} — {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Batch Number</span>
                    <input
                      type="text"
                      placeholder="B-2026-01"
                      value={batchForm.batch_number}
                      onChange={(e) =>
                        setBatchForm((prev) => ({
                          ...prev,
                          batch_number: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Expiry Date</span>
                    <input
                      type="date"
                      value={batchForm.expiry_date}
                      onChange={(e) =>
                        setBatchForm((prev) => ({
                          ...prev,
                          expiry_date: e.target.value,
                        }))
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Cost / Base Unit</span>
                    <input
                      type="number"
                      step="0.0001"
                      value={batchForm.purchase_cost_per_base_unit}
                      onChange={(e) =>
                        setBatchForm((prev) => ({
                          ...prev,
                          purchase_cost_per_base_unit: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Register Batch
                </button>
              </form>
            ) : null}
          </section>

          {canAdjustInventory ? (
            <section className="panel">
              <h2>Stock Adjustment &amp; Write-Off</h2>
              <form onSubmit={handleRecordAdjustment} className="stack-form">
                <div className="two-col">
                  <label className="field">
                    <span>Location</span>
                    <select
                      value={adjustForm.location_id}
                      onChange={(e) =>
                        setAdjustForm((prev) => ({
                          ...prev,
                          location_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.code} — {loc.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Adjustment Type</span>
                    <select
                      value={adjustForm.adjustment_type}
                      onChange={(e) =>
                        setAdjustForm((prev) => ({
                          ...prev,
                          adjustment_type: e.target.value,
                        }))
                      }
                    >
                      {ADJUSTMENT_TYPES.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Product</span>
                    <select
                      value={adjustForm.product_id}
                      onChange={(e) =>
                        setAdjustForm((prev) => ({
                          ...prev,
                          product_id: e.target.value,
                          batch_id: "",
                        }))
                      }
                      required
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku} — {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Batch (if tracked)</span>
                    <select
                      value={adjustForm.batch_id}
                      onChange={(e) =>
                        setAdjustForm((prev) => ({
                          ...prev,
                          batch_id: e.target.value,
                        }))
                      }
                    >
                      <option value="">None / Unbatched</option>
                      {batches
                        .filter((b) => b.product_id === adjustForm.product_id)
                        .map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.batch_number}
                          </option>
                        ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Stock Status</span>
                    <select
                      value={adjustForm.stock_status}
                      onChange={(e) =>
                        setAdjustForm((prev) => ({
                          ...prev,
                          stock_status: e.target.value,
                        }))
                      }
                    >
                      {STOCK_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Unit &amp; Quantity</span>
                    <div className="two-col">
                      <select
                        value={adjustForm.unit_id}
                        onChange={(e) =>
                          setAdjustForm((prev) => ({
                            ...prev,
                            unit_id: e.target.value,
                          }))
                        }
                        required
                      >
                        {units.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.code}
                          </option>
                        ))}
                      </select>
                      <input
                        type="number"
                        step="0.0001"
                        placeholder="Qty"
                        value={adjustForm.quantity}
                        onChange={(e) =>
                          setAdjustForm((prev) => ({
                            ...prev,
                            quantity: e.target.value,
                          }))
                        }
                        required
                      />
                    </div>
                  </label>
                </div>
                <label className="field">
                  <span>Reason</span>
                  <input
                    type="text"
                    placeholder="Opening stock count"
                    value={adjustForm.reason}
                    onChange={(e) =>
                      setAdjustForm((prev) => ({
                        ...prev,
                        reason: e.target.value,
                      }))
                    }
                    required
                  />
                </label>
                <button type="submit" className="btn-primary">
                  Post Stock Adjustment
                </button>
              </form>
            </section>
          ) : null}

          {canWriteInventory ? (
            <section className="panel">
              <h2>Status Transfer &amp; Location Shift</h2>
              <form onSubmit={handleStatusTransfer} className="stack-form">
                <h3>Status Transfer (Quarantine / Damaged / Expired)</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Location</span>
                    <select
                      value={statusForm.location_id}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          location_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.code}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Product</span>
                    <select
                      value={statusForm.product_id}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          product_id: e.target.value,
                          batch_id: "",
                        }))
                      }
                      required
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Batch (if tracked)</span>
                    <select
                      value={statusForm.batch_id}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          batch_id: e.target.value,
                        }))
                      }
                    >
                      <option value="">None / Unbatched</option>
                      {batches
                        .filter((b) => b.product_id === statusForm.product_id)
                        .map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.batch_number}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Unit</span>
                    <select
                      value={statusForm.unit_id}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          unit_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {units.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.code}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>From Status</span>
                    <select
                      value={statusForm.from_status}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          from_status: e.target.value,
                        }))
                      }
                    >
                      {STOCK_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>To Status</span>
                    <select
                      value={statusForm.to_status}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          to_status: e.target.value,
                        }))
                      }
                    >
                      {STOCK_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Quantity</span>
                    <input
                      type="number"
                      step="0.0001"
                      value={statusForm.quantity}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          quantity: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Status Reason</span>
                    <input
                      type="text"
                      placeholder="Damaged in transit"
                      value={statusForm.reason}
                      onChange={(e) =>
                        setStatusForm((prev) => ({
                          ...prev,
                          reason: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-secondary">
                  Transfer Status
                </button>
              </form>

              <form
                onSubmit={handleCreateTransfer}
                className="stack-form divider-top"
              >
                <h3>Inter-Location Transfer</h3>
                <div className="two-col">
                  <label className="field">
                    <span>From Location</span>
                    <select
                      value={transferForm.from_location_id}
                      onChange={(e) =>
                        setTransferForm((prev) => ({
                          ...prev,
                          from_location_id: e.target.value,
                        }))
                      }
                    >
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.code}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>To Location</span>
                    <select
                      value={transferForm.to_location_id}
                      onChange={(e) =>
                        setTransferForm((prev) => ({
                          ...prev,
                          to_location_id: e.target.value,
                        }))
                      }
                    >
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.code}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Product</span>
                    <select
                      value={transferForm.product_id}
                      onChange={(e) =>
                        setTransferForm((prev) => ({
                          ...prev,
                          product_id: e.target.value,
                          batch_id: "",
                        }))
                      }
                      required
                    >
                      {products.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Batch (if tracked)</span>
                    <select
                      value={transferForm.batch_id}
                      onChange={(e) =>
                        setTransferForm((prev) => ({
                          ...prev,
                          batch_id: e.target.value,
                        }))
                      }
                    >
                      <option value="">None / Unbatched</option>
                      {batches
                        .filter((b) => b.product_id === transferForm.product_id)
                        .map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.batch_number}
                          </option>
                        ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Unit &amp; Transfer Qty</span>
                    <div className="two-col">
                      <select
                        value={transferForm.unit_id}
                        onChange={(e) =>
                          setTransferForm((prev) => ({
                            ...prev,
                            unit_id: e.target.value,
                          }))
                        }
                        required
                      >
                        {units.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.code}
                          </option>
                        ))}
                      </select>
                      <input
                        type="number"
                        step="0.0001"
                        value={transferForm.quantity}
                        onChange={(e) =>
                          setTransferForm((prev) => ({
                            ...prev,
                            quantity: e.target.value,
                          }))
                        }
                        required
                      />
                    </div>
                  </label>
                  <label className="field-inline">
                    <input
                      type="checkbox"
                      checked={transferForm.auto_receive}
                      onChange={(e) =>
                        setTransferForm((prev) => ({
                          ...prev,
                          auto_receive: e.target.checked,
                        }))
                      }
                    />
                    <span>Receive Immediately</span>
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Dispatch Stock Transfer
                </button>
              </form>

              <h3 className="divider-top">
                Recent Transfers ({transfers.length})
              </h3>
              <ul className="item-list">
                {transfers.map((tr) => (
                  <li key={tr.id} className="item-row">
                    <div>
                      <strong>
                        {locationMap[tr.from_location_id]?.code || "SRC"} →{" "}
                        {locationMap[tr.to_location_id]?.code || "DEST"}
                      </strong>
                      <div className="item-meta">
                        <span>Status: {tr.status}</span>
                        <span>Lines: {tr.items?.length || 0}</span>
                      </div>
                    </div>
                    {tr.status === "DISPATCHED" ? (
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleReceiveTransfer(tr.id)}
                      >
                        Receive
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>
      )}
    </main>
  );
}
