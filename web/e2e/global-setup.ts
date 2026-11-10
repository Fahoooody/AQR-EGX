import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { OUT } from "./playwright.config";

// The shared interpreter (verify.ps1's -Python default). verify.ps1 puts this worktree's src first on PYTHONPATH, so
// `egxlab` below is the code under test, not the editable install pinned to the main checkout.
const PYTHON = "C:\\Users\\mofah\\AppData\\Local\\egx-py312\\Scripts\\python.exe";
const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SRC = path.resolve(WEB, "..", "src");

const same = (a: string, b: string) => path.resolve(a).toLowerCase() === path.resolve(b).toLowerCase();

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const a = s.address();
      s.close(() => (a && typeof a === "object" ? resolve(a.port) : reject(new Error("no port"))));
    });
  });
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  const home = path.resolve(process.env.EGXLAB_HOME as string);
  const pyPath = process.env.PYTHONPATH ?? "";
  if (!same(pyPath, SRC)) {
    throw new Error(`PYTHONPATH must be this worktree's src (${SRC}), got "${pyPath}": run through scripts\\verify.ps1`);
  }
  if (!fs.existsSync(path.join(WEB, "dist", "index.html"))) throw new Error("web/dist is not built (npm run e2e builds it)");
  fs.mkdirSync(path.join(OUT, "scans"), { recursive: true });
  fs.mkdirSync(path.join(OUT, "screenshots"), { recursive: true });

  // EGXLAB_* other than HOME and CONFIG never reach the app (verify.ps1 refuses them at the start anyway).
  const env: NodeJS.ProcessEnv = Object.fromEntries(
    Object.entries(process.env).filter(([k]) => !k.toUpperCase().startsWith("EGXLAB_") || ["EGXLAB_HOME", "EGXLAB_CONFIG"].includes(k.toUpperCase())),
  );
  const base = ["-m", "egxlab.cli", "--home", home, "--mode", "demo"];

  const seed = spawnSync(PYTHON, [...base, "demo", "--replay", "3"], { env, cwd: OUT, encoding: "utf-8", timeout: 300_000, windowsHide: true });
  fs.writeFileSync(path.join(OUT, "seed.log"), `${seed.stdout ?? ""}${seed.stderr ?? ""}`, "utf-8");
  if (seed.status !== 0) throw new Error(`demo seeding failed (status ${seed.status}); see ${path.join(OUT, "seed.log")}`);

  const port = await freePort();
  if (port === 8799) throw new Error("refusing the owner's port 8799");
  const url = `http://127.0.0.1:${port}/`;
  const log = fs.openSync(path.join(OUT, "server.log"), "w");
  const server = spawn(PYTHON, [...base, "app", "--port", String(port), "--no-browser", "--market-home", path.join(home, "market")],
    { env, cwd: OUT, stdio: ["ignore", log, log], windowsHide: true });
  let exited: number | null = null;
  server.on("exit", (code) => { exited = code ?? -1; });

  const stop = async () => {
    if (exited === null && server.pid) {
      // The whole process tree: the interpreter launcher may have started the server as a child process.
      spawnSync("taskkill", ["/PID", String(server.pid), "/T", "/F"], { windowsHide: true });
      await new Promise((r) => setTimeout(r, 1000));
    }
    fs.closeSync(log);
    writeSummary();
  };

  try {
    let ready = false;
    for (let i = 0; i < 180 && !ready; i++) {
      if (exited !== null) throw new Error(`app exited with ${exited}; see ${path.join(OUT, "server.log")}`);
      try { ready = (await fetch(url, { signal: AbortSignal.timeout(2000) })).ok; } catch { /* not listening yet */ }
      if (!ready) await new Promise((r) => setTimeout(r, 500));
    }
    if (!ready) throw new Error("app did not become ready");
    const session = await (await fetch(`${url}api/v1/session`, { signal: AbortSignal.timeout(10_000) })).json() as { data?: { mode?: string } };
    if (session.data?.mode !== "demo") throw new Error(`the app serves mode "${session.data?.mode}", expected demo`);
  } catch (e) {
    await stop();
    throw e;
  }
  process.env.E2E_BASE_URL = url;
  fs.writeFileSync(path.join(OUT, "run.json"), JSON.stringify({
    started_utc: new Date().toISOString(), url, home, python: PYTHON, pythonpath: pyPath, web: WEB,
  }, null, 2), "utf-8");
  return stop;
}

/** One file listing every scan's verdict and findings, for the task record. */
function writeSummary() {
  const dir = path.join(OUT, "scans");
  const scans = fs.existsSync(dir)
    ? fs.readdirSync(dir).filter((f) => f.endsWith(".json")).sort().map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf-8")))
    : [];
  const summary = scans.map((s) => ({
    width: s.width, view: s.view, heading: s.heading, overflow: s.overflow, page_errors: s.page_errors.length,
    violations: s.violations.map((v: { id: string; nodes: unknown[] }) => `${v.id} x${v.nodes.length}`),
    ledger: s.ledger,
  }));
  fs.writeFileSync(path.join(OUT, "summary.json"), JSON.stringify({ finished_utc: new Date().toISOString(), scans: summary.length, summary }, null, 2), "utf-8");
}
