// Owner entry forms (record a trade, a cash movement or a correction), shared by the Portfolio page and the terminal's
// Portfolio workspace. Recording is not ordering: these only write the owner's record of something already done.
//
// Lifecycle of one entry:
// * editing  -> the owner fills the form; one submission id belongs to it.
// * preparing -> FIRST send only: the submission id and exact payload are frozen at the click and the form is locked while
//               the submission (id, kind, payload and the form values) is saved in this browser's journal for the production
//               home, in one transaction that other windows' updates cannot interleave with (pendingJournal.ts). Further
//               clicks do nothing. Only when that transaction has committed is the request sent; if it cannot be saved,
//               nothing is sent and the form returns to editing with the same id: a lost response could then not be finished
//               safely after a reload.
// * sending  -> the request is in flight (no journal transaction is open meanwhile).
// * recorded -> saved. The form is LOCKED (values shown, inputs disabled) until "Record another entry" clears it and
//               starts a NEW submission id. Clicking again therefore cannot record a second copy by accident, and an
//               intentionally identical later trade is entered as a new entry.
// * refused  -> the server wrote nothing for this submission (validation, ledger check, or a request rejected before the
//               entry code on its first send). The form stays editable with the same id.
// * unknown  -> the response was lost. The submission is FROZEN: the same id and the exact payload that was sent are kept
//               (the values stay shown but locked), in this page and in the browser's journal, so a reload, a closed tab or
//               a restart brings it back unresolved. "Send again (safe)" resends precisely that; if the first send was
//               saved, the server answers "already recorded". It stays until the server answers for it; it is never
//               replaced by starting another entry, and discarding it takes an explicit confirmation.
// * discarding -> the confirmed discard is being removed from the journal; nothing can be resent meanwhile. If it cannot be
//               removed, the entry is unresolved again.
// The form's fields are keyed by the submission id: when it changes (a new entry, a discard, another window's unresolved
// entry shown instead) they are rebuilt from that submission, so what is shown is always what would be sent.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { api, ApiError, invalidatePortfolioState, newSubmissionId } from "./api";
import {
  addPending, clearUnreadable, type EntryKind, type Journal, loadJournal, type PendingEntry, removePending, type Scope,
} from "./pendingJournal";
import type { TLedger } from "./schemas";
import { Note } from "./ui";

/** What both portfolio views say about interrupted entries: exactly the recovery that is implemented and tested. */
export const RECOVERY_NOTE = "If a submit is interrupted (a lost connection, or the page closed or reloaded), this browser "
  + "keeps the entry and its submission until you send it again, so it is recorded at most once. That copy is kept only in "
  + "this browser, for this data folder, at this address; a private window, or clearing this site's data, loses it.";
export type Outcome = { ok: boolean; message: string; effect: string } | null;
export type Phase = "editing" | "preparing" | "sending" | "recorded" | "refused" | "unknown" | "discarding";
export type SecurityOption = { id: string; label: string };

type Body = Record<string, unknown>;
/** One submission as it was sent: its id and its exact payload. */
type Sent = { sid: string; body: Body };

/**
 * The submission of each kind of entry, per production home, lives here outside any component (its id, phase, result, the
 * exact payload that was sent and the form values it came from), so a form that is unmounted and mounted again comes back
 * with the same submission. What survives a reload is the browser's journal; this page reads it once per home, before
 * the forms are shown.
 */
type Entry = { sid: string; phase: Phase; result: Outcome; sent: Sent | null; snapshot: unknown };
/** What this page knows about the journal: still loading (forms not shown yet), being read again (forms shown, new entries
 *  paused), usable, or unavailable (nothing new may be sent). */
type JournalState = { status: "loading" | "rereading" | "ok" | "unavailable"; unreadable: number };
const STORE = new Map<string, Entry>();
const JOURNAL = new Map<string, JournalState>();
/** Submissions settled in this page: answered by the server, or discarded by the owner. They may still be listed in the
 *  journal (if removing them failed) or in a journal read that began before they were settled; they are never restored. */
const ANSWERED = new Set<string>();
const LISTENERS = new Set<() => void>();
const NO_ENTRY: Entry = { sid: "", phase: "editing", result: null, sent: null, snapshot: undefined };
const LOADING: JournalState = { status: "loading", unreadable: 0 };
const REREADING: JournalState = { status: "rereading", unreadable: 0 };
const UNAVAILABLE: JournalState = { status: "unavailable", unreadable: 0 };
const key = (s: Scope, kind: string) => `${s.homeId}|${kind}`;
const notify = () => LISTENERS.forEach((l) => l());
const blankEntry = (): Entry => ({ sid: newSubmissionId(), phase: "editing", result: null, sent: null, snapshot: undefined });

