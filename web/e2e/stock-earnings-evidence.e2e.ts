import { expect, test } from "@playwright/test";

// T-105: Stock Detail Finance Bento earnings evidence & provenance (verified, pending, unavailable)
// at desktop and iPhone (390x844) viewports with keyboard navigation.
const META = {
  api_version: "egx-api/1",
  mode: "demo",
  demo: true,
  origins: ["DEMO"],
  context: "RESEARCH",
  generated_at: "2026-05-15T12:00:00Z",
  report: null,
  notes: [],
};

test.describe("Stock Detail earnings evidence & provenance (T-105)", () => {
  test("verified state opens provenance via keyboard on iPhone viewport with no horizontal overflow", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.setViewportSize({ width: 390, height: 844 });
    await page.route("**/api/v1/research/numeric-facts*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            as_of: "2026-05-15T12:00:00Z",
            excluded_other_origin: 0,
            notes: [],
            confirmed: [
              {
                fact_id: "fact_synth_cib_2026q1_np_v1",
                issuer_id: "iss_cib_egx_synth",
                security_id: "sec_cib_comi_synth",
                metric_name: "net_profit_for_the_period",
                period_start: "2026-01-01",
                period_end: "2026-03-31",
                fiscal_period_label: "2026Q1",
                reporting_basis: "CONSOLIDATED",
                currency: "EGP",
                unit_multiplier: 1000,
                raw_numeric_value: 17822042,
                sign: 1,
                signed_value: 17822042,
                scaled_value: 17822042000,
                extraction_method: "OCR_PROPOSAL",
                document_id: "doc_synth_cib_2026q1_consolidated_r1",
                document_revision: 1,
                page_number: 4,
                table_or_section_id: "condensed_consolidated_interim_income_statement",
                row_label: "Net profit for the period",
                column_label: "Mar. 31, 2026 (EGP Thousands)",
                raw_cell_text: "17,822,042",
                release_ts: null,
                source_release_date: "2026-05-12",
                observed_ts: "2026-05-12T09:00:00Z",
                verified_at: "2026-05-12T10:00:00Z",
                source_url: "https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf#page=4",
                document_sha256: null,
                revision_number: 1,
                supersedes_fact_id: null,
                second_checker_id: "independent_reviewer_a",
                evidence_sha256: "abcdef0123456789abcdef0123456789",
                origin: "FIXTURE",
                recorded_at: "2026-05-12T10:00:00Z",
              },
            ],
            proposals: [],
            events: [],
          },
        }),
      });
    });

    await page.goto(`${base}/?view=stock`);
    const card = page.locator("#st-earnings");
    await expect(card).toBeVisible({ timeout: 15_000 });
    await card.scrollIntoViewIfNeeded();

    const trigger = card.getByRole("button", { name: /Net profit for the period/i });
    await expect(trigger).toBeVisible();
    await trigger.focus();
    await page.keyboard.press("Enter");
    await expect(trigger).toHaveAttribute("aria-expanded", "true");

    const region = card.getByRole("region", { name: /Provenance for Net profit for the period/i });
    await expect(region).toBeVisible();
    await expect(region.locator('a[href*="9499D_1-2026-5-12.pdf#page=4"]')).toBeVisible();
    await expect(region).toContainText("Page 4");
    await expect(region).toContainText("2026Q1");
    await expect(region).toContainText("CONSOLIDATED");
    await expect(region).toContainText("EGP thousands");
    await expect(region).toContainText("Published 2026-05-12 (time unavailable)");
    await expect(region).toContainText("Verified");

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);

    await page.keyboard.press("Escape");
    await expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  test("pending and unavailable states render clearly on Stock Detail", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    // 1. Pending state
    await page.route("**/api/v1/research/numeric-facts*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            as_of: null,
            excluded_other_origin: 0,
            notes: [],
            confirmed: [],
            proposals: [
              {
                fact_id: "fact_synth_cib_2026q1_np_v2_pending",
                issuer_id: "iss_cib_egx_synth",
                security_id: "sec_cib_comi_synth",
                metric_name: "net_profit_for_the_period",
                period_start: "2026-01-01",
                period_end: "2026-03-31",
                fiscal_period_label: "2026Q1",
                reporting_basis: "CONSOLIDATED",
                currency: "EGP",
                unit_multiplier: 1000,
                raw_numeric_value: 17910000,
                sign: 1,
                extraction_method: "OCR_PROPOSAL",
                document_id: "doc_synth_cib_2026q1_r2",
                document_revision: 2,
                page_number: 4,
                table_or_section_id: "income_statement",
                row_label: "Net profit for the period",
                column_label: "Mar. 31, 2026",
                raw_cell_text: "17,910,000",
                release_ts: "2026-05-18T08:00:00Z",
                observed_ts: "2026-05-18T09:00:00Z",
                source_url: "https://example.invalid/synthetic/cib-2026q1-restatement-v2.pdf#page=4",
                document_sha256: null,
                revision_number: 2,
                supersedes_fact_id: "fact_synth_cib_2026q1_np_v1",
                status: "CANDIDATE",
                reasons: ["SECOND_CHECK_REQUIRED"],
                origin: "FIXTURE",
                recorded_at: "2026-05-18T09:05:00Z",
                benchmark_raw_cell_text: "17,910,000",
                benchmark_expected_signed_value: 17910000,
                second_checker_id: null,
              },
            ],
            events: [],
          },
        }),
      });
    });

    await page.goto(`${base}/?view=stock`);
    const card = page.locator("#st-earnings");
    await expect(card).toContainText("Pending verification", { timeout: 15_000 });
    await card.getByRole("button", { name: /Net profit for the period/i }).click();
    await expect(card.getByRole("region")).toContainText("SECOND_CHECK_REQUIRED");

    // 2. Unavailable state
    await page.unroute("**/api/v1/research/numeric-facts*");
    await page.route("**/api/v1/research/numeric-facts*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: { as_of: null, excluded_other_origin: 0, notes: [], confirmed: [], proposals: [], events: [] },
        }),
      });
    });

    await page.reload();
    await expect(card).toContainText("Unavailable", { timeout: 15_000 });
    await expect(card).toContainText("No source-verified or pending earnings figures are stored");
  });
});
