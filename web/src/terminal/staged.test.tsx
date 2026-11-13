// @vitest-environment jsdom
// An unresolved identity conflict in the staged master is shown in words (review of the F5 repair): the eligibility panel
// lists the series it withholds, and a staged history's notes say what the conflict is, never an empty "identity
// conflict" line or raw JSON. Synthetic fixtures; only the network layer is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "STAGING_DESCRIPTIVE",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const CONFLICT = { kind: "conflict", merged: false,
  detail: { isin: "EGS000000001", kind: "identity_conflict", detail: "Two issuers claim this ISIN." } };
const PAIR = { kind: "same_name_pair", merged: false, tickers: ["PAIRA", "PAIRB"], isins: ["EGS0000000A1", "EGS0000000B1"],
  reading: "Two listings of one name with different ISINs." };
const ROW = { series_id: "ser_good", symbol: "GOOD.CA", isin: "EGS000000001", currency: "EGP", first_session: "2024-01-02",
  last_session: "2024-03-28", n_rows: 60, price_basis: "historical reported close", listing_status: null, name_en: "Good Co",
  name_ar: null, identity_flag: null };
let stagingSeriesPayload: Record<string, unknown> | null = null;
const defaultSeries = () => ({ series_id: "ser_good", symbol: "GOOD.CA",
  isin: "EGS000000001", currency: "EGP", price_basis: "historical reported close", price_field: "close", points: [],
  first_session: "2024-01-02", last_session: "2024-03-28", n_rows: 60, source_url: null, observations: [], derivation: {},
  provider_events: [], notes: [], issues: [], identity: {}, provider_instrument_type: null, warnings: [],
  names: { name_en: "Good Co", name_ar: null }, identity_notes: [CONFLICT], selection: null, uses: [],
  display_blocked: "Withheld: an unresolved identity conflict names this ISIN." });
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    stagingSummary: () => Promise.resolve({ meta: META, data: { home_name: "review", adapter: "synthetic", series: 2,
      rejected: [], first_session: "2024-01-02", last_session: "2024-03-28", decision: null, warnings: [], master: null,
      identity_notes: [CONFLICT, PAIR],
      unresolved: { identity_conflicts: ["GOOD.CA"], currency_conflicts: [], index_levels_withheld: [], not_established: [] },
      uses: [], context_only: [] } }),
    stagingSeriesList: () => Promise.resolve({ meta: META, data: [ROW] }),
    stagingSeries: () => Promise.resolve({ meta: META, data: stagingSeriesPayload ?? defaultSeries() }),
  } };
});

import { TermCtx, type TermValue } from "./context";
import { EligibilityPanel } from "./panels/data";
import { CompanyPanel } from "./panels/market";

function mount(node: React.ReactNode) {
  const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview", series: "ser_good" }, go: () => undefined,
    report: undefined, rid: undefined, staging: true, openPanel: () => undefined };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><TermCtx.Provider value={value}>{node}</TermCtx.Provider></QueryClientProvider>);
}

afterEach(() => { stagingSeriesPayload = null; cleanup(); });

describe("unresolved identity conflicts in the staged views", () => {
  it("the eligibility panel lists the series an identity conflict withholds", async () => {
    mount(<EligibilityPanel />);
    const term = await screen.findByText("Identity conflicts");
    expect(term.nextElementSibling?.textContent).toBe("GOOD.CA");
    const text = document.body.textContent ?? "";
    expect(text).toMatch(/Unresolved identity conflict: Two issuers claim this ISIN\./);
    expect(text).toMatch(/PAIRA and PAIRB.*Two listings of one name/);                  // a relationship still reads as before
    expect(text).not.toMatch(/\{"isin"/);
  });

  it("a staged history names its conflict instead of an empty identity-conflict line", async () => {
    mount(<CompanyPanel />);
    await screen.findByText(/Withheld: an unresolved identity conflict/);
    const text = document.body.textContent ?? "";
    expect(text).toMatch(/Unresolved identity conflict: Two issuers claim this ISIN\./);
    expect(text).not.toMatch(/not merged: identity conflict\./);
  });

  it("a collector staged history shows its collector source instead of Yahoo expansion", async () => {
    stagingSeriesPayload = { ...defaultSeries(), display_blocked: null, identity_notes: [],
      derivation: { source: "EGX_PUBLIC_BETA", n_rows: 60 } };
    mount(<CompanyPanel />);
    await screen.findByText(/Collector source EGX_PUBLIC_BETA \(60 rows\)/);
    const text = document.body.textContent ?? "";
    expect(text).toContain("EGX_PUBLIC_BETA (collector staged history; research-only, not admitted for decisions)");
    expect(text).not.toContain("Yahoo chart API via the expansion package");
  });
});