const RESTORED = "This entry was being sent when the page was closed or reloaded, so its outcome is not known. Send it again "
  + "(safe): the same submission is used, so it is recorded at most once.";
const OTHER_WINDOW = "Not sent: another window of this program has an entry of this kind whose outcome is unknown. It is shown "
  + "here; send it again (safe) to finish it before starting another. Nothing new was recorded.";
const NOT_KEPT: Record<"unavailable" | "unreadable" | "too_large", string> = {
  unavailable: "Not sent: this browser could not keep a recovery copy of the entry (its site storage, IndexedDB, is blocked, "
    + "full, or still busy with another window of this program), so a lost response could not be finished safely after a "
    + "reload. Nothing was recorded. Try again; if this keeps happening, allow site data for this address or use a current "
    + "version of Edge, Chrome or Firefox.",
  unreadable: "Not sent: recovery data kept by this browser could not be read (see the notice above). Nothing was recorded.",
  too_large: "Not sent: this entry could not be kept as a recovery copy (it is too large; shorten the note). Nothing was recorded.",
};
/** Rejections that happen before the entry code runs: the request that got them wrote nothing. */
const BEFORE_ENTRY_CODE = new Set([400, 403, 413, 415, 422]);

function pending(p: PendingEntry, message: string): Entry {
  return { sid: p.sid, phase: "unknown", sent: { sid: p.sid, body: p.body }, snapshot: p.snapshot,
    result: { ok: false, effect: "", message } };
}
/** What was read from the journal becomes this page's state: restored entries (an entry under way here stays as it is), and
 *  the journal's status exactly as read. */
function apply(scope: Scope, loaded: Journal) {
  if (loaded.status === "ok") {
    for (const p of loaded.entries) {
      if (ANSWERED.has(p.sid)) continue;                       // settled here meanwhile: a read older than that
      const k = key(scope, p.kind);
      const cur = STORE.get(k);
      if (!cur || cur.phase === "editing") STORE.set(k, pending(p, RESTORED));
    }
  }
  JOURNAL.set(scope.homeId, loaded.status === "ok" ? { status: "ok", unreadable: loaded.unreadable } : UNAVAILABLE);
  notify();
}
/** Read the home's journal again (moving a 411a8ff copy first). The forms stay as they are, with new entries paused, until
 *  it has been read; a restored entry then replaces an entry not yet sent (its new submission id rebuilds the form). */
function reload(scope: Scope) {
  JOURNAL.set(scope.homeId, REREADING);
  notify();
  void loadJournal(scope).then((loaded) => apply(scope, loaded));
}
/** Start reading the home's journal once per page. */
function hydrate(scope: Scope): JournalState {
  const known = JOURNAL.get(scope.homeId);
  if (known) return known;
  JOURNAL.set(scope.homeId, LOADING);
  void loadJournal(scope).then((loaded) => apply(scope, loaded));
  return LOADING;
}
function read(scope: Scope, kind: string): Entry {
  hydrate(scope);
  let e = STORE.get(key(scope, kind));
  if (!e) { e = blankEntry(); STORE.set(key(scope, kind), e); }
  return e;
}
function write(scope: Scope, kind: string, patch: Partial<Entry>) {
  STORE.set(key(scope, kind), { ...read(scope, kind), ...patch });
  notify();
}
const subscribe = (l: () => void) => { LISTENERS.add(l); return () => { LISTENERS.delete(l); }; };

/** For tests: forget what this page holds, as a reload does (the browser's journal itself is left alone). */
export function resetEntryStateForTests() { STORE.clear(); JOURNAL.clear(); ANSWERED.clear(); notify(); }

/** The production home this page writes to (from the session), or why it is not known yet. */
function useEntryScope(): { scope: Scope | null; error: unknown; loaded: boolean } {
  const s = useQuery({ queryKey: ["session"], queryFn: api.session, staleTime: Infinity });
  const d = s.data?.data;
  return { scope: d && d.home_id ? { homeId: d.home_id, mode: d.mode } : null, error: s.error, loaded: !!d };
}

