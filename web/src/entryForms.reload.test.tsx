// @vitest-environment jsdom
// Audit R1 (review of be88ed6): a committed entry whose response was lost must survive a full page reload. Before the
// repair a fresh page forgot the submission, and re-entering the same purchase sent a NEW submission id, which the
// server rightly recorded as a second trade (20 shares instead of 10). Here a "reload" is what a fresh page has: the
// module state is gone (resetEntryStateForTests) and only the browser's journal store survives (an in-memory transactional
// store with IndexedDB's contract, testing/journalStore.ts; a 411a8ff copy in localStorage is moved into it). Only the
// network layer is replaced; the transport below records each submission id once, like the real entry code does.
// Audit C1 (review of 411a8ff): the journal is shared by all windows of the home; see the last groups of cases.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const HOME_A = "a".repeat(32);
const HOME_B = "b".repeat(32);
let session = { home_id: HOME_A, mode: "real" as "real" | "demo" };
const action = vi.fn();
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api,
    action: (...a: unknown[]) => action(...a),
    session: () => Promise.resolve({ meta: {}, data: { token: "not-stored", mode: session.mode, home_name: "synthetic",
      home_id: session.home_id, config_id: "", version: "1", write_actions: [] } }),
  } };
});

import { ApiError } from "./api";
import { CorrectionForm, resetEntryStateForTests, TradeForm } from "./entryForms";
import { addPending, legacyJournalKey, loadJournal, setJournalStore } from "./pendingJournal";
import { MemoryJournal } from "./testing/journalStore";
import type { TLedger } from "./schemas";

type Body = Record<string, unknown>;
/** A synthetic server: each submission id is recorded once; ``lose`` drops the response of the next new record. */
function server() {
  const recorded = new Map<string, Body>();
  const requests: Body[] = [];
  let lose = 0;
  action.mockImplementation(async (_kind: string, body: Body) => {
    requests.push(structuredClone(body));
    const sid = String(body.submission_id);
    if (recorded.has(sid)) return { meta: {}, data: { ok: true, message: "Already recorded (same submission).", effect: "" } };
    recorded.set(sid, structuredClone(body));
    if (lose > 0) { lose -= 1; throw new ApiError(0, "offline", "The connection dropped."); }
    return { meta: {}, data: { ok: true, message: "Recorded synthetic purchase.", effect: "" } };
  });
  return { recorded, requests, loseNext: () => { lose += 1; } };
}

const SECS = [{ id: "SEC_SYNTHETIC", label: "Synthetic issuer" }];
function mountTrade() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={qc}><TradeForm secs={SECS} today="2026-10-08" /></QueryClientProvider>);
}
async function enterPurchase(u: ReturnType<typeof userEvent.setup>) {
  await u.selectOptions(await screen.findByLabelText("Security"), "SEC_SYNTHETIC");
  await u.type(screen.getByLabelText("Quantity (shares)"), "10");
  await u.type(screen.getByLabelText("Price per share (EGP)"), "5");
  await u.clear(screen.getByLabelText("Fees paid (EGP)"));
  await u.type(screen.getByLabelText("Fees paid (EGP)"), "2");
  await u.click(screen.getByRole("button", { name: "Record this trade" }));
}
/** A full page reload: the page's memory is gone, the browser's journal store stays. */
function reload(view: { unmount: () => void }) { view.unmount(); resetEntryStateForTests(); }
const scopeA = () => ({ homeId: HOME_A, mode: "real" as const });
const journalA = () => loadJournal(scopeA());
const purchase = (sid: string, quantity: string) => ({ kind: "record-fill" as const, sid, snapshot: {},
  body: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity, price: "5", fees: "2",
    settlement_date: null, note: "" } });
const qty = () => (screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value;

let store: MemoryJournal;
beforeEach(() => {
  localStorage.clear(); resetEntryStateForTests(); action.mockReset(); session = { home_id: HOME_A, mode: "real" };
  store = new MemoryJournal(); setJournalStore(store);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); setJournalStore(null); });

