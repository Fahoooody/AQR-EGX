// @vitest-environment jsdom
// Audit C1 (review of 411a8ff): two windows of the same production home updating the recovery journal at the same time
// must never lose an acknowledged entry. Each case starts the second window's operation at the exact write boundary of
// the first (inside its transaction, after it has read the journal and just before it writes the replacement), as Codex's
// counterexample did; nothing here depends on timing or sleeps. The journal's store is an in-memory transactional store
// with IndexedDB's contract (testing/journalStore.ts); a journal that read and wrote in separate steps would lose entries
// in exactly these cases (the 411a8ff localStorage journal did: all four failed against it).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { addPending, clearUnreadable, legacyJournalKey, loadJournal, removePending, setJournalStore } from "./pendingJournal";
import { MemoryJournal } from "./testing/journalStore";

const scope = { homeId: "a".repeat(32), mode: "real" as const };
const cash = { kind: "record-cash" as const, sid: "cash-review-01", snapshot: {},
  body: { kind: "DEPOSIT", on: "2026-10-08", amount: "100", security_id: null, note: "" } };
const fill = { kind: "record-fill" as const, sid: "fill-review-01", snapshot: {},
  body: { side: "BUY", security_id: "SEC_SYNTHETIC", trade_date: "2026-10-08", quantity: "10", price: "5", fees: "2",
    settlement_date: null, note: "" } };
const fill2 = { ...fill, sid: "fill-review-02", body: { ...fill.body, quantity: "7" } };
const none = new Set<string>();
const record = (entries: unknown[]) => ({ v: 1, home_id: scope.homeId, mode: scope.mode, entries });

let store: MemoryJournal;
/** Start ``other`` (another window) inside the next transaction that writes, just before its write. */
function atNextWrite<T>(other: () => Promise<T>): { result: () => Promise<T> } {
  let started: Promise<T> | null = null;
  store.beforeWrite = () => { started = other(); };
  return { result: () => { expect(started, "the other window's operation was started").not.toBeNull(); return started!; } };
}
const sids = async () => {
  const j = await loadJournal(scope);
  return j.status === "ok" ? j.entries.map((e) => e.sid).sort() : [];
};

beforeEach(() => { localStorage.clear(); store = new MemoryJournal(); setJournalStore(store); });
afterEach(() => { vi.restoreAllMocks(); setJournalStore(null); });

describe("concurrent journal updates from two windows of the same home (audit C1)", () => {
  it("save versus save of different kinds: both acknowledged entries are kept", async () => {
    const other = atNextWrite(() => addPending(scope, fill, none));
    expect(await addPending(scope, cash, none)).toEqual({ ok: true });
    expect(await other.result()).toEqual({ ok: true });
    expect(await sids()).toEqual([cash.sid, fill.sid].sort());
  });

  it("save versus save of the same kind: the first is kept and the second is told about it, never acknowledged and lost", async () => {
    const other = atNextWrite(() => addPending(scope, fill2, none));
    expect(await addPending(scope, fill, none)).toEqual({ ok: true });
    expect(await other.result()).toMatchObject({ ok: false, reason: "other_pending", other: { sid: fill.sid } });
    expect(await sids()).toEqual([fill.sid]);
  });

  it("remove versus save: removing an answered entry never erases a newly saved one", async () => {
    expect(await addPending(scope, cash, none)).toEqual({ ok: true });
    const other = atNextWrite(() => addPending(scope, fill, none));
    expect(await removePending(scope, cash.sid)).toBe(true);
    expect(await other.result()).toEqual({ ok: true });
    expect(await sids()).toEqual([fill.sid]);
  });

  it("clear versus save: clearing unreadable data never erases a newly saved one", async () => {
    // two purchases of the same kind: the second cannot be shown, so it counts as unreadable until the owner clears it
    store.records.set(scope.homeId, record([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }, { ...fill2, saved_at: "2026-10-08T07:00:01Z" }]));
    const other = atNextWrite(() => addPending(scope, cash, none));
    expect(await clearUnreadable(scope)).toBe(true);
    expect(await other.result()).toEqual({ ok: true });
    expect(await sids()).toEqual([cash.sid, fill.sid].sort());
  });

  it("each update is one transaction: the read, the check and the write happen inside it, with no separate read", async () => {
    const reads = vi.spyOn(store, "read");
    const updates = vi.spyOn(store, "update");
    await addPending(scope, cash, none);
    await removePending(scope, cash.sid);
    await clearUnreadable(scope);
    expect(updates).toHaveBeenCalledTimes(3);
    expect(reads).not.toHaveBeenCalled();
  });
});

