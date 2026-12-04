import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PurchasesView from "./PurchasesView";

const OWNER_USER = {
  id: "u1",
  username: "owner_admin",
  full_name: "Adinath Owner",
  is_read_only: false,
  permissions: ["purchases:read", "purchases:write", "purchases:reverse"],
};

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => "application/json" },
    json: async () => data,
  };
}

describe("PurchasesView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders purchase invoices and posts new purchase bill with Idempotency-Key", async () => {
    const fetchMock = vi.fn(async (url, options = {}) => {
      if (url.endsWith("/api/v1/locations")) {
        return jsonResponse([{ id: "loc1", code: "MAIN-SHOP" }]);
      }
      if (url.endsWith("/api/v1/parties/suppliers")) {
        return jsonResponse([
          { id: "sup1", code: "SUP-CORO", name: "Coromandel" },
        ]);
      }
      if (url.endsWith("/api/v1/catalog/products")) {
        return jsonResponse([
          {
            id: "p1",
            sku: "UREA-50",
            name: "Neem Urea",
            base_unit_id: "u-bag",
          },
        ]);
      }
      if (url.endsWith("/api/v1/catalog/units")) {
        return jsonResponse([{ id: "u-bag", code: "BAG" }]);
      }
      if (url.endsWith("/api/v1/inventory/batches")) {
        return jsonResponse([]);
      }
      if (url.endsWith("/api/v1/purchases/invoices") && !options.method) {
        return jsonResponse([
          {
            id: "pi1",
            document_number: "PI/2026-27/0001",
            supplier_id: "sup1",
            invoice_date: "2026-06-15",
            total_amount: "751.00",
            balance_due: "751.00",
            status: "POSTED",
          },
        ]);
      }
      if (
        url.endsWith("/api/v1/purchases/invoices") &&
        options.method === "POST"
      ) {
        return jsonResponse({ id: "pi2" }, 201);
      }
      if (url.endsWith("/api/v1/purchases/returns")) {
        return jsonResponse([]);
      }
      return jsonResponse([]);
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<PurchasesView accessToken="tok" currentUser={OWNER_USER} />);

    expect(
      await screen.findByText("PI/2026-27/0001 · Coromandel", {
        selector: "strong",
      })
    ).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("Buy Qty"), {
      target: { value: "5" },
    });
    fireEvent.change(screen.getByPlaceholderText("Unit Cost"), {
      target: { value: "250.00" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Post Purchase Invoice" })
    );

    await waitFor(() => {
      const postCalls = fetchMock.mock.calls.filter(
        ([url, opts]) =>
          url.endsWith("/api/v1/purchases/invoices") && opts?.method === "POST"
      );
      expect(postCalls).toHaveLength(1);
      expect(postCalls[0][1].headers["Idempotency-Key"]).toBeTruthy();
    });
  });
});
