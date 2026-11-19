import { expect, test } from "@playwright/test";

// T-100: execution scenario & trading-rule profile editing, persistence, and responsive viewport check on /system.
test.describe("execution scenario settings workflow", () => {
  test("displays shipped scenarios, saves a home-exec-* scenario, persists across reload, and avoids horizontal overflow", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.setViewportSize({ width: 1440, height: 900 });
    const resp = await page.goto(base);
    expect(resp?.ok()).toBe(true);
    await page.locator('main a[href*="view=system"]').first().click();
    await expect.poll(() => new URL(page.url()).searchParams.get("view")).toBe("system");

    const heading = page.locator("#sys-execution");
    await heading.waitFor({ timeout: 15_000 });
    await heading.scrollIntoViewIfNeeded();

    const section = page.locator('section[aria-labelledby="sys-execution"]');
    const blueCard = section.locator('article[aria-label="Execution scenario exec-liquid-bluechip"]');
    await expect(blueCard).toBeVisible({ timeout: 15_000 });

    await blueCard.getByRole("button", { name: /Copy to home-exec-\*/i }).click();
    await section.getByRole("button", { name: /^Save execution scenario$/i }).click();
    await expect(section.getByText(/Saved execution scenario home-exec-exec-liquid-bluechip-copy version 1\./i)).toBeVisible({
      timeout: 15_000,
    });

    await page.reload();
    await heading.waitFor({ timeout: 15_000 });
    const savedCard = section.locator('article[aria-label="Execution scenario home-exec-exec-liquid-bluechip-copy"]');
    await expect(savedCard).toBeVisible({ timeout: 15_000 });

    const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(desktopOverflow).toBe(false);

    await page.setViewportSize({ width: 390, height: 844 });
    await heading.scrollIntoViewIfNeeded();
    await expect(savedCard).toBeVisible();
    const phoneOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(phoneOverflow).toBe(false);
  });
});
