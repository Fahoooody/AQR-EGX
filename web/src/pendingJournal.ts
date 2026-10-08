// Durable journal of owner entries whose outcome is not known yet (audit R1, review of be88ed6).
//
// Before an entry is sent for the FIRST time, its submission id, its kind and the exact payload (plus the form values it
// came from, to show it again) are saved in this browser under the production home it belongs to: the server's home id,
// which names the database, the mode and the account. Changing only the staging, bridge or collector folders keeps the same
// home id, so a pending entry is not stranded by that. After a reload, a closed tab or a restart the entry comes back
// unresolved and can be sent again unchanged; the server records one submission id at most once. An entry leaves the
// journal only when the server has answered for that submission, or when the owner explicitly discards it after checking
// their records.
//
// Kept: kind, submission id, payload, form values, time saved. Never kept: the session token or anything read from the
// service. Bounded: one entry per kind (three kinds), each at most MAX_ENTRY characters. Anything that cannot be read back
// (another home's or mode's data, an unknown shape) is never replayed: it is counted as unreadable and new entries wait
// until the owner has checked their records and cleared it. When the store cannot be used, the caller must not send: a
// lost response could then not be finished safely after a reload.
//
// Several windows (tabs) of the program can update the same home's journal at once (audit C1, review of 411a8ff). The
// journal therefore lives in a TRANSACTIONAL store, IndexedDB, one record per production home: every update (adding,
// removing, clearing) is one read-write transaction that reads the record, checks it and writes the replacement, and it
// counts only once that transaction has committed. The browser runs read-write transactions on the same store one after
// another for every window of this address, and a transaction sees what the previous one committed, so no window can
// replace the journal from a stale read. Nothing is awaited and no network request is made inside a transaction. When
// IndexedDB is unavailable, or a transaction fails or does not finish in time, nothing is changed and nothing new may be
// sent: there is no unprotected fallback. (Until 411a8ff the journal was one localStorage key; such a copy is moved into
// IndexedDB the first time a page loads it, and is never dropped.)

export type Scope = { homeId: string; mode: "demo" | "real" };
export const ENTRY_KINDS = ["record-fill", "record-cash", "record-correction"] as const;
export type EntryKind = (typeof ENTRY_KINDS)[number];
type Rec = Record<string, unknown>;
export type PendingEntry = { kind: EntryKind; sid: string; body: Rec; snapshot: unknown; saved_at: string };
export type Journal = { status: "ok"; entries: PendingEntry[]; unreadable: number } | { status: "unavailable" };
export type AddResult = { ok: true }
  | { ok: false; reason: "unavailable" | "unreadable" | "too_large" }
  | { ok: false; reason: "other_pending"; other: PendingEntry };

/** A transactional store with one record per production home. */
export interface JournalStore {
  /** The home's record as last committed (undefined when there is none). */
  read(homeId: string): Promise<unknown>;
  /** ONE atomic read-write transaction: read the record, let ``change`` decide synchronously, write what it returns
   *  (``write``: a record, null to delete it, or absent to leave it), and resolve with ``result`` only after the
   *  transaction has committed. Rejects (and changes nothing) when the store cannot be used or the transaction fails. */
  update<T>(homeId: string, change: (record: unknown) => { write?: unknown; result: T }): Promise<T>;
}

const MAX_ENTRY = 16_000;
/** How long an update may wait for other windows' transactions before it is abandoned, changing nothing. */
const WAIT_MS = 10_000;
/** The keys each kind's payload must carry as text: enough to recognise a payload this page wrote. */
const REQUIRED: Record<EntryKind, string[]> = {
  "record-fill": ["side", "security_id", "trade_date", "quantity", "price"],
  "record-cash": ["kind", "on", "amount"],
  "record-correction": ["corrects_event_id", "on", "reason"],
};
const FORBIDDEN = ["submission_id", "token", "x-egx-session"];

/** Where 411a8ff kept the journal (one localStorage key per home); read only to move such a copy into IndexedDB. */
export const legacyJournalKey = (s: Scope) => `egx-pending-submissions/v1/${s.homeId}`;
const isRec = (x: unknown): x is Rec => typeof x === "object" && x !== null && !Array.isArray(x);
const flat = (v: unknown) => v === null || (typeof v === "string" && v.length <= 600);

function parseEntry(x: unknown): PendingEntry | null {
  if (!isRec(x) || !(ENTRY_KINDS as readonly unknown[]).includes(x.kind)) return null;
  const kind = x.kind as EntryKind;
  if (typeof x.sid !== "string" || !/^[A-Za-z0-9_-]{8,64}$/.test(x.sid) || typeof x.saved_at !== "string") return null;
  const body = x.body;
  if (!isRec(body) || FORBIDDEN.some((k) => k in body)) return null;
  for (const [k, v] of Object.entries(body)) {
    if (k === "replacement" && kind === "record-correction") {
      if (v !== null && !(isRec(v) && Object.values(v).every(flat))) return null;
    } else if (!flat(v)) return null;
  }
  if (REQUIRED[kind].some((k) => typeof body[k] !== "string")) return null;
  if (x.snapshot !== undefined && !isRec(x.snapshot)) return null;
  if (JSON.stringify(x).length > MAX_ENTRY) return null;
  return { kind, sid: x.sid, body, snapshot: x.snapshot, saved_at: x.saved_at };
}

