// @vitest-environment jsdom
// Audit of 63183a8, findings C1-M1 and C1-M2: a recovery copy left by 411a8ff in localStorage must never be skipped. Here
// the original purchase was recorded by the server but its response never reached the earlier page, so only its old
// submission id (resent unchanged) can finish it without recording it twice. The two cases follow the audit's
// regression scenarios (auditMigration.test.tsx): a failed read of the old copy, and clearing corrupt IndexedDB data while a
// readable old copy waits. Only the transport and the stores are replaced; synthetic values.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const action = vi.fn();
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, action: (...a: unknown[]) => action(...a) } };
});

import { resetEntryStateForTests, TradeForm } from "./entryForms";
import { legacyJournalKey, loadJournal, setJournalStore } from "./pendingJournal";
import { MemoryJournal } from "./testing/journalStore";

const HOME = "e".repeat(32);
const OLD_SID = "old_purchase_sid";
const scope = { homeId: HOME, mode: "real" as const };
const oldEntry = { kind: "record-fill", sid: OLD_SID, saved_at: "2026-10-08T00:00:00Z", snapshot: {},
  body: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity: "10", price: "5", fees: "2",
    settlement_date: null, note: "" } };

let store: MemoryJournal;
let recorded: Map<string, unknown>;
beforeEach(() => {
  localStorage.clear(); resetEntryStateForTests(); action.mockReset();
  store = new MemoryJournal(); setJournalStore(store);
  localStorage.setItem(legacyJournalKey(scope), JSON.stringify({ v: 1, home_id: HOME, mode: "real", entries: [oldEntry] }));
  recorded = new Map([[OLD_SID, oldEntry.body]]);             // the server recorded it; its answer never reached the page
  action.mockImplementation((_kind: string, body: { submission_id: string }) => {
    const again = recorded.has(body.submission_id);
    recorded.set(body.submission_id, body);
    return Promise.resolve({ meta: {}, data: { ok: true, effect: "",
      message: again ? "Already recorded (same submission)." : "Recorded synthetic audit purchase" } });
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); setJournalStore(null); });

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(["session"], { meta: {}, data: { home_id: HOME, mode: "real", token: "synthetic" } });
  return render(<QueryClientProvider client={qc}>
    <TradeForm secs={[{ id: "SEC_SYNTHETIC", label: "Synthetic issuer" }]} today="2026-10-08" /></QueryClientProvider>);
}
/** Try to record a NEW purchase the way the owner would; does nothing when the form offers no new entry. */
async function enterIfEnabled() {
  const u = userEvent.setup();
  await screen.findByLabelText("Security");
  const button = screen.queryByRole("button", { name: "Record this trade" }) as HTMLButtonElement | null;
  if (!button || button.disabled) return;
  await u.selectOptions(screen.getByLabelText("Security"), "SEC_SYNTHETIC");
  await u.type(screen.getByLabelText("Quantity (shares)"), "10");
  await u.type(screen.getByLabelText("Price per share (EGP)"), "5");
  await u.click(button);
  await screen.findByText("Recorded synthetic audit purchase");
}
/** The restored old purchase is finished with its ORIGINAL submission id and payload, recorded once. */
async function finishOldPurchase() {
  expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
  expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("10");
  await userEvent.setup().click(screen.getByRole("button", { name: "Send again (safe)" }));
  await screen.findByText(/Already recorded/);
  expect(action).toHaveBeenCalledTimes(1);
  expect(action.mock.calls[0]![1]).toEqual({ ...oldEntry.body, submission_id: OLD_SID });
  expect(recorded.size).toBe(1);
}

describe("C1-M1: an old recovery copy that cannot be read is never treated as absent", () => {
  it("new entries are withheld while it cannot be read, and its original id is restored once access returns", async () => {
    const real = Storage.prototype.getItem;
    const blocked = vi.spyOn(Storage.prototype, "getItem").mockImplementation(function (this: Storage, k: string) {
      if (k === legacyJournalKey(scope)) throw new DOMException("synthetic legacy read failure", "SecurityError");
      return real.call(this, k);
    });
    const page = mount();
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(0);                                 // the audit's assertion
    expect(recorded.size).toBe(1);
    expect(screen.getByText(/cannot keep a recovery copy/i)).toBeTruthy();
    blocked.mockRestore();                                                   // access returns; the page is reloaded
    page.unmount(); resetEntryStateForTests();
    mount();
    await finishOldPurchase();
    expect(localStorage.getItem(legacyJournalKey(scope))).toBeNull();        // moved, then removed
  });

  it("when the old key positively does not exist, the journal stays usable (positive control)", async () => {
    localStorage.removeItem(legacyJournalKey(scope));
    mount();
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(1);
    expect(await loadJournal(scope)).toMatchObject({ status: "ok", unreadable: 0 });
  });
});

