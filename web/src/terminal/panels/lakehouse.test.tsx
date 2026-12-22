// @vitest-environment jsdom
// T-149 B18: the Arabic/English toggle, the glossary popover, the export links and the screener's filter expression.
// Perspective itself (WASM) is replaced by a probe that records what the panel gives it; the network layer is mocked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "RESEARCH", generated_at: "2026-12-02T00:00:00Z", report: null, notes: [] };
const SHA = "ab".repeat(32);
const STATUS = { meta: META, data: { label: "RESEARCH_ONLY", home: "lakehouse_v2", schema_version: "lakehouse/4", tables: [{ name: "securities", rows: 2 }],
  views: ["securities"], snapshot_id: "research_snapshot_20260303T230000000000Z", snapshot_sha256: SHA, knowledge_ts: "2026-03-03T23:00:00+00:00",
  batches: 3, exclusions: [], excluded_batches: [], ex_post_columns: ["ret_real", "ret_usd"],
  consensus_summary: { rule_version: "consensus/2", tiers: { A: { bars: 10, isins: 2 }, C: { bars: 5, isins: 1 } } } } };

const mocks = vi.hoisted(() => ({ status: vi.fn(), binary: vi.fn(), grid: vi.fn(), scanner: vi.fn(), portfolio: vi.fn(), save: vi.fn() }));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, getBinary: mocks.binary, api: { ...real.api, lakehouseStatus: mocks.status, lakehouseAlphaScanner: mocks.scanner,
    scannerPortfolio: mocks.portfolio, saveScannerPortfolio: mocks.save } };
});
vi.mock("./PerspectiveGrid", () => ({
  default: (p: { config: Record<string, unknown>; label: string; onSchema?: (t: Record<string, string>) => void }) => {
    mocks.grid(p.config);
    useEffect(() => { p.onSchema?.({ isin: "string", close: "float", tier: "string" }); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
    return <div role="region" aria-label={p.label} data-testid="grid" />;
  },
}));

import { LangToggle, reloadLang } from "../../i18n";
import { Glossary } from "../glossary";
import { buildFilter, loadScreens } from "../screener";
import { AlphaScannerPanel, ReturnsPanel, ScreenerPanel, UniversePanel } from "./lakehouse";
import * as S from "../../schemas";

const wrap = (ui: React.ReactElement) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

beforeEach(() => {
  localStorage.clear(); reloadLang();
  mocks.status.mockResolvedValue(STATUS); mocks.binary.mockResolvedValue(new ArrayBuffer(8)); mocks.grid.mockClear();
});
afterEach(() => { cleanup(); localStorage.clear(); reloadLang(); });

describe("Arabic / English toggle", () => {
  it("sets dir and lang on the root, translates the chrome, and persists", async () => {
    const user = userEvent.setup();
    render(<LangToggle />);
    expect(document.documentElement.dir).toBe("ltr");
    await user.click(screen.getByRole("button", { name: "العربية" }));
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
    expect(localStorage.getItem("egx-lang")).toBe("ar");
    expect(screen.getByRole("group", { name: "اللغة" })).toBeTruthy();
    reloadLang();                                   // a new visit reads the stored choice
    expect(document.documentElement.dir).toBe("rtl");
    await user.click(screen.getByRole("button", { name: "English" }));
    expect(document.documentElement.dir).toBe("ltr");
    expect(localStorage.getItem("egx-lang")).toBe("en");
  });
});

describe("glossary popover", () => {
  it("opens with aria-expanded, closes on Escape and returns focus to its button", async () => {
    const user = userEvent.setup();
    render(<Glossary term="tier A" />);
    const b = screen.getByRole("button", { name: /What is tier A/ });
    expect(b.getAttribute("aria-expanded")).toBe("false");
    await user.click(b);
    expect(b.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("note").textContent).toMatch(/at least three sources agree/);
    expect(b.getAttribute("aria-controls")).toBe(screen.getByRole("note").id);
    await user.keyboard("{Escape}");
    expect(b.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("note")).toBeNull();
    expect(document.activeElement).toBe(b);
  });
  it("is keyboard operable and closes on an outside click; every named term has an entry", async () => {
    const user = userEvent.setup();
    render(<Glossary term="DSR" />);
    screen.getByRole("button").focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("note")).toBeTruthy();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("note")).toBeNull();
    const { GLOSSARY } = await import("../glossary");
    for (const k of ["tier A", "tier B", "tier C", "tier D", "tier X", "consensus", "available_at", "nominal", "excess", "real", "usd", "ZRD",
      "Amihud", "Dimson beta", "FX beta", "DSR", "PBO", "MCS", "OWNER_SUPPLIED"]) expect(GLOSSARY[k]?.ar, k).toBeTruthy();
  });
});

