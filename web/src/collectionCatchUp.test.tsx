// @vitest-environment jsdom
// T-112: the Home "Collection" widget says what the collector captured and what is still missing. Pending catch-up must
// read as pending, never as done. Only the network read is replaced; the schema and the widget are the real ones.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const H = vi.hoisted(() => ({ body: null as unknown }));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    api: {
      ...real.api,
      collectionCatchUp: () => (H.body instanceof Error ? Promise.reject(H.body) : Promise.resolve(H.body)),
    },
  };
});

import { CollectionCatchUp, envelope } from "./schemas";
import { Home } from "./shell/Home";

const META = {
  api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "MARKET_DATA",
  generated_at: "2026-11-26T08:00:00Z", report: null, notes: [],
};
const data = (over: Record<string, unknown> = {}) => ({
  state: "PENDING", reason: null, today: "2026-11-26", today_session: true, today_collected: false, lookback_days: 30,
  last_success: { session_date: "2026-11-19", collected_at_utc: "2026-11-19T12:40:00Z", capture: "snap-19", status: null, error: null },
  last_attempt: null,
  missed_sessions: [22, 23, 24, 25].map((n) => ({
    session_date: `2026-11-${n}`, attempted: n === 23, closing_snapshot: "NOT_RECOVERABLE", history_securities: 0, universe: 222, history_state: "PENDING",
  })),
  beyond_calendar_dates: [], calendar_covers_through: "2026-12-31", calendar_verification: "UNVERIFIED",
  problems: [], notes: [], ...over,
});

function show(body: unknown) {
  H.body = body instanceof Error ? body : { meta: META, data: body };
  const qc = new QueryClient();
  render(
    <QueryClientProvider client={qc}>
      <Home reportsReady mode="real" url={{ view: "home" } as never} go={() => undefined} />
    </QueryClientProvider>,
  );
  return screen.findByRole("heading", { name: /Collection/ });
}
const widget = async () => within((await screen.findByRole("heading", { name: /Collection/ })).closest("a") as HTMLElement);

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("Home Collection widget", () => {
  it("the contract parses what the API sends", () => {
    expect(CollectionCatchUp.parse(data()).missed_sessions).toHaveLength(4);
    expect(envelope(CollectionCatchUp).parse({ meta: META, data: data() }).data.state).toBe("PENDING");
  });

  it("pending catch-up reads as pending, with the history count and the calendar qualifier", async () => {
    await show(data());
    const w = await widget();
    await waitFor(() => expect(w.getByText(/Catch-up: Pending/)).toBeTruthy());
    expect(w.getByText("19 Nov 2026")).toBeTruthy();
    expect(w.getByText(/collected 14:40 Cairo time/)).toBeTruthy();
    expect(w.getByText(/Missed sessions \(last 30 days\): 4, 22 Nov 2026, 23 Nov 2026, 24 Nov 2026, 25 Nov 2026/)).toBeTruthy();
    expect(w.getByText("Today's session: not collected yet")).toBeTruthy();
    expect(w.getByText("History requests recorded after 25 Nov 2026 for 0 securities. Price coverage is unverified.")).toBeTruthy();
    expect(w.getByText("1 with an attempt recorded, 3 with no attempt recorded (PC off or task not run)")).toBeTruthy();
    expect(w.getByText("Calendar unverified: provisional")).toBeTruthy();
    expect(w.queryByText(/caught up/i)).toBeNull();
  });

  it("more than five missed sessions are summarised", async () => {
    const many = [1, 2, 3, 4, 5, 6, 8].map((n) => ({
      session_date: `2026-11-0${n}`, closing_snapshot: "NOT_RECOVERABLE", history_securities: 1, universe: 222, history_state: "PARTIAL",
    }));
    await show(data({ missed_sessions: many }));
    expect(await (await widget()).findByText(/7, .* \+2 more/)).toBeTruthy();
  });

  it("history requests for the whole universe still read as pending, never caught up (T-112 R3)", async () => {
    await show(data({
      state: "PENDING", today_collected: true,
      missed_sessions: [{ session_date: "2026-11-25", closing_snapshot: "NOT_RECOVERABLE", history_securities: 222, universe: 222, history_state: "PARTIAL" }],
    }));
    const w = await widget();
    expect(await w.findByText("Catch-up: Pending")).toBeTruthy();
    expect(w.queryByText(/caught up/i)).toBeNull();
    expect(w.getByText("Closing snapshots of missed days cannot be recovered")).toBeTruthy();
    expect(w.getByText("Today's session: collected")).toBeTruthy();
  });

  it("up to date, with no missed sessions and a verified calendar", async () => {
    await show(data({ state: "UP_TO_DATE", missed_sessions: [], calendar_verification: "VERIFIED" }));
    const w = await widget();
    expect(await w.findByText("Catch-up: Up to date")).toBeTruthy();
    expect(w.getByText(/Missed sessions \(last 30 days\): None/)).toBeTruthy();
    expect(w.queryByText(/Calendar unverified/)).toBeNull();
  });

  it("unavailable names the reason and shows no figures", async () => {
    await show(data({ state: "UNAVAILABLE", reason: "No collector folder is configured.", last_success: null, missed_sessions: [] }));
    const w = await widget();
    expect(await w.findByText("No collector folder is configured.")).toBeTruthy();
    expect(w.queryByText(/Catch-up/)).toBeNull();
  });

  it("an API error is shown as an error, not as an empty or up-to-date state", async () => {
    await show(new Error("boom: collection read failed"));
    const w = await widget();
    expect(await w.findByText(/boom: collection read failed/)).toBeTruthy();
    expect(w.queryByText(/Up to date/)).toBeNull();
  });
});
