import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// T-106: Stock Detail price date, chart end, scoped feed failure, date disagreement, and missing/quarantined history
// verified across desktop (1440x900) and iPhone (390x844), light & dark themes, keyboard access, and axe contrast.
const META = {
  api_version: "egx-api/1",
  mode: "real",
  demo: false,
  origins: [],
  context: "MARKET_DATA",
  generated_at: "2026-11-21T17:32:06Z",
  report: null,
  notes: [],
};

const COMI_ISIN = "EGS60121C018";
const CFGH_ISIN = "EGS672I2C014";
const SWDY_ISIN = "EGS3G0Z1C014";

function makeCard(over: Record<string, unknown>) {
  return {
    isin: COMI_ISIN,
    name_en: "Commercial International Bank-Egypt (CIB)",
    name_ar: "البنك التجاري الدولي -مصر",
    instrument_type: "EQUITY",
    instrument_type_basis: "DEFAULT_EQUITY",
    currency: "EGP",
    provider_tickers: { egx: "COMI.CA", yahoo: null, mubasher: "COMI" },
    display_labels: ["Observed", "Needs review"],
    admission: { research_admission: "NOT_ADMITTED", reason: "Inspection only." },
    latest_quote: {
      source: "EGX_PUBLIC_BETA",
      price: 128.82,
      price_field: "closePrice",
      session_label: "2026-11-15",
      session_label_state: "UNVERIFIED",
      write_time: "202611161535",
      collected_at_utc: "2026-11-16T17:30:07Z",
      age_days: 3,
      session_label_lag_days: 1,
      state: "FRESHNESS_UNKNOWN",
      source_url: "https://beta.egx.com.eg/api/bff/egx/market-watch",
      raw_sha256: "a".repeat(64),
      capture: "20261116T173007344090Z_783",
    },
    volume: { value: 3444823, state: "OBSERVED", source: "EGX_PUBLIC_BETA" },
    traded_value: { amount: 442576641.74, currency: "EGP", kind: "ACTUAL_REPORTED", source: "EGX_PUBLIC_BETA", note: "reported" },
    trade_count: { value: 4867, state: "OBSERVED", source: "EGX_PUBLIC_BETA" },
    derived: {},
    history: {
      available: true,
      source: "EGX_PUBLIC_BETA",
      first_session: "2023-10-08",
      last_session: "2026-11-15",
      n_rows: 735,
      price_basis: "UNKNOWN",
      quality: "PARSED_RESEARCH_ONLY",
      series_id: "b".repeat(64),
      notes: ["official close and volume only; no open/high/low is admitted"],
    },
    financials: [],
    announcements: [],
    corporate_actions: [],
    sources: [],
    states: { missing: [], stale: [], conflicts: [], quarantined: [], failed: [] },
    warnings: [],
    price_status: null,
    ...over,
  };
}

