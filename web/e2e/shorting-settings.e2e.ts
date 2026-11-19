import { expect, test } from "@playwright/test";

// T-101: opt-in competition shorting settings & side-by-side comparison on /system.
test.describe("competition shorting settings workflow", () => {
  test("displays long-only default, real-market block, saves home-short-*, and compares safely", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.setViewportSize({ width: 1440, height: 900 });
    const resp = await page.goto(base);
    expect(resp?.ok()).toBe(true);
    await page.locator('main a[href*="view=system"]').first().click();
    await expect.poll(() => new URL(page.url()).searchParams.get("view")).toBe("system");

    const heading = page.locator("#sys-shorting");
    await heading.waitFor({ timeout: 15_000 });
    await heading.scrollIntoViewIfNeeded();

    const section = page.locator('section[aria-labelledby="sys-shorting"]');
    await expect(section.getByText(/UNVERIFIED_EGX_SHORT_RULES/i)).toBeVisible({ timeout: 15_000 });
    const compCard = section.locator('article[aria-label="Shorting profile short-competition-fra155"]');
    await expect(compCard).toBeVisible();

    await compCard.getByRole("button", { name: /Compare vs no-short \(flat cash\)/i }).click();
    await expect(section.getByLabel("No-short baseline vs hypothetical short comparison")).toBeVisible({ timeout: 15_000 });

    await compCard.getByRole("button", { name: /Copy to home-short-\*/i }).click();
    await section.getByRole("button", { name: /^Save shorting profile$/i }).click();
    await expect(section.getByText(/Saved shorting profile home-short-short-competition-fra155-copy version 1 \(/i)).toBeVisible({
      timeout: 15_000,
    });
  });
});
