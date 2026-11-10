// @vitest-environment jsdom
// Broker fee estimate (T-063): the server's figures are shown as sent (worked example E10: brokerage 7.00 unverified,
// EGX 0.50 and stamp duty 2.50 verified, usable total 3.00), each status keeps its own words, a missing term shows
// "No amount" (never 0), a conflict shows every reading and picks none, and inputs reach the request.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "SYSTEM",
  generated_at: "2026-11-10T00:00:00Z", report: null, notes: [] };

function version(id: string, amount: string | null, extra: Record<string, unknown> = {}) {
  return { rule_id: id, identity: `${id}@0123456789abcdef`, origin: "REAL", verification: "VERIFIED", scope: "market=EGX",
    value: {}, effective_from: "2026-08-18", effective_to: null, primary_source: null, notes: null, amount,
    per_execution: amount ? [amount] : [], reason: "", ...extra };
}

function comp(component: string, status: string, amount: string | null, versions: unknown[], reason = "") {
  return { component, rule_type: component.split(":")[0], required: true, status, amount, versions, reason };
}

const DATA = {
  source: "home", source_note: "This home's rule versions usable in real mode.", mode: "real", broker: "thndr", plan: "standard",
  configured_broker: null, configured_plan: null, options: [{ broker: "thndr", plan: "standard" }, { broker: "thndr", plan: "trader" }],
  trade_date: "2026-11-10", side: "BUY", executions: [{ quantity: "500", price: "10.00", session: "2026-11-10", value: "5000.00" }],
  notional: "5000.00",
  components: [
    comp("COMMISSION:brokerage", "UNVERIFIED", "7.00", [version("thndr-std", "7.00", { verification: "UNVERIFIED" })], "no primary evidence"),
    comp("EXCHANGE_FEE:EGX", "VERIFIED", "0.50", [version("egx-fee", "0.50", { primary_source: "https://gazette.example sha256:abc" })]),
    comp("EXCHANGE_FEE:FRA", "MISSING", null, [], "no version applies on 2026-11-10"),
    comp("EXCHANGE_FEE:MCDR", "CONFLICT", null, [version("mcdr-a", "0.50"), version("mcdr-b", "0.63")], "2 versions tie"),
    comp("TAX", "VERIFIED", "2.50", [version("stamp", "2.50")]),
  ],
  usable_total: "3.00", complete: false, unresolved: ["COMMISSION:brokerage", "EXCHANGE_FEE:FRA", "EXCHANGE_FEE:MCDR"],
  what_if_low: null, what_if_high: null, identity: "feedfacecafebeef",
  unsupported: ["Same-session stamp duty adjustment is not represented."],
};

const getMock = vi.fn((_path: string, _schema: unknown) => Promise.resolve({ meta: META, data: DATA } as unknown));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, get: (path: string, schema: unknown) => getMock(path, schema) };
});

import { FeeEstimate, FeeEstimateSection } from "./pages/FeeEstimate";

afterEach(() => { cleanup(); getMock.mockClear(); });

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <FeeEstimateSection />
  </QueryClientProvider>);
}

describe("broker fee estimate", () => {
  it("parses the server's shape", () => {
    expect(FeeEstimate.safeParse(DATA).success).toBe(true);
  });

  it("shows each figure as sent, with its status words, and never a zero for a missing term", async () => {
    show();
    const brk = within(await screen.findByRole("article", { name: "COMMISSION:brokerage" }));
    expect(brk.getByText("Unverified candidate (what-if only)")).toBeTruthy();
    expect(brk.getByText(/What-if only: EGP 7\.00 \(not counted in the total\)/)).toBeTruthy();
    expect(brk.getAllByText(/EGP 7\.00/).length).toBeGreaterThan(0);
    const egx = within(screen.getByRole("article", { name: "EXCHANGE_FEE:EGX" }));
    expect(egx.getByText("Verified (primary evidence)")).toBeTruthy();
    expect(egx.getByText(/sha256:abc/)).toBeTruthy();
    const fra = within(screen.getByRole("article", { name: "EXCHANGE_FEE:FRA" }));
    expect(fra.getByText("Missing term (no amount)")).toBeTruthy();
    expect(fra.getByText(/No amount/)).toBeTruthy();
    expect(fra.queryByText(/EGP 0/)).toBeNull();
    const totals = within(screen.getByLabelText("Totals"));
    expect(totals.getByText("Total from usable terms: EGP 3.00")).toBeTruthy();
    expect(totals.getByText("Incomplete: 3 terms unresolved")).toBeTruthy();
    expect(totals.getByText(/No what-if total/)).toBeTruthy();
    expect(screen.getByText("Same-session stamp duty adjustment is not represented.")).toBeTruthy();
  });

  it("shows every conflicting reading and picks none", async () => {
    show();
    const mcdr = within(await screen.findByRole("article", { name: "EXCHANGE_FEE:MCDR" }));
    expect(mcdr.getByText("Conflicting readings (none chosen)")).toBeTruthy();
    expect(mcdr.getByText("mcdr-a@0123456789abcdef")).toBeTruthy();
    expect(mcdr.getByText("mcdr-b@0123456789abcdef")).toBeTruthy();
    expect(mcdr.getByText(/Each reading below; the estimate picks none/)).toBeTruthy();
  });

  it("never calls a demo-rule total verified, and shows a what-if range when readings conflict", async () => {
    const demo = { ...DATA, mode: "demo", complete: true, unresolved: [], usable_total: "7.00", what_if_low: "5.00",
      what_if_high: "7.00", components: [comp("COMMISSION:brokerage", "FIXTURE", "7.00", [version("fx", "7.00", { origin: "FIXTURE" })])] };
    getMock.mockImplementationOnce(() => Promise.resolve({ meta: META, data: demo } as unknown));
    show();
    const totals = within(await screen.findByLabelText("Totals"));
    expect(totals.getByText("Complete with demo rules (not verified)")).toBeTruthy();
    expect(totals.queryByText("Complete")).toBeNull();
    expect(totals.getByText(/EGP 5\.00 to EGP 7\.00/)).toBeTruthy();
  });

  it("shows the server's refusal instead of figures", async () => {
    getMock.mockImplementationOnce(() => Promise.reject(new Error("trade_date must be YYYY-MM-DD")));
    show();
    expect(await screen.findByText(/trade_date must be YYYY-MM-DD/)).toBeTruthy();
    expect(screen.queryByLabelText("Totals")).toBeNull();
  });

  it("sends the chosen broker, plan, date, side and fills", async () => {
    show();
    await screen.findByRole("article", { name: "TAX" });
    fireEvent.change(screen.getByLabelText("Broker"), { target: { value: "thndr" } });
    fireEvent.change(screen.getByLabelText("Plan"), { target: { value: "trader" } });
    fireEvent.change(screen.getByLabelText("Trade date"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("Side"), { target: { value: "SELL" } });
    fireEvent.change(screen.getByLabelText(/Fills/), { target: { value: "100@10.00,150@10.05" } });
    fireEvent.click(screen.getByRole("button", { name: "Estimate" }));
    await vi.waitFor(() => expect(getMock).toHaveBeenCalledTimes(2));
    const path = getMock.mock.calls[1]![0];
    const q = new URLSearchParams(path.split("?")[1]);
    expect(path.startsWith("/engine-settings/fee-estimate?")).toBe(true);
    expect([q.get("broker"), q.get("plan"), q.get("trade_date"), q.get("side"), q.get("fills"), q.get("source")])
      .toEqual(["thndr", "trader", "2026-12-01", "SELL", "100@10.00,150@10.05", "home"]);
  });
});
