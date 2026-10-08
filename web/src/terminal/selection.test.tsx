// @vitest-environment jsdom
// The linked selection. An EXPLICIT selection from the address bar (a staged `series` or a report `stock`) that cannot be
// resolved must stay visibly loading / unavailable / failed until it resolves or the user deliberately picks something
// else. It must never turn into a different security (and with it a different data category). Only when the address bar
// names nothing does the first report security become the default. Driven through the real terminal on a narrow screen
// (one panel at a time) with only the network layer replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UrlState } from "../lib";
import type { TReportRef } from "../schemas";

const meta = (context: string, mode: "demo" | "real") => ({
  api_version: "egx-api/1", mode, demo: mode === "demo", origins: [], context, generated_at: "2026-10-07T00:00:00Z",
  report: null, notes: [],
});
const card = (sid: string, ticker: string, name: string) => ({
  security_id: sid, ticker, name_en: name, name_ar: null, display_name: name, action: "ABSTAIN", action_label: "No recommendation",
  action_explain: "", price: null, currency: "EGP", price_session: null, price_status: "NONE", held_shares: null,
  net_opportunity: null, forecast_available: false, risk_level: null, reasons: [],
});
// The report's securities and the staged histories are deliberately DIFFERENT issuers, so a silent switch is visible.
const CARDS = [card("rep-sec-1", "FIRST", "First Report Co"), card("rep-sec-2", "SECOND", "Second Report Co")];
const STAGED = [{
  series_id: "ser_abuk", symbol: "ABUK.CA", isin: "EGS38191C010", currency: "EGP", first_session: "2003-01-01",
  last_session: "2026-10-05", n_rows: 6104, price_basis: "UNKNOWN", listing_status: "current_snapshot_only",
  name_en: "Abou Kir Fertilizers", name_ar: null, identity_flag: null,
}];

type Mode = "demo" | "real";
let mode: Mode = "real";
let staged: "ok" | "empty" | "fail" | "notfound" | "gated" = "ok";
let securities: "ok" | "fail" = "ok";
let release: () => void = () => undefined;
const calls: string[] = [];
const writes = vi.fn();

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return {
    ...real,
    api: {
      ...real.api,
      securities: () => {
        calls.push("securities");
        return securities === "fail" ? Promise.reject(new real.ApiError(500, "internal", "The report could not be read"))
          : Promise.resolve({ meta: meta("REPORT_SNAPSHOT", mode), data: { securities: CARDS, total: CARDS.length } });
      },
      stagingSeriesList: () => {
        calls.push("staging-series");
        const ok = { meta: meta("STAGING_DESCRIPTIVE", mode), data: STAGED };
        if (staged === "fail") return Promise.reject(new real.ApiError(500, "internal", "The staged list could not be read"));
        if (staged === "notfound") return Promise.reject(new real.ApiError(404, "not_found", "No staging home is configured"));
        if (staged === "empty") return Promise.resolve({ ...ok, data: [] });
        if (staged === "gated") return new Promise((res) => { release = () => res(ok); });
        return Promise.resolve(ok);
      },
      stagingSeries: () => Promise.resolve({ meta: meta("STAGING_DESCRIPTIVE", mode), data: {
        ...STAGED[0], price_field: "close", points: [{ session: "2026-10-05", close: 1 }], source_url: null, observations: [],
        derivation: {}, provider_events: [], notes: [], issues: [], identity: {}, provider_instrument_type: "MUTUALFUND",
        warnings: ["Research-only data: not admitted for recommendations, forecasts, portfolio values or strategy tests."],
        names: { name_en: "Abou Kir Fertilizers" }, identity_notes: [], selection: null, display_blocked: null,
        uses: [{ use: "recommendation", label: "Recommendations", decision: "NEVER", recorded: null, reasons: ["never"] }] } }),
      security: (_rid: string, sid: string) => {
        const c = CARDS.find((x) => x.security_id === sid)!;
        return Promise.resolve({ meta: meta("REPORT_SNAPSHOT", mode), data: { card: c, forecasts: [], recommendation_reasons: [],
          proposed_qty_change: null, primary_horizon: 20, forecast_note: "", confidence_label: "", cost_model_label: "",
          risk: { label: "Not available", volatility_ann: null, downside_q05_20d: null, concentration: null, days_to_exit: null, vetoes: [] } } });
      },
      action: (...a: unknown[]) => { writes(...a); return Promise.reject(new Error("no writes expected")); },
      saveLayout: (...a: unknown[]) => { writes(...a); return Promise.reject(new Error("no writes expected")); },
    },
  };
});