describe("a committed entry whose response was lost survives a page reload (audit R1)", () => {
  it("comes back unresolved with its values, and sending it again records it once (10 shares, not 20)", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    const first = mountTrade();
    await enterPurchase(u);
    await screen.findByText(/outcome is unknown/i);
    expect(srv.recorded.size).toBe(1);                       // the server committed it; the page never heard back
    reload(first);
    mountTrade();
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
    expect(qty()).toBe("10");
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(true);          // locked via its fieldset
    expect(screen.queryByRole("button", { name: "Start a new entry" })).toBeNull();
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(srv.requests).toHaveLength(2);
    expect(srv.requests[1]).toEqual(srv.requests[0]);         // the original submission id and the exact payload
    expect(srv.recorded.size).toBe(1);                        // one purchase of 10 shares
    await waitFor(async () => expect(await journalA()).toMatchObject({ status: "ok", entries: [], unreadable: 0 }));
  });

  it("never keeps the session token in the recovery copy", async () => {
    const srv = server();
    srv.loseNext();
    mountTrade();
    await enterPurchase(userEvent.setup());
    await screen.findByText(/outcome is unknown/i);
    const raw = JSON.stringify([...store.records.values()])
      + Object.keys(localStorage).map((k) => localStorage.getItem(k) ?? "").join("\n");
    expect(raw).toContain("SEC_SYNTHETIC");
    expect(raw).not.toMatch(/not-stored|x-egx-session|"token"/);
  });

  it("an intentionally identical new trade after the first is resolved gets a new submission id", async () => {
    const srv = server();
    const u = userEvent.setup();
    mountTrade();
    await enterPurchase(u);
    await screen.findByText(/Recorded synthetic purchase/);
    await u.click(screen.getByRole("button", { name: "Record another entry" }));
    await enterPurchase(u);
    await waitFor(() => expect(srv.recorded.size).toBe(2));
    const [a, b] = srv.requests;
    expect(a!.submission_id).not.toBe(b!.submission_id);
    const { submission_id: _a, ...va } = a!;
    const { submission_id: _b, ...vb } = b!;
    expect(va).toEqual(vb);
    await waitFor(async () => expect(await journalA()).toMatchObject({ entries: [] }));
  });

  it("an unresolved entry is never replaced by starting another; discarding it takes an explicit confirmation", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    mountTrade();
    await enterPurchase(u);
    await screen.findByText(/outcome is unknown/i);
    expect(screen.queryByRole("button", { name: "Start a new entry" })).toBeNull();
    await u.click(screen.getByRole("button", { name: /Discard it/ }));
    expect(await journalA()).toMatchObject({ entries: [{ kind: "record-fill" }] });   // not yet: confirmation first
    await u.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.getByRole("button", { name: "Send again (safe)" })).toBeTruthy();
    await u.click(screen.getByRole("button", { name: /Discard it/ }));
    await u.click(screen.getByRole("button", { name: /Yes, discard it/ }));
    await waitFor(() => expect(qty()).toBe(""));
    expect(await journalA()).toMatchObject({ entries: [] });
  });

  it("an entry left unresolved by another window is shown instead of being overwritten by a new one", async () => {
    const srv = server();
    const u = userEvent.setup();
    mountTrade();
    await screen.findByLabelText("Security");
    // another window of the same program and data folder froze a purchase after this page was opened
    expect(await addPending(scopeA(), purchase("c".repeat(32), "7"), new Set())).toEqual({ ok: true });
    await enterPurchase(u);
    expect(await screen.findByText(/another window/i)).toBeTruthy();
    expect(srv.requests).toHaveLength(0);
    expect(qty()).toBe("7");
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await waitFor(() => expect(srv.requests).toHaveLength(1));
    expect(srv.requests[0]!.submission_id).toBe("c".repeat(32));
  });
});

describe("a correction recovers after a reload although its target has disappeared (audit R1)", () => {
  const ledger = (withTarget: boolean) => ({ rows: [], account_id: "acct", note: "",
    correctable: withTarget ? [{ event_id: "fill_1", label: "Bought 10 SEC on 2026-10-01" }] : [] }) as unknown as TLedger;
  function mountCorrection(withTarget: boolean) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(<QueryClientProvider client={qc}>
      <CorrectionForm ledger={ledger(withTarget)} secs={SECS} today="2026-10-08" /></QueryClientProvider>);
  }

  it("resends the original correction unchanged after the reload", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    const first = mountCorrection(true);
    await u.selectOptions(await screen.findByLabelText("Entry to correct"), "fill_1");
    await u.type(screen.getByLabelText("Why (required)"), "entered twice");
    await u.click(screen.getByRole("button", { name: "Record correction" }));
    await screen.findByText(/outcome is unknown/i);
    reload(first);
    mountCorrection(false);                                    // the committed correction removed its own target
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
    const target = screen.getByLabelText("Entry to correct") as HTMLSelectElement;
    expect(target.value).toBe("fill_1");
    expect(within(target).getByRole("option", { name: /no longer listed/ })).toBeTruthy();
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(srv.requests[1]).toEqual(srv.requests[0]);
    expect(srv.recorded.size).toBe(1);
  });
});

