// @vitest-environment jsdom
// The research-collector card has to show a run whose steps all exited 0 but whose market build was incomplete as
// PARTIAL — not as a healthy collection, and not as a failure. What is asserted is what a reader sees: the pill's word,
// the sentence under it, and the step table that still carries every exit code.
//
// Before T-024 this card read only step exit codes, so such a run said "All steps exited normally". The reader now
// sends PARTIAL with its own explanation; the card must not contradict it with a step-failure heading that lists nothing.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { TSystem } from "./schemas";
import { CollectorSection } from "./pages/System";

afterEach(cleanup);

type Collector = TSystem["collector"];

const STEPS = [
  "egx-market-observation", "egx-history-refresh", "yahoo-history", "egx-history",
  "public-document-sample", "status", "collection-report", "market-pipeline",
];

function collector(status: string, statusText: string, exitCodes: Record<string, number> = {}, names: string[] = STEPS): Collector {
  return {
    configured: true,
    root_name: "egx_collection_v1",
    runs: [{
      stamp: "20261029T173004969Z",
      finished_at: "2026-10-29T17:34:46Z",
      status: status as Collector["runs"][number]["status"],
      status_text: statusText,
      steps: names.map((step) => ({
        step, exit_code: exitCodes[step] ?? 0, timed_out: false, note: "",
      })),
      admission: "RESEARCH_ONLY",
      production_eligible: false,
    }],
    task: null,
    note: "",
  };
}

const MARKET_TEXT = "Collection finished, but the market output is incomplete. The build reported PARTIAL and published the snapshot.";
const OPTIONAL_TEXT = "Collection finished, but an optional source failed: public-document-sample exited 1. The market output is complete.";

describe("the research-collector card", () => {
  it("shows a degraded market run as PARTIAL with its own explanation", () => {
    render(<CollectorSection col={collector("PARTIAL", MARKET_TEXT)} />);
    const card = screen.getByText(/Run 20261029T173004969Z/).closest(".card") as HTMLElement;
    expect(within(card).getByText("Partial")).toBeTruthy();
    expect(within(card).getByText(MARKET_TEXT)).toBeTruthy();
    // No step failed, so a "steps that failed" heading would list nothing and read as a contradiction.
    expect(within(card).queryByText(/Steps that failed/)).toBeNull();
    expect(within(card).getByText("All steps (8)")).toBeTruthy();
  });

  it("keeps every step's exit code visible for that run", () => {
    render(<CollectorSection col={collector("PARTIAL", MARKET_TEXT)} />);
    const card = screen.getByText(/Run 20261029T173004969Z/).closest(".card") as HTMLElement;
    const row = within(card).getByText("market-pipeline").closest("tr") as HTMLElement;
    expect(within(row).getByText("0")).toBeTruthy();
  });

  it("shows an optional-source degradation as PARTIAL and names the step that failed", () => {
    render(<CollectorSection col={collector("PARTIAL", OPTIONAL_TEXT, { "public-document-sample": 1 })} />);
    const card = screen.getByText(/Run 20261029T173004969Z/).closest(".card") as HTMLElement;
    expect(within(card).getByText("Partial")).toBeTruthy();
    expect(within(card).getByText(OPTIONAL_TEXT)).toBeTruthy();
    // Here a step did fail, so the detail list must still be there, naming the step and its exit code.
    expect(within(card).getByText(/Steps that failed \(1 of 8\)/)).toBeTruthy();
    expect(within(card).getByText(/exit code 1/)).toBeTruthy();
  });

  it("still shows a healthy run as complete", () => {
    render(<CollectorSection col={collector("COMPLETE", "All 8 steps exited normally (data quality is checked separately)")} />);
    expect(screen.getByText("All steps exited normally")).toBeTruthy();
    expect(screen.queryByText("Partial")).toBeNull();
  });

  it("still shows a failed run's failed steps", () => {
    const allFailed = Object.fromEntries(STEPS.map((s) => [s, 1]));
    render(<CollectorSection col={collector("FAILED", "Failed: no step completed", allFailed)} />);
    // The words appear twice: in the pill and in the sentence under it.
    expect(screen.getAllByText("Failed: no step completed").length).toBeGreaterThan(0);
    expect(screen.getByText("Steps that failed")).toBeTruthy();
  });

  it("does not print an empty failure list when a failed run has no step records", () => {
    render(<CollectorSection col={collector("FAILED", "Failed: no step completed", {}, [])} />);
    expect(screen.queryByText(/Steps that failed/)).toBeNull();
  });

  it("does not claim a crashed run is still going", () => {
    const crashed = "Not recorded as finished. Cannot find path 'C:\\collector\\collect.py' because it does not exist.";
    render(<CollectorSection col={collector("RUNNING_OR_INTERRUPTED", crashed)} />);
    expect(screen.getByText(crashed)).toBeTruthy();
    expect(screen.queryByText(/still going/)).toBeNull();
  });

  it("still shows an unfinished run as not recorded as finished", () => {
    render(<CollectorSection col={collector("RUNNING_OR_INTERRUPTED", "Not recorded as finished")} />);
    // The words appear twice on purpose: in the pill and in the sentence under it.
    expect(screen.getAllByText("Not recorded as finished").length).toBeGreaterThan(0);
    expect(screen.queryByText("Partial")).toBeNull();
  });
});