describe("lakehouse panels", () => {
  it("shows RESEARCH_ONLY with the snapshot id and sha, and tier counts with glossary buttons", async () => {
    wrap(<UniversePanel />);
    expect(await screen.findByText(/research_snapshot_20260303T230000000000Z/)).toBeTruthy();
    expect(screen.getByText("RESEARCH_ONLY")).toBeTruthy();
    expect(screen.getByText(/sha256 abababababab/).getAttribute("title")).toBe(SHA);
    expect(screen.getByText(/2026-03-03T23:00:00\+00:00/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /What is tier A/ })).toBeTruthy();
  });

  it("says so when no research snapshot exists", async () => {
    mocks.status.mockResolvedValue({ ...STATUS, data: { ...STATUS.data, snapshot_id: null, snapshot_sha256: null, knowledge_ts: null, ex_post_columns: [] } });
    wrap(<UniversePanel />);
    expect(await screen.findByText("No research snapshot yet")).toBeTruthy();
  });

  it("export links go to the server's export route with the same filters and the chosen numeraire column", async () => {
    const user = userEvent.setup();
    wrap(<ReturnsPanel />);
    await waitFor(() => expect(mocks.binary).toHaveBeenCalledWith(
      `/api/v1/lakehouse/table/research_returns?columns=${encodeURIComponent("isin,trade_date,ret_nominal,flags,tier_t")}`));   // no ISIN needed
    expect(await screen.findByText(/Ex-post: ret_real, ret_usd/)).toBeTruthy();
    expect(screen.getByLabelText(/Real \(ex-post\)/, { selector: "input" })).toBeTruthy();
    expect(screen.getByLabelText(/Nominal/, { selector: "input" }).closest("label")!.textContent).not.toMatch(/ex-post/);
    await user.type(screen.getByLabelText(/ISIN codes/), "eg0001");
    await user.click(screen.getByLabelText(/Real/, { selector: "input" }));
    await user.click(screen.getByRole("button", { name: "Load" }));
    const csv = await screen.findByRole("link", { name: "Export CSV" });
    const cols = encodeURIComponent("isin,trade_date,ret_real,flags,tier_t");
    expect(csv.getAttribute("href")).toBe(`/api/v1/lakehouse/export/research_returns?isin=EG0001&columns=${cols}&format=csv`);
    expect(screen.getByRole("link", { name: "Export Parquet" }).getAttribute("href")).toBe(
      `/api/v1/lakehouse/export/research_returns?isin=EG0001&columns=${cols}&format=parquet`);
    await waitFor(() => expect(mocks.binary).toHaveBeenCalledWith(`/api/v1/lakehouse/table/research_returns?isin=EG0001&columns=${cols}`));
    await waitFor(() => expect(mocks.grid).toHaveBeenCalled());
    expect(mocks.grid.mock.calls.at(-1)![0]).toMatchObject({ plugin: "Datagrid", columns: ["trade_date", "ret_real", "flags", "tier_t"] });
  });

  it("a missing lakehouse shows the server's 503 message, not an empty grid", async () => {
    mocks.binary.mockRejectedValue(new Error("No lakehouse at X. Build one or set EGXLAB_LAKEHOUSE."));
    wrap(<UniversePanel />);
    expect(await screen.findByText(/EGXLAB_LAKEHOUSE/)).toBeTruthy();
    expect(screen.queryByTestId("grid")).toBeNull();
  });
});