describe("the recovery copy belongs to one data folder and mode (audit R1)", () => {
  it("a pending entry of another home or mode is never shown or replayed, and is left in place", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    const first = mountTrade();
    await enterPurchase(u);
    await screen.findByText(/outcome is unknown/i);
    const sidA = srv.requests[0]!.submission_id;
    reload(first);
    session = { home_id: HOME_B, mode: "demo" };              // the same address now serves another home (a restart)
    mountTrade();
    await screen.findByLabelText("Security");
    expect(screen.queryByText(/outcome is not known/i)).toBeNull();
    expect(screen.queryByRole("button", { name: "Send again (safe)" })).toBeNull();
    await enterPurchase(u);
    await waitFor(() => expect(srv.requests).toHaveLength(2));
    expect(srv.requests[1]!.submission_id).not.toBe(sidA);
    expect(await journalA()).toMatchObject({ entries: [{ sid: sidA }] });    // still waiting for its own home
  });

  it("a copy whose own home or mode disagrees with where it is stored is not replayed", async () => {
    const srv = server();
    store.records.set(HOME_A, { v: 1, home_id: HOME_B, mode: "demo", entries: [{ ...purchase("d".repeat(32), "10"),
      saved_at: "2026-10-08T07:00:00Z" }] });
    mountTrade();
    expect(await screen.findByText(/could not be read/i)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send again (safe)" })).toBeNull();
    expect(srv.requests).toHaveLength(0);
  });
});

describe("storage that is unavailable or unreadable never leads to an unsafe send (audit R1)", () => {
  it("when the recovery copy cannot be written, nothing is sent", async () => {
    const srv = server();
    store.failUpdates = true;
    mountTrade();
    await enterPurchase(userEvent.setup());
    expect(await screen.findByText(/could not keep a recovery copy/i)).toBeTruthy();
    expect(srv.requests).toHaveLength(0);
  });

  it("when the journal cannot even be read, the form says so and sends nothing", async () => {
    const srv = server();
    store.failReads = true;
    mountTrade();
    expect(await screen.findByText(/cannot keep a recovery copy/i)).toBeTruthy();
    await enterPurchase(userEvent.setup());
    expect(srv.requests).toHaveLength(0);
  });

  it("unreadable recovery data is not replayed; new entries wait until the owner clears it after checking", async () => {
    const srv = server();
    const u = userEvent.setup();
    localStorage.setItem(legacyJournalKey(scopeA()), "{not json");          // an unreadable copy left by 411a8ff
    mountTrade();
    expect(await screen.findByText(/could not be read/i)).toBeTruthy();
    await enterPurchase(u);
    expect(srv.requests).toHaveLength(0);
    await u.click(screen.getByRole("button", { name: /I checked my records/ }));
    await waitFor(() => expect(screen.queryByText(/could not be read/i)).toBeNull());
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await waitFor(() => expect(srv.requests).toHaveLength(1));
    expect(srv.recorded.size).toBe(1);
  });
});

describe("which failures settle a submission (audit R1)", () => {
  it("a first send rejected before the entry code runs is not recorded and leaves no recovery copy", async () => {
    action.mockRejectedValueOnce(new ApiError(422, "invalid", "quantity: field required"));
    mountTrade();
    await enterPurchase(userEvent.setup());
    expect(await screen.findByText(/Not recorded: quantity: field required/)).toBeTruthy();
    await waitFor(async () => expect(await journalA()).toMatchObject({ entries: [] }));
  });

  it("a resend rejected before the entry code runs stays unresolved: the first send may still have been recorded", async () => {
    const u = userEvent.setup();
    action.mockRejectedValueOnce(new ApiError(0, "offline", "The connection dropped."));
    action.mockRejectedValueOnce(new ApiError(403, "session", "Missing or wrong session token."));
    mountTrade();
    await enterPurchase(u);
    await screen.findByText(/outcome is unknown/i);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await waitFor(() => expect(action).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "Send again (safe)" })).toBeTruthy();
    expect(await journalA()).toMatchObject({ entries: [{ kind: "record-fill" }] });
  });
});

