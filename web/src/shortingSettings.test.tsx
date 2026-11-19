// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = {
  api_version: "egx-api/1",
  mode: "demo",
  demo: true,
  origins: ["DEMO"],
  context: "SYSTEM",
  generated_at: "2026-11-19T00:00:00Z",
  report: null,
  notes: [],
};

const SAMPLE = {
  meta: META,
  data: {
    profiles: [
      {
        profile_id: "short-disabled-long-only",
        label: "Long-only baseline (short selling disabled)",
        enabled: false,
        basis: "LONG_ONLY_DISABLED",
        effective_from: "2023-09-25",
        annual_borrow_bps: null,
        short_rebate_bps_annual: "0",
        locate_fee_egp: "0",
        initial_cash_margin_pct: "0",
        maintenance_coverage_pct: "100",
        cure_days: 0,
        max_short_exposure_pct: "0",
        max_single_position_pct: "0",
        uptick_rule_required: true,
        dividend_in_lieu_multiplier: "1",
        eligible_strategies: [],
        version: "1",
        real_market_execution_allowed: false,
        rule7_status: "UNAMENDED_WORKER_RULE_7_REAL_BLOCKED",
        provenance: "Default long-only.",
        source: "shipped",
        versions: null,
        identity: "short-disabled-long-only@1234",
        description: {},
      },
      {
        profile_id: "short-competition-fra155",
        label: "HYPOTHETICAL COMPETITION: FRA 155/2026",
        enabled: true,
        basis: "HYPOTHETICAL_COMPETITION_SHORTING",
        effective_from: "2026-11-01",
        annual_borrow_bps: "350",
        short_rebate_bps_annual: "0",
        locate_fee_egp: "25",
        initial_cash_margin_pct: "50",
        maintenance_coverage_pct: "140",
        cure_days: 2,
        max_short_exposure_pct: "30",
        max_single_position_pct: "10",
        uptick_rule_required: true,
        dividend_in_lieu_multiplier: "1",
        eligible_strategies: ["pairs", "factors", "hedge"],
        version: "1",
        real_market_execution_allowed: false,
        rule7_status: "UNAMENDED_WORKER_RULE_7_REAL_BLOCKED",
        provenance: "FRA 155/2026 hypothetical.",
        source: "shipped",
        versions: null,
        identity: "short-competition-fra155@abcd",
        description: {},
      },
    ],
    default_profile: "short-disabled-long-only",
    real_market_blocked: true,
    real_market_reason: "UNVERIFIED_EGX_SHORT_RULES: blocked for real EGX trades.",
    editable: true,
    edit_note: "Default paths stay long-only.",
  },
};

const mocks = vi.hoisted(() => ({
  shortingProfiles: vi.fn(),
  saveShortingProfile: vi.fn(),
  compareShorting: vi.fn(),
  session: vi.fn(),
}));

vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { BLANK_SHORT_DRAFT, buildShortBody, ShortingSettingsSection } from "./pages/ShortingSettings";

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ShortingSettingsSection />
    </QueryClientProvider>
  );
}

beforeEach(() => {
  mocks.shortingProfiles.mockReset().mockResolvedValue(SAMPLE);
  mocks.saveShortingProfile.mockReset().mockResolvedValue({
    meta: META,
    data: { ok: true, message: "Saved shorting profile home-short-comp version 1.", effect: "HYPOTHETICAL" },
  });
  mocks.compareShorting.mockReset().mockResolvedValue({
    meta: META,
    data: {
      evidence_status: "HYPOTHETICAL_COMPETITION_SHORTING",
      real_market_execution_allowed: false,
      baseline_kind: "FLAT_CASH_NO_SHORT",
      note: "Synthetic check",
      long_only: { net_return: 0 },
      short_enabled: { net_return: 0.015, borrow_cost_egp: "1.92", forced_covers: 0, margin_insufficient_blocks: 0 },
      net_return_diff: 0.015,
    },
  });
  mocks.session.mockReset().mockResolvedValue({ meta: META, data: { home_id: "home-demo-1" } });
});
afterEach(cleanup);

describe("ShortingSettingsSection", () => {
  it("refuses maintenance >= initial total coverage and saves valid home-short-* draft", () => {
    expect("refusal" in buildShortBody({ ...BLANK_SHORT_DRAFT, suffix: "x", label: "ok", maintenanceCoveragePct: "150", initialCashMarginPct: "50" })).toBe(true);
    const built = buildShortBody({ ...BLANK_SHORT_DRAFT, suffix: "comp", label: "Comp pairs" });
    expect("body" in built && built.body.profile_id).toBe("home-short-comp");
  });

  it("displays real-market block notice, saves profile, and renders comparison", async () => {
    mount();
    expect(await screen.findByText(/UNVERIFIED_EGX_SHORT_RULES/i)).toBeTruthy();
    const btns = screen.getAllByRole("button", { name: "Copy to home-short-*" });
    fireEvent.click(btns[1]!);
    fireEvent.click(screen.getByRole("button", { name: "Save shorting profile" }));
    await waitFor(() => expect(mocks.saveShortingProfile).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Saved shorting profile home-short-comp/)).toBeTruthy();

    const cmpBtns = screen.getAllByRole("button", { name: /Compare vs no-short \(flat cash\)/i });
    fireEvent.click(cmpBtns[1]!);
    expect(await screen.findByText(/Side-by-side synthetic check/)).toBeTruthy();
    expect(screen.getByText(/No-short \(flat cash\) net:/i)).toBeTruthy();
  });
});
