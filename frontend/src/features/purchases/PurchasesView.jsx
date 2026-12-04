import { useCallback, useEffect, useMemo, useState } from "react";
import { apiRequest } from "../../lib/apiClient";

export default function PurchasesView({ accessToken, currentUser }) {
  const canReadPurchases = currentUser.permissions?.includes("purchases:read");
  const canWritePurchases =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("purchases:write");
  const canReversePurchases =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("purchases:reverse");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [locations, setLocations] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [products, setProducts] = useState([]);
  const [units, setUnits] = useState([]);
  const [batches, setBatches] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [returns, setReturns] = useState([]);

  const [invoiceForm, setInvoiceForm] = useState({
    location_id: "",
    supplier_id: "",
    supplier_invoice_no: "",
    invoice_date: new Date().toISOString().slice(0, 10),
    product_id: "",
    batch_number: "",
    expiry_date: "",
    unit_id: "",
    quantity: "",
    unit_cost: "",
  });

  const [returnForm, setReturnForm] = useState({
    location_id: "",
    supplier_id: "",
    original_invoice_id: "",
    return_date: new Date().toISOString().slice(0, 10),
    stock_status: "EXPIRED",
    product_id: "",
    batch_id: "",
    unit_id: "",
    quantity: "",
    unit_cost: "",
    reason: "",
  });

  const supplierMap = useMemo(
    () => Object.fromEntries(suppliers.map((s) => [s.id, s])),
    [suppliers]
  );

  const loadPurchases = useCallback(async () => {
    if (!canReadPurchases) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [
        locList,
        supList,
        prodList,
        unitList,
        batchList,
        invList,
        retList,
      ] = await Promise.all([
        apiRequest("/api/v1/locations", { accessToken }),
        apiRequest("/api/v1/parties/suppliers", { accessToken }),
        apiRequest("/api/v1/catalog/products", { accessToken }),
        apiRequest("/api/v1/catalog/units", { accessToken }),
        apiRequest("/api/v1/inventory/batches", { accessToken }),
        apiRequest("/api/v1/purchases/invoices", { accessToken }),
        apiRequest("/api/v1/purchases/returns", { accessToken }),
      ]);

      setLocations(locList || []);
      setSuppliers(supList || []);
      setProducts(prodList || []);
      setUnits(unitList || []);
      setBatches(batchList || []);
      setInvoices(invList || []);
      setReturns(retList || []);

      const firstLoc = locList?.[0]?.id || "";
      const firstSup = supList?.[0]?.id || "";
      const firstProd = prodList?.[0]?.id || "";
      const firstUnit = prodList?.[0]?.base_unit_id || unitList?.[0]?.id || "";

      setInvoiceForm((prev) => ({
        ...prev,
        location_id: prev.location_id || firstLoc,
        supplier_id: prev.supplier_id || firstSup,
        product_id: prev.product_id || firstProd,
        unit_id: prev.unit_id || firstUnit,
      }));
      setReturnForm((prev) => ({
        ...prev,
        location_id: prev.location_id || firstLoc,
        supplier_id: prev.supplier_id || firstSup,
        product_id: prev.product_id || firstProd,
        unit_id: prev.unit_id || firstUnit,
      }));
    } catch (err) {
      setError(err.message || "Failed to load purchase workspace.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, canReadPurchases]);

  useEffect(() => {
    loadPurchases();
  }, [loadPurchases]);

  async function handleCreateInvoice(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/purchases/invoices", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          location_id: invoiceForm.location_id,
          supplier_id: invoiceForm.supplier_id,
          supplier_invoice_no: invoiceForm.supplier_invoice_no || null,
          invoice_date: invoiceForm.invoice_date,
          items: [
            {
              product_id: invoiceForm.product_id,
              batch_number: invoiceForm.batch_number || null,
              expiry_date: invoiceForm.expiry_date || null,
              unit_id: invoiceForm.unit_id,
              quantity: invoiceForm.quantity,
              unit_cost: invoiceForm.unit_cost,
            },
          ],
        },
      });
      setInvoiceForm((prev) => ({
        ...prev,
        supplier_invoice_no: "",
        batch_number: "",
        expiry_date: "",
        quantity: "",
        unit_cost: "",
      }));
      setNotice("Purchase invoice posted and batch inwarded cleanly.");
      await loadPurchases();
    } catch (err) {
      setError(err.message || "Failed to post purchase invoice.");
    }
  }

  async function handleCreateReturn(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/purchases/returns", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          location_id: returnForm.location_id,
          supplier_id: returnForm.supplier_id,
          original_invoice_id: returnForm.original_invoice_id || null,
          return_date: returnForm.return_date,
          stock_status: returnForm.stock_status,
          reason: returnForm.reason,
          items: [
            {
              product_id: returnForm.product_id,
              batch_id: returnForm.batch_id || null,
              unit_id: returnForm.unit_id,
              quantity: returnForm.quantity,
              unit_cost: returnForm.unit_cost,
            },
          ],
        },
      });
      setReturnForm((prev) => ({
        ...prev,
        quantity: "",
        unit_cost: "",
        reason: "",
      }));
      setNotice("Supplier return posted cleanly.");
      await loadPurchases();
    } catch (err) {
      setError(err.message || "Failed to post supplier return.");
    }
  }

  async function handleReverseInvoice(invoiceId) {
    setError("");
    setNotice("");
    try {
      await apiRequest(`/api/v1/purchases/invoices/${invoiceId}/reverse`, {
        method: "POST",
        accessToken,
        body: { reason: "Reversed from purchases workspace" },
      });
      setNotice("Purchase invoice reversed with compensating entries.");
      await loadPurchases();
    } catch (err) {
      setError(err.message || "Failed to reverse purchase invoice.");
    }
  }

  if (!canReadPurchases) {
    return (
      <main className="dashboard-page">
        <section className="panel">
          <div className="alert alert-error">
            Your role does not have permission to view purchase bills.
          </div>
        </section>
      </main>
    );
  }

  return (
    <main className="dashboard-page">
      <div className="topbar topbar-sub">
        <div>
          <p className="eyebrow">Purchases &amp; Returns — Phase 2.2</p>
          <h1>Purchase Bills, Batch Inwarding &amp; Supplier Returns</h1>
        </div>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}
      {notice ? <div className="alert alert-success">{notice}</div> : null}

      {loading ? (
        <section className="panel">Loading purchase bills...</section>
      ) : (
        <div className="panel-grid">
          <section className="panel">
            <h2>Purchase Invoices ({invoices.length})</h2>
            <ul className="item-list">
              {invoices.map((inv) => (
                <li key={inv.id} className="item-row">
                  <div>
                    <strong>
                      {inv.document_number} ·{" "}
                      {supplierMap[inv.supplier_id]?.name || inv.supplier_id}
                    </strong>
                    <div className="item-meta">
                      <span>Date: {inv.invoice_date}</span>
                      <span>Total: ₹{inv.total_amount}</span>
                      <span>Due: ₹{inv.balance_due}</span>
                      <span>{inv.status}</span>
                    </div>
                  </div>
                  {canReversePurchases && inv.status === "POSTED" ? (
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => handleReverseInvoice(inv.id)}
                    >
                      Reverse
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>

            {canWritePurchases ? (
              <form
                onSubmit={handleCreateInvoice}
                className="stack-form divider-top"
              >
                <h3>Post Purchase Bill</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Supplier</span>
                    <select
                      value={invoiceForm.supplier_id}
                      onChange={(e) =>
                        setInvoiceForm((prev) => ({
                          ...prev,
                          supplier_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {suppliers.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.code} — {s.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Location</span>
                    <select
                      value={invoiceForm.location_id}
                      onChange={(e) =>
                        setInvoiceForm((prev) => ({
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
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Product</span>
                    <select
                      value={invoiceForm.product_id}
                      onChange={(e) =>
                        setInvoiceForm((prev) => ({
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
                    <span>Batch No (if tracked)</span>
                    <input
                      type="text"
                      placeholder="B-INW-01"
                      value={invoiceForm.batch_number}
                      onChange={(e) =>
                        setInvoiceForm((prev) => ({
                          ...prev,
                          batch_number: e.target.value,
                        }))
                      }
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Unit &amp; Quantity</span>
                    <div className="two-col">
                      <select
                        value={invoiceForm.unit_id}
                        onChange={(e) =>
                          setInvoiceForm((prev) => ({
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
                        placeholder="Buy Qty"
                        value={invoiceForm.quantity}
                        onChange={(e) =>
                          setInvoiceForm((prev) => ({
                            ...prev,
                            quantity: e.target.value,
                          }))
                        }
                        required
                      />
                    </div>
                  </label>
                  <label className="field">
                    <span>Unit Cost (₹)</span>
                    <input
                      type="number"
                      step="0.01"
                      placeholder="Unit Cost"
                      value={invoiceForm.unit_cost}
                      onChange={(e) =>
                        setInvoiceForm((prev) => ({
                          ...prev,
                          unit_cost: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Post Purchase Invoice
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Supplier Returns (Q4) ({returns.length})</h2>
            <ul className="item-list">
              {returns.map((ret) => (
                <li key={ret.id} className="item-row">
                  <div>
                    <strong>
                      {ret.document_number} · {ret.stock_status}
                    </strong>
                    <div className="item-meta">
                      <span>Total: ₹{ret.total_amount}</span>
                      <span>{ret.status}</span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {canWritePurchases ? (
              <form
                onSubmit={handleCreateReturn}
                className="stack-form divider-top"
              >
                <h3>Post Supplier Return</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Original Invoice</span>
                    <select
                      value={returnForm.original_invoice_id}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          original_invoice_id: e.target.value,
                        }))
                      }
                    >
                      <option value="">
                        Unlinked Legacy Return (Manager+)
                      </option>
                      {invoices
                        .filter((inv) => inv.status === "POSTED")
                        .map((inv) => (
                          <option key={inv.id} value={inv.id}>
                            {inv.document_number}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Stock Bucket</span>
                    <select
                      value={returnForm.stock_status}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          stock_status: e.target.value,
                        }))
                      }
                    >
                      <option value="EXPIRED">EXPIRED</option>
                      <option value="DAMAGED">DAMAGED</option>
                      <option value="QUARANTINE">QUARANTINE</option>
                      <option value="SELLABLE">SELLABLE</option>
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Batch</span>
                    <select
                      value={returnForm.batch_id}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          batch_id: e.target.value,
                        }))
                      }
                    >
                      <option value="">Unbatched</option>
                      {batches
                        .filter((b) => b.product_id === returnForm.product_id)
                        .map((b) => (
                          <option key={b.id} value={b.id}>
                            {b.batch_number}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Return Qty</span>
                    <input
                      type="number"
                      step="0.0001"
                      placeholder="Return Qty"
                      value={returnForm.quantity}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          quantity: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Credit Rate (₹)</span>
                    <input
                      type="number"
                      step="0.01"
                      placeholder="Credit Rate"
                      value={returnForm.unit_cost}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          unit_cost: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Return Reason</span>
                    <input
                      type="text"
                      placeholder="Expired stock returned"
                      value={returnForm.reason}
                      onChange={(e) =>
                        setReturnForm((prev) => ({
                          ...prev,
                          reason: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-secondary">
                  Post Supplier Return
                </button>
              </form>
            ) : null}
          </section>
        </div>
      )}
    </main>
  );
}