test.describe("Stock Detail price date, chart end & capture failure provenance (T-106)", () => {
  test("Case 1 (COMI failed capture) & Case 2 (CFGH lagging chart): iPhone 390x844 + desktop, light & dark contrast, keyboard", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    const comiFailedCard = makeCard({
      price_status: {
        snapshot_built_at_utc: "2026-11-19T17:35:45Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: {
          component: "egx_whole_market",
          label: "Whole-market snapshot (EGX official)",
          state: "FAILED",
          code: "SNAPSHOT_ABORTED",
          reason: "The collector discarded the whole-market snapshot: URLError: getaddrinfo failed.",
          attempt_date: "2026-11-19",
          last_success_date: "2026-11-16",
          last_success_collected_at_utc: "2026-11-16T17:30:07Z",
        },
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: 0,
        date_conflict: null,
        absence_reason: "CAPTURE_FAILED",
        absence_reason_note: "Latest Whole-market snapshot capture failed (SNAPSHOT_ABORTED).",
      },
    });

    const cfghLagCard = makeCard({
      isin: CFGH_ISIN,
      name_en: "Concrete Fashion Group",
      currency: "USD",
      provider_tickers: { egx: "CFGH.CA", yahoo: null, mubasher: "CFGH" },
      warnings: ["Currency conflict: the exchange route reports this security in USD."],
      latest_quote: {
        source: "EGX_PUBLIC_BETA",
        price: 0.107,
        price_field: "closePrice",
        session_label: "2026-11-17",
        session_label_state: "UNVERIFIED",
        write_time: "202611191547",
        collected_at_utc: "2026-11-21T17:30:04Z",
        age_days: 0,
        session_label_lag_days: 4,
        state: "FRESHNESS_UNKNOWN",
        source_url: null,
        raw_sha256: null,
        capture: "20261121T173004630320Z_855",
      },
      history: {
        available: true,
        source: "EGX_PUBLIC_BETA",
        first_session: "2023-10-08",
        last_session: "2026-10-04",
        n_rows: 666,
        price_basis: "UNKNOWN",
        quality: "PARSED_RESEARCH_ONLY",
        series_id: "c".repeat(64),
        notes: [],
      },
      price_status: {
        snapshot_built_at_utc: "2026-11-21T17:32:06Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: null,
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: 44,
        date_conflict: null,
        absence_reason: "STALE_HISTORY",
        absence_reason_note: "Plotted price history ends on 2026-10-04.",
      },
    });

    await page.route("**/api/v1/market/status", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            available: true,
            built_at_utc: "2026-11-19T17:35:45Z",
            published_at_utc: "2026-11-19T17:36:32Z",
            snapshot_file: "market_snapshot_20261119T173545Z.json",
            outcome: { state: "PARTIAL", exit_code: 2, reasons: ["egx_whole_market is FAILED — SNAPSHOT_ABORTED"] },
            data_status: {
              state: "PARTIAL",
              as_of_utc: "2026-11-19T17:36:32Z",
              age_days: 0,
              basis: "published_at_utc",
              reasons: ["egx_whole_market is FAILED — SNAPSHOT_ABORTED"],
              calendar_verified: false,
            },
            collection: [
              {
                component: "egx_whole_market",
                label: "Whole-market snapshot (EGX official)",
                state: "FAILED",
                errors: [{ code: "SNAPSHOT_ABORTED", text: "URLError: getaddrinfo failed", action: null }],
                notes: [],
              },
            ],
            counts: { securities: 2, equities: 2, non_equity_instruments: 0, with_quote: 2, with_history: 2, with_financials: 0, needing_review: 2 },
            notes: [],
          },
        }),
      });
    });

    await page.route("**/api/v1/market/securities?*", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            total: 2,
            returned: 2,
            rows: [
              { isin: COMI_ISIN, name_en: "Commercial International Bank-Egypt (CIB)", ticker: "COMI.CA", instrument_type: "EQUITY", currency: "EGP", display_labels: ["Observed"], last_price: 128.82, session_label: "2026-11-15", age_days: 3, volume: 3444823, traded_value: 442576641.74, traded_value_kind: "ACTUAL_REPORTED", history_available: true, states_count: 2 },
              { isin: CFGH_ISIN, name_en: "Concrete Fashion Group", ticker: "CFGH.CA", instrument_type: "EQUITY", currency: "USD", display_labels: ["Observed"], last_price: 0.107, session_label: "2026-11-17", age_days: 0, volume: 280, traded_value: 1612.462, traded_value_kind: "ACTUAL_REPORTED", history_available: true, states_count: 2 },
            ],
          },
        }),
      });
    });

    await page.route(`**/api/v1/market/securities/${COMI_ISIN}`, async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ meta: META, data: comiFailedCard }) });
    });
    await page.route(`**/api/v1/market/securities/${CFGH_ISIN}`, async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ meta: META, data: cfghLagCard }) });
    });
    await page.route(`**/api/v1/market/securities/${COMI_ISIN}/history*`, async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            isin: COMI_ISIN,
            source: "EGX_PUBLIC_BETA",
            price_basis: "UNKNOWN",
            built_at_utc: "2026-11-19T17:35:45Z",
            points: [
              { session: "2026-11-14", close: 127.1, volume: 2100000 },
              { session: "2026-11-15", close: 128.82, volume: 3444823 },
            ],
            note: "Closing prices only.",
          },
        }),
      });
    });
    await page.route(`**/api/v1/market/securities/${CFGH_ISIN}/history*`, async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            isin: CFGH_ISIN,
            source: "EGX_PUBLIC_BETA",
            price_basis: "UNKNOWN",
            built_at_utc: "2026-11-21T17:32:06Z",
            points: [
              { session: "2026-10-03", close: 0.11, volume: 4000 },
              { session: "2026-10-04", close: 0.112, volume: 5000 },
            ],
            note: "Closing prices only.",
          },
        }),
      });
    });

    for (const theme of ["light", "dark"] as const) {
      await page.addInitScript((t) => {
        try {
          window.localStorage.setItem("egx-theme", t);
        } catch {
          // ignore
        }
      }, theme);

      for (const vp of [
        { width: 390, height: 844 },
        { width: 1440, height: 900 },
      ]) {
        await page.setViewportSize(vp);
        await page.goto(`${base}/?view=market&market=${COMI_ISIN}`);
        const quoteRegion = page.getByRole("region", { name: "Latest observed price" });
        const histRegion = page.getByRole("region", { name: "Price history" });
        await expect(quoteRegion).toBeVisible({ timeout: 15_000 });
        await expect(quoteRegion).toContainText("SNAPSHOT_ABORTED");
        await expect(quoteRegion).toContainText("15 Nov 2026");
        await expect(histRegion).toContainText("Chart ends on 15 Nov 2026");
        await expect(histRegion).toContainText("build time is not the last plotted price date");

        // Keyboard access to price provenance disclosure
        const summary = quoteRegion.locator("summary", { hasText: "Where this price came from" });
        await summary.focus();
        await page.keyboard.press("Enter");
        await expect(quoteRegion).toContainText("Snapshot built");

        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `COMI ${theme} ${vp.width}px overflow`).toBeLessThanOrEqual(1);

        const axe = await new AxeBuilder({ page })
          .include('section[aria-labelledby="md-quote"]')
          .include('section[aria-labelledby="md-history"]')
          .withRules(["color-contrast"])
          .analyze();
        expect(axe.violations, `COMI ${theme} ${vp.width}px contrast`).toEqual([]);
      }
    }

    // Case 2: CFGH lagging history + USD currency warning preserved on iPhone viewport
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/?view=market&market=${CFGH_ISIN}`);
    await expect(page.locator("#md-sec")).toContainText("Currency conflict: the exchange route reports this security in USD.");
    const cfghHist = page.getByRole("region", { name: "Price history" });
    await expect(cfghHist).toContainText("Chart ends on 4 Oct 2026 — newer quote is outside plotted history.");
    await expect(cfghHist).toContainText("17 Nov 2026");
  });

  test("Case 3 (COMI date conflict) & Case 4 (SWDY quarantined history) render clearly", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    const comiConflict = makeCard({
      latest_quote: {
        source: "EGX_PUBLIC_BETA",
        price: 127.5,
        price_field: "closePrice",
        session_label: "2026-11-18",
        session_label_state: "UNVERIFIED",
        write_time: "202611191547",
        collected_at_utc: "2026-11-21T17:30:04Z",
        age_days: 0,
        session_label_lag_days: 3,
        state: "FRESHNESS_UNKNOWN",
        source_url: null,
        raw_sha256: null,
        capture: "20261121T173004630320Z_855",
      },
      history: {
        available: true,
        source: "EGX_PUBLIC_BETA",
        first_session: "2023-10-08",
        last_session: "2026-11-19",
        n_rows: 739,
        price_basis: "UNKNOWN",
        quality: "PARSED_RESEARCH_ONLY",
        series_id: "d".repeat(64),
        notes: [],
      },
      price_status: {
        snapshot_built_at_utc: "2026-11-21T17:32:06Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: null,
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: -1,
        date_conflict: {
          quote_source: "EGX_PUBLIC_BETA market-watch",
          quote_price: 127.5,
          quote_session_label: "2026-11-18",
          quote_session_label_state: "UNVERIFIED",
          history_source: "EGX_PUBLIC_BETA price history",
          history_last_session: "2026-11-19",
          history_last_close: 127.5,
          history_close_on_quote_date: 128.0,
          note: "Date disagreement preserved.",
        },
        absence_reason: null,
        absence_reason_note: null,
      },
    });

    const swdyCard = makeCard({
      isin: SWDY_ISIN,
      name_en: "ELSWEDY ELECTRIC",
      provider_tickers: { egx: "SWDY.CA", yahoo: null, mubasher: "SWDY" },
      history: {
        available: false,
        source: "YAHOO_FINANCE_CHART_API",
        first_session: null,
        last_session: null,
        n_rows: 5077,
        price_basis: "UNKNOWN",
        quality: "QUARANTINED",
        series_id: null,
        notes: ["a Yahoo history exists but is quarantined; it is not shown as a price history"],
      },
    });

    await page.route("**/api/v1/market/status", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            available: true,
            built_at_utc: "2026-11-21T17:32:06Z",
            published_at_utc: "2026-11-21T17:33:00Z",
            collection: [{ component: "egx_whole_market", label: "Whole-market snapshot (EGX official)", state: "OK", errors: [], notes: [] }],
            counts: { securities: 2, equities: 2, non_equity_instruments: 0, with_quote: 2, with_history: 1, with_financials: 0, needing_review: 2 },
            notes: [],
          },
        }),
      });
    });
    await page.route("**/api/v1/market/securities?*", async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ meta: META, data: { total: 0, returned: 0, rows: [] } }) });
    });
    await page.route(`**/api/v1/market/securities/${COMI_ISIN}`, async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ meta: META, data: comiConflict }) });
    });
    await page.route(`**/api/v1/market/securities/${SWDY_ISIN}`, async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ meta: META, data: swdyCard }) });
    });
    await page.route(`**/api/v1/market/securities/${COMI_ISIN}/history*`, async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          meta: META,
          data: {
            isin: COMI_ISIN,
            source: "EGX_PUBLIC_BETA",
            price_basis: "UNKNOWN",
            built_at_utc: "2026-11-21T17:32:06Z",
            points: [
              { session: "2026-11-18", close: 128.0, volume: 2859469 },
              { session: "2026-11-19", close: 127.5, volume: 2263137 },
            ],
            note: "Closing prices only.",
          },
        }),
      });
    });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/?view=market&market=${COMI_ISIN}`);
    const quoteRegion = page.getByRole("region", { name: "Latest observed price" });
    const histRegion = page.getByRole("region", { name: "Price history" });
    await expect(quoteRegion).toContainText("Sources report different dates — both readings preserved");
    await expect(quoteRegion).toContainText("128.00");
    await expect(histRegion).toContainText("Source date disagreement — chart ends on 19 Nov 2026 while quote label is 18 Nov 2026");

    await page.goto(`${base}/?view=market&market=${SWDY_ISIN}`);
    const swdyHist = page.getByRole("region", { name: "Price history" });
    await expect(swdyHist).toContainText("No usable price history.");
    await expect(swdyHist).toContainText("Yahoo history exists but is quarantined");
  });
});