describe("screener", () => {
  it("builds Perspective filter expressions: numbers as numbers, in-lists, null checks", () => {
    const types = { close: "float", tier: "string", n: "integer" };
    expect(buildFilter([
      { column: "close", op: ">", value: "12.5" }, { column: "tier", op: "in", value: "A, B" }, { column: "n", op: "==", value: "abc" },
      { column: "tier", op: "is null", value: "" }, { column: "tier", op: "==", value: "  " }, { column: "", op: "==", value: "x" },
    ], types)).toEqual([["close", ">", 12.5], ["tier", "in", ["A", "B"]], ["n", "==", "abc"], ["tier", "is null", null]]);
  });

  it("applies the conditions to the grid config and keeps saved screens in localStorage only", async () => {
    const user = userEvent.setup();
    wrap(<ScreenerPanel />);
    await screen.findByTestId("grid");
    await user.click(screen.getByRole("button", { name: "Add condition" }));
    await user.selectOptions(screen.getByLabelText("Column"), "close");
    await user.selectOptions(screen.getByLabelText("Operator"), ">=");
    await user.type(screen.getByLabelText("Value"), "10");
    await user.selectOptions(screen.getByLabelText("Match all"), "or");
    await user.click(screen.getByRole("button", { name: "Apply screen" }));
    await waitFor(() => expect(mocks.grid.mock.calls.at(-1)![0]).toMatchObject({ filter: [["close", ">=", 10]], filter_op: "or" }));
    await user.type(screen.getByLabelText("Name", { selector: "input" }), "liquid");
    await user.click(screen.getByRole("button", { name: "Save screen" }));
    expect(loadScreens()).toEqual([{ name: "liquid", view: "securities", isin: "", op: "or", conditions: [{ column: "close", op: ">=", value: "10" }] }]);
    expect(screen.getByRole("button", { name: "Open liquid" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Delete liquid" }));
    expect(loadScreens()).toEqual([]);
  });
});

describe("scanner and tracker (T-156)", () => {
  const row = S.LakehouseAlphaRow.parse({ isin: "EG1", ticker: "AAA", name: "Aaa", last_bar_date: "2026-12-21", close: 10, pct_of_52w_high: 90,
    mom_12_1_pct: 1, vol_60d_ann_pct: 1, down_vol_ann_pct: 1, med_adv_egp_m: 1, mf_score: 1, hdlv_score: 1, hrp_weight_pct: 5,
    delta_shares: 100, action: "BUY", trade_notional_egp: 1000, trade_fee_egp: 2 });
  const book = S.ScannerPortfolioOut.parse({ positions: { ZZZ: 7 }, cash_egp: 500, excluded_tickers: ["OLD"] });
  beforeEach(() => {
    mocks.scanner.mockResolvedValue({ meta: META, data: S.LakehouseAlphaScanner.parse({ label: "RESEARCH_ONLY", snapshot_id: "s", snapshot_sha256: SHA,
      as_of_date: "2026-12-21", universe_count: 1, top_n: 1, sort: "mf_hrp", min_adv_egp: 0, regime_note: "", insider_flagged_count: 0,
      thin_adv_count: 0, tv_matched_count: 0, mode: "rebalance", ledger_source: "scanner_portfolio", rows: [row] }) });
    mocks.portfolio.mockResolvedValue({ meta: META, data: book });
    mocks.save.mockReset();
  });

  it("Exclude sends only the exclusions, so holdings, cash and alerts cannot be reset", async () => {
    mocks.save.mockResolvedValue({ meta: META, data: book });
    const user = userEvent.setup();
    wrap(<AlphaScannerPanel />);
    await user.click(await screen.findByText("AAA"));
    await user.click(await screen.findByRole("button", { name: "Exclude AAA" }));
    await waitFor(() => expect(mocks.save).toHaveBeenCalledTimes(1));
    expect(mocks.save.mock.calls[0]?.[0]).toEqual({ excluded_tickers: ["AAA", "OLD"] });
  });

  it("a retried Log keeps its id, so the server can refuse to count the fill twice", async () => {
    mocks.save.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    wrap(<AlphaScannerPanel />);
    await screen.findByText("AAA");
    await user.click(screen.getByText("Rebalance vs Ledger"));
    await user.click(await screen.findByRole("button", { name: "Log" }));
    const confirm = screen.getByRole("button", { name: /Confirm & Update Tracker/ });
    await user.click(confirm);
    await waitFor(() => expect(mocks.save).toHaveBeenCalledTimes(1));
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
    await user.click(confirm);
    await waitFor(() => expect(mocks.save).toHaveBeenCalledTimes(2));
    const ids = mocks.save.mock.calls.map((c) => c[0].log_fill.tx_id);
    expect(ids[0]).toMatch(/^ui_AAA_/);
    expect(ids[1]).toBe(ids[0]);
  });
});