describe("review of the R1 repair", () => {
  const stored = (snapshotQty: string) => localStorage.setItem(legacyJournalKey(scopeA()), JSON.stringify({
    v: 1, home_id: HOME_A, mode: "real", entries: [{ kind: "record-fill", sid: "e".repeat(32), saved_at: "2026-10-08T07:00:00Z",
      body: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity: "7", price: "5", fees: "2",
        settlement_date: null, note: "" },
      snapshot: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity: snapshotQty, price: "5", fees: "2",
        settlement_date: "", note: "" } }] }));

  it("a restored entry shows exactly the values that will be resent (its payload), whatever else was stored", async () => {
    const srv = server();
    const u = userEvent.setup();
    stored("999");                                                         // a 411a8ff copy, moved into the store
    mountTrade();
    await screen.findByText(/outcome is not known/i);
    expect(qty()).toBe("7");
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await waitFor(() => expect(srv.requests).toHaveLength(1));
    expect(srv.requests[0]!.quantity).toBe("7");
  });

  it("a service that does not say which data folder it serves: the forms say so and send nothing", async () => {
    const srv = server();
    session = { home_id: "", mode: "real" };
    mountTrade();
    expect(await screen.findByText(/out of date/i)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Record this trade" })).toBeNull();
    expect(srv.requests).toHaveLength(0);
  });

  it("a reload while the first send is still in flight brings the entry back unresolved", async () => {
    action.mockImplementation(() => new Promise(() => undefined));          // never answers before the page goes away
    const first = mountTrade();
    await enterPurchase(userEvent.setup());
    await screen.findByRole("button", { name: "Recording…" });
    reload(first);
    mountTrade();
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Send again (safe)" })).toBeTruthy();
  });

  it("a refused entry that is edited and sent again under its id is kept with its new values before the send", async () => {
    const u = userEvent.setup();
    const seen: Promise<unknown>[] = [];
    action.mockImplementationOnce(async () => ({ meta: {}, data: { ok: false, message: "Not recorded: too many shares.", effect: "" } }));
    action.mockImplementationOnce(async () => { seen.push(journalA()); throw new ApiError(0, "offline", "dropped"); });
    mountTrade();
    await enterPurchase(u);
    await screen.findByText(/too many shares/);
    await waitFor(async () => expect(await journalA()).toMatchObject({ entries: [] }));
    await u.clear(screen.getByLabelText("Quantity (shares)"));
    await u.type(screen.getByLabelText("Quantity (shares)"), "4");
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/i);
    expect(await seen[0]).toMatchObject({ entries: [{ kind: "record-fill", body: { quantity: "4" } }] });   // kept before sending
    expect(action.mock.calls[1]![1]).toMatchObject({ quantity: "4", submission_id: action.mock.calls[0]![1].submission_id });
  });
});

describe("a cash movement also survives a reload (audit R1)", () => {
  it("comes back unresolved and is resent unchanged", async () => {
    const { CashForm } = await import("./entryForms");
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    const mountCash = () => render(<QueryClientProvider client={new QueryClient()}><CashForm secs={SECS} today="2026-10-08" /></QueryClientProvider>);
    const first = mountCash();
    await u.type(await screen.findByLabelText("Amount (EGP)"), "500");
    await u.click(screen.getByRole("button", { name: "Record cash movement" }));
    await screen.findByText(/outcome is unknown/i);
    reload(first);
    mountCash();
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
    expect((screen.getByLabelText("Amount (EGP)") as HTMLInputElement).value).toBe("500");
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(srv.requests[1]).toEqual(srv.requests[0]);
    expect(srv.recorded.size).toBe(1);
  });
});

describe("every write names the production home it belongs to (review of the R1 repair)", () => {
  it("the trade form passes the session's home id with the request, so another home's service refuses it", async () => {
    server();
    mountTrade();
    await enterPurchase(userEvent.setup());
    await waitFor(() => expect(action).toHaveBeenCalledTimes(1));
    expect(action.mock.calls[0]![2]).toBe(HOME_A);
  });
});

