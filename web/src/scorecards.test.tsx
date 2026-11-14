// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, fetchScorecards } from "./api";
import { ScorecardsSection } from "./pages/Scorecards";
import type { TMeta, TScorecardsOut } from "./schemas";

const BASE_META: TMeta = {
  api_version: "egx-api/1",
  mode: "real",
  demo: false,
  origins: ["REAL", "MANUAL"],
  context: "RESEARCH",
  generated_at: "2026-11-14T12:00:00Z",
  report: null,
  notes: [],
};

function sampleScorecards(): TScorecardsOut {
  return {
    as_of: "2026-11-12T18:00:00+02:00",
    calendar_verification: "UNVERIFIED",
    excluded_other_origin: 1,
    notes: [
      "As-of evaluation only: outcomes exclude price bars and revisions recorded after the queried as_of timestamp.",
      "EGX calendar status is UNVERIFIED: REAL forward results stay FORWARD_WITHHELD until the calendar is verified.",
    ],
    scorecards: [
      {
        contract_version: "scorecard/1",
        selection_id: "sc_real@2026-11-09#r0",
        scorecard_id: "sc_real",
        revision: 0,
        supersedes: null,
        correction_reason: null,
        superseded_by: "sc_real@2026-11-09#r1",
        origin: "REAL",
        process_frozen_at: "2026-11-09T15:00:00+02:00",
        issued_at: "2026-11-09T16:00:00+02:00",
        anchor_session: "2026-11-09",
        horizon_sessions: 2,
        model_id: "m1",
        model_config_hash: "cfg1",
        engine_version: "1.0",
        baseline_model_id: "cash_flat",
        cost: {
          round_trip_bps: "220",
          basis: "SCENARIO: Percent 1.1% per side",
          profile_id: "scenario-pct-1.1",
          profile_version: "1@abc123def456",
        },
        as_of: "2026-11-12T18:00:00+02:00",
        entry_session: "2026-11-10",
        exit_session: "2026-11-12",
        matures_at: "2026-11-12T15:00:00+02:00",
        counts: { PENDING: 0, MATURED: 1, ABSTAINED: 1, UNAVAILABLE: 0 },
        mean_net_return: "0.078",
        baseline_mean_net_return: "0",
        evidence_class: "FORWARD_WITHHELD",
        evidence_reasons: ["a price bar used is not VERIFIED"],
        historical_evaluation: "NOT_APPLICABLE: a forward scorecard scores frozen selections forward; it does not evaluate history",
        limitations: ["daily close-to-close at the next eligible session; daily OHLCV cannot prove intraday fills"],
        entries: [
          {
            security_id: "sec_comi",
            direction: "LONG",
            status: "MATURED",
            reason: null,
            abstain_reason: null,
            input_bar_version: 1,
            input_recorded_at: "2026-11-09T15:00:00+02:00",
            entry_bar_version: 1,
            exit_bar_version: 1,
            gross_return: "0.1",
            net_return: "0.078",
            forward_status: "PROSPECTIVE",
            forward_reasons: [],
            forward_version: "forward-evidence/1",
            bar_origins: ["REAL"],
            bars_verified: true,
          },
          {
            security_id: "sec_etel",
            direction: "ABSTAIN",
            status: "ABSTAINED",
            reason: "liquidity_screen",
            abstain_reason: "liquidity_screen",
            input_bar_version: null,
            input_recorded_at: null,
            entry_bar_version: null,
            exit_bar_version: null,
            gross_return: null,
            net_return: null,
            forward_status: null,
            forward_reasons: [],
            forward_version: null,
            bar_origins: [],
            bars_verified: false,
          },
        ],
        baseline_entries: [],
      },
      {
        contract_version: "scorecard/1",
        selection_id: "sc_pend@2026-11-11#r0",
        scorecard_id: "sc_pend",
        revision: 0,
        supersedes: null,
        correction_reason: null,
        superseded_by: null,
        origin: "FIXTURE",
        process_frozen_at: "2026-11-11T15:00:00+02:00",
        issued_at: "2026-11-11T16:00:00+02:00",
        anchor_session: "2026-11-11",
        horizon_sessions: 3,
        model_id: "m_fix",
        model_config_hash: "cfgf",
        engine_version: "1.0",
        baseline_model_id: "cash_flat",
        cost: {
          round_trip_bps: "4",
          basis: "OWNER_MODEL: Fixed 2 EGP per order",
          profile_id: "owner-flat-egp2",
          profile_version: null,
        },
        as_of: "2026-11-12T18:00:00+02:00",
        entry_session: "2026-11-12",
        exit_session: "2026-11-16",
        matures_at: "2026-11-16T15:00:00+02:00",
        counts: { PENDING: 1, MATURED: 0, ABSTAINED: 0, UNAVAILABLE: 0 },
        mean_net_return: null,
        baseline_mean_net_return: null,
        evidence_class: "SOFTWARE_VERIFICATION_ONLY",
        evidence_reasons: ["the selection or a price bar it uses is FIXTURE/DEMO"],
        historical_evaluation: "NOT_APPLICABLE",
        limitations: [],
        entries: [
          {
            security_id: "sec_pend",
            direction: "LONG",
            status: "PENDING",
            reason: "matures at 2026-11-16T15:00:00+02:00",
            abstain_reason: null,
            input_bar_version: 1,
            input_recorded_at: "2026-11-11T15:00:00+02:00",
            entry_bar_version: null,
            exit_bar_version: null,
            gross_return: null,
            net_return: null,
            forward_status: null,
            forward_reasons: [],
            forward_version: null,
            bar_origins: [],
            bars_verified: false,
          },
        ],
        baseline_entries: [],
      },
    ],
  };
}

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ScorecardsSection", () => {
  it("renders scorecard evidence classes, cost profiles, excluded origin note, and non-zero abstention/pending rows", async () => {
    const loader = vi.fn().mockResolvedValue({ meta: BASE_META, data: sampleScorecards() });
    renderWithQuery(<ScorecardsSection load={loader} />);

    await screen.findByText("sc_real@2026-11-09#r0");
    expect(screen.getByText(/EGX calendar:\s*UNVERIFIED/i)).toBeTruthy();
    expect(screen.getByText(/1 selection\(s\) from other origin\(s\) excluded/i)).toBeTruthy();
    expect(screen.getByText(/Forward evidence withheld/i)).toBeTruthy();
    expect(screen.getByText(/Software verification only/i)).toBeTruthy();
    expect(screen.getByText(/Superseded by/i)).toBeTruthy();
    expect(screen.getByText("sc_real@2026-11-09#r1")).toBeTruthy();
    expect(screen.getByText(/scenario-pct-1\.1/i)).toBeTruthy();
    expect(screen.getAllByText(/\+7\.80%/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("liquidity_screen")).toBeTruthy();
    expect(screen.getAllByText("Not available").length).toBeGreaterThanOrEqual(2);
  });

  it("queries with user-entered scorecard_id and as_of filters and resets cleanly", async () => {
    const loader = vi.fn().mockResolvedValue({ meta: BASE_META, data: sampleScorecards() });
    renderWithQuery(<ScorecardsSection load={loader} />);
    await screen.findByText("sc_real@2026-11-09#r0");

    fireEvent.change(screen.getByLabelText(/Scorecard filter/i), { target: { value: "sc_real" } });
    fireEvent.change(screen.getByLabelText(/As-of replay time/i), { target: { value: "2026-11-11T12:00:00+02:00" } });
    fireEvent.click(screen.getByRole("button", { name: /Apply replay filter/i }));

    await waitFor(() => {
      expect(loader).toHaveBeenLastCalledWith({
        scorecard_id: "sc_real",
        as_of: "2026-11-11T12:00:00+02:00",
      });
    });

    fireEvent.click(screen.getByRole("button", { name: /Reset/i }));
    await waitFor(() => {
      expect(loader).toHaveBeenLastCalledWith({});
    });
  });

  it("renders empty state and surfaces API errors without throwing", async () => {
    const emptyLoader = vi.fn().mockResolvedValue({
      meta: BASE_META,
      data: {
        scorecards: [],
        excluded_other_origin: 2,
        as_of: "2026-11-14T12:00:00Z",
        calendar_verification: "UNVERIFIED",
        notes: [],
      },
    });
    renderWithQuery(<ScorecardsSection load={emptyLoader} />);
    await screen.findByText(/No forward scorecards recorded/i);
    expect(screen.getByText(/2 selection\(s\) from other origin\(s\) excluded/i)).toBeTruthy();

    cleanup();
    const errLoader = vi.fn().mockRejectedValue(new ApiError(400, "invalid as_of timestamp", "invalid as_of timestamp"));
    renderWithQuery(<ScorecardsSection load={errLoader} />);
    await screen.findByText(/This part could not be shown/i);
    expect(screen.getByText(/invalid as_of timestamp/i)).toBeTruthy();
    expect(typeof fetchScorecards).toBe("function");
  });
});
