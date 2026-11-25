import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { measureNodes, parseColor, ratio } from "./contrast";
import { OUT } from "./playwright.config";

// T-107: Release-blocking UI acceptance regression suite covering T-098 findings F-01 through F-14.
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

function baseUrl(): string {
  const base = process.env.E2E_BASE_URL;
  if (!base) throw new Error("E2E_BASE_URL not set by global setup");
  return base;
}

function routeUrl(route: string): string {
  const base = baseUrl();
  return route === "home" ? base : `${base}${base.includes("?") ? "&" : "?"}view=${route}`;
}

test.describe("T-107 release-blocking UI acceptance repairs", () => {
  test("F-01: /api/v1/reports 500 renders role=alert with Retry and keeps live Portfolio forms usable", async ({ page }) => {
    let failReports = true;
    await page.route("**/api/v1/reports*", async (route) => {
      if (failReports) {
        await route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "internal", message: "Simulated reports outage" } }),
        });
      } else {
        await route.continue();
      }
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(routeUrl("portfolio"));

    // Alert banner with Retry must appear promptly
    const alert = page.locator(".aq-notes [role='alert']").first();
    await expect(alert).toBeVisible({ timeout: 15_000 });
    const retryBtn = page.getByRole("button", { name: /Retry/i }).first();
    await expect(retryBtn).toBeVisible();

    // Live Portfolio sections (Cash form, ledger history) stay usable even without reports
    await expect(page.getByRole("heading", { level: 1, name: "Portfolio" })).toBeVisible();
    await expect(page.locator("#pf-forms")).toBeVisible();
    await expect(page.locator("#pf-hist")).toBeVisible();

    // Clicking Retry after backend recovers loads the report selector
    failReports = false;
    await retryBtn.click();
    await expect(page.locator(".aq-report select")).toBeVisible({ timeout: 15_000 });

    // Also verify overview shows alert + retry when failing
    failReports = true;
    await page.goto(routeUrl("overview"));
    await expect(page.locator(".aq-notes [role='alert']").first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("button", { name: /Retry/i }).first()).toBeVisible();
  });

  test("F-02: Portfolio active '30 reports' pill has white-on-dark high contrast in Light and Auto+OS-Light", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });

    for (const mode of ["light", "auto-light"] as const) {
      if (mode === "light") {
        await page.emulateMedia({ colorScheme: "dark" });
        await page.addInitScript(() => {
          window.localStorage.setItem("egx-theme", "light");
        });
      } else {
        await page.emulateMedia({ colorScheme: "light" });
        await page.addInitScript(() => {
          window.localStorage.setItem("egx-theme", "system");
        });
      }

      await page.goto(routeUrl("portfolio"));
      const pill = page.locator('.ob-seg button[aria-pressed="true"]').first();
      await expect(pill).toBeVisible({ timeout: 15_000 });
      await expect(pill).toContainText("30 reports");

      const styles = await pill.evaluate((el) => {
        const cs = getComputedStyle(el);
        return { color: cs.color, bg: cs.backgroundColor };
      });
      const fg = parseColor(styles.color);
      const bg = parseColor(styles.bg);
      expect(fg, `${mode} fg ${styles.color}`).not.toBeNull();
      expect(bg, `${mode} bg ${styles.bg}`).not.toBeNull();
      expect(styles.color, `${mode} active pill foreground`).toBe("rgb(255, 255, 255)");
      expect(styles.bg, `${mode} active pill background`).toBe("rgb(13, 15, 20)");
      expect(ratio(fg!, bg!), `${mode} active pill ratio`).toBeGreaterThanOrEqual(4.5);

      if (mode === "light") {
        await page.screenshot({ path: path.join(OUT, "screenshots", "t107-light-portfolio-1440.png") });
      }
    }

    // Also test live Dark -> Light theme button toggle on Portfolio (checking both .ob-seg and .seg active pills)
    await page.emulateMedia({ colorScheme: "dark" });
    await page.addInitScript(() => window.localStorage.setItem("egx-theme", "dark"));
    await page.goto(routeUrl("portfolio"));
    await expect(page.locator(".aq-theme")).toBeVisible({ timeout: 15_000 });
    await page.locator(".aq-theme").getByRole("button", { name: "Light" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    for (const sel of ['.ob-seg button[aria-pressed="true"]', '.aq .ob .seg button[aria-pressed="true"]']) {
      const btn = page.locator(sel).first();
      await expect(btn).toBeVisible();
      const s = await btn.evaluate((el) => {
        const cs = getComputedStyle(el);
        return { color: cs.color, bg: cs.backgroundColor };
      });
      expect(s.color, `live Light toggle ${sel} fg`).toBe("rgb(255, 255, 255)");
      expect(s.bg, `live Light toggle ${sel} bg`).toBe("rgb(13, 15, 20)");
    }
  });

  test("F-03 & F-07: Embedded Quant/ML .aq-workbench carries --t-* token scope and passes axe + rendered contrast in Dark, Light, Auto+OS-Light", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const requiredTokens = ["--t-panel", "--t-divider", "--t-text-2", "--t-text-3", "--t-accent", "--t-focus", "--t-input", "--t-raise"];

    for (const mode of ["dark", "light", "auto-light"] as const) {
      if (mode === "dark") {
        await page.emulateMedia({ colorScheme: "dark" });
        await page.addInitScript(() => window.localStorage.setItem("egx-theme", "dark"));
      } else if (mode === "light") {
        await page.emulateMedia({ colorScheme: "dark" });
        await page.addInitScript(() => window.localStorage.setItem("egx-theme", "light"));
      } else {
        await page.emulateMedia({ colorScheme: "light" });
        await page.addInitScript(() => window.localStorage.setItem("egx-theme", "system"));
      }

      await page.goto(routeUrl("research"));
      await expect(page.getByRole("heading", { level: 1, name: "Research" })).toBeVisible({ timeout: 15_000 });

      for (const wb of ["Quant", "ML"] as const) {
        const btn = page.getByRole("button", { name: new RegExp(`Open ${wb} workbench here`, "i") });
        await btn.click();
        const host = page.locator(".aq-workbench");
        await expect(host).toBeVisible({ timeout: 15_000 });
        await page.waitForLoadState("networkidle", { timeout: 15_000 });

        // F-07: every --t-* token must resolve to a non-empty value on .aq-workbench
        const resolved = await host.evaluate((el, toks) => {
          const cs = getComputedStyle(el);
          return Object.fromEntries(toks.map((t) => [t, cs.getPropertyValue(t).trim()]));
        }, requiredTokens);
        for (const t of requiredTokens) {
          expect(resolved[t], `${mode} ${wb} ${t}`).not.toBe("");
        }

        // F-03: zero axe WCAG 2.2 AA violations inside .aq-workbench
        const axe = await new AxeBuilder({ page }).include(".aq-workbench").withTags(TAGS).analyze();
        expect(
          axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`),
          `${mode} ${wb} axe violations`,
        ).toEqual([]);

        // Measure undecided contrast nodes inside .aq-workbench
        const undecided = axe.incomplete
          .filter((r) => r.id === "color-contrast")
          .flatMap((r) => r.nodes.map((n) => n.target))
          .filter((t) => t.length === 1 && typeof t[0] === "string")
          .map((t) => t[0] as string);
        if (undecided.length) {
          const measured = await measureNodes(page, undecided);
          const bad = measured.filter((m) => m.status === "fail");
          expect(bad, `${mode} ${wb} rendered contrast failures`).toEqual([]);
        }
      }
    }

    // Explicitly verify ML Workbench table <th> foreground contrast in Light mode with rendered rows/headers
    await page.emulateMedia({ colorScheme: "dark" });
    await page.addInitScript(() => window.localStorage.setItem("egx-theme", "light"));
    await page.route("**/api/v1/ml", async (route) => {
      const resp = await route.fetch();
      const json = await resp.json();
      if (json?.data && (!json.data.runs || !json.data.runs.length)) {
        json.data.runs = [
          {
            run_id: "mlr_e2e_light",
            dataset_id: "mld_e2e_light",
            model_id: "base_rate",
            params: {},
            folds: 4,
            holdout_examined: false,
            status: "COMPLETED",
            attempts: 1,
            started_at: "2026-10-10T02:18:45Z",
            research: {
              model: { n: 100, up: 50, up_rate: 0.5, accuracy: 0.52, brier: 0.24, log_loss: 0.68, auc: 0.53, unavailable: {} },
              baseline: { n: 100, up: 50, up_rate: 0.5, accuracy: 0.5, brier: 0.25, log_loss: 0.69, auc: 0.5, unavailable: {} },
              comparison: { accuracy_difference: 0.02, brier_difference: -0.01, log_loss_difference: -0.01, auc_difference: 0.03, brier_skill: 0.04, unavailable: {} },
            },
          },
        ];
      }
      await route.fulfill({ response: resp, json });
    });
    await page.goto(routeUrl("research"));
    await page.getByRole("button", { name: /Open ML workbench here/i }).click();
    const mlTh = page.locator(".aq-workbench table.dt th").first();
    await expect(mlTh).toBeVisible({ timeout: 15_000 });
    const thContrast = await mlTh.evaluate((el) => {
      const cs = getComputedStyle(el);
      return { color: cs.color, bg: cs.backgroundColor };
    });
    const thFg = parseColor(thContrast.color);
    const thBg = parseColor(thContrast.bg);
    expect(thFg, `ML Light <th> fg ${thContrast.color}`).not.toBeNull();
    expect(thBg, `ML Light <th> bg ${thContrast.bg}`).not.toBeNull();
    expect(ratio(thFg!, thBg!), "ML Light <th> contrast >= 4.5:1").toBeGreaterThanOrEqual(4.5);
    const mlAxe = await new AxeBuilder({ page }).include(".aq-workbench").withTags(TAGS).analyze();
    expect(mlAxe.violations, "ML Light table axe violations").toEqual([]);
    await page.screenshot({ path: path.join(OUT, "screenshots", "t107-light-ml-workbench-1440.png") });
  });

  test("F-04: SimplePageNav anchors clear sticky .aq-bar at 1440x900 and 1280x800, and #main shows focus-visible ring", async ({ page }) => {
    const pagesToCheck = ["stock", "portfolio", "research", "system"];
    for (const vp of [
      { width: 1440, height: 900 },
      { width: 1280, height: 800 },
    ]) {
      await page.setViewportSize(vp);
      for (const view of pagesToCheck) {
        await page.goto(routeUrl(view));
        await expect(page.locator(".simple-page-nav a").first()).toBeVisible({ timeout: 15_000 });
        const hrefs = await page.locator('.simple-page-nav a[href^="#"]').evaluateAll((els) =>
          els.map((el) => el.getAttribute("href") || ""),
        );
        expect(hrefs.length, `${view}@${vp.width} jump links`).toBeGreaterThan(0);

        for (const href of hrefs) {
          const id = href.slice(1);
          await page.locator(`.simple-page-nav a[href="${href}"]`).first().click();
          await page.waitForTimeout(100);
          const check = await page.evaluate((targetId) => {
            const bar = document.querySelector(".aq-bar");
            const el = document.getElementById(targetId);
            if (!bar || !el) return { missing: true, barBottom: 0, targetTop: 0, scrollMarginTop: 0, atBottom: false };
            const barBottom = bar.getBoundingClientRect().bottom;
            const targetTop = el.getBoundingClientRect().top;
            const scrollMarginTop = parseFloat(getComputedStyle(el).scrollMarginTop || "0");
            const atBottom = Math.ceil(window.scrollY + window.innerHeight) >= document.documentElement.scrollHeight - 2;
            return { missing: false, barBottom, targetTop, scrollMarginTop, atBottom };
          }, id);
          expect(check.missing, `${view}#${id}@${vp.width} exists`).toBe(false);
          expect(check.scrollMarginTop, `${view}#${id}@${vp.width} scroll-margin-top >= barBottom`).toBeGreaterThanOrEqual(check.barBottom);
          if (!check.atBottom) {
            expect(check.targetTop, `${view}#${id}@${vp.width} top clears sticky bar (${check.barBottom})`).toBeGreaterThanOrEqual(check.barBottom - 1);
          }
        }
      }
    }

    // Verify #main does not suppress :focus-visible outline
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(routeUrl("overview"));
    await expect(page.locator("#main")).toBeVisible({ timeout: 15_000 });
    await page.keyboard.press("Tab"); // focuses Skip to content
    await page.keyboard.press("Enter"); // jumps to #main
    const mainOutline = await page.locator("#main").evaluate((el) => {
      const cs = getComputedStyle(el);
      return { style: cs.outlineStyle, width: parseFloat(cs.outlineWidth || "0") };
    });
    expect(mainOutline.style, "#main focus-visible outline-style").not.toBe("none");
    expect(mainOutline.width, "#main focus-visible outline-width").toBeGreaterThanOrEqual(1);
  });

  test("F-05: Landscape phone (844x390, 932x430) compacts chrome and keeps Terminal & Workspace panel body visible in initial viewport", async ({ page }) => {
    for (const vp of [
      { width: 844, height: 390 },
      { width: 932, height: 430 },
    ]) {
      await page.setViewportSize(vp);

      // Terminal
      await page.goto(routeUrl("terminal"));
      await expect(page.getByRole("heading", { level: 1, name: "Terminal" })).toBeVisible({ timeout: 15_000 });
      const termMetrics = await page.evaluate(() => {
        const bar = document.querySelector(".aq-bar") as HTMLElement | null;
        const aq = document.querySelector('.aq[data-view="terminal"]') as HTMLElement | null;
        const dock = document.querySelector("#t-dock") as HTMLElement | null;
        const barCs = bar ? getComputedStyle(bar) : null;
        const aqCs = aq ? getComputedStyle(aq) : null;
        return {
          barPosition: barCs?.position ?? "",
          barHeight: bar?.getBoundingClientRect().height ?? 0,
          aqMinHeight: parseFloat(aqCs?.minHeight || "0"),
          dockTop: dock?.getBoundingClientRect().top ?? 9999,
          dockHeight: dock?.getBoundingClientRect().height ?? 0,
          viewportHeight: window.innerHeight,
          overflow: document.documentElement.scrollWidth - window.innerWidth,
        };
      });
      expect(termMetrics.overflow, `terminal@${vp.width}x${vp.height} overflow`).toBeLessThanOrEqual(1);
      if (termMetrics.barPosition === "sticky" || termMetrics.barPosition === "fixed") {
        expect(termMetrics.barHeight, `terminal@${vp.width}x${vp.height} sticky bar height`).toBeLessThanOrEqual(76);
      }
      expect(termMetrics.aqMinHeight, `terminal@${vp.width}x${vp.height} relaxes min-height: 620px`).toBeLessThanOrEqual(vp.height);
      expect(termMetrics.dockTop, `terminal@${vp.width}x${vp.height} panel body starts inside initial viewport`).toBeLessThan(vp.height - 60);
      expect(termMetrics.dockHeight, `terminal@${vp.width}x${vp.height} panel body height`).toBeGreaterThanOrEqual(100);
      if (vp.width === 844) {
        await page.screenshot({ path: path.join(OUT, "screenshots", "t107-landscape-844x390-terminal.png") });
      }

      // Workspace
      await page.goto(routeUrl("workspace"));
      await expect(page.getByRole("heading", { level: 1, name: "Advanced workspace" })).toBeVisible({ timeout: 15_000 });
      const wsMetrics = await page.evaluate(() => {
        const host = document.querySelector(".workspace-host") as HTMLElement | null;
        const bar = document.querySelector(".aq-bar") as HTMLElement | null;
        const hostCs = host ? getComputedStyle(host) : null;
        const barCs = bar ? getComputedStyle(bar) : null;
        return {
          barPosition: barCs?.position ?? "",
          barHeight: bar?.getBoundingClientRect().height ?? 0,
          hostMinHeight: parseFloat(hostCs?.minHeight || "0"),
          hostTop: host?.getBoundingClientRect().top ?? 9999,
          hostHeight: host?.getBoundingClientRect().height ?? 0,
          viewportHeight: window.innerHeight,
          overflow: document.documentElement.scrollWidth - window.innerWidth,
        };
      });
      expect(wsMetrics.overflow, `workspace@${vp.width}x${vp.height} overflow`).toBeLessThanOrEqual(1);
      if (wsMetrics.barPosition === "sticky" || wsMetrics.barPosition === "fixed") {
        expect(wsMetrics.barHeight, `workspace@${vp.width}x${vp.height} sticky bar height`).toBeLessThanOrEqual(76);
      }
      expect(wsMetrics.hostMinHeight, `workspace@${vp.width}x${vp.height} relaxes min-height: 520px`).toBeLessThanOrEqual(vp.height);
      expect(wsMetrics.hostHeight, `workspace@${vp.width}x${vp.height} host visible height`).toBeGreaterThanOrEqual(160);
    }
  });

  test("F-06: SimpleSearch matches Arabic tashkeel and security_id, and both SimpleSearch & StockFinder render ArabicName alongside name_en", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(routeUrl("stock"));
    await expect(page.getByRole("heading", { level: 1, name: "Stock details" })).toBeVisible({ timeout: 15_000 });

    // Discover a security that has both name_en and name_ar from the live demo API
    const sample = await page.evaluate(async () => {
      const r = await fetch("/api/v1/reports").then((x) => x.json());
      const rid = r.data.reports[0].report_id;
      const secs = await fetch(`/api/v1/reports/${rid}/securities`).then((x) => x.json());
      return secs.data.securities.find((s: { name_en?: string; name_ar?: string }) => s.name_en && s.name_ar);
    });
    expect(sample, "demo security with both name_en and name_ar").toBeTruthy();

    // Inject Arabic fatha diacritic (tashkeel) after the first character of the first Arabic word
    const firstWord = String(sample.name_ar).split(/\s+/)[0]!;
    const withTashkeel = `${firstWord[0]}\u064e${firstWord.slice(1)}`;

    const searchInput = page.getByRole("combobox", { name: /Search assets/i });
    await expect(searchInput).toBeEnabled({ timeout: 15_000 });

    // 1. Search by Arabic with tashkeel
    await searchInput.fill(withTashkeel);
    const optTashkeel = page.locator('.simple-search-results [role="option"]').first();
    await expect(optTashkeel).toBeVisible({ timeout: 5_000 });
    await expect(optTashkeel).toContainText(sample.ticker);
    await expect(optTashkeel.locator(".ar[lang='ar'][dir='rtl']")).toBeVisible();
    await expect(optTashkeel).toContainText(sample.name_en);

    // 2. Search by security_id
    await searchInput.fill(sample.security_id);
    const optId = page.locator('.simple-search-results [role="option"]').first();
    await expect(optId).toBeVisible({ timeout: 5_000 });
    await expect(optId).toContainText(sample.ticker);
    await expect(optId.locator(".ar[lang='ar'][dir='rtl']")).toBeVisible();

    // 3. StockFinder table renders ArabicName alongside name_en
    const finderSummary = page.locator("details.aq-finder > summary");
    await finderSummary.click();
    const finderRow = page.locator("details.aq-finder tbody tr", { hasText: sample.ticker }).first();
    await expect(finderRow).toBeVisible({ timeout: 5_000 });
    await expect(finderRow).toContainText(sample.name_en);
    await expect(finderRow.locator(".ar[lang='ar'][dir='rtl']")).toBeVisible();
  });

  test("F-08, F-09, F-10, F-11, F-12, F-14: Safe P2/P3 T-098 repairs", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });

    // F-08: Research nav includes #rs-numeric-facts
    await page.goto(routeUrl("research"));
    await expect(page.locator('.simple-page-nav a[href="#rs-numeric-facts"]')).toBeVisible({ timeout: 15_000 });

    // F-11 & F-09: System page in DEMO mode issues 0 404 requests to /api/v1/staging/summary, and FeeEstimate uses Bento controls + no #ddd border
    const staging404s: string[] = [];
    page.on("response", (res) => {
      if (res.url().includes("/api/v1/staging/summary") && res.status() >= 400) {
        staging404s.push(`${res.status()} ${res.url()}`);
      }
    });
    await page.goto(routeUrl("system"));
    await expect(page.locator("#sys-fee-estimate")).toBeVisible({ timeout: 15_000 });
    await page.waitForLoadState("networkidle", { timeout: 15_000 });
    expect(staging404s, "DEMO mode must not 404 on /api/v1/staging/summary").toEqual([]);

    const feeCheck = await page.locator("#sys-fee-estimate").locator("..").locator("..").evaluate((sec) => {
      const labels = Array.from(sec.querySelectorAll("form label"));
      const btn = sec.querySelector('form button[type="submit"]');
      const dddBorders = Array.from(sec.querySelectorAll("*")).filter((el) => {
        const cs = getComputedStyle(el);
        return cs.borderTopColor === "rgb(221, 221, 221)" && parseFloat(cs.borderTopWidth) > 0;
      }).length;
      return {
        labelCount: labels.length,
        allFields: labels.every((l) => l.classList.contains("field")),
        btnPrimary: !!btn?.classList.contains("btn") && !!btn?.classList.contains("primary"),
        btnHeight: btn?.getBoundingClientRect().height ?? 0,
        dddBorders,
      };
    });
    expect(feeCheck.labelCount).toBeGreaterThanOrEqual(5);
    expect(feeCheck.allFields, "FeeEstimate labels use .field").toBe(true);
    expect(feeCheck.btnPrimary, "FeeEstimate submit uses .btn.primary").toBe(true);
    expect(feeCheck.btnHeight, "FeeEstimate submit height >= 34px").toBeGreaterThanOrEqual(34);
    expect(feeCheck.dddBorders, "FeeEstimate has zero #ddd fallback borders").toBe(0);

    // F-10: Closing all Workspace panels displays empty-state watermark with Reset layout button
    await page.goto(routeUrl("workspace"));
    await expect(page.getByRole("heading", { level: 1, name: "Advanced workspace" })).toBeVisible({ timeout: 15_000 });
    for (let i = 0; i < 10; i++) {
      const closeBtn = page.locator(".aq-dock-actions button").first();
      if ((await closeBtn.count()) === 0) break;
      await closeBtn.click();
    }
    const watermarkReset = page.locator(".workspace-host").getByRole("button", { name: /Reset layout/i });
    await expect(watermarkReset).toBeVisible({ timeout: 5_000 });
    await watermarkReset.click();
    await expect(page.locator(".aq-dock .dv-tab").first()).toBeVisible({ timeout: 5_000 });

    // F-12: Terminal + Add panel ArrowDown moves focus into menuitem & Escape returns focus to trigger, and icon buttons >= 24x24
    await page.goto(routeUrl("terminal"));
    await expect(page.getByRole("heading", { level: 1, name: "Terminal" })).toBeVisible({ timeout: 15_000 });
    const addBtn = page.getByRole("button", { name: /Add panel/i });
    await addBtn.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator('.t-menu[role="menu"]')).toBeVisible();
    await page.keyboard.press("ArrowDown");
    const activeRole = await page.evaluate(() => document.activeElement?.getAttribute("role"));
    expect(activeRole, "ArrowDown focuses menuitem").toBe("menuitem");
    await page.keyboard.press("Escape");
    await expect(page.locator('.t-menu[role="menu"]')).toHaveCount(0);
    await expect(addBtn).toBeFocused();

    const smallHeadBtns = await page.locator(".t-head-actions button").evaluateAll((btns) =>
      btns
        .map((b) => {
          const r = b.getBoundingClientRect();
          return { w: r.width, h: r.height };
        })
        .filter((r) => r.w > 0 && (r.w < 24 || r.h < 24)),
    );
    expect(smallHeadBtns, "Terminal header action buttons >= 24x24px").toEqual([]);

    // F-14: Single-row .aq-bar at 1024x768 and 1280x800 (height <= 68px)
    for (const vp of [
      { width: 1280, height: 800 },
      { width: 1024, height: 768 },
    ]) {
      await page.setViewportSize(vp);
      await page.goto(routeUrl("system"));
      await expect(page.locator(".aq-bar")).toBeVisible({ timeout: 15_000 });
      const barH = await page.locator(".aq-bar").evaluate((el) => el.getBoundingClientRect().height);
      expect(barH, `.aq-bar single-row height at ${vp.width}x${vp.height}`).toBeLessThanOrEqual(68);
    }
  });
});