type Raw = { status: "unparseable" } | { status: "ok"; raw: unknown[] };

/** The stored entries of a record. The record must say it belongs to the home and mode it is stored under; otherwise it is
 *  never replayed here. */
function rawOf(scope: Scope, record: unknown): Raw {
  if (record === undefined) return { status: "ok", raw: [] };
  if (!isRec(record) || record.v !== 1 || record.home_id !== scope.homeId || record.mode !== scope.mode
    || !Array.isArray(record.entries)) return { status: "unparseable" };
  return { status: "ok", raw: record.entries };
}
const recordOf = (scope: Scope, raw: unknown[]) =>
  (raw.length ? { v: 1, home_id: scope.homeId, mode: scope.mode, entries: raw } : null);

/** Split stored entries into readable ones (one per kind) and a count of everything else. */
function sort(raw: unknown[]): { entries: PendingEntry[]; unreadable: number } {
  const entries: PendingEntry[] = [];
  let unreadable = 0;
  for (const r of raw) {
    const p = parseEntry(r);
    if (p && !entries.some((e) => e.kind === p.kind)) entries.push(p);
    else unreadable += 1;
  }
  return { entries, unreadable };
}

// ------------------------------------------------------------------------------------------------- the store itself

const DB_NAME = "egx-pending-journal";
const OBJECTS = "journal";
let opening: Promise<IDBDatabase> | null = null;

function database(): Promise<IDBDatabase> {
  if (!opening) {
    opening = new Promise<IDBDatabase>((resolve, reject) => {
      const idb = typeof indexedDB === "undefined" ? undefined : indexedDB;
      if (!idb) { reject(new Error("IndexedDB is not available")); return; }
      let req: IDBOpenDBRequest;
      try { req = idb.open(DB_NAME, 1); } catch (e) { reject(e); return; }
      const timer = setTimeout(() => reject(new Error("IndexedDB did not open in time")), WAIT_MS);
      req.onupgradeneeded = () => { req.result.createObjectStore(OBJECTS); };
      req.onsuccess = () => {
        clearTimeout(timer);
        const db = req.result;
        // a connection the browser closes (site data cleared, a newer version) is opened again on the next use
        db.onclose = () => { opening = null; };
        db.onversionchange = () => { db.close(); opening = null; };
        resolve(db);
      };
      req.onerror = () => { clearTimeout(timer); reject(req.error ?? new Error("IndexedDB could not be opened")); };
      req.onblocked = () => { clearTimeout(timer); reject(new Error("IndexedDB is blocked by another window")); };
    });
    opening.catch(() => { opening = null; });                        // try again on the next use
  }
  return opening;
}

/** The production store: IndexedDB, one read-write transaction per update, committed with strict durability. */
export const indexedDbStore: JournalStore = {
  async read(homeId) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(OBJECTS, "readonly");
      const timer = setTimeout(() => { try { tx.abort(); } catch { /* it has already finished */ } }, WAIT_MS);
      const got = tx.objectStore(OBJECTS).get(homeId);
      tx.oncomplete = () => { clearTimeout(timer); resolve(got.result); };
      tx.onerror = () => { clearTimeout(timer); reject(tx.error ?? new Error("read failed")); };
      tx.onabort = () => { clearTimeout(timer); reject(tx.error ?? new Error("read aborted")); };
    });
  },
  async update(homeId, change) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(OBJECTS, "readwrite", { durability: "strict" });
      const objects = tx.objectStore(OBJECTS);
      let out: { write?: unknown; result: unknown } | null = null;
      // a transaction still waiting for other windows after WAIT_MS is abandoned: nothing of it is written
      const timer = setTimeout(() => { try { tx.abort(); } catch { /* it has already finished */ } }, WAIT_MS);
      const got = objects.get(homeId);
      got.onsuccess = () => {
        try {
          out = change(got.result);
        } catch {
          tx.abort();
          return;
        }
        if (out.write === null) objects.delete(homeId);
        else if (out.write !== undefined) objects.put(out.write, homeId);
      };
      tx.oncomplete = () => { clearTimeout(timer); resolve(out!.result as never); };
      tx.onerror = () => { clearTimeout(timer); reject(tx.error ?? new Error("update failed")); };
      tx.onabort = () => { clearTimeout(timer); reject(tx.error ?? new Error("update aborted")); };
    });
  },
};

let chosen: JournalStore | null = null;
/** The store the journal uses: IndexedDB unless another transactional store is given (the tests give an in-memory one). */
export function setJournalStore(store: JournalStore | null) { chosen = store; }
const store = () => chosen ?? indexedDbStore;

// ------------------------------------------------------------------------------------------- reading and updating

