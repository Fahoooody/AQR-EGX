import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// T-102: Light-theme & OS-auto-light WCAG AA accessibility, contrast, and overflow across all 9 views.
const VIEWS: [route: string, heading: RegExp][] = [
  ["home", /Home/],
  ["overview", /Overview/],
  ["portfolio", /Portfolio/],
  ["stock", /Stock details/],
  ["research", /Research/],
  ["market", /Market data/],
  ["system", /Data & system/],
  ["workspace", /Advanced workspace/],
  ["terminal", /Terminal/],
];

const WIDTHS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "phone", width: 390, height: 844 },
];

test.describe("light theme & auto-light WCAG accessibility", () => {
  test("passes axe WCAG 2.x A/AA (including color-contrast) and has no overflow across all 9 views x 2 widths", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.addInitScript(() => {
      try {
        window.localStorage.setItem("egx-theme", "light");
      } catch {
        // ignore storage errors
      }
    });

    const failures: string[] = [];
    for (const vp of WIDTHS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const [route, heading] of VIEWS) {
        const url = route === "home" ? base : `${base}${base.includes("?") ? "&" : "?"}view=${route}`;
        const resp = await page.goto(url);
        expect(resp?.ok(), `${route} @ ${vp.name} status`).toBe(true);
        await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible({ timeout: 15_000 });
        await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

        const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
        for (const v of axe.violations) {
          const sample = v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ");
          failures.push(`${route}@${vp.width}: ${v.id} (${v.nodes.length}) -> ${sample}`);
        }
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        if (overflow > 1) {
          failures.push(`${route}@${vp.width}: horizontal overflow ${overflow}px`);
        }
      }
    }
    expect(failures).toEqual([]);
  });

  test("OS prefers-color-scheme: light with Auto theme has zero contrast or overflow violations", async ({ page }) => {
    const base = process.env.E2E_BASE_URL;
    if (!base) throw new Error("E2E_BASE_URL not set by global setup");

    await page.emulateMedia({ colorScheme: "light" });
    await page.addInitScript(() => {
      try {
        window.localStorage.setItem("egx-theme", "system");
      } catch {
        // ignore
      }
    });
    await page.setViewportSize({ width: 1440, height: 900 });

    const failures: string[] = [];
    for (const [route, heading] of [
      ["home", /Home/],
      ["overview", /Overview/],
      ["market", /Market data/],
      ["system", /Data & system/],
      ["terminal", /Terminal/],
    ] as [string, RegExp][]) {
      const url = route === "home" ? base : `${base}${base.includes("?") ? "&" : "?"}view=${route}`;
      const resp = await page.goto(url);
      expect(resp?.ok()).toBe(true);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible({ timeout: 15_000 });

      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      for (const v of axe.violations) {
        const sample = v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ");
        failures.push(`auto-light ${route}: ${v.id} (${v.nodes.length}) -> ${sample}`);
      }
    }
    expect(failures).toEqual([]);
  });
});