export function useEntryAction(kind: EntryKind) {
  const qc = useQueryClient();
  const { scope } = useEntryScope();
  const e = useSyncExternalStore(subscribe, () => (scope ? read(scope, kind) : NO_ENTRY));
  const journal = useSyncExternalStore(subscribe, () => (scope ? hydrate(scope) : LOADING));
  /** Send the form's values (``snapshot`` is the form state they came from). A first send freezes the id and payload at
   *  this click, saves the recovery copy in one journal transaction and sends only once it has committed. While the
   *  outcome is unknown this ignores the form and resends the frozen submission unchanged. When another window's
   *  unresolved entry of this kind exists, that one is shown instead and nothing is sent. */
  const submit = (build: () => Body, snapshot: unknown) => {
    if (!scope) return;
    const cur = read(scope, kind);
    if (cur.phase === "preparing" || cur.phase === "sending" || cur.phase === "discarding") return;   // one click, one send
    if (cur.phase === "unknown" && cur.sent) { send(scope, cur.sent, cur.snapshot, true); return; }
    // a NEW entry also waits while unreadable data is present: the clear runs in a transaction before the journal is read
    // again, and a submit inside it must not save a fresh id ahead of an old entry being restored (audit C1-M3)
    if (journal.status === "rereading" || journal.unreadable > 0) return;
    if (journal.status !== "ok") {
      write(scope, kind, { result: { ok: false, effect: "", message: NOT_KEPT.unavailable } });
      return;
    }
    const s: Sent = { sid: cur.sid, body: build() };
    write(scope, kind, { phase: "preparing", sent: s, snapshot, result: null });
    ANSWERED.delete(s.sid);
    void addPending(scope, { kind, sid: s.sid, body: s.body, snapshot }, ANSWERED).then((kept) => {
      if (kept.ok) { send(scope, s, snapshot, false); return; }
      if (kept.reason === "other_pending") {
        STORE.set(key(scope, kind), pending(kept.other, OTHER_WINDOW));   // a new submission id: the form is rebuilt from it
        notify();
        return;
      }
      // not kept, so not sent: back to where the owner was, with the same submission id
      write(scope, kind, { phase: cur.phase, sent: cur.sent, snapshot: cur.snapshot,
        result: { ok: false, effect: "", message: NOT_KEPT[kept.reason] } });
    });
  };
  /** The request itself; no journal transaction is open while it is in flight. */
  const send = (scope: Scope, s: Sent, snap: unknown, resend: boolean) => {
    write(scope, kind, { phase: "sending", sent: s, snapshot: snap });
    const settled = () => { ANSWERED.add(s.sid); void removePending(scope, s.sid); };
    // the outcome is written to the store even if every form has been unmounted meanwhile
    api.action(kind, { ...s.body, submission_id: s.sid }, scope.homeId).then((r) => {
      settled();                                     // the entry code answered for this submission: recorded or refused
      write(scope, kind, { phase: r.data.ok ? "recorded" : "refused", result: r.data });
      if (r.data.ok) void invalidatePortfolioState(qc);
    }, (err: unknown) => {
      // A rejection before the entry code settles only a FIRST send. On a resend it says nothing about the earlier
      // request, which may have been recorded: the entry stays unresolved.
      if (!resend && err instanceof ApiError && BEFORE_ENTRY_CODE.has(err.status)) {
        settled();
        write(scope, kind, { phase: "refused", result: { ok: false, effect: "", message: `Not recorded: ${err.message}` } });
        return;
      }
      const why = err instanceof ApiError
        ? (err.status === 0 ? "The local service did not answer (it may have stopped, or the connection dropped)." : err.message)
        : String(err);
      write(scope, kind, { phase: "unknown", result: { ok: false, effect: "", message: `${why} The outcome is unknown. This `
        + "browser keeps the entry, even if the page is reloaded, until it is sent again: the same submission is used, so it "
        + "is recorded at most once." } });
    });
  };
  /** A new entry with a new submission id; never while the current one is unresolved or in flight. */
  const startNew = () => {
    if (!scope || e.phase === "unknown" || e.phase === "sending" || e.phase === "preparing" || e.phase === "discarding") return;
    STORE.set(key(scope, kind), blankEntry()); notify();
  };
  /** The owner confirmed (after checking their records) that the unresolved entry is to be dropped. */
  const discard = async (): Promise<boolean> => {
    if (!scope) return false;
    const cur = read(scope, kind);
    if (cur.phase !== "unknown") return false;
    write(scope, kind, { phase: "discarding" });               // nothing can be resent while it is being removed
    if (!(await removePending(scope, cur.sid))) {
      write(scope, kind, { phase: "unknown", result: { ok: false, effect: "", message: "It could not be discarded: this "
        + "browser's site storage is not available. It is still unresolved." } });
      return false;
    }
    ANSWERED.add(cur.sid);                                    // settled by the owner: never restored by an older read
    if (read(scope, kind).sid === cur.sid) { STORE.set(key(scope, kind), blankEntry()); notify(); }
    return true;
  };
  const clearUnreadableData = () => {
    if (!scope) return;
    // after the clear the journal is read again (a readable 411a8ff copy is moved and restored with its original id); new
    // entries stay paused until then, and whatever that read finds, unavailable or unreadable, still holds (audit C1-M2)
    void clearUnreadable(scope).then((ok) => { if (ok) reload(scope); });
  };
  /** True while the values belong to a submission that was sent (or is being sent): shown, but not editable. */
  const locked = e.phase !== "editing" && e.phase !== "refused";
  /** The payload of the current submission once it was sent: a form mounted afterwards (or after a reload) shows exactly
   *  these values, so what is shown is what "Send again" sends. */
  const sentBody = e.phase === "editing" ? undefined : e.sent?.body;
  /** The form state it was sent from (used only for what the payload does not carry, such as a correction target's label). */
  const restored = e.phase === "editing" ? undefined : e.snapshot;
  /** New entries are paused while the browser cannot keep a recovery copy, or holds unreadable recovery data. */
  const paused = journal.status !== "ok" || journal.unreadable > 0;
  return { submit, phase: e.phase, result: e.result, startNew, discard, sid: e.sid, locked, sentBody, restored, journal, paused,
    clearUnreadable: clearUnreadableData };
}

