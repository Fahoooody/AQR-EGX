import path from "node:path";
import { defineConfig } from "@playwright/test";

// T-064: the repeatable browser + axe check. Run only through scripts\verify.ps1 (`npm --prefix web run e2e`):
// verify.ps1 supplies a fresh EGXLAB_HOME inside its run folder and puts this worktree's src on PYTHONPATH.
// Everything the check writes (the DEMO home, logs, per-scan JSON, screenshots) stays in that run folder.
const home = process.env.EGXLAB_HOME;
if (!home) throw new Error("EGXLAB_HOME is not set: run this check through scripts\\verify.ps1");
export const OUT = path.join(path.dirname(path.resolve(home)), "e2e");

export default defineConfig({
  testDir: ".",
  testMatch: /.*\.e2e\.ts$/,
  globalSetup: "./global-setup.ts",
  outputDir: path.join(OUT, "test-results"),
  // One app server; the scans run one after another (they are CPU-heavy and share the server).
  workers: 1,
  fullyParallel: false,
  retries: 0,
  forbidOnly: true,
  timeout: 90_000,
  reporter: [["list"], ["json", { outputFile: path.join(OUT, "report.json") }]],
  use: {
    // The installed Microsoft Edge; no Playwright browser download.
    channel: "msedge",
    headless: true,
    colorScheme: "dark",
    // Settled frames for axe and screenshots (fewer timing-dependent contrast and visibility results).
    reducedMotion: "reduce",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
});
