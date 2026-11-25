import { expect, test } from "@playwright/test";

test("the System view shows the full annual calendar span and its evidence status", async ({ page }) => {
  const base = process.env.E2E_BASE_URL;
  if (!base) throw new Error("E2E_BASE_URL not set by global setup");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(new URL("?view=system", base).href);
  const health = page.locator("#sys-glance");
  await expect(health).toContainText("EGX calendar.");
  await expect(health).toContainText(/Coverage from \d+ \w+ \d{4} to \d+ \w+ \d{4}/);
  await expect(health).toContainText(/Exchange sessions are unverified|Today's session status is unknown/);
});
