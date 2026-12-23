// @vitest-environment jsdom
// T-157: Home never shows a green regime for unknown or old data.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as S from "./schemas";

const mocks = vi.hoisted(() => ({ scanner: vi.fn() }));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  const never = () => new Promise(() => undefined);
  const api = Object.fromEntries(Object.keys(real.api).map((k) => [k, never]));
  return { ...real, api: { ...api, lakehouseAlphaScanner: mocks.scanner } };
});
import { Home } from "./shell/Home";

const scan = (o: object) => ({ data: S.LakehouseAlphaScanner.parse({
  label: "RESEARCH_ONLY", snapshot_id: "s", snapshot_sha256: "x", as_of_date: "2026-12-03", universe_count: 75, top_n: 0, sort: "mf_hrp",
  min_adv_egp: 0, regime_note: "", insider_flagged_count: 0, thin_adv_count: 0, tv_matched_count: 0, rows: [], ...o }) });
const show = () => render(<QueryClientProvider client={new QueryClient()}>
  <Home mode="real" reportsReady url={{ view: "home" } as never} go={() => undefined} /></QueryClientProvider>);
afterEach(cleanup);

it("shows the old-data message and drops the green pill", async () => {
  const msg = "OLD DATA: the newest prices are from 2026-12-03, 13 trading days behind 2026-12-22.";
  mocks.scanner.mockResolvedValue(scan({ regime_bm_above_10m_sma: true, data_lag_sessions: 13, risk_alerts: [msg] }));
  show();
  expect((await screen.findByRole("alert")).textContent).toBe(msg);
  expect(screen.getByText(/RISK-ON/).className).toContain("warn");
});

it("says the regime is unknown instead of RISK-ON", async () => {
  mocks.scanner.mockResolvedValue(scan({ regime_bm_above_10m_sma: null }));
  show();
  expect((await screen.findByText("REGIME UNKNOWN")).className).toContain("warn");
  expect(screen.queryByText(/RISK-ON/)).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("names background data that is old", async () => {
  mocks.scanner.mockResolvedValue(scan({ regime_bm_above_10m_sma: true, background_note: "Older background data: insider trades to 2026-11-25." }));
  show();
  expect(await screen.findByText(/insider trades to 2026-11-25/)).toBeTruthy();
});

it("stays green when the data are current", async () => {
  mocks.scanner.mockResolvedValue(scan({ regime_bm_above_10m_sma: true }));
  show();
  expect((await screen.findByText("RISK-ON")).className).toContain("ok");
});
