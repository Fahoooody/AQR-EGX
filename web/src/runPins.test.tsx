// @vitest-environment jsdom
// Run settings (T-070): each pin state is shown in words, a field a run did not record reads "Not pinned" (never a zero,
// a blank or a bare dash), long hashes are shortened to the eye with the full value kept, and the section mounts on Data & system.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "SYSTEM",
  generated_at: "2026-11-11T00:00:00Z", report: null, notes: [] };

const pinned = (value: string, note: string | null = null) => ({ value, state: "pinned", note });
const none = (note: string | null = null) => ({ value: null, state: "not_pinned", note });
const HASH = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90";

const DATA = {
  reports: [{
    report_id: "rep_one", run_id: "run_one", as_of_session: "2026-11-10", issued_at: "2026-11-10T18:00:00Z", mode: "demo",
    risk_profile: pinned("balanced@2"), fee_profile: pinned("owner-flat-egp2", "Owner flat EGP 2 per order"),
    fee_identity: { value: "owner-flat-egp2@0123456789abcdef", state: "derived",
      note: "derived from the recorded fee terms; compare with the fee-profile list" },
    rule_ids: pinned("r1, r2", "ids only, versions not pinned"), rule_versions: none("a daily report does not record rule versions"),
    code_revision: none("a daily report does not record a code revision"), approval_id: none(), numeric_hash: pinned(HASH),
  }],
  trials: [{
    trial_id: "tr_one", family: "fam", trial_number: 3, started_at: "2026-11-09T09:00:00Z",
    config_hash: pinned(HASH), code_revision: { value: "unknown", state: "unknown", note: null }, data_hash: pinned("d".repeat(64)),
    universe_version: pinned("u1"), rule_versions: none(), cost_profile: pinned("owner-flat-egp2"), broker_plan: none(),
    seed: pinned("7"), rules_in_force: pinned("COST_PROFILE=owner-flat-egp2@0123456789abcdef; TAX=stamp@abcd"),
  }],
  notes: ["Every value is read from the stored record; nothing is recomputed from today's settings."],
};

const getMock = vi.fn((_path: string, _schema: unknown) => Promise.resolve({ meta: META, data: DATA } as unknown));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, runPins: () => getMock("/engine-settings/run-pins", real.RunPins) } };
});

import { RunPins } from "./api";
import { RunPinsSection } from "./pages/RunPins";

const disk = await import("node:" + "fs");
const systemPage = String(disk.readFileSync("src/pages/System.tsx", "utf8"));   // vitest runs with web/ as its working folder

afterEach(() => { cleanup(); getMock.mockClear(); });

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <RunPinsSection />
  </QueryClientProvider>);
}

