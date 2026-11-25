// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NumericFactsSection } from "./pages/NumericFacts";
import type { TActionResult, TMeta, TNumericFactsOut } from "./schemas";

const BASE_META: TMeta = {
  api_version: "egx-api/1",
  mode: "demo",
  demo: true,
  origins: ["DEMO", "FIXTURE"],
  context: "RESEARCH",
  generated_at: "2026-11-15T09:00:00Z",
  report: null,
  notes: [],
};

function sampleFacts(): TNumericFactsOut {
  return {
    as_of: null,
    excluded_other_origin: 1,
    notes: [
      "Point-in-time verified disclosure figures: only CONFIRMED facts with a verified source anchor and independent second check are exported.",
    ],
    confirmed: [
      {
        fact_id: "fact_demo_fxa_2026q3_ni_v2",
        issuer_id: "iss_demo_fxa",
        security_id: "DEMO-FXA",
        metric_name: "net_income",
        period_start: "2026-07-01",
        period_end: "2026-09-30",
        fiscal_period_label: "2026Q3",
        reporting_basis: "CONSOLIDATED",
        currency: "EGP",
        unit_multiplier: 1000000,
        raw_numeric_value: 1180.5,
        sign: 1,
        signed_value: 1180.5,
        scaled_value: 1180500000,
        extraction_method: "TABLE_PARSER",
        document_id: "doc_demo_fxa_2026q3_r2",
        document_revision: 2,
        page_number: 4,
        table_or_section_id: "income_statement",
        row_label: "Profit for the period",
        column_label: "2026Q3 (EGP millions)",
        raw_cell_text: "1,180.5",
        release_ts: "2026-11-01T14:00:00+02:00",
        observed_ts: "2026-11-03T10:00:00+02:00",
        revision_number: 2,
        supersedes_fact_id: "fact_demo_fxa_2026q3_ni_v1",
        second_checker_id: "reviewer_demo",
        evidence_sha256: "28bee01c4fa94db2c61f70b93effc99da4cf81e2e111cc0",
        origin: "DEMO",
        recorded_at: "2026-11-03T08:05:00Z",
      },
    ],
    proposals: [
      {
        fact_id: "fact_demo_fxb_2026q3_rev_v1",
        issuer_id: "iss_demo_fxb",
        security_id: "DEMO-FXB",
        metric_name: "revenue",
        period_start: "2026-07-01",
        period_end: "2026-09-30",
        fiscal_period_label: "2026Q3",
        reporting_basis: "CONSOLIDATED",
        currency: "EGP",
        unit_multiplier: 1000000,
        raw_numeric_value: 4820.0,
        sign: 1,
        extraction_method: "OCR_PROPOSAL",
        document_id: "doc_demo_fxb_2026q3_r1",
        document_revision: 1,
        page_number: 2,
        table_or_section_id: "income_statement",
        row_label: "Revenue",
        column_label: "2026Q3 (EGP millions)",
        raw_cell_text: "4,820.0",
        release_ts: "2026-11-02T14:00:00+02:00",
        observed_ts: "2026-11-02T14:15:00+02:00",
        revision_number: 1,
        supersedes_fact_id: null,
        status: "CANDIDATE",
        reasons: ["SECOND_CHECK_REQUIRED"],
        origin: "DEMO",
        recorded_at: "2026-11-02T12:20:00Z",
        benchmark_raw_cell_text: "4,820.0",
        benchmark_expected_signed_value: 4820.0,
        second_checker_id: null,
      },
    ],
    events: [
      {
        event_id: "evt_demo_1",
        fact_id: "fact_demo_fxa_2026q3_ni_v2",
        security_id: "DEMO-FXA",
        origin: "DEMO",
        recorded_at: "2026-11-03T08:10:00Z",
        status: "CONFIRMED",
        reasons: [],
        checker_id: "reviewer_demo",
      },
    ],
  };
}

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

afterEach(() => cleanup());

describe("NumericFactsSection", () => {
  it("renders confirmed facts, pending OCR candidate, and submits second-check verification", async () => {
    const load = vi.fn().mockResolvedValue({ meta: BASE_META, data: sampleFacts() });
    const verify = vi.fn().mockResolvedValue({
      meta: BASE_META,
      data: { ok: true, message: "Confirmed fact_demo_fxb_2026q3_rev_v1.", effect: "CONFIRMED" } satisfies TActionResult,
    });

    wrap(<NumericFactsSection load={load} verify={verify} />);

    expect((await screen.findAllByText(/fact_demo_fxa_2026q3_ni_v2/)).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1 extraction\(s\) from other origin\(s\) excluded in this mode/)).toBeTruthy();
    expect(screen.getAllByText(/fact_demo_fxb_2026q3_rev_v1/).length).toBeGreaterThanOrEqual(1);

    fireEvent.change(screen.getByLabelText(/Reviewer \/ checker id/i), { target: { value: "owner_fahd" } });
    fireEvent.click(screen.getByLabelText(/confirm this matches the original disclosure cell/i));
    fireEvent.click(screen.getByRole("button", { name: /Verify & confirm figure/i }));

    await waitFor(() =>
      expect(verify).toHaveBeenCalledWith(
        expect.objectContaining({
          fact_id: "fact_demo_fxb_2026q3_rev_v1",
          checker_id: "owner_fahd",
          verified_value: 4820.0,
          verified_currency: "EGP",
          verified_unit_multiplier: 1000000,
          verified_sign: 1,
          verified_period_end: "2026-09-30",
          verified_reporting_basis: "CONSOLIDATED",
          confirmed: true,
        }),
      ),
    );
    expect(await screen.findByText(/Confirmed fact_demo_fxb_2026q3_rev_v1/)).toBeTruthy();
  });

  it("marks invalid numeric fields with aria-invalid and moves focus on validation rejection (F-09)", async () => {
    const load = vi.fn().mockResolvedValue({ meta: BASE_META, data: sampleFacts() });
    const verify = vi.fn();
    wrap(<NumericFactsSection load={load} verify={verify} />);
    const unitInput = await screen.findByLabelText(/Unit multiplier/i);
    fireEvent.change(unitInput, { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: /Verify & confirm figure/i }));
    expect(verify).not.toHaveBeenCalled();
    expect(unitInput.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(unitInput);
    expect(screen.getByRole("alert")).toBeTruthy();
  });
});