describe("C1-M2: clearing corrupt IndexedDB data restores a readable old copy before new entries", () => {
  it("after the clear the old purchase comes back with its original id, and no new entry is offered meanwhile", async () => {
    store.records.set(HOME, { corrupt: "synthetic" });
    mount();
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "I checked my records: clear the unreadable data" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "I checked my records: clear the unreadable data" })).toBeNull());
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(0);                                 // the audit's assertion
    expect(recorded.size).toBe(1);
    await finishOldPurchase();
  });

  it("if moving the old copy fails after the clear, new entries stay paused", async () => {
    store.records.set(HOME, { corrupt: "synthetic" });
    mount();
    store.beforeWrite = () => { store.failUpdates = true; };                 // the clear commits; the move after it fails
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "I checked my records: clear the unreadable data" }));
    expect(await screen.findByText(/cannot keep a recovery copy/i)).toBeTruthy();
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(0);
    expect(localStorage.getItem(legacyJournalKey(scope))).not.toBeNull();    // the old copy is kept for a later load
  });
});

describe("while the journal is read again after a clear (final review of the C1-M2 repair)", () => {
  it("nothing new is sent until the re-read is finished, even by a submit that bypasses the disabled button", async () => {
    store.records.set(HOME, { corrupt: "synthetic" });
    // an old copy of ANOTHER kind (a cash entry): moving it is a transaction the re-read must wait for, and it does not
    // replace the trade form, so only the pause is tested here
    localStorage.setItem(legacyJournalKey(scope), JSON.stringify({ v: 1, home_id: HOME, mode: "real", entries: [{
      kind: "record-cash", sid: "old_cash_sid", saved_at: "2026-10-08T00:00:00Z", snapshot: {},
      body: { kind: "DEPOSIT", on: "2026-10-08", amount: "100", security_id: null, note: "" } }] }));
    mount();
    const u = userEvent.setup();
    await u.selectOptions(await screen.findByLabelText("Security"), "SEC_SYNTHETIC");
    await u.type(screen.getByLabelText("Quantity (shares)"), "10");
    await u.type(screen.getByLabelText("Price per share (EGP)"), "5");
    let release: () => void = () => undefined;
    store.beforeWrite = () => { release = store.hold(); };                   // the clear commits; the re-read then waits
    await u.click(screen.getByRole("button", { name: "I checked my records: clear the unreadable data" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /clear the unreadable data/ })).toBeNull());
    const button = screen.getByRole("button", { name: "Record this trade" });
    expect(button.matches(":disabled")).toBe(true);
    fireEvent.submit(screen.getByRole("form", { name: "Record a trade" }));
    expect(action).toHaveBeenCalledTimes(0);
    release();
    await waitFor(() => expect(screen.getByRole("button", { name: "Record this trade" }).matches(":disabled")).toBe(false));
    expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("10");   // typed values kept
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await waitFor(() => expect(action).toHaveBeenCalledTimes(1));
  });

  it("a re-read that finds unreadable data keeps new entries paused until that is cleared too", async () => {
    store.records.set(HOME, { corrupt: "synthetic" });
    localStorage.setItem(legacyJournalKey(scope), "{not json");              // the old copy itself cannot be read either
    mount();
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "I checked my records: clear the unreadable data" }));
    expect(await screen.findByRole("button", { name: "I checked my records: clear the unreadable data" })).toBeTruthy();
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(0);
    await u.click(screen.getByRole("button", { name: "I checked my records: clear the unreadable data" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /clear the unreadable data/ })).toBeNull());
    await enterIfEnabled();
    expect(action).toHaveBeenCalledTimes(1);
  });
});

describe("C1-M3 (review of 794cbec): a submit during the clear transaction itself", () => {
  it("a programmatic submit at the clear's write boundary saves and sends nothing; the old purchase is restored and resent", async () => {
    store.records.set(HOME, { corrupt: "synthetic" });
    mount();
    const u = userEvent.setup();
    // the owner types the very purchase whose earlier send was recorded (the old copy holds it)
    await u.selectOptions(await screen.findByLabelText("Security"), "SEC_SYNTHETIC");
    await u.type(screen.getByLabelText("Quantity (shares)"), "10");
    await u.type(screen.getByLabelText("Price per share (EGP)"), "5");
    await u.clear(screen.getByLabelText("Fees paid (EGP)"));
    await u.type(screen.getByLabelText("Fees paid (EGP)"), "2");
    // a submit that bypasses the disabled button, dispatched exactly inside the clear transaction, before its write (no sleeps)
    store.beforeWrite = () => fireEvent.submit(screen.getByRole("form", { name: "Record a trade" }));
    await u.click(await screen.findByRole("button", { name: "I checked my records: clear the unreadable data" }));
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();   // migration restored the old purchase
    expect(action).toHaveBeenCalledTimes(0);                                 // the audit saw one fresh send here
    expect(recorded.size).toBe(1);
    const record = store.records.get(HOME) as { entries: { sid: string }[] };
    expect(record.entries.map((e) => e.sid)).toEqual([OLD_SID]);             // no fresh entry was saved either
    await finishOldPurchase();                                               // its original id and payload, recorded once
  });
});