/** Move a copy kept by 411a8ff in localStorage into the store (in one transaction), then remove the old key. Its entries are
 *  added unless the same submission is already there; a copy that cannot be read becomes unreadable data, never replayed. */
async function moveLegacy(scope: Scope): Promise<void> {
  // Only a positive "there is no old copy" (null) lets the journal be used without one. A failed read proves nothing: the
  // copy may hold an unresolved entry, so the failure is passed on and the journal is unavailable (audit C1-M1); the
  // copy stays where it is and is moved on a later load, once it can be read.
  const text = window.localStorage.getItem(legacyJournalKey(scope));
  if (text === null) return;
  let legacy: unknown[];
  try {
    const doc: unknown = JSON.parse(text);
    const r = rawOf(scope, doc);
    legacy = r.status === "ok" && doc !== undefined ? r.raw : [text];
  } catch {
    legacy = [text];
  }
  const moved = await store().update(scope.homeId, (record) => {
    const cur = rawOf(scope, record);
    if (cur.status === "unparseable") return { result: false };   // left where it is until the owner clears the record
    const have = new Set(cur.raw.filter(isRec).map((e) => e.sid));
    const add = legacy.filter((e) => !(isRec(e) && have.has(e.sid)));
    return add.length ? { write: recordOf(scope, [...cur.raw, ...add]), result: true } : { result: true };
  });
  // removed only if it is still exactly what was moved: a 411a8ff tab may have changed it meanwhile (moved on the next load)
  if (moved) {
    try {
      if (window.localStorage.getItem(legacyJournalKey(scope)) === text) window.localStorage.removeItem(legacyJournalKey(scope));
    } catch { /* moved again (without duplicates) next time */ }
  }
}

/** What this browser holds for the home: readable unresolved entries (one per kind) and a count of unreadable data. */
export async function loadJournal(scope: Scope): Promise<Journal> {
  // an old copy that could not be moved may hold an unresolved entry: then nothing new may be sent (fail closed); the old
  // copy stays where it is and is moved on a later load
  try { await moveLegacy(scope); } catch { return { status: "unavailable" }; }
  let record: unknown;
  try { record = await store().read(scope.homeId); } catch { return { status: "unavailable" }; }
  const r = rawOf(scope, record);
  if (r.status === "unparseable") return { status: "ok", entries: [], unreadable: 1 };
  return { status: "ok", ...sort(r.raw) };
}

/**
 * Keep ``entry`` before its first send, in one transaction. Refused when the store is unavailable or the transaction does
 * not commit, when unreadable data is present (it may be an unresolved entry), when the entry is too large, or when
 * ANOTHER unresolved entry of the same kind exists (for example from another window): that one is returned so it can be
 * finished first. Entries whose submission the server has already answered in this page (``answered``) are dropped.
 * ``ok`` only once the transaction has committed.
 */
export async function addPending(scope: Scope, entry: Omit<PendingEntry, "saved_at">, answered: ReadonlySet<string>): Promise<AddResult> {
  const full: PendingEntry = { ...entry, saved_at: new Date().toISOString() };
  if (!parseEntry(full)) return { ok: false, reason: "too_large" };
  try {
    return await store().update(scope.homeId, (record): { write?: unknown; result: AddResult } => {
      const cur = rawOf(scope, record);
      if (cur.status === "unparseable") return { result: { ok: false, reason: "unreadable" } };
      const kept: unknown[] = [];
      for (const r of cur.raw) {
        const p = parseEntry(r);
        if (!p) return { result: { ok: false, reason: "unreadable" } };
        if (p.sid === entry.sid || answered.has(p.sid)) continue;
        if (p.kind === entry.kind) return { result: { ok: false, reason: "other_pending", other: p } };
        kept.push(r);
      }
      return { write: recordOf(scope, [...kept, full]), result: { ok: true } };
    });
  } catch {
    return { ok: false, reason: "unavailable" };
  }
}

/** Remove the entry of one submission (answered by the server, or discarded by the owner), in one transaction. Other
 *  entries are kept as they are. False when nothing could be changed. */
export async function removePending(scope: Scope, sid: string): Promise<boolean> {
  try {
    return await store().update(scope.homeId, (record) => {
      const cur = rawOf(scope, record);
      if (cur.status === "unparseable") return { result: false };
      return { write: recordOf(scope, cur.raw.filter((r) => !(isRec(r) && r.sid === sid))), result: true };
    });
  } catch {
    return false;
  }
}

/** The owner checked their records: drop what cannot be read or restored (including a second entry of a kind that is
 *  already restored, which cannot be shown), keep every entry that is restored. One transaction. */
export async function clearUnreadable(scope: Scope): Promise<boolean> {
  try {
    return await store().update(scope.homeId, (record) => {
      const cur = rawOf(scope, record);
      if (cur.status === "unparseable") return { write: null, result: true };
      return { write: recordOf(scope, sort(cur.raw).entries), result: true };
    });
  } catch {
    return false;
  }
}