type Action = ReturnType<typeof useEntryAction>;

/** Forms wait for the session, which names the production home their recovery copies belong to, and for that home's
 *  journal to be read. Their fields are keyed by the current submission id (see the lifecycle above). */
function Gate({ kind, children }: { kind: EntryKind; children: (sid: string) => React.ReactNode }) {
  const { scope, error, loaded } = useEntryScope();
  const journal = useSyncExternalStore(subscribe, () => (scope ? hydrate(scope) : LOADING));
  const ready = !!scope && journal.status !== "loading";
  const entry = useSyncExternalStore(subscribe, () => (scope && ready ? read(scope, kind) : NO_ENTRY));
  if (ready) return <>{children(entry.sid)}</>;
  if (scope) return <p className="muted small">Preparing the form…</p>;
  if (loaded) {
    return <Note tone="bad">The local service is out of date: it does not say which data folder it serves, so entries could not be
      kept safely and are not offered. Restart the program from its shortcut.</Note>;
  }
  if (error) return <Note tone="bad">The entry forms are not available: the session of the local service could not be read.</Note>;
  return <p className="muted small">Preparing the form…</p>;
}

function Result({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div role="status" aria-live="polite">
      <Note tone={r.ok ? "good" : "bad"}>{r.message}{r.effect ? <><br /><span className="small">{r.effect}</span></> : null}</Note>
    </div>
  );
}

/** Says when this browser cannot keep, or could not read, recovery copies of entries. */
function RecoveryNotice({ a }: { a: Action }) {
  if (a.journal.status === "unavailable") {
    return (
      <Note tone="warn">This browser cannot keep a recovery copy of an entry here, or could not read one it kept earlier (its site
        storage is blocked or unavailable), so entries are not sent from this page: after a lost response and a reload, the
        entry could not be finished safely. Allow site data for this address and reload the page, or use a current version of
        Edge, Chrome or Firefox.</Note>
    );
  }
  if (a.journal.unreadable > 0) {
    return (
      <Note tone="warn">This browser holds recovery data for an entry that could not be read, so it was not sent, and new
        entries are paused. Check “Your records” for the entry you were making and enter it again only if it is missing; then
        clear the unreadable data.{" "}
        <button className="btn" type="button" onClick={a.clearUnreadable}>I checked my records: clear the unreadable data</button>
      </Note>
    );
  }
  return null;
}

