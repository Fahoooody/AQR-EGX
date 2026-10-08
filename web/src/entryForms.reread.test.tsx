// @vitest-environment jsdom
// Final review of the C1-M2 repair: a journal read that began before an entry was settled in this page (answered by the
// server, or discarded by the owner) must not bring that entry back. Here the re-read after "clear unreadable data" returns
// such a stale snapshot (loadJournal is replaced for that one call); the discarded purchase must stay discarded. Only the
// transport, the store and that one journal read are replaced; synthetic values.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const action = vi.fn();
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, action: (...a: unknown[]) => action(...a) } };
});
const stale = vi.hoisted(() => ({ next: null as unknown }));
vi.mock("./pendingJournal", async (orig) => {
  const real = await orig<typeof import("./pendingJournal")>();
  return { ...real, loadJournal: (scope: Parameters<typeof real.loadJournal>[0]) => {
    if (stale.next) { const j = stale.next; stale.next = null; return Promise.resolve(j); }
    return real.loadJournal(scope);
  } };
});

import { resetEntryStateForTests, TradeForm } from "./entryForms";
import { setJournalStore } from "./pendingJournal";
import { MemoryJournal } from "./testing/journalStore";

const HOME = "f".repeat(32);
const X = { kind: "record-fill" as const, sid: "purchase_x_sid", saved_at: "2026-10-08T00:00:00Z", snapshot: {},
  body: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity: "10", price: "5", fees: "2",
    settlement_date: null, note: "" } };
let store: MemoryJournal;
beforeEach(() => {
  localStorage.clear(); resetEntryStateForTests(); action.mockReset(); stale.next = null;
  store = new MemoryJournal(); setJournalStore(store);
  // a readable unresolved purchase and an unreadable entry next to it
  store.records.set(HOME, { v: 1, home_id: HOME, mode: "real", entries: [X, "unreadable"] });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); setJournalStore(null); });

it("a discarded entry is not brought back by a re-read that began before it was discarded", async () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(["session"], { meta: {}, data: { home_id: HOME, mode: "real", token: "synthetic" } });
  render(<QueryClientProvider client={qc}><TradeForm secs={[{ id: "SEC_SYNTHETIC", label: "Synthetic issuer" }]} today="2026-10-08" /></QueryClientProvider>);
  const u = userEvent.setup();
  expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
  await u.click(screen.getByRole("button", { name: /Discard it/ }));
  await u.click(screen.getByRole("button", { name: /Yes, discard it/ }));
  await waitFor(() => expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe(""));
  // the owner clears the unreadable entry; the journal read after it reflects a moment before the discard
  stale.next = { status: "ok", entries: [X], unreadable: 0 };
  await u.click(screen.getByRole("button", { name: "I checked my records: clear the unreadable data" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: /clear the unreadable data/ })).toBeNull());
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByText(/outcome is not known/i)).toBeNull();
  expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("");
  expect(action).not.toHaveBeenCalled();
});

it("while unreadable data waits to be cleared, an already unresolved entry can still be sent again under its own id", async () => {
  action.mockResolvedValue({ meta: {}, data: { ok: true, message: "Already recorded (same submission).", effect: "" } });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(["session"], { meta: {}, data: { home_id: HOME, mode: "real", token: "synthetic" } });
  render(<QueryClientProvider client={qc}><TradeForm secs={[{ id: "SEC_SYNTHETIC", label: "Synthetic issuer" }]} today="2026-10-08" /></QueryClientProvider>);
  expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
  expect(screen.getByRole("button", { name: "I checked my records: clear the unreadable data" })).toBeTruthy();
  await userEvent.setup().click(screen.getByRole("button", { name: "Send again (safe)" }));
  await screen.findByText(/Already recorded/);
  expect(action).toHaveBeenCalledTimes(1);
  expect(action.mock.calls[0]![1]).toEqual({ ...X.body, submission_id: X.sid });
});