import { Terminal } from "./Terminal";
import { TermCtx, type TermValue, useSelection, useSelectionState } from "./context";

const REPORT = { report_id: "rep_1", as_of_session: "2026-10-06", issued_at: "2026-10-06T17:33:00Z", origin: "REAL",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true } as TReportRef;

function Harness({ initial, m }: { initial: UrlState; m: Mode }) {
  const [url, setUrl] = useState<UrlState>(initial);
  return (
    <Terminal url={url} go={(p) => setUrl((u) => ({ ...u, ...p }))} mode={m} homeName="test" reports={[REPORT]} report={REPORT}
      reportsReady theme="dark" setTheme={() => undefined} />
  );
}

function mount(initial: UrlState, m: Mode = "real") {
  mode = m;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><Harness initial={initial} m={m} /></QueryClientProvider>);
}

const COMPANY: UrlState = { view: "overview", ws: "company" };      // narrow screens open on the Company panel
const bar = () => document.querySelector("footer.t-status") as HTMLElement;
const linked = () => within(bar()).queryByText(/Linked 1:/);

beforeEach(() => {
  mode = "real"; staged = "ok"; securities = "ok"; release = () => undefined;
  calls.length = 0;
  writes.mockReset();
  window.matchMedia = ((q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => {},
    removeEventListener: () => {}, onchange: null, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
afterEach(cleanup);

describe("an unavailable explicit staged selection never becomes another security", () => {
  it("a staged id that is not in the list shows 'not available' in the panels and the status bar", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, series: "ser_missing" });
    expect(await screen.findByText(/The selected staged history ser_missing is not available/)).toBeTruthy();
    expect(screen.getByText(/pick another security/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();     // not the first report security
    expect(screen.queryByText(/First Report Co/)).toBeNull();
    expect(linked()).toBeNull();                                                           // not "Linked 1: FIRST (report snapshot)"
    expect(bar().textContent).toMatch(/ser_missing/);
    expect(bar().textContent).toMatch(/not available/);
    expect(bar().textContent).not.toMatch(/FIRST/);

    await u.selectOptions(screen.getByLabelText("Panel"), "price");                        // the price chart says the same
    expect(await screen.findByText(/The selected staged history ser_missing is not available/)).toBeTruthy();
    expect(screen.queryByText(/FIRST/)).toBeNull();
    expect(writes).not.toHaveBeenCalled();
  });

  it("while the staged list is still loading the selection is loading, not a fallback", async () => {
    staged = "gated";
    const u = userEvent.setup();
    mount({ ...COMPANY, series: "ser_abuk" });
    expect(await screen.findByText(/Loading the selected staged history ser_abuk/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
    expect(bar().textContent).toMatch(/ser_abuk/);
    await u.selectOptions(screen.getByLabelText("Panel"), "price");
    expect(await screen.findByText(/Loading the selected staged history ser_abuk/)).toBeTruthy();
    expect(screen.queryByText(/FIRST/)).toBeNull();

    release();                                                                             // the list arrives: it resolves
    expect(await within(bar()).findByText(/Linked 1: ABUK\.CA \(research-only staged history\)/)).toBeTruthy();
  });

  it("when the staged request fails the selection is an error, not a fallback", async () => {
    staged = "fail";
    mount({ ...COMPANY, series: "ser_abuk" });
    expect(await screen.findByText(/The selected staged history ser_abuk is not available/)).toBeTruthy();
    expect(screen.getByText(/The staged list could not be read/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
    expect(bar().textContent).not.toMatch(/FIRST/);
  });

  it("when no staging home is configured (404) the selection is unavailable, not a fallback", async () => {
    staged = "notfound";
    mount({ ...COMPANY, series: "ser_abuk" });
    expect(await screen.findByText(/The selected staged history ser_abuk is not available/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
  });

  it("in demo mode, where staged data are never offered, an explicit series is unavailable and nothing is requested", async () => {
    mount({ ...COMPANY, series: "ser_abuk" }, "demo");
    expect(await screen.findByText(/The selected staged history ser_abuk is not available/)).toBeTruthy();
    expect(screen.getByText(/not offered in demo mode/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
    expect(calls).not.toContain("staging-series");
  });
});

describe("an unavailable explicit report security never becomes another security", () => {
  it("a report security id that is not in the report shows 'not available'", async () => {
    mount({ ...COMPANY, stock: "no-such-security" });
    expect(await screen.findByText(/The selected report security no-such-security is not available/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
    expect(bar().textContent).toMatch(/no-such-security/);
    expect(bar().textContent).not.toMatch(/FIRST/);
  });

  it("when the report's securities cannot be loaded the explicit selection is an error", async () => {
    securities = "fail";
    mount({ ...COMPANY, stock: "rep-sec-2" });
    expect(await screen.findByText(/The selected report security rep-sec-2 is not available/)).toBeTruthy();
    expect(screen.getByText(/The report could not be read/)).toBeTruthy();
    expect(linked()).toBeNull();
  });
});

describe("a malformed selection in the address is unavailable, not silently dropped (review of the F4 repair)", () => {
  it("an invalid stock identifier shows 'not available' instead of the first report security", async () => {
    mount({ ...COMPANY, invalid: ["stock"] });
    expect(await screen.findByText(/not a valid identifier/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /FIRST in this report/ })).toBeNull();
    expect(linked()).toBeNull();
  });

  it("an invalid series identifier is unavailable as a staged history, and picking a security replaces it", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, invalid: ["series"] });
    expect(await screen.findByText(/selected staged history .* is not available: .*not a valid identifier/)).toBeTruthy();
    await u.type(screen.getByRole("combobox", { name: /Search securities/ }), "second");
    await u.keyboard("{Enter}");
    expect(await screen.findByRole("region", { name: "SECOND in this report" })).toBeTruthy();
    expect(screen.queryByText(/not a valid identifier/)).toBeNull();
  });
});

describe("selections that do resolve (positive controls)", () => {
  it("with no explicit selection the first report security is the default", async () => {
    mount(COMPANY);
    expect(await screen.findByRole("region", { name: "FIRST in this report" })).toBeTruthy();
    expect(await within(bar()).findByText(/Linked 1: FIRST \(report snapshot\)/)).toBeTruthy();
  });

  it("an explicit valid report security is shown", async () => {
    mount({ ...COMPANY, stock: "rep-sec-2" });
    expect(await screen.findByRole("region", { name: "SECOND in this report" })).toBeTruthy();
    expect(await within(bar()).findByText(/Linked 1: SECOND \(report snapshot\)/)).toBeTruthy();
  });

  it("an explicit valid staged history is shown as staged, apart from report securities", async () => {
    mount({ ...COMPANY, series: "ser_abuk" });
    expect(await screen.findByText("Not admitted for decisions")).toBeTruthy();
    expect(await within(bar()).findByText(/Linked 1: ABUK\.CA \(research-only staged history\)/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: /in this report/ })).toBeNull();
  });
});

describe("deliberately picking a security replaces an unresolved selection", () => {
  it("picking a report security in the search box", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, series: "ser_missing" });
    await screen.findByText(/The selected staged history ser_missing is not available/);
    await u.type(screen.getByRole("combobox", { name: /Search securities/ }), "second");
    await u.keyboard("{Enter}");
    expect(await screen.findByRole("region", { name: "SECOND in this report" })).toBeTruthy();
    expect(await within(bar()).findByText(/Linked 1: SECOND \(report snapshot\)/)).toBeTruthy();
    expect(screen.queryByText(/is not available/)).toBeNull();
  });

  it("picking a staged history in the search box", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, stock: "no-such-security" });
    await screen.findByText(/The selected report security no-such-security is not available/);
    await u.type(screen.getByRole("combobox", { name: /Search securities/ }), "abuk");
    await u.keyboard("{Enter}");
    expect(await within(bar()).findByText(/Linked 1: ABUK\.CA \(research-only staged history\)/)).toBeTruthy();
    expect(screen.queryByText(/is not available/)).toBeNull();
  });

  it("picking a row in the watchlist", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, series: "ser_missing" });
    await screen.findByText(/The selected staged history ser_missing is not available/);
    await u.selectOptions(screen.getByLabelText("Panel"), "securities");
    await u.click(await screen.findByRole("row", { name: /SECOND/ }));
    expect(await within(bar()).findByText(/Linked 1: SECOND \(report snapshot\)/)).toBeTruthy();
    await u.selectOptions(screen.getByLabelText("Panel"), "company");
    expect(await screen.findByRole("region", { name: "SECOND in this report" })).toBeTruthy();
  });

  it("picking a row in the staged list", async () => {
    const u = userEvent.setup();
    mount({ ...COMPANY, series: "ser_missing" });
    await screen.findByText(/The selected staged history ser_missing is not available/);
    await u.selectOptions(screen.getByLabelText("Panel"), "staged");
    await u.click(await screen.findByRole("row", { name: /ABUK\.CA/ }));
    expect(await within(bar()).findByText(/Linked 1: ABUK\.CA \(research-only staged history\)/)).toBeTruthy();
  });
});

