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
        profile_id: "exec-liquid-bluechip",
        basis: "SCENARIO",
        label: "SCENARIO: Liquid large-cap assumption",
        identity: "exec-liquid-bluechip@0123456789abcdef",
        effective_from: "2026-01-01",
        fee_profile: "owner-flat-egp2",
        version: "1",
        half_spread_bps: "10",
        slippage_bps: "5",
        impact_bps_at_full_volume: "25",
        linear_impact_bps: "0",
        cash_reserve_pct: "5",
        min_trade_egp: "500",
        settlement_days: 2,
        excluded: [],
        provenance: "Shipped scenario assumption.",
        source: "shipped",
        versions: null,
        description: {},
      },
    ],
    default_profile: "exec-baseline-zero",
    editable: true,
    edit_note: "Shipped scenarios stay read-only; home-exec-* versions append.",
  },
};

const mocks = vi.hoisted(() => ({
  executionProfiles: vi.fn(),
  saveExecutionProfile: vi.fn(),
  session: vi.fn(),
}));

vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { BLANK_EXEC_DRAFT, buildExecutionBody, ExecutionSettingsSection } from "./pages/ExecutionSettings";

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ExecutionSettingsSection />
    </QueryClientProvider>
  );
}

beforeEach(() => {
  mocks.executionProfiles.mockReset().mockResolvedValue(SAMPLE);
  mocks.saveExecutionProfile.mockReset().mockResolvedValue({
    meta: META,
    data: { ok: true, message: "Saved execution scenario home-exec-blue version 1.", effect: "SCENARIO pinned." },
  });
  mocks.session.mockReset().mockResolvedValue({ meta: META, data: { home_id: "home-demo-1" } });
});
afterEach(cleanup);

describe("ExecutionSettingsSection", () => {
  it("validates home-exec-* draft and rejects >=100% cash reserve", () => {
    expect("refusal" in buildExecutionBody({ ...BLANK_EXEC_DRAFT, suffix: "bad name!", label: "ok" })).toBe(true);
    expect("refusal" in buildExecutionBody({ ...BLANK_EXEC_DRAFT, suffix: "ok", label: "ok", cashReservePct: "100" })).toBe(true);
    const built = buildExecutionBody({ ...BLANK_EXEC_DRAFT, suffix: "blue", label: "Bluechip" });
    expect("body" in built && built.body.profile_id).toBe("home-exec-blue");
  });

  it("renders shipped scenario, edits into home form, and posts with homeId guard", async () => {
    mount();
    expect(await screen.findByText("exec-liquid-bluechip")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy to home-exec-*" }));
    fireEvent.click(screen.getByRole("button", { name: "Save execution scenario" }));
    await waitFor(() => expect(mocks.saveExecutionProfile).toHaveBeenCalledTimes(1));
    const firstCall = mocks.saveExecutionProfile.mock.calls[0];
    expect(firstCall?.[0]?.profile_id).toBe("home-exec-exec-liquid-bluechip-copy");
    expect(firstCall?.[1]).toBe("home-demo-1");
    expect(await screen.findByText(/Saved execution scenario home-exec-blue/)).toBeTruthy();
  });
});
