import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { measureNodes } from "./contrast";

// T-102 + T-107: Light-theme & OS-auto-light WCAG 2.2 AA accessibility, rendered pixel contrast, and overflow across all 9 views.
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

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

test.describe("light theme & auto-light WCAG accessibility", () => {
  for (const vp of WIDTHS) {
    test(`Light theme (${vp.name} ${vp.width}x${vp.height}): passes axe WCAG 2.2 AA and rendered contrast with no overflow across all 9 views`, async ({ page }) => {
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
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const [route, heading] of VIEWS) {
        const url = route === "home" ? base : `${base}${base.includes("?") ? "&" : "?"}view=${route}`;
        const resp = await page.goto(url);
        expect(resp?.ok(), `${route} @ ${vp.name} status`).toBe(true);
        await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible({ timeout: 15_000 });
        await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
        await page.waitForLoadState("networkidle", { timeout: 15_000 });

        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        if (overflow > 1) {
          failures.push(`${route}@${vp.width}: horizontal overflow ${overflow}px`);
        }

        const axe = await new AxeBuilder({ page }).withTags(TAGS).analyze();
        for (const v of axe.violations) {
          const sample = v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ");
          failures.push(`${route}@${vp.width}: ${v.id} (${v.nodes.length}) -> ${sample}`);
        }
        const undecided = axe.incomplete
          .filter((r) => r.id === "color-contrast")
          .flatMap((r) => r.nodes.map((n) => n.target))
          .filter((t) => t.length === 1 && typeof t[0] === "string")
          .map((t) => t[0] as string);
        if (undecided.length) {
          const measured = await measureNodes(page, undecided);
          for (const m of measured.filter((x) => x.status === "fail")) {
            failures.push(`${route}@${vp.width}: measured contrast ${m.ratio}:1 < ${m.required}:1 (${m.fg} on ${m.worst_bg}) -> ${m.target}`);
          }
        }
      }
      expect(failures).toEqual([]);
    });
  }

  test("OS prefers-color-scheme: light with Auto theme has zero contrast or overflow violations across all 9 views", async ({ page }) => {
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
    for (const [route, heading] of VIEWS) {
      const url = route === "home" ? base : `${base}${base.includes("?") ? "&" : "?"}view=${route}`;
      const resp = await page.goto(url);
      expect(resp?.ok()).toBe(true);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible({ timeout: 15_000 });
      await page.waitForLoadState("networkidle", { timeout: 15_000 });

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (overflow > 1) {
        failures.push(`auto-light ${route}: horizontal overflow ${overflow}px`);
      }

      const axe = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      for (const v of axe.violations) {
        const sample = v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ");
        failures.push(`auto-light ${route}: ${v.id} (${v.nodes.length}) -> ${sample}`);
      }
      const undecided = axe.incomplete
        .filter((r) => r.id === "color-contrast")
        .flatMap((r) => r.nodes.map((n) => n.target))
        .filter((t) => t.length === 1 && typeof t[0] === "string")
        .map((t) => t[0] as string);
      if (undecided.length) {
        const measured = await measureNodes(page, undecided);
        for (const m of measured.filter((x) => x.status === "fail")) {
          failures.push(`auto-light ${route}: measured contrast ${m.ratio}:1 < ${m.required}:1 (${m.fg} on ${m.worst_bg}) -> ${m.target}`);
        }
      }
    }
    expect(failures).toEqual([]);
  });
});