// ------------------------------------------------------------------------------------------------ the hooks themselves
describe("useSelectionState / useSelection", () => {
  function setup(url: UrlState, over: Partial<TermValue> = {}) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const value: TermValue = { mode: "real", theme: "dark", url, staging: true, rid: "rep_1", report: REPORT, go: () => undefined,
      openPanel: () => undefined, ...over };
    const wrapper = ({ children }: { children: ReactNode }) =>
      <QueryClientProvider client={qc}><TermCtx.Provider value={value}>{children}</TermCtx.Provider></QueryClientProvider>;
    return renderHook(() => ({ state: useSelectionState(), sel: useSelection() }), { wrapper });
  }

  it("an explicit missing staged id is 'missing' and resolves to no selection (not to the first report security)", async () => {
    const { result } = setup({ view: "overview", series: "ser_missing" });
    await waitFor(() => expect(result.current.state.status).toBe("missing"));
    expect(result.current.state).toMatchObject({ status: "missing", kind: "STAGING_DESCRIPTIVE", id: "ser_missing" });
    expect(result.current.sel).toBeNull();
  });

  it("loading, then resolved, for a staged id whose list is still on its way", async () => {
    staged = "gated";
    const { result } = setup({ view: "overview", series: "ser_abuk" });
    await waitFor(() => expect(calls).toContain("staging-series"));
    expect(result.current.state).toMatchObject({ status: "loading", kind: "STAGING_DESCRIPTIVE", id: "ser_abuk" });
    expect(result.current.sel).toBeNull();
    release();
    await waitFor(() => expect(result.current.state.status).toBe("resolved"));
    expect(result.current.sel).toMatchObject({ kind: "STAGING_DESCRIPTIVE", id: "ser_abuk", ticker: "ABUK.CA" });
  });

  it("a failed staged request is an 'error' that carries the message", async () => {
    staged = "fail";
    const { result } = setup({ view: "overview", series: "ser_abuk" });
    await waitFor(() => expect(result.current.state.status).toBe("error"));
    expect(result.current.state).toMatchObject({ status: "error", kind: "STAGING_DESCRIPTIVE", id: "ser_abuk",
      message: "The staged list could not be read" });
    expect(result.current.sel).toBeNull();
  });

  it("an explicit report security that is not in the report is 'missing'", async () => {
    const { result } = setup({ view: "overview", stock: "no-such-security" });
    await waitFor(() => expect(result.current.state.status).toBe("missing"));
    expect(result.current.state).toMatchObject({ kind: "REPORT_SNAPSHOT", id: "no-such-security" });
    expect(result.current.sel).toBeNull();
  });

  it("without an explicit selection the first report security is resolved by default", async () => {
    const { result } = setup({ view: "overview" });
    await waitFor(() => expect(result.current.state.status).toBe("resolved"));
    expect(result.current.sel).toMatchObject({ kind: "REPORT_SNAPSHOT", id: "rep-sec-1", ticker: "FIRST" });
  });

  it("is 'none' when nothing is explicit and there is no report to default from", () => {
    const { result } = setup({ view: "overview" }, { rid: undefined, report: undefined });
    expect(result.current.state).toEqual({ status: "none" });
    expect(result.current.sel).toBeNull();
  });
});
