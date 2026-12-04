import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CatalogView from "./CatalogView";

describe("Phase 1.1 Catalog & Units UI smoke tests", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders categories, units, products and submits a new product with Idempotency-Key", async () => {
    const products = [];
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((url, init = {}) => {
        const path = String(url);
        if (path.endsWith("/api/v1/catalog/categories")) {
          return Promise.resolve(
            new Response(
              JSON.stringify([
                {
                  id: "cat-1",
                  code: "FERT",
                  name: "Fertilizers",
                  default_track_batches: true,
                  default_track_expiry: true,
                },
              ]),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
        }
        if (path.endsWith("/api/v1/catalog/brands")) {
          return Promise.resolve(
            new Response(JSON.stringify([]), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        if (path.endsWith("/api/v1/catalog/units")) {
          return Promise.resolve(
            new Response(
              JSON.stringify([
                {
                  id: "unit-1",
                  code: "KG",
                  name: "Kilogram",
                  is_fractional_allowed: true,
                },
              ]),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
        }
        if (
          path.includes("/api/v1/catalog/products") &&
          init.method === "POST"
        ) {
          const body = JSON.parse(init.body);
          products.push({
            id: "prod-1",
            sku: body.sku.toUpperCase(),
            name: body.name,
            track_batches: body.track_batches,
            track_expiry: body.track_expiry,
            near_expiry_alert_days: 90,
          });
          return Promise.resolve(
            new Response(JSON.stringify(products[0]), {
              status: 201,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        if (path.includes("/api/v1/catalog/products")) {
          return Promise.resolve(
            new Response(JSON.stringify(products), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        return Promise.resolve(new Response("{}", { status: 404 }));
      });

    render(
      <CatalogView
        accessToken="test-token"
        currentUser={{
          full_name: "Adinath Owner",
          roles: ["OWNER"],
          permissions: ["catalog:read", "catalog:write"],
          is_read_only: false,
        }}
      />
    );

    expect(
      await screen.findByText(/FERT — Fertilizers/i, { selector: "strong" })
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/^SKU$/i), {
      target: { value: "UREA-50" },
    });
    fireEvent.change(screen.getByLabelText(/Product Name/i), {
      target: { value: "Neem Coated Urea" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Product/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/UREA-50 — Neem Coated Urea/i, { selector: "strong" })
      ).toBeInTheDocument();
    });

    const postCall = fetchMock.mock.calls.find(
      ([u, opts]) =>
        String(u).endsWith("/api/v1/catalog/products") &&
        opts?.method === "POST"
    );
    expect(postCall).toBeTruthy();
    expect(postCall[1].headers["Idempotency-Key"]).toBeTruthy();
  });
});