describe("run settings", () => {
  it("parses the server's shape and asks the run-pins route", async () => {
    expect(RunPins.safeParse(DATA).success).toBe(true);
    show();
    await screen.findByRole("heading", { name: "Daily reports" });
    expect(getMock.mock.calls[0]![0]).toBe("/engine-settings/run-pins");
  });

  it("shows each state in words", async () => {
    show();
    await screen.findByRole("heading", { name: "Research trials" });
    expect(screen.getByRole("heading", { name: "Run settings" })).toBeTruthy();
    expect(screen.getByText("balanced@2")).toBeTruthy();                                   // pinned: the value
    expect(screen.getByText("Derived from the recorded fee terms", { exact: false })).toBeTruthy();
    expect(screen.getByText("owner-flat-egp2@0123456789abcdef")).toBeTruthy();             // derived: the value too
    expect(screen.getAllByText(/Not pinned/).length).toBeGreaterThanOrEqual(5);
    expect(screen.getByText("Unknown (recorded as unknown)")).toBeTruthy();                                       // code_revision "unknown"
    expect(screen.getByText(/ids only, versions not pinned/)).toBeTruthy();
    expect(screen.getByText(/COST_PROFILE=owner-flat-egp2@0123456789abcdef; TAX=stamp@abcd/)).toBeTruthy();
    expect(screen.getByText(/Quant and ML runs show their engine and code identity on their own detail pages\./)).toBeTruthy();
  });

  it("never renders a not-pinned field as zero, blank or a bare dash", async () => {
    show();
    await screen.findByRole("heading", { name: "Research trials" });
    const row = within(screen.getByText("rep_one").closest("tr")!);
    for (const col of ["Rule versions", "Code revision", "Approval"]) {
      const i = (screen.getAllByRole("columnheader", { name: col })[0]! as HTMLTableCellElement).cellIndex;
      const text = (row.getAllByRole("cell")[i]!.textContent ?? "").trim();
      expect(text.startsWith("Not pinned"), col).toBe(true);
      expect(["0", "", "—", "-"]).not.toContain(text);
    }
    const trial = within(screen.getByText("tr_one").closest("tr")!);
    const text = trial.getAllByRole("cell").map((c) => (c.textContent ?? "").trim());
    expect(text.filter((t) => t.startsWith("Not pinned")).length).toBe(2);               // rule versions, broker plan
    expect(text).not.toContain("0");
    expect(text).not.toContain("");
  });

  it("shortens long hashes to the eye but keeps the full value for hover and screen readers", async () => {
    show();
    await screen.findByRole("heading", { name: "Research trials" });
    const cell = screen.getAllByTitle(HASH)[0]!;
    expect(cell.querySelector("[aria-hidden='true']")?.textContent).toBe(`${HASH.slice(0, 12)}…${HASH.slice(-4)}`);
    expect(cell.querySelector(".sr-only")?.textContent).toBe(HASH);
  });

  it("shows the stored word for an unknown, shortens only hash-like runs, and keeps lists and ids whole", async () => {
    const t = { ...DATA.trials[0]!, trial_id: "tr_0123456789abcdef01234567", data_hash: { value: "unavailable", state: "unknown", note: null },
      rules_in_force: pinned(`COST_PROFILE=owner-flat-egp2@${HASH}; TAX=stamp@abcd; LISTING=UNKNOWN`) };
    getMock.mockImplementationOnce(() => Promise.resolve({ meta: META, data: { ...DATA, trials: [t] } } as unknown));
    show();
    await screen.findByRole("heading", { name: "Research trials" });
    expect(screen.getByText("Unknown (recorded as unavailable)")).toBeTruthy();
    const cell = screen.getByTitle(/^COST_PROFILE=owner-flat-egp2@/);
    expect(cell.textContent).toContain("COST_PROFILE=owner-flat-egp2@");       // the profile id stays readable
    expect(cell.textContent).toContain("; TAX=stamp@abcd; LISTING=UNKNOWN");   // the rest of the list is whole
    expect(cell.querySelector("[aria-hidden='true']")?.textContent).toBe(`${HASH.slice(0, 12)}…${HASH.slice(-4)}`);
    expect(cell.querySelector(".sr-only")?.textContent).toBe(HASH);
    expect(screen.getByText("tr_0123456789abcdef01234567")).toBeTruthy();       // trial id: whole text, no shortened copy
  });

  it("shows the server's refusal instead of a table", async () => {
    getMock.mockImplementationOnce(() => Promise.reject(new Error("boom")));
    show();
    expect(await screen.findByText(/boom/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Daily reports" })).toBeNull();
  });

  it("says so when nothing is recorded", async () => {
    getMock.mockImplementationOnce(() => Promise.resolve({ meta: META, data: { reports: [], trials: [], notes: [] } } as unknown));
    show();
    expect(await screen.findByText("No daily reports are recorded yet.")).toBeTruthy();
    expect(screen.getByText("No research trials are recorded yet.")).toBeTruthy();
  });

  it("is mounted on Data & system after the fee estimate, with a page-nav link", () => {
    expect(systemPage).toMatch(/<FeeEstimateSection \/>\s*<RunPinsSection \/>/);
    expect(systemPage).toContain('["sys-run-pins", "Run settings"]');
  });
});
