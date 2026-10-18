// @vitest-environment jsdom
// A report the address names but that does not exist (or is not a valid identifier) is never replaced silently by the
// latest report: the latest is shown with a visible note (review of the F4 repair). Network layer mocked; narrow screen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "SESSION",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const REPORT = { report_id: "rep_1", as_of_session: "2025-08-18", issued_at: "2025-08-18T14:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true };
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api,
    session: () => Promise.resolve({ meta: META, data: { token: "t", mode: "demo", home_name: "demo", version: "1",
      write_actions: [] } }),
    reports: () => Promise.resolve({ meta: META, data: { reports: [REPORT], profiles: [], excluded_other_origin: 0 } }),
    securities: () => Promise.resolve({ meta: META, data: { securities: [], total: 0 } }),
    overview: () => new Promise(() => undefined),
  } };
});

import { App } from "./App";

function open(search: string) {
  window.history.replaceState(null, "", `/${search}`);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><App /></QueryClientProvider>);
}

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  window.matchMedia = ((q: string) => ({ matches: q.includes("max-width"), media: q, addEventListener: () => {},
    removeEventListener: () => {}, onchange: null, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("a report named in the address that is not available", () => {
  it("terminal: an unknown report id shows the latest report with a visible note", async () => {
    open("?ws=market&report=rep_gone");
    expect(await screen.findByText(/report in the address \(rep_gone\) is not available/i)).toBeTruthy();
  });

  it("simple view: an invalid report value shows the latest report with a visible note", async () => {
    open("?ui=simple&view=overview&report=%3Cscript%3E");
    expect(await screen.findByText(/report in the address is not a valid identifier/i)).toBeTruthy();
  });

  it("a valid report id shows no such note (positive control)", async () => {
    open("?ws=market&report=rep_1");
    await screen.findAllByText(/Report 18 Aug 2025/);
    expect(screen.queryByText(/report in the address/i)).toBeNull();
  });
  it("opens a new Simple View page at the top and moves keyboard focus to its content", async () => {
    open("?ui=simple&view=overview");
    fireEvent.click(screen.getByRole("link", { name: "Stock details" }));
    await screen.findByRole("heading", { name: "No securities in this report" });
    expect(window.scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: "instant" });
    expect(document.activeElement).toBe(document.getElementById("main"));
  });
});