describe("an unavailable store never leads to an unprotected update (audit C1)", () => {
  it("nothing is saved, removed or cleared when transactions cannot run", async () => {
    store.records.set(scope.homeId, record([{ ...cash, saved_at: "2026-10-08T07:00:00Z" }]));
    store.failUpdates = true;
    expect(await addPending(scope, fill, none)).toEqual({ ok: false, reason: "unavailable" });
    expect(await removePending(scope, cash.sid)).toBe(false);
    expect(await clearUnreadable(scope)).toBe(false);
    store.failUpdates = false;
    expect(await sids()).toEqual([cash.sid]);
  });

  it("when the store cannot be read, the journal reports itself unavailable", async () => {
    store.failReads = true;
    expect(await loadJournal(scope)).toEqual({ status: "unavailable" });
  });
});

describe("a copy kept by 411a8ff in localStorage is moved into the store, never dropped", () => {
  const legacy = (entries: unknown[]) => localStorage.setItem(legacyJournalKey(scope), JSON.stringify(record(entries)));

  it("its entries are restored and the old key is removed", async () => {
    legacy([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }]);
    expect(await sids()).toEqual([fill.sid]);
    expect(localStorage.getItem(legacyJournalKey(scope))).toBeNull();
    expect(store.records.get(scope.homeId)).toMatchObject({ entries: [{ sid: fill.sid }] });
  });

  it("two windows moving it at the same time keep one copy of each entry", async () => {
    legacy([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }, { ...cash, saved_at: "2026-10-08T07:00:01Z" }]);
    const [a, b] = await Promise.all([loadJournal(scope), loadJournal(scope)]);
    expect(a).toMatchObject({ status: "ok", unreadable: 0 });
    expect(b).toMatchObject({ status: "ok", unreadable: 0 });
    expect((store.records.get(scope.homeId) as { entries: unknown[] }).entries).toHaveLength(2);
  });

  it("when moving it fails, the journal is unavailable (new entries stay paused), and it is moved on a later load", async () => {
    legacy([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }]);
    store.failUpdates = true;                                   // e.g. the move's transaction was aborted
    expect(await loadJournal(scope)).toEqual({ status: "unavailable" });
    expect(localStorage.getItem(legacyJournalKey(scope))).not.toBeNull();
    store.failUpdates = false;
    expect(await sids()).toEqual([fill.sid]);
  });

  it("an old copy changed by a still-running 411a8ff tab during the move is kept and moved on the next load", async () => {
    legacy([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }]);
    store.beforeWrite = () => legacy([{ ...fill, saved_at: "2026-10-08T07:00:00Z" }, { ...cash, saved_at: "2026-10-08T07:00:02Z" }]);
    expect(await sids()).toEqual([fill.sid]);
    expect(localStorage.getItem(legacyJournalKey(scope))).not.toBeNull();   // not removed: it no longer matches what was moved
    expect(await sids()).toEqual([cash.sid, fill.sid].sort());
    expect(localStorage.getItem(legacyJournalKey(scope))).toBeNull();
  });

  it("an unreadable old copy becomes unreadable data: never replayed, kept until the owner clears it", async () => {
    localStorage.setItem(legacyJournalKey(scope), "{not json");
    expect(await loadJournal(scope)).toEqual({ status: "ok", entries: [], unreadable: 1 });
    expect(localStorage.getItem(legacyJournalKey(scope))).toBeNull();
    expect(await addPending(scope, fill, none)).toEqual({ ok: false, reason: "unreadable" });
    expect(await clearUnreadable(scope)).toBe(true);
    expect(await addPending(scope, fill, none)).toEqual({ ok: true });
  });
});
