import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { measureNodes, type NodeResult } from "./contrast";
import { compareWithLedger, ledgerProblems, type Known } from "./ledger";
import { OUT } from "./playwright.config";

// T-064: every destination at desktop and phone widths. A scan fails when the route or the main level-1 heading is
// wrong, the document scrolls sideways, the page throws, or axe's violations differ from the known-findings ledger.
// T-069: text contrast axe leaves undecided is measured from pixels; failures are rule `color-contrast-measured`,
// nodes the measurement cannot take are rule `color-contrast-unmeasured`; both go through the exact ledger.

const VIEWS: [route: string, heading: string][] = [
  ["home", "Home"], ["overview", "Overview"], ["stock", "Stock details"], ["portfolio", "Portfolio"],
  ["research", "Research"], ["market", "Market data"], ["system", "Data & system"],
  ["workspace", "Advanced workspace"], ["terminal", "Terminal"],
];
const WIDTHS = [
  { width: "desktop", viewport: { width: 1440, height: 900 } },
  { width: "phone", viewport: { width: 390, height: 844 } },
] as const;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

const LEDGER = JSON.parse(fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "known-a11y.json"), "utf-8")) as
  { version: number; axe: string; entries: Known[] };

test("the known-findings ledger names only scanned views and widths, once each", () => {
  expect(ledgerProblems(LEDGER.entries, VIEWS.map(([r]) => r), WIDTHS.map((w) => w.width))).toEqual([]);
});

for (const w of WIDTHS) {
  test.describe(`${w.width} ${w.viewport.width}x${w.viewport.height}`, () => {
    test.use({ viewport: w.viewport });
    for (const [route, heading] of VIEWS) {
      test(`${route}: route, heading, overflow, axe`, async ({ page }) => {
        const base = process.env.E2E_BASE_URL;
        if (!base) throw new Error("E2E_BASE_URL not set by global setup");
        const errors: string[] = [];
        page.on("pageerror", (e) => errors.push(String(e)));

        const resp = await page.goto(base);
        expect(resp?.ok()).toBe(true);
        await page.locator("main").waitFor({ timeout: 15_000 });
        if (route !== "home") {
          // Reached the way a person does: through the home's own link to it.
          const link = page.locator(`main a[href*="view=${route}"]`).first();
          await expect(link).toHaveCount(1);
          await link.click({ timeout: 10_000 });
          await expect.poll(() => new URL(page.url()).searchParams.get("view")).toBe(route);
        } else {
          expect(new URL(page.url()).searchParams.get("view") ?? "home").toBe("home");
        }
        await page.locator("main").getByRole("heading", { name: heading, exact: true, level: 1 }).waitFor({ timeout: 15_000 });
        await expect(page.locator("main").getByRole("heading", { level: 1 }), "exactly one level-1 heading").toHaveCount(1);
        await page.waitForLoadState("networkidle", { timeout: 15_000 });

        const axe = await new AxeBuilder({ page }).withTags(TAGS).analyze();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        const title = await page.title();
        await page.screenshot({ path: path.join(OUT, "screenshots", `${w.width}-${route}.png`) });

        // T-069: the text-contrast nodes axe could not decide are measured from rendered pixels (last: it hides text).
        const undecided = axe.incomplete.filter((r) => r.id === "color-contrast").flatMap((r) => r.nodes.map((n) => n.target));
        const plain = undecided.filter((t) => t.length === 1 && typeof t[0] === "string").map((t) => t[0] as string);
        const measured: NodeResult[] = [
          ...undecided.filter((t) => !(t.length === 1 && typeof t[0] === "string"))
            .map((t) => ({ target: JSON.stringify(t), status: "unmeasurable" as const, reason: "frame or shadow-root target" })),
          ...await measureNodes(page, plain),
        ];
        const measuredFails = measured.filter((m) => m.status === "fail").length;
        const unmeasured = measured.filter((m) => m.status === "unmeasurable").length;

        const found = new Map(axe.violations.map((v) => [v.id, v.nodes.length] as [string, number]));
        if (measuredFails) found.set("color-contrast-measured", measuredFails);
        if (unmeasured) found.set("color-contrast-unmeasured", unmeasured); // never passed silently
        const ledger = compareWithLedger(route, w.width, found, LEDGER.entries);
        const items = (r: typeof axe.violations) =>
          r.map((x) => ({ id: x.id, impact: x.impact, description: x.description, nodes: x.nodes.map((n) => n.target) }));
        const tally = (s: NodeResult["status"]) => measured.filter((m) => m.status === s).length;
        fs.writeFileSync(path.join(OUT, "scans", `${w.width}-${route}.json`), JSON.stringify({
          scanned_utc: new Date().toISOString(), width: w.width, viewport: w.viewport, view: route, url: page.url(),
          title, heading, overflow, page_errors: errors,
          axe_version: axe.testEngine.version, tags: TAGS, passes: axe.passes.length,
          violations: items(axe.violations), incomplete: items(axe.incomplete),
          contrast_measured: { pass: tally("pass"), fail: tally("fail"), unmeasurable: tally("unmeasurable"), nodes: measured },
          ledger,
        }, null, 2), "utf-8");

        expect(axe.testEngine.version, "axe-core version differs from the ledger's").toBe(LEDGER.axe);
        expect(overflow, "document scrolls sideways").toBeLessThanOrEqual(0);
        expect(errors, "uncaught page errors").toEqual([]);
        expect(ledger, "axe violations differ from web/e2e/known-a11y.json").toEqual([]);
      });
    }
  });
}
