// @vitest-environment jsdom
// The simple Stock page never shows another security in place of the one the address named (review of the F4 repair): a
// security that is not in the report, or a value that is not a valid identifier, is shown as unavailable and nothing is
// loaded for another security; only an address with no security falls back to the first one. Network layer mocked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UrlState } from "../lib";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const card = (security_id: string, ticker: string) => ({ security_id, ticker, name_en: `${ticker} Co`, name_ar: null,
  display_name: `${ticker} Co`, action: "HOLD", action_label: "Hold", action_explain: "", price: "10", currency: "EGP",
  price_session: "2025-08-18", price_status: "CURRENT", held_shares: null, net_opportunity: null, forecast_available: false,
  risk_level: null, reasons: [] });
const CARDS = [card("SEC_A", "AAA"), card("SEC_B", "BBB")];
const detailCalls: string[] = [];
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    securities: () => Promise.resolve({ meta: META, data: { securities: CARDS, total: 2 } }),
    security: (_rid: string, sid: string) => { detailCalls.push(sid); return new Promise(() => undefined); },   // stays loading
    prices: () => new Promise(() => undefined),
  } };
});

import { StockPage } from "./Stock";

const REPORT = { report_id: "rep_1", as_of_session: "2025-08-18", issued_at: "2025-08-18T14:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true };

function Harness({ initial }: { initial: UrlState }) {
  const [url, setUrl] = useState<UrlState>(initial);
  return <StockPage rid="rep_1" report={REPORT} url={url} go={(p) => setUrl((u) => ({ ...u, ...p }))} theme="light" mode="demo" />;
}

function mount(initial: UrlState) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><Harness initial={initial} /></QueryClientProvider>);
}

beforeEach(() => { detailCalls.length = 0; });
afterEach(cleanup);

describe("simple Stock page: the named security or an explicit 'not available'", () => {
  it("a security that is not in this report is shown as unavailable, and no other security is loaded", async () => {
    mount({ view: "stock", stock: "NOT_IN_REPORT" });
    expect(await screen.findByText(/NOT_IN_REPORT is not in this report/)).toBeTruthy();
    expect(detailCalls).toEqual([]);
  });

  it("a value that is not a valid identifier is shown as unavailable, and no other security is loaded", async () => {
    mount({ view: "stock", invalid: ["stock"] });
    expect(await screen.findByText(/not a valid identifier/)).toBeTruthy();
    expect(detailCalls).toEqual([]);
  });

  it("without a security in the address the first one is shown (positive control)", async () => {
    mount({ view: "stock" });
    await screen.findByRole("heading", { name: "Stock details" });
    expect(detailCalls).toEqual(["SEC_A"]);
  });

  it("picking a security from the finder replaces the unavailable one", async () => {
    const u = userEvent.setup();
    mount({ view: "stock", stock: "NOT_IN_REPORT" });
    await screen.findByText(/NOT_IN_REPORT is not in this report/);
    await u.click(screen.getByText("BBB"));
    expect(detailCalls).toEqual(["SEC_B"]);
    expect(screen.queryByText(/is not in this report/)).toBeNull();
  });
});
