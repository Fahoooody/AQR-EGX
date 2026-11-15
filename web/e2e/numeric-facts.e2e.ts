import { expect, test } from "@playwright/test";

// T-092: end-to-end verification of source-verified financial figures on /research against the live DEMO server.
test.describe("source-verified numeric facts workflow", () => {
  test("displays confirmed figures and promotes pending OCR proposal via second check", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    const resp = await page.goto(base);
    expect(resp?.ok()).toBe(true);
    await page.locator('main a[href*="view=research"]').first().click();
    await expect.poll(() => new URL(page.url()).searchParams.get("view")).toBe("research");

    const heading = page.locator("#rs-numeric-facts");
    await heading.waitFor({ timeout: 15_000 });
    await heading.scrollIntoViewIfNeeded();

    const section = page.locator('section[aria-labelledby="rs-numeric-facts"]');
    await expect(section.getByText("fact_demo_fxa_2026q3_ni_v2").first()).toBeVisible({ timeout: 15_000 });
    await expect(section.getByText("fact_demo_fxb_2026q3_rev_v1").first()).toBeVisible();

    await section.locator("#nf-checker-id").fill("owner_e2e");
    await section.locator('input[type="checkbox"]').check();
    await section.getByRole("button", { name: /Verify & confirm figure/i }).click();

    await expect(section.getByText(/Confirmed fact_demo_fxb_2026q3_rev_v1/i)).toBeVisible({ timeout: 15_000 });
  });
});
