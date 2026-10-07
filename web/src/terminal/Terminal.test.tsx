// @vitest-environment jsdom
// The terminal shell, driven through the real components on a narrow screen (one panel at a time; only the network
// layer is replaced): demo mode never offers staged data, real-mode search keeps report securities and research-only
// staged histories apart, choosing a staged history relabels the linked context, and opening the terminal writes nothing.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UrlState } from "../lib";

const meta = (context: string, mode: "demo" | "real") => ({
  api_version: "egx-api/1", mode, demo: mode === "demo", origins: [], context, generated_at: "2026-10-07T00:00:00Z",
  report: null, notes: [],
});
const card = (sid: string, ticker: string, name: string) => ({
  security_id: sid, ticker, name_en: name, name_ar: null, display_name: name, action: "ABSTAIN", action_label: "No recommendation",
  action_explain: "", price: null, currency: "EGP", price_session: null, price_status: "NONE", held_shares: null,
  net_opportunity: null, forecast_available: false, risk_level: null, reasons: [],
});
const STAGED = [{
  series_id: "ser_abuk", symbol: "ABUK.CA", isin: "EGS38191C010", currency: "EGP", first_session: "2003-01-01",
  last_session: "2026-10-05", n_rows: 6104, price_basis: "UNKNOWN", listing_status: "current_snapshot_only",
  name_en: "Abou Kir Fertilizers", name_ar: null, identity_flag: null,
}];

let mode: "demo" | "real" = "demo";
const writes = vi.fn();
const calls: string[] = [];
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  const log = (n: string, v: unknown) => { calls.push(n); return Promise.resolve(v); };
  return {
    ...real,
    api: {
      ...real.api,
      securities: () => log("securities", { meta: meta("REPORT_SNAPSHOT", mode), data: {
        securities: [card("EGS38191C010", "ABUK", "Abou Kir Fertilizers"), card("DEMO-FXA", "FXA", "Fixture Alpha Bank")], total: 2 } }),
      stagingSeriesList: () => (mode === "real" ? log("staging-series", { meta: meta("STAGING_DESCRIPTIVE", mode), data: STAGED })
        : (calls.push("staging-series"), Promise.reject(Object.assign(new Error("not offered in demo mode"), { status: 404 })))),
      stagingSeries: () => log("staging-one", { meta: meta("STAGING_DESCRIPTIVE", mode), data: {
        ...STAGED[0], price_field: "close", points: [{ session: "2026-10-05", close: 1 }], source_url: null, observations: [],
        derivation: {}, provider_events: [], notes: [], issues: [], identity: {}, provider_instrument_type: "MUTUALFUND",
        warnings: ["Research-only data: not admitted for recommendations, forecasts, portfolio values or strategy tests."],
        names: { name_en: "Abou Kir Fertilizers" }, identity_notes: [], selection: null, display_blocked: null,
        uses: [{ use: "recommendation", label: "Recommendations", decision: "NEVER", recorded: null, reasons: ["never"] }] } }),
      action: (...a: unknown[]) => { writes(...a); return Promise.reject(new Error("no writes expected")); },
      saveLayout: (...a: unknown[]) => { writes(...a); return Promise.reject(new Error("no writes expected")); },
    },
  };
});

import { Terminal } from "./Terminal";

const REPORT = { report_id: "rep_1", as_of_session: "2026-10-06", issued_at: "2026-10-06T17:33:00Z", origin: "REAL",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true };

function Harness({ m }: { m: "demo" | "real" }) {
  const [url, setUrl] = useState<UrlState>({ view: "overview", ws: "market" });
  return (
    <Terminal url={url} go={(p) => setUrl((u) => ({ ...u, ...p }))} mode={m} homeName="test" reports={[REPORT]} report={REPORT}
      reportsReady theme="dark" setTheme={() => undefined} />
  );
}

function mount(m: "demo" | "real") {
  mode = m;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><Harness m={m} /></QueryClientProvider>);
}

beforeEach(() => {
  writes.mockReset();
  calls.length = 0;
  window.matchMedia = ((q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => {},
    removeEventListener: () => {}, onchange: null, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
afterEach(cleanup);

describe("terminal on a narrow screen", () => {
  it("shows one panel at a time with every workspace reachable, and opening it writes nothing", async () => {
    mount("demo");
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Daily / Market", "Company", "Portfolio", "Research", "Data"]);
    expect((screen.getByLabelText("Panel") as HTMLSelectElement).value).toBe("securities");
    await screen.findByRole("table", { name: "Securities in this report" });
    expect(writes).not.toHaveBeenCalled();
  });

  it("never offers staged histories in demo mode", async () => {
    const u = userEvent.setup();
    mount("demo");
    await u.type(screen.getByRole("combobox", { name: /Search securities/ }), "abu");
    const list = await screen.findByRole("listbox", { name: "Search results" });
    expect(within(list).queryByText("Research-only staged histories")).toBeNull();
    expect(within(list).getAllByRole("option")).toHaveLength(1);
    expect(calls).not.toContain("staging-series");
  });

  it("keeps report securities and staged histories apart and relabels the linked context for a staged one", async () => {
    const u = userEvent.setup();
    mount("real");
    await screen.findByRole("table", { name: "Securities in this report" });
    await u.type(screen.getByRole("combobox", { name: /Search securities/ }), "abu");
    const list = await screen.findByRole("listbox", { name: "Search results" });
    await within(list).findByText("Research-only staged histories");
    const options = within(list).getAllByRole("option");
    expect(options.map((o) => within(o).getByText(/Report|Staged/).textContent)).toEqual(["Report", "Staged"]);
    await u.keyboard("{ArrowDown}{Enter}");
    expect(await screen.findByText(/Linked 1: ABUK\.CA \(research-only staged history\)/)).toBeTruthy();
    await u.selectOptions(screen.getByLabelText("Panel"), "company");
    expect(await screen.findByText("Not admitted for decisions")).toBeTruthy();
    expect(screen.getByText("Research-only staging")).toBeTruthy();
    expect(writes).not.toHaveBeenCalled();
  });
});
