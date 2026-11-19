import { expect, test } from "@playwright/test";

// T-102: Arabic/RTL mixed text, mobile clipping, sticky anchor clearance, and reports-500 empty-state handling.
test.describe("Arabic/RTL, mobile layout, anchor clearance, and error states", () => {
  test("renders mixed Arabic/RTL text cleanly without mobile opportunity clipping or horizontal overflow", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.setViewportSize({ width: 390, height: 844 });
    const resp = await page.goto(`${base}?view=overview`);
    expect(resp?.ok()).toBe(true);
    await expect(page.getByRole("heading", { level: 1, name: /Overview/ })).toBeVisible({ timeout: 15_000 });

    const dirNodes = await page.locator('[dir="rtl"], [dir="auto"], [lang="ar"], .ar').count();
    expect(dirNodes).toBeGreaterThan(0);

    const clipped = await page.evaluate(() => {
      const bad: string[] = [];
      for (const el of Array.from(document.querySelectorAll(".ob-opp-name"))) {
        const rect = el.getBoundingClientRect();
        if (rect.width > 0 && el.scrollWidth > el.clientWidth + 2) {
          bad.push(`${el.textContent?.trim() ?? ""} (scroll=${el.scrollWidth}, client=${el.clientWidth})`);
        }
      }
      return bad;
    });
    expect(clipped).toEqual([]);

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);

    await page.goto(`${base}?view=stock`);
    await expect(page.getByRole("heading", { level: 1, name: /Stock details/ })).toBeVisible({ timeout: 15_000 });
    expect(await page.locator('[dir="rtl"], [dir="auto"], .ar').count()).toBeGreaterThan(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  });

  test("anchor section headings clear the sticky top bar with sufficient scroll-margin-top", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}?view=system`);
    await expect(page.locator("#sys-blockers")).toBeVisible({ timeout: 15_000 });

    const margins = await page.evaluate(() => {
      const ids = ["sys-blockers", "sys-sources", "sys-collector", "sys-ai"];
      return ids.map((id) => {
        const el = document.getElementById(id);
        return { id, scrollMarginTop: el ? parseFloat(getComputedStyle(el).scrollMarginTop || "0") : -1 };
      });
    });
    for (const m of margins) {
      expect(m.scrollMarginTop, `#${m.id} scroll-margin-top`).toBeGreaterThanOrEqual(90);
    }

    await page.goto(`${base}?view=portfolio`);
    await expect(page.locator("#pf-forms")).toBeVisible({ timeout: 15_000 });
    const pfMargin = await page.evaluate(() => {
      const el = document.getElementById("pf-forms");
      return el ? parseFloat(getComputedStyle(el).scrollMarginTop || "0") : -1;
    });
    expect(pfMargin).toBeGreaterThanOrEqual(90);
  });

  test("does not leave main empty when /api/v1/reports fails with HTTP 500 on portfolio or overview", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.route("**/api/v1/reports*", (route) =>
      route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ error: "injected reports failure" }),
      })
    );

    await page.setViewportSize({ width: 1440, height: 900 });
    for (const view of ["portfolio", "overview"]) {
      await page.goto(`${base}?view=${view}`);
      await expect.poll(async () => (await page.locator("#main").innerText()).trim().length, { timeout: 15_000 }).toBeGreaterThan(20);
    }
  });
});