function Actions({ a, label, onNew, onDiscard }: { a: Action; label: string; onNew: () => void; onDiscard: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const { phase } = a;
  if (phase === "recorded") {
    return <div><button className="btn" type="button" onClick={onNew}>Record another entry</button></div>;
  }
  if (phase === "unknown" && confirm) {
    return (
      <div className="stack" style={{ gap: 6 }}>
        <Note tone="warn">Discard this unresolved entry? Do this only after checking “Your records”: if it is listed there it was
          recorded, and entering it again would record it twice.</Note>
        <div className="row">
          <button className="btn" type="button" onClick={() => { setConfirm(false); onDiscard(); }}>Yes, discard it (I checked my records)</button>
          <button className="btn primary" type="button" onClick={() => setConfirm(false)}>Keep it</button>
        </div>
      </div>
    );
  }
  return (
    <div className="row">
      <button className="btn primary" type="submit"
        disabled={phase === "preparing" || phase === "sending" || phase === "discarding" || (phase !== "unknown" && a.paused)}>
        {phase === "preparing" ? "Keeping a recovery copy…" : phase === "sending" ? "Recording…"
          : phase === "discarding" ? "Discarding…" : phase === "unknown" ? "Send again (safe)" : label}
      </button>
      {phase === "refused" ? <button className="btn" type="button" onClick={onNew}>Start a new entry</button> : null}
      {phase === "unknown" ? <button className="btn" type="button" onClick={() => setConfirm(true)}>Discard it…</button> : null}
    </div>
  );
}

/** The listed choices, plus the one an unresolved or restored entry carries when it is no longer listed. */
function withCurrent(secs: SecurityOption[], id: string, note: string): SecurityOption[] {
  return id && !secs.some((s) => s.id === id) ? [...secs, { id, label: `${id} (${note})` }] : secs;
}

/** Form values from a payload that was sent (or is about to be resent): null becomes an empty field. */
function fromBody<T extends Record<string, string>>(base: T, body: unknown): T {
  const out: Record<string, string> = { ...base };
  if (body && typeof body === "object") {
    for (const k of Object.keys(base)) {
      const v = (body as Body)[k];
      if (typeof v === "string") out[k] = v;
      else if (v === null) out[k] = "";
    }
  }
  return out as T;
}

const TRADE0 = { side: "BUY", security_id: "", trade_date: "", quantity: "", price: "", fees: "0", settlement_date: "", note: "" };

/**
 * The date a new entry starts on. The parent decides it (today in Cairo in real mode, see dates.ts); it is read when the
 * form mounts and again on "Record another entry", never on a re-render, so it cannot overwrite a date the owner typed or
 * the values of a submission that was already sent. A function is read at that moment, so a page left open past midnight
 * starts the next entry on the new day.
 */
export type DefaultDate = string | (() => string);
const dateOf = (d: DefaultDate) => (typeof d === "function" ? d() : d);

/** Says where the default date comes from when it is not simply today (demo mode). */
function DateNote({ text }: { text?: string }) {
  return text ? <p className="tiny" style={{ margin: 0 }}>{text}</p> : null;
}

type FormProps = { secs: SecurityOption[]; today: DefaultDate; dateNote?: string };

export function TradeForm(p: FormProps) {
  return <Gate kind="record-fill">{(sid) => <TradeFields key={sid} {...p} />}</Gate>;
}

function TradeFields({ secs, today, dateNote }: FormProps) {
  const a = useEntryAction("record-fill");
  // No default security: recording against the wrong one is worse than one more click.
  const [f, setF] = useState(() => (a.sentBody ? fromBody(TRADE0, a.sentBody) : { ...TRADE0, trade_date: dateOf(today) }));
  if (!secs.length && a.phase === "editing") {
    return (
      <p className="muted small">
        No securities in this report to record against. Recording a purchase or sale requires a security from an issued daily
        report; cash deposits, withdrawals and account-level fees can be recorded on the Cash tab without a report.
      </p>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.submit(() => ({ ...f, settlement_date: f.settlement_date || null }), f);
  };
  const fresh = () => a.startNew();                          // a new submission id: the fields are rebuilt for it
  const drop = () => { void a.discard(); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a trade">
      <RecoveryNotice a={a} />
      <fieldset disabled={a.locked} className="bare stack" style={{ gap: 10 }}>
        <div className="grid3">
          <label className="field">Security
            <select required value={f.security_id} onChange={(e) => setF({ ...f, security_id: e.target.value })}>
              <option value="" disabled>Choose the security</option>
              {withCurrent(secs, f.security_id, "not in this report").map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select></label>
          <label className="field">Bought or sold
            <select value={f.side} onChange={(e) => setF({ ...f, side: e.target.value })}>
              <option value="BUY">Bought (purchase)</option><option value="SELL">Sold (sale)</option>
            </select></label>
          <label className="field">Trade date<input type="date" required value={f.trade_date} onChange={(e) => setF({ ...f, trade_date: e.target.value })} /></label>
          <label className="field">Quantity (shares)<input inputMode="decimal" required value={f.quantity} onChange={(e) => setF({ ...f, quantity: e.target.value })} /></label>
          <label className="field">Price per share (EGP)<input inputMode="decimal" required value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} /></label>
          <label className="field">Fees paid (EGP)<input inputMode="decimal" value={f.fees} onChange={(e) => setF({ ...f, fees: e.target.value })} /></label>
          <label className="field">Settlement date (if known)<input type="date" value={f.settlement_date} onChange={(e) => setF({ ...f, settlement_date: e.target.value })} /></label>
          <label className="field" style={{ gridColumn: "1 / -1" }}>Note (optional)<input value={f.note} maxLength={500} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        </div>
      </fieldset>
      <DateNote text={dateNote} />
      <Actions a={a} label="Record this trade" onNew={fresh} onDiscard={drop} />
      <Result r={a.result} />
    </form>
  );
}

const CASH0 = { kind: "DEPOSIT", on: "", amount: "", security_id: "", note: "" };

export function CashForm(p: FormProps) {
  return <Gate kind="record-cash">{(sid) => <CashFields key={sid} {...p} />}</Gate>;
}

function CashFields({ secs, today, dateNote }: FormProps) {
  const a = useEntryAction("record-cash");
  const [f, setF] = useState(() => (a.sentBody ? fromBody(CASH0, a.sentBody) : { ...CASH0, on: dateOf(today) }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.submit(() => ({ ...f, security_id: f.security_id || null }), f);
  };
  const fresh = () => a.startNew();
  const drop = () => { void a.discard(); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a cash movement">
      <RecoveryNotice a={a} />
      <fieldset disabled={a.locked} className="bare">
        <div className="grid3">
          <label className="field">Type
            <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="DEPOSIT">Deposit into my account</option><option value="WITHDRAWAL">Withdrawal from my account</option>
              <option value="FEE">Fee charged</option><option value="DIVIDEND_PAYMENT">Dividend received</option>
            </select></label>
          <label className="field">Date<input type="date" required value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} /></label>
          <label className="field">Amount (EGP)<input inputMode="decimal" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></label>
          <label className="field">Security (dividends or fees only)
            <select value={f.security_id} onChange={(e) => setF({ ...f, security_id: e.target.value })}>
              <option value="">None</option>
              {withCurrent(secs, f.security_id, "not in this report").map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select></label>
          <label className="field" style={{ gridColumn: "1 / -1" }}>Note (optional)<input value={f.note} maxLength={500} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        </div>
      </fieldset>
      {!secs.length ? (
        <p className="tiny muted" style={{ margin: 0 }}>
          {f.kind === "DIVIDEND_PAYMENT"
            ? "Dividends require a security from an issued daily report. Deposits, withdrawals and account-level fees can be recorded without a report."
            : "Deposits, withdrawals and account-level fees work without a daily report. Security-linked dividends require an issued report."}
        </p>
      ) : null}
      <DateNote text={dateNote} />
      <Actions a={a} label="Record cash movement" onNew={fresh} onDiscard={drop} />
      <Result r={a.result} />
    </form>
  );
}

const CORR0 = { corrects_event_id: "", on: "", reason: "" };

type CorrectionProps = FormProps & { ledger?: TLedger };

export function CorrectionForm(p: CorrectionProps) {
  return <Gate kind="record-correction">{(sid) => <CorrectionFields key={sid} {...p} />}</Gate>;
}

function CorrectionFields({ ledger, secs, today, dateNote }: CorrectionProps) {
  const a = useEntryAction("record-correction");
  const targets = ledger?.correctable ?? [];
  type Snap = { f: typeof CORR0; pickedLabel: string; withRepl: boolean; r: typeof TRADE0 };
  // a submission sent from an earlier mount or page: its payload gives the values, the snapshot only the target's label
  const sent = a.sentBody;
  const replOf = (b: Body) => (b.replacement && typeof b.replacement === "object" ? b.replacement : null);
  const [f, setF] = useState(() => (sent ? fromBody(CORR0, sent) : { ...CORR0, on: dateOf(today) }));
  const [pickedLabel, setPickedLabel] = useState(() => (a.restored as Partial<Snap> | undefined)?.pickedLabel ?? "");
  const [withRepl, setWithRepl] = useState(() => (sent ? replOf(sent) !== null : false));
  const [r, setR] = useState(() => (sent && replOf(sent) ? fromBody(TRADE0, replOf(sent)) : { ...TRADE0, trade_date: dateOf(today) }));
  // Only STARTING a correction needs a listed target. Once one is chosen (and especially once it has been sent) the form
  // stays, with its status and retry controls, even if a ledger refresh no longer lists that entry: a correction that
  // committed but whose response was lost removes its own target.
  const chosen = f.corrects_event_id;
  if (!targets.length && !chosen) return <p className="muted small">No recorded entries to correct yet.</p>;
  const options = chosen && !targets.some((t) => t.event_id === chosen)
    ? [...targets, { event_id: chosen, label: `${pickedLabel || chosen} (no longer listed)` }] : targets;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.submit(() => ({ ...f, replacement: withRepl ? { ...r, settlement_date: r.settlement_date || null } : null }),
      { f, pickedLabel, withRepl, r } satisfies Snap);
  };
  const fresh = () => a.startNew();
  const drop = () => { void a.discard(); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a correction">
      <RecoveryNotice a={a} />
      <fieldset disabled={a.locked} className="bare stack" style={{ gap: 10 }}>
        <label className="field">Entry to correct
          <select required value={f.corrects_event_id} onChange={(e) => {
            setF({ ...f, corrects_event_id: e.target.value });
            setPickedLabel(targets.find((t) => t.event_id === e.target.value)?.label ?? "");
          }}>
            <option value="" disabled>Choose the entry to cancel</option>
            {options.map((t) => <option key={t.event_id} value={t.event_id}>{t.label}</option>)}
          </select></label>
        <div className="grid2">
          <label className="field">Correction date<input type="date" required value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} /></label>
          <label className="field">Why (required)<input required maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></label>
        </div>
        <label className="check"><input type="checkbox" checked={withRepl} onChange={(e) => setWithRepl(e.target.checked)} />
          Also record the right trade in the same step (both are checked together and saved together, or neither is)</label>
        {withRepl ? (
          <>
            {!secs.length && !r.security_id ? (
              <p className="tiny muted" style={{ margin: 0 }}>
                Cancelling an entry works without a daily report. Recording a replacement trade requires a security from an issued daily report.
              </p>
            ) : null}
            <div className="grid3">
              <label className="field">Security
                <select required value={r.security_id} onChange={(e) => setR({ ...r, security_id: e.target.value })}>
                  <option value="" disabled>Choose the security</option>
                  {withCurrent(secs, r.security_id, "not in this report").map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select></label>
              <label className="field">Bought or sold
                <select value={r.side} onChange={(e) => setR({ ...r, side: e.target.value })}>
                  <option value="BUY">Bought (purchase)</option><option value="SELL">Sold (sale)</option>
                </select></label>
              <label className="field">Trade date<input type="date" required value={r.trade_date} onChange={(e) => setR({ ...r, trade_date: e.target.value })} /></label>
              <label className="field">Quantity (shares)<input inputMode="decimal" required value={r.quantity} onChange={(e) => setR({ ...r, quantity: e.target.value })} /></label>
              <label className="field">Price per share (EGP)<input inputMode="decimal" required value={r.price} onChange={(e) => setR({ ...r, price: e.target.value })} /></label>
              <label className="field">Fees paid (EGP)<input inputMode="decimal" value={r.fees} onChange={(e) => setR({ ...r, fees: e.target.value })} /></label>
            </div>
          </>
        ) : null}
      </fieldset>
      <DateNote text={dateNote} />
      <p className="tiny" style={{ margin: 0 }}>The original entry stays visible and is marked as cancelled. A correction that would
        leave a later sale without shares is refused; record the right trade with it instead.</p>
      <Actions a={a} label="Record correction" onNew={fresh} onDiscard={drop} />
      <Result r={a.result} />
    </form>
  );
}
