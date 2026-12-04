import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../../App";
import SettingsLocationsView from "./SettingsLocationsView";

describe("Phase 0.5 Settings & Locations UI smoke tests", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders login screen when no active refresh session exists", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      if (String(url).endsWith("/health")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              status: "ok",
              environment: "development",
              database: "connected",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify({ detail: "Missing refresh token." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        })
      );
    });

    render(<App />);

    expect(
      await screen.findByRole("heading", { name: /Sign in to your workspace/i })
    ).toBeInTheDocument();
    expect(
      await screen.findByText(/API & DB Connected \(development\)/i)
    ).toBeInTheDocument();
  });

  it("renders business settings, locations, FYs, sequences and submits new location with Idempotency-Key", async () => {
    const locations = [
      {
        id: "loc-1",
        code: "MAIN-SHOP",
        name: "Main Shop & Godown",
        location_type: "SHOP",
        is_default: true,
        is_active: true,
      },
    ];

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((url, init = {}) => {
        const path = String(url);
        if (path.endsWith("/api/v1/settings/business")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                id: "biz-1",
                legal_name: "Adinath Agri Services",
                trade_name: "Adinath Agri Services",
                state_code: "29",
                gstin: null,
                base_currency: "INR",
              }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
        }
        if (path.endsWith("/api/v1/locations") && init.method === "POST") {
          const body = JSON.parse(init.body);
          locations.push({
            id: "loc-2",
            code: body.code.toUpperCase(),
            name: body.name,
            location_type: body.location_type,
            is_default: false,
            is_active: true,
          });
          return Promise.resolve(
            new Response(JSON.stringify(locations[1]), {
              status: 201,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        if (path.endsWith("/api/v1/locations")) {
          return Promise.resolve(
            new Response(JSON.stringify(locations), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            })
          );
        }
        if (path.endsWith("/api/v1/settings/financial-years")) {
          return Promise.resolve(
            new Response(
              JSON.stringify([
                {
                  id: "fy-1",
                  code: "2026-27",
                  start_date: "2026-04-01",
                  end_date: "2027-03-31",
                  is_active: true,
                  is_closed: false,
                },
              ]),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
        }
        if (path.endsWith("/api/v1/settings/sequences")) {
          return Promise.resolve(
            new Response(
              JSON.stringify([
                {
                  id: "seq-1",
                  document_type: "SALES_INVOICE",
                  prefix: "AAS/26-27/",
                  current_number: 0,
                  padding_length: 4,
                  location_id: null,
                },
              ]),
              { status: 200, headers: { "Content-Type": "application/json" } }
            )
          );
        }
        return Promise.resolve(new Response("{}", { status: 404 }));
      });

    render(
      <SettingsLocationsView
        accessToken="test-token"
        currentUser={{
          full_name: "Adinath Owner",
          roles: ["OWNER"],
          permissions: ["settings:read", "settings:write"],
          is_read_only: false,
        }}
        onLogout={vi.fn()}
      />
    );

    expect(
      await screen.findByText(/MAIN-SHOP — Main Shop & Godown/i, {
        selector: "strong",
      })
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Legal Name/i)).toHaveValue(
      "Adinath Agri Services"
    );

    fireEvent.change(screen.getByLabelText(/Location Code/i), {
      target: { value: "GODOWN-1" },
    });
    fireEvent.change(screen.getByLabelText(/Location Name/i), {
      target: { value: "North Godown" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Location/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/GODOWN-1 — North Godown/i, { selector: "strong" })
      ).toBeInTheDocument();
    });

    const postCall = fetchMock.mock.calls.find(
      ([u, opts]) =>
        String(u).endsWith("/api/v1/locations") && opts?.method === "POST"
    );
    expect(postCall).toBeTruthy();
    expect(postCall[1].headers["Idempotency-Key"]).toBeTruthy();
  });
});
