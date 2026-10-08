// @vitest-environment jsdom
// The terminal company panel explains what its forecast ranges are and shows the measured record (audit F7): ranges are
// model-estimated intervals with nominal coverage; measured coverage comes only from scored forecasts, with its horizon,
// sample sizes and pooled scope; without scored forecasts it says there is no record. Only the network layer is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const CARD = { security_id: "DEMO-FXA", ticker: "FXA", name_en: "Fixture Alpha", name_ar: null, display_name: "Fixture Alpha",
  action: "HOLD", action_label: "Hold", action_explain: "Keep it.", price: "64.84", currency: "EGP", price_session: "2025-08-18",
  price_status: "CURRENT", held_shares: null, net_opportunity: null, forecast_available: true, risk_level: "MEDIUM", reasons: [] };
const fc = (horizon: number, semantics: string) => ({ horizon, kind: "90", median: "65", low90: "60", high90: "70", low50: "62",
  high50: "68", anchor: "64.84", model: "baseline.empirical.v1", evidence: "BASELINE", semantics, reasons: [],
  interval_basis: "historical_return_quantiles" });
let calibration: unknown = null;
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    securities: () => Promise.resolve({ meta: META, data: { securities: [CARD], total: 1 } }),
    security: () => Promise.resolve({ meta: META, data: {
      card: CARD, recommendation_reasons: [], proposed_qty_change: null, modeled_round_trip: null,
      cost_model_label: "Modeled fees: EGP 2 per executed order (owner assumption).", primary_horizon: 20,
      forecasts: [fc(5, "SEM-5: a central 90% interval taken from this security's own past 5-session price moves."),
        fc(20, "SEM-20: a central 90% interval taken from this security's own past 20-session price moves.")],
      forecast_note: "Forecasts are endpoint estimates.", calibration, confidence_label: "Low",
      confidence_explain: "The record is short.",
      risk: { level: "MEDIUM", label: "Medium risk", explain: "", volatility_ann: null, downside_q05_20d: null, concentration: null,
        days_to_exit: null, vetoes: [] }, exit_conditions: [], news: [], technical: {} } }),
  } };
});

import { TermCtx, type TermValue } from "./context";
import { CompanyPanel } from "./panels/market";

const REPORT = { report_id: "rep_1", as_of_session: "2025-08-18", issued_at: "2025-08-18T14:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true };

function mount() {
  const value: TermValue = { mode: "demo", theme: "dark", url: { view: "overview", stock: "DEMO-FXA" }, go: () => undefined,
    report: REPORT, rid: "rep_1", staging: false, openPanel: () => undefined };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><TermCtx.Provider value={value}><CompanyPanel /></TermCtx.Provider></QueryClientProvider>);
}

afterEach(cleanup);

describe("terminal company panel: forecast meaning and measured record", () => {
  it("shows each horizon's meaning and the pooled, primary-horizon measured record against its nominal coverage", async () => {
    calibration = { horizon: 20, nominal: 0.9, empirical_coverage: 0.6, n_scored: 120, n_effective: 6, interval: "90",
      scope: "pooled_all_followed_securities", model: "baseline.empirical.v1",
      sample: "Measured on matured, scored forecasts pooled across all followed securities, for the 20-session horizon only." };
    mount();
    await screen.findByText(/Measured record: Low/);
    const text = document.body.textContent ?? "";
    expect(text).toMatch(/SEM-5/);
    expect(text).toMatch(/SEM-20/);
    expect(text).toMatch(/contained the outcome 60\.00% of the time/);
    expect(text).toMatch(/nominal 90\.00%/);
    expect(text).toMatch(/20-session horizon only, pooled across all followed securities/);
    expect(text).toMatch(/5 sessions have no measured record/);
    expect(text).not.toMatch(/past outcomes|9 in 10/);
  });

  it("says there is no measured record when nothing has been scored", async () => {
    calibration = null;
    mount();
    await screen.findByText(/Measured record: Low/);
    expect(document.body.textContent).toMatch(/No measured record yet/);
  });
});
