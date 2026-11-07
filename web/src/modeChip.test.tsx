// @vitest-environment jsdom
// The Simple-view sidebar chip names the session's mode: REAL mode is named as such, and nothing is claimed while the
// session is still loading (pilot review finding 3). Network layer mocked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ mode: "real" as "real" | "demo" | "pending" }));
const META = { api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "SESSION",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  const pending = () => new Promise<never>(() => undefined);
  return { ...real, api: { ...real.api,
    session: () => h.mode === "pending" ? pending() : Promise.resolve({ meta: { ...META, mode: h.mode, demo: h.mode === "demo" },
      data: { token: "t", mode: h.mode, home_name: "home", version: "1", write_actions: [] } }),
    reports: () => h.mode === "pending" ? pending()
      : Promise.resolve({ meta: { ...META, mode: h.mode }, data: { reports: [], profiles: [], excluded_other_origin: 0 } }),
    overview: pending,
    securities: pending,
  } };
});

import { App } from "./App";

function open() {
  window.history.replaceState(null, "", "/?ui=simple&view=overview");
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><App /></QueryClientProvider>);
}

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  window.matchMedia = ((q: string) => ({ matches: false, media: q, addEventListener: () => {},
    removeEventListener: () => {}, onchange: null, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("sidebar mode chip", () => {
  it("names REAL mode", async () => {
    h.mode = "real";
    const { container } = open();
    await screen.findByText(/REAL MODE: suggestions only/);
    expect(container.querySelector(".simple-mode")?.textContent).toBe("Real mode");
  });
  it("names demo mode (positive control)", async () => {
    h.mode = "demo";
    const { container } = open();
    await screen.findByText(/DEMO: fictional companies/);
    expect(container.querySelector(".simple-mode")?.textContent).toBe("Demo account");
  });
  it("the widget home works with no daily report: every destination stays reachable and says why it has no preview", async () => {
    h.mode = "demo";
    window.history.replaceState(null, "", "/");
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><App /></QueryClientProvider>);
    expect(await screen.findByText(/No daily report yet ·/)).toBeTruthy();
    for (const n of ["Overview", "Stock details", "Portfolio", "Research", "Market data", "Data & system", "Advanced workspace", "Terminal"]) {
      expect(screen.getByRole("link", { name: n })).toBeTruthy();
    }
    expect(screen.getAllByText(/Needs an issued daily report; none is stored yet/).length).toBeGreaterThan(0);
  });
  it("claims no mode while the session is loading", () => {
    h.mode = "pending";
    const { container } = open();
    expect(container.querySelector(".simple-mode")).toBeNull();
    expect(screen.queryByText("Local research")).toBeNull();
  });
});