describe("saving the recovery copy is one transaction shared with the program's other windows (audit C1)", () => {
  it("while another window's transaction runs, nothing is sent; clicks and edits are frozen; it is sent once afterwards", async () => {
    const srv = server();
    const u = userEvent.setup();
    mountTrade();
    await screen.findByLabelText("Security");
    const release = store.hold();                                      // another window is updating this home's journal
    await enterPurchase(u);
    const button = await screen.findByRole("button", { name: /Keeping a recovery copy/ });
    expect(button.matches(":disabled")).toBe(true);
    await u.click(button);
    await u.click(screen.getByRole("button", { name: /Keeping a recovery copy/ }));
    await u.type(screen.getByLabelText("Quantity (shares)"), "99");    // the values are frozen while the copy is saved
    const form = screen.getByRole("form", { name: "Record a trade" });
    fireEvent.submit(form);                                            // even a submit that bypasses the disabled button
    fireEvent.submit(form);
    expect(srv.requests).toHaveLength(0);
    expect(await journalA()).toMatchObject({ entries: [] });
    release();
    await screen.findByText(/Recorded synthetic purchase/);
    expect(srv.requests).toHaveLength(1);
    expect(srv.requests[0]).toMatchObject({ quantity: "10", price: "5", fees: "2" });
    await waitFor(async () => expect(await journalA()).toMatchObject({ entries: [] }));
  });

  it("an entry another window saves while this one waits is kept, and both come back after a reload", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    const first = mountTrade();
    await screen.findByLabelText("Security");
    const release = store.hold();
    await enterPurchase(u);                                           // this window: a purchase, waiting for the journal
    const otherWindow = addPending(scopeA(), { kind: "record-cash", sid: "f".repeat(32), snapshot: {},
      body: { kind: "DEPOSIT", on: "2026-10-08", amount: "100", security_id: null, note: "" } }, new Set());
    release();
    expect(await otherWindow).toEqual({ ok: true });
    await screen.findByText(/outcome is unknown/i);                   // the purchase was committed; its answer was lost
    expect(await journalA()).toMatchObject({ entries: [{ kind: "record-fill" }, { kind: "record-cash" }] });
    reload(first);
    mountTrade();
    expect(await screen.findByText(/outcome is not known/i)).toBeTruthy();
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(srv.requests[1]).toEqual(srv.requests[0]);
    expect(srv.recorded.size).toBe(1);                                // one purchase of 10 shares
    await waitFor(async () => expect(await journalA()).toMatchObject({ entries: [{ kind: "record-cash" }] }));
  });

  it("when the journal transaction does not commit, nothing is sent and the entry stays editable", async () => {
    const srv = server();
    const u = userEvent.setup();
    store.failUpdates = true;
    mountTrade();
    await enterPurchase(u);
    expect(await screen.findByText(/could not keep a recovery copy/i)).toBeTruthy();
    expect(srv.requests).toHaveLength(0);
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(false);
    store.failUpdates = false;
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/Recorded synthetic purchase/);
    expect(srv.requests).toHaveLength(1);
  });

  it("nothing can be resent while a confirmed discard is being removed from the journal", async () => {
    const srv = server();
    const u = userEvent.setup();
    srv.loseNext();
    mountTrade();
    await enterPurchase(u);
    await screen.findByText(/outcome is unknown/i);
    const release = store.hold();
    await u.click(screen.getByRole("button", { name: /Discard it/ }));
    await u.click(screen.getByRole("button", { name: /Yes, discard it/ }));
    const button = await screen.findByRole("button", { name: "Discarding…" });
    expect(button.matches(":disabled")).toBe(true);
    fireEvent.submit(screen.getByRole("form", { name: "Record a trade" }));
    expect(srv.requests).toHaveLength(1);                             // only the first, lost send
    release();
    await waitFor(() => expect(qty()).toBe(""));
    expect(srv.requests).toHaveLength(1);
    expect(await journalA()).toMatchObject({ entries: [] });
  });

  it("another window's entry shown instead is displayed by a form that was remounted while waiting", async () => {
    const srv = server();
    const u = userEvent.setup();
    const first = mountTrade();
    await screen.findByLabelText("Security");
    const release = store.hold();
    const otherWindow = addPending(scopeA(), purchase("c".repeat(32), "7"), new Set());   // queued first
    await enterPurchase(u);                                           // this window's purchase (10) waits behind it
    await screen.findByRole("button", { name: /Keeping a recovery copy/ });
    first.unmount();                                                  // the owner moves to another view and back
    mountTrade();
    release();
    expect(await otherWindow).toEqual({ ok: true });
    expect(await screen.findByText(/another window/i)).toBeTruthy();
    expect(qty()).toBe("7");                                          // what is shown is what "Send again" sends
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await waitFor(() => expect(srv.requests).toHaveLength(1));
    expect(srv.requests[0]).toMatchObject({ submission_id: "c".repeat(32), quantity: "7" });
  });
});
