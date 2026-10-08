// Durable journal of owner entries whose outcome is not known yet (audit R1, review of be88ed6).
//
// Before an entry is sent for the FIRST time, its submission id, its kind and the exact payload (plus the form values it
// came from, to show it again) are written to this browser's site storage under the production home it belongs to: the
// server's home id, which names the database, the mode and the account. Changing only the staging, bridge or collector
// folders keeps the same home id, so a pending entry is not stranded by that. After a reload, a closed tab or a restart
// the entry comes back unresolved and can be sent again unchanged; the server records one submission id at most once. An
// entry leaves the journal only when the server has answered for that submission, or when the owner explicitly discards
// it after checking their records.
//
// Kept: kind, submission id, payload, form values, time saved. Never kept: the session token or anything read from the
// service. Bounded: one entry per kind (three kinds), each at most MAX_ENTRY characters. Anything that cannot be read back
// (corrupt JSON, another home's or mode's data, an unknown shape) is never replayed: it is counted as unreadable and new
// entries wait until the owner has checked their records and cleared it. When site storage cannot be read or written, the
// caller must not send: a lost response could then not be finished safely after a reload.

export type Scope = { homeId: string; mode: "demo" | "real" };
export const ENTRY_KINDS = ["record-fill", "record-cash", "record-correction"] as const;
export type EntryKind = (typeof ENTRY_KINDS)[number];
type Rec = Record<string, unknown>;
export type PendingEntry = { kind: EntryKind; sid: string; body: Rec; snapshot: unknown; saved_at: string };
export type Journal = { status: "ok"; entries: PendingEntry[]; unreadable: number } | { status: "unavailable" };
export type AddResult = { ok: true }
  | { ok: false; reason: "unavailable" | "unreadable" | "too_large" }
  | { ok: false; reason: "other_pending"; other: PendingEntry };

const PREFIX = "egx-pending-submissions/v1/";
const MAX_ENTRY = 16_000;
/** The keys each kind's payload must carry as text: enough to recognise a payload this page wrote. */
const REQUIRED: Record<EntryKind, string[]> = {
  "record-fill": ["side", "security_id", "trade_date", "quantity", "price"],
  "record-cash": ["kind", "on", "amount"],
  "record-correction": ["corrects_event_id", "on", "reason"],
};
const FORBIDDEN = ["submission_id", "token", "x-egx-session"];

export const journalKey = (s: Scope) => `${PREFIX}${s.homeId}`;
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

type Raw = { status: "unavailable" } | { status: "unparseable" } | { status: "ok"; raw: unknown[] };

function readRaw(scope: Scope): Raw {
  let text: string | null;
  try { text = window.localStorage.getItem(journalKey(scope)); } catch { return { status: "unavailable" }; }
  if (text === null) return { status: "ok", raw: [] };
  let doc: unknown;
  try { doc = JSON.parse(text); } catch { return { status: "unparseable" }; }
  // the copy must say it belongs to the home and mode it is stored under; otherwise it is never replayed here
  if (!isRec(doc) || doc.v !== 1 || doc.home_id !== scope.homeId || doc.mode !== scope.mode || !Array.isArray(doc.entries)) {
    return { status: "unparseable" };
  }
  return { status: "ok", raw: doc.entries };
}

function store(scope: Scope, raw: unknown[]): boolean {
  try {
    if (raw.length) {
      window.localStorage.setItem(journalKey(scope), JSON.stringify({ v: 1, home_id: scope.homeId, mode: scope.mode, entries: raw }));
    } else window.localStorage.removeItem(journalKey(scope));
    return true;
  } catch {
    return false;
  }
}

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

export function loadJournal(scope: Scope): Journal {
  const r = readRaw(scope);
  if (r.status === "unavailable") return { status: "unavailable" };
  if (r.status === "unparseable") return { status: "ok", entries: [], unreadable: 1 };
  return { status: "ok", ...sort(r.raw) };
}

/**
 * Keep ``entry`` before its first send. Refused when storage is unavailable, when unreadable data is present (it may be an
 * unresolved entry), when the entry is too large, or when ANOTHER unresolved entry of the same kind exists (for example
 * from another window): that one is returned so it can be finished first. Entries whose submission the server has
 * already answered in this page (``answered``) are dropped. The write is read back before it counts.
 */
export function addPending(scope: Scope, entry: Omit<PendingEntry, "saved_at">, answered: ReadonlySet<string>): AddResult {
  const cur = readRaw(scope);
  if (cur.status === "unavailable") return { ok: false, reason: "unavailable" };
  if (cur.status === "unparseable") return { ok: false, reason: "unreadable" };
  const kept: unknown[] = [];
  for (const r of cur.raw) {
    const p = parseEntry(r);
    if (!p) return { ok: false, reason: "unreadable" };
    if (p.sid === entry.sid || answered.has(p.sid)) continue;
    if (p.kind === entry.kind) return { ok: false, reason: "other_pending", other: p };
    kept.push(r);
  }
  const full: PendingEntry = { ...entry, saved_at: new Date().toISOString() };
  if (!parseEntry(full)) return { ok: false, reason: "too_large" };
  if (!store(scope, [...kept, full])) return { ok: false, reason: "unavailable" };
  const back = loadJournal(scope);
  if (back.status !== "ok" || !back.entries.some((e) => e.sid === entry.sid)) return { ok: false, reason: "unavailable" };
  return { ok: true };
}

/** Remove the entry of one submission (answered by the server, or discarded by the owner). Other entries are kept as they are. */
export function removePending(scope: Scope, sid: string): boolean {
  const cur = readRaw(scope);
  if (cur.status !== "ok") return false;
  return store(scope, cur.raw.filter((r) => !(isRec(r) && r.sid === sid)));
}

/** The owner checked their records: drop what cannot be read or restored (including a second entry of a kind that is
 *  already restored, which cannot be shown), keep every entry that is restored. */
export function clearUnreadable(scope: Scope): boolean {
  const cur = readRaw(scope);
  if (cur.status === "unavailable") return false;
  if (cur.status === "unparseable") return store(scope, []);
  const { entries } = sort(cur.raw);
  return store(scope, entries);
}
