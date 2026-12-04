import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../../lib/apiClient";

export default function PartiesView({ accessToken, currentUser }) {
  const canReadParties = currentUser.permissions?.includes("parties:read");
  const canWriteParties =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("parties:write");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [customers, setCustomers] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [openingBalances, setOpeningBalances] = useState([]);

  const [selectedParty, setSelectedParty] = useState({
    type: "CUSTOMER",
    id: "",
  });
  const [partySummary, setPartySummary] = useState(null);
  const [creditStatus, setCreditStatus] = useState(null);
  const [ledgerEntries, setLedgerEntries] = useState([]);

  const [customerForm, setCustomerForm] = useState({
    code: "",
    name: "",
    phone: "",
    credit_limit: "0.00",
    credit_days: "30",
  });

  const [supplierForm, setSupplierForm] = useState({
    code: "",
    name: "",
    phone: "",
    gstin: "",
    payment_terms_days: "30",
  });

  const [openingForm, setOpeningForm] = useState({
    party_type: "CUSTOMER",
    party_id: "",
    reference_no: "",
    bill_date: new Date().toISOString().slice(0, 10),
    due_date: "",
    amount: "",
    is_legacy_bill: false,
    notes: "",
  });

  const loadPartyDetail = useCallback(
    async (partyType, partyId) => {
      if (!partyId || !canReadParties) {
        setPartySummary(null);
        setCreditStatus(null);
        setLedgerEntries([]);
        return;
      }
      try {
        const requests = [
          apiRequest(`/api/v1/parties/${partyType}/${partyId}/summary`, {
            accessToken,
          }),
          apiRequest(`/api/v1/parties/${partyType}/${partyId}/ledger`, {
            accessToken,
          }),
        ];
        if (partyType === "CUSTOMER") {
          requests.push(
            apiRequest(`/api/v1/parties/customers/${partyId}/credit-status`, {
              accessToken,
            })
          );
        }
        const [summary, entries, credit] = await Promise.all(requests);
        setPartySummary(summary || null);
        setLedgerEntries(entries || []);
        setCreditStatus(partyType === "CUSTOMER" ? credit || null : null);
      } catch (err) {
        setError(err.message || "Failed to load party ledger details.");
      }
    },
    [accessToken, canReadParties]
  );

  const loadParties = useCallback(async () => {
    if (!canReadParties) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [custList, supList, obList] = await Promise.all([
        apiRequest("/api/v1/parties/customers", { accessToken }),
        apiRequest("/api/v1/parties/suppliers", { accessToken }),
        apiRequest("/api/v1/parties/opening-balances", { accessToken }),
      ]);
      setCustomers(custList || []);
      setSuppliers(supList || []);
      setOpeningBalances(obList || []);

      const defaultId = custList?.[0]?.id || supList?.[0]?.id || "";
      const defaultType = custList?.[0]?.id ? "CUSTOMER" : "SUPPLIER";

      setSelectedParty((prev) => {
        if (prev.id) {
          return prev;
        }
        return { type: defaultType, id: defaultId };
      });
      setOpeningForm((prev) => ({
        ...prev,
        party_id:
          prev.party_id ||
          (prev.party_type === "CUSTOMER"
            ? custList?.[0]?.id || ""
            : supList?.[0]?.id || ""),
      }));
    } catch (err) {
      setError(err.message || "Failed to load customers and suppliers.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, canReadParties]);

  useEffect(() => {
    loadParties();
  }, [loadParties]);

  useEffect(() => {
    loadPartyDetail(selectedParty.type, selectedParty.id);
  }, [selectedParty, loadPartyDetail]);

  async function handleCreateCustomer(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const created = await apiRequest("/api/v1/parties/customers", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          ...customerForm,
          credit_days: Number(customerForm.credit_days || 0),
        },
      });
      setCustomerForm({
        code: "",
        name: "",
        phone: "",
        credit_limit: "0.00",
        credit_days: "30",
      });
      setNotice("Customer saved successfully.");
      await loadParties();
      setSelectedParty({ type: "CUSTOMER", id: created.id });
    } catch (err) {
      setError(err.message || "Failed to create customer.");
    }
  }

  async function handleCreateSupplier(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const created = await apiRequest("/api/v1/parties/suppliers", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          ...supplierForm,
          payment_terms_days: Number(supplierForm.payment_terms_days || 0),
        },
      });
      setSupplierForm({
        code: "",
        name: "",
        phone: "",
        gstin: "",
        payment_terms_days: "30",
      });
      setNotice("Supplier saved successfully.");
      await loadParties();
      setSelectedParty({ type: "SUPPLIER", id: created.id });
    } catch (err) {
      setError(err.message || "Failed to create supplier.");
    }
  }

  async function handleCreateOpeningBalance(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/parties/opening-balances", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          party_type: openingForm.party_type,
          party_id: openingForm.party_id,
          reference_no: openingForm.reference_no || null,
          bill_date: openingForm.bill_date,
          due_date: openingForm.due_date || null,
          amount: openingForm.amount,
          is_legacy_bill: openingForm.is_legacy_bill,
          notes: openingForm.notes || null,
        },
      });
      setOpeningForm((prev) => ({
        ...prev,
        reference_no: "",
        amount: "",
        notes: "",
      }));
      setNotice("Opening balance posted to subledger.");
      await loadParties();
      await loadPartyDetail(openingForm.party_type, openingForm.party_id);
    } catch (err) {
      setError(err.message || "Failed to record opening balance.");
    }
  }

  if (!canReadParties) {
    return (
      <main className="dashboard-page">
        <section className="panel">
          <div className="alert alert-error">
            Your role does not have permission to view customers or suppliers.
          </div>
        </section>
      </main>
    );
  }

  const openingPartyOptions =
    openingForm.party_type === "CUSTOMER" ? customers : suppliers;

  return (
    <main className="dashboard-page">
      <div className="topbar topbar-sub">
        <div>
          <p className="eyebrow">Parties, Credit &amp; Ledgers — Phase 2.1</p>
          <h1>Customers, Suppliers &amp; Opening Balances</h1>
        </div>
        <div className="topbar-actions">
          {partySummary ? (
            <span className="badge">
              Net: ₹{partySummary.net_balance} ({partySummary.balance_side})
            </span>
          ) : null}
        </div>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}
      {notice ? <div className="alert alert-success">{notice}</div> : null}

      {loading ? (
        <section className="panel">
          Loading customers, suppliers, and subledger...
        </section>
      ) : (
        <div className="panel-grid">
          <section className="panel">
            <h2>Customers ({customers.length})</h2>
            <ul className="item-list">
              {customers.map((c) => (
                <li key={c.id} className="item-row">
                  <div>
                    <strong>
                      {c.code} — {c.name}
                    </strong>
                    <div className="item-meta">
                      <span>Limit: ₹{c.credit_limit}</span>
                      <span>Terms: {c.credit_days}d</span>
                      {c.phone ? <span>Tel: {c.phone}</span> : null}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() =>
                      setSelectedParty({ type: "CUSTOMER", id: c.id })
                    }
                  >
                    Ledger
                  </button>
                </li>
              ))}
            </ul>

            {canWriteParties ? (
              <form
                onSubmit={handleCreateCustomer}
                className="stack-form divider-top"
              >
                <h3>Add Customer</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Customer Code</span>
                    <input
                      type="text"
                      placeholder="CUST-001"
                      value={customerForm.code}
                      onChange={(e) =>
                        setCustomerForm((prev) => ({
                          ...prev,
                          code: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Customer Name</span>
                    <input
                      type="text"
                      placeholder="Patil Agro Farm"
                      value={customerForm.name}
                      onChange={(e) =>
                        setCustomerForm((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Credit Limit (₹)</span>
                    <input
                      type="number"
                      step="0.01"
                      value={customerForm.credit_limit}
                      onChange={(e) =>
                        setCustomerForm((prev) => ({
                          ...prev,
                          credit_limit: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Credit Days</span>
                    <input
                      type="number"
                      min="0"
                      value={customerForm.credit_days}
                      onChange={(e) =>
                        setCustomerForm((prev) => ({
                          ...prev,
                          credit_days: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Add Customer
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Suppliers ({suppliers.length})</h2>
            <ul className="item-list">
              {suppliers.map((s) => (
                <li key={s.id} className="item-row">
                  <div>
                    <strong>
                      {s.code} — {s.name}
                    </strong>
                    <div className="item-meta">
                      <span>Terms: {s.payment_terms_days}d</span>
                      {s.gstin ? <span>GSTIN: {s.gstin}</span> : null}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() =>
                      setSelectedParty({ type: "SUPPLIER", id: s.id })
                    }
                  >
                    Ledger
                  </button>
                </li>
              ))}
            </ul>

            {canWriteParties ? (
              <form
                onSubmit={handleCreateSupplier}
                className="stack-form divider-top"
              >
                <h3>Add Supplier</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Supplier Code</span>
                    <input
                      type="text"
                      placeholder="SUP-IFFCO"
                      value={supplierForm.code}
                      onChange={(e) =>
                        setSupplierForm((prev) => ({
                          ...prev,
                          code: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Supplier Name</span>
                    <input
                      type="text"
                      placeholder="IFFCO Depot"
                      value={supplierForm.name}
                      onChange={(e) =>
                        setSupplierForm((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>GSTIN (Optional)</span>
                    <input
                      type="text"
                      placeholder="27AAACI1234F1Z5"
                      value={supplierForm.gstin}
                      onChange={(e) =>
                        setSupplierForm((prev) => ({
                          ...prev,
                          gstin: e.target.value,
                        }))
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Payment Terms (Days)</span>
                    <input
                      type="number"
                      min="0"
                      value={supplierForm.payment_terms_days}
                      onChange={(e) =>
                        setSupplierForm((prev) => ({
                          ...prev,
                          payment_terms_days: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Add Supplier
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Opening Balances (Q9) ({openingBalances.length})</h2>
            <ul className="item-list">
              {openingBalances.map((ob) => (
                <li key={ob.id} className="item-row">
                  <div>
                    <strong>
                      {ob.party_type} · {ob.reference_no || "Lump Sum"}
                    </strong>
                    <div className="item-meta">
                      <span>Bill: {ob.bill_date}</span>
                      <span>Due: ₹{ob.balance_due}</span>
                      <span>{ob.direction}</span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {canWriteParties ? (
              <form
                onSubmit={handleCreateOpeningBalance}
                className="stack-form divider-top"
              >
                <h3>Post Opening Balance</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Party Type</span>
                    <select
                      value={openingForm.party_type}
                      onChange={(e) => {
                        const nextType = e.target.value;
                        const firstTarget =
                          nextType === "CUSTOMER"
                            ? customers?.[0]?.id || ""
                            : suppliers?.[0]?.id || "";
                        setOpeningForm((prev) => ({
                          ...prev,
                          party_type: nextType,
                          party_id: firstTarget,
                        }));
                      }}
                    >
                      <option value="CUSTOMER">CUSTOMER</option>
                      <option value="SUPPLIER">SUPPLIER</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>Party</span>
                    <select
                      value={openingForm.party_id}
                      onChange={(e) =>
                        setOpeningForm((prev) => ({
                          ...prev,
                          party_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {openingPartyOptions.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.code} — {item.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Reference No (Required if Open Bill)</span>
                    <input
                      type="text"
                      placeholder="OLD-SI-101"
                      value={openingForm.reference_no}
                      onChange={(e) =>
                        setOpeningForm((prev) => ({
                          ...prev,
                          reference_no: e.target.value,
                        }))
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Amount (₹)</span>
                    <input
                      type="number"
                      step="0.01"
                      placeholder="Opening Amount"
                      value={openingForm.amount}
                      onChange={(e) =>
                        setOpeningForm((prev) => ({
                          ...prev,
                          amount: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Bill Date</span>
                    <input
                      type="date"
                      value={openingForm.bill_date}
                      onChange={(e) =>
                        setOpeningForm((prev) => ({
                          ...prev,
                          bill_date: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field-inline">
                    <input
                      type="checkbox"
                      checked={openingForm.is_legacy_bill}
                      onChange={(e) =>
                        setOpeningForm((prev) => ({
                          ...prev,
                          is_legacy_bill: e.target.checked,
                        }))
                      }
                    />
                    <span>Invoice-Wise Legacy Open Bill</span>
                  </label>
                </div>
                <button type="submit" className="btn-secondary">
                  Post Opening Balance
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Subledger &amp; Credit Exposure</h2>
            {creditStatus ? (
              <div className="alert alert-success">
                {creditStatus.customer_code} Credit: ₹
                {creditStatus.current_exposure} / ₹{creditStatus.credit_limit} (
                {creditStatus.warning_level})
              </div>
            ) : null}
            <ul className="item-list">
              {ledgerEntries.length === 0 ? (
                <li className="item-row">
                  <span>No ledger entries yet for selected party.</span>
                </li>
              ) : (
                ledgerEntries.map((entry) => (
                  <li key={entry.id} className="item-row">
                    <div>
                      <strong>
                        {entry.entry_date} · {entry.source_type}
                      </strong>
                      <div className="item-meta">
                        <span>{entry.description || "Posted entry"}</span>
                      </div>
                    </div>
                    <span className="badge">
                      {Number(entry.debit_amount) > 0
                        ? `DR ₹${entry.debit_amount}`
                        : `CR ₹${entry.credit_amount}`}
                    </span>
                  </li>
                ))
              )}
            </ul>
          </section>
        </div>
      )}
    </main>
  );
}
