// @vitest-environment jsdom
// Forecast ranges are model-estimated intervals with nominal coverage; the chart never claims they "held" past outcomes
// (audit F7). Measured coverage is shown elsewhere, only from scored forecasts.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ForecastRecord, RangeBars } from "./charts";
import type { THorizon } from "./schemas";

afterEach(cleanup);

const fc = (horizon: number, kind: THorizon["kind"], low90: number | null, high90: number | null): THorizon => ({
  horizon, kind, median: 100, low90, high90, low50: 95, high50: 105, anchor: 100, model: "baseline.lognormal.v1",
  evidence: "BASELINE", semantics: "", reasons: [], interval_basis: "lognormal_model",
});

describe("measured forecast record", () => {
  it("shows observed against nominal coverage with its horizon, sample sizes and pooled scope", () => {
    const cal = { horizon: 20, nominal: 0.9, empirical_coverage: 0.6, n_scored: 120, n_effective: 6, interval: "90",
      scope: "pooled_all_followed_securities", model: "baseline.empirical.v1", sample: "Measured on matured, scored forecasts…" };
    const { container } = render(<ForecastRecord cal={cal} label="Low" explain="The record is short." horizons={[5, 20, 60]} />);
    const t = container.textContent ?? "";
    expect(t).toMatch(/central 90% interval contained the outcome 60\.00% of the time/);
    expect(t).toMatch(/nominal 90\.00%/);
    expect(t).toMatch(/20-session horizon only/);
    expect(t).toMatch(/pooled across all followed securities/);
    expect(t).toMatch(/120 scored forecasts, about 6 independent/);
    expect(t).toMatch(/5 and 60 sessions have no measured record/);
    expect(t).not.toMatch(/this security's record/i);
  });

  it("says there is no measured record when nothing has been scored", () => {
    const { container } = render(<ForecastRecord cal={null} label="No track record yet" explain="" horizons={[20]} />);
    expect(container.textContent).toMatch(/No measured record yet/);
    expect(container.textContent).toMatch(/model estimates with nominal coverage/);
  });
});

describe("forecast ranges", () => {
  it("label the ranges as central 90%/50% model-estimated intervals, never as a record of past outcomes", () => {
    const { container } = render(<RangeBars forecasts={[fc(20, "90", 80, 120), fc(60, "50", null, null)]} />);
    const text = container.textContent ?? "";
    expect(text).toMatch(/central 90% interval/i);
    expect(text).toMatch(/central 50% interval/i);
    expect(text).toMatch(/model-estimated/i);
    expect(text).not.toMatch(/past outcomes|9 in 10|1 in 2/i);
    expect(screen.getByRole("img", { name: /20 sessions ahead/ }).getAttribute("aria-label")).toMatch(/central 90% interval/);
  });
});
