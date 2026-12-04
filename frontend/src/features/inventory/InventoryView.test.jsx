import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import InventoryView from "./InventoryView";

const OWNER_USER = {
  id: "u1",
  username: "owner_admin",
  full_name: "Adinath Owner",
  is_read_only: false,
  permissions: ["inventory:read", "inventory:write", "inventory:adjust"],
};

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => "application/json" },
    json: async () => data,
  };
}

describe("InventoryView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders batch balances, near-expiry alerts, and submits adjustment with Idempotency-Key", async () => {
    const fetchMock = vi.fn(async (url, options = {}) => {
      if (url.endsWith("/api/v1/locations")) {
        return jsonResponse([
          { id: "loc1", code: "MAIN-SHOP", name: "Main Shop" },
        ]);
      }
      if (url.endsWith("/api/v1/catalog/products")) {
        return jsonResponse([
          {
            id: "p1",
            sku: "UREA-50",
            name: "Neem Coated Urea",
            base_unit_id: "u-kg",
          },
        ]);
      }
      if (url.endsWith("/api/v1/catalog/units")) {
        return jsonResponse([{ id: "u-kg", code: "KG", name: "Kilogram" }]);
      }
      if (url.endsWith("/api/v1/inventory/batches")) {
        return jsonResponse([
          {
            id: "b1",
            product_id: "p1",
            batch_number: "BATCH-EXP30",
            expiry_date: "2026-07-05",
            purchase_cost_per_base_unit: "5.0000",
            mrp: "320.00",
          },
        ]);
      }
      if (url.endsWith("/api/v1/inventory/balances")) {
        return jsonResponse([
          {
            id: "bal1",
            location_id: "loc1",
            product_id: "p1",
            batch_id: "b1",
            stock_status: "SELLABLE",
            quantity_on_hand: "500.0000",
          },
        ]);
      }
      if (url.endsWith("/api/v1/inventory/alerts/near-expiry")) {
        return jsonResponse([
          {
            location_id: "loc1",
            location_code: "MAIN-SHOP",
            product_id: "p1",
            sku: "UREA-50",
            product_name: "Neem Coated Urea",
            batch_id: "b1",
            batch_number: "BATCH-EXP30",
            expiry_date: "2026-07-05",
            days_to_expiry: 20,
            alert_bucket: "EXPIRY_30",
            stock_status: "SELLABLE",
            quantity_on_hand: "500.0000",
          },
        ]);
      }
      if (url.endsWith("/api/v1/inventory/transfers")) {
        return jsonResponse([]);
      }
      if (url.endsWith("/api/v1/inventory/reconciliation")) {
        return jsonResponse({
          is_reconciled: true,
          balance_mismatches: 0,
          unbalanced_status_transfer_groups: 0,
        });
      }
      if (
        url.endsWith("/api/v1/inventory/adjustments") &&
        options.method === "POST"
      ) {
        return jsonResponse({ id: "mov1" }, 201);
      }
      return jsonResponse([]);
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<InventoryView accessToken="tok" currentUser={OWNER_USER} />);

    expect(
      await screen.findByText("UREA-50 — MAIN-SHOP", { selector: "strong" })
    ).toBeInTheDocument();
    expect(screen.getByText("EXPIRY_30")).toBeInTheDocument();
    expect(screen.getByText("Stock Ledger Reconciled")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("Qty"), {
      target: { value: "25" },
    });
    fireEvent.change(screen.getByPlaceholderText("Opening stock count"), {
      target: { value: "Godown cycle count" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Post Stock Adjustment" })
    );

    await waitFor(() => {
      const adjustCalls = fetchMock.mock.calls.filter(([url]) =>
        url.endsWith("/api/v1/inventory/adjustments")
      );
      expect(adjustCalls).toHaveLength(1);
      expect(adjustCalls[0][1].headers["Idempotency-Key"]).toBeTruthy();
    });
  });
});
