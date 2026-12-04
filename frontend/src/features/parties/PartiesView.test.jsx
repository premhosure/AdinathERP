import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PartiesView from "./PartiesView";

const OWNER_USER = {
  id: "u1",
  username: "owner_admin",
  full_name: "Adinath Owner",
  is_read_only: false,
  permissions: ["parties:read", "parties:write", "parties:override_credit"],
};

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => "application/json" },
    json: async () => data,
  };
}

describe("PartiesView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders customers, suppliers, credit warning status, and creates customer with Idempotency-Key", async () => {
    const fetchMock = vi.fn(async (url, options = {}) => {
      if (url.endsWith("/api/v1/parties/customers") && !options.method) {
        return jsonResponse([
          {
            id: "c1",
            code: "CUST-PATIL",
            name: "Patil Agro Farm",
            credit_limit: "10000.00",
            credit_days: 30,
          },
        ]);
      }
      if (
        url.endsWith("/api/v1/parties/customers") &&
        options.method === "POST"
      ) {
        return jsonResponse({ id: "c2", code: "CUST-NEW" }, 201);
      }
      if (url.endsWith("/api/v1/parties/suppliers")) {
        return jsonResponse([
          {
            id: "s1",
            code: "SUP-IFFCO",
            name: "IFFCO Depot",
            payment_terms_days: 45,
          },
        ]);
      }
      if (url.endsWith("/api/v1/parties/opening-balances")) {
        return jsonResponse([]);
      }
      if (url.includes("/summary")) {
        return jsonResponse({
          party_type: "CUSTOMER",
          party_id: "c1",
          total_debit: "6000.00",
          total_credit: "0.00",
          net_balance: "6000.00",
          balance_side: "DR",
          open_opening_bills_due: "6000.00",
        });
      }
      if (url.includes("/credit-status")) {
        return jsonResponse({
          customer_id: "c1",
          customer_code: "CUST-PATIL",
          customer_name: "Patil Agro Farm",
          credit_limit: "10000.00",
          credit_days: 30,
          current_exposure: "6000.00",
          overdue_amount: "0.00",
          utilization_pct: "60.00",
          is_over_limit: false,
          has_overdue: false,
          warning_level: "SOFT_WARNING",
        });
      }
      if (url.includes("/ledger")) {
        return jsonResponse([]);
      }
      return jsonResponse([]);
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<PartiesView accessToken="tok" currentUser={OWNER_USER} />);

    expect(
      await screen.findByText("CUST-PATIL — Patil Agro Farm", {
        selector: "strong",
      })
    ).toBeInTheDocument();
    expect(await screen.findByText(/SOFT_WARNING/)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("CUST-001"), {
      target: { value: "CUST-NEW" },
    });
    fireEvent.change(screen.getByPlaceholderText("Patil Agro Farm"), {
      target: { value: "New Agro Buyer" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add Customer" }));

    await waitFor(() => {
      const postCalls = fetchMock.mock.calls.filter(
        ([url, opts]) =>
          url.endsWith("/api/v1/parties/customers") && opts?.method === "POST"
      );
      expect(postCalls).toHaveLength(1);
      expect(postCalls[0][1].headers["Idempotency-Key"]).toBeTruthy();
    });
  });
});
