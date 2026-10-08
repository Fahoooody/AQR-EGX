// Owner entry forms (record a trade, a cash movement or a correction), shared by the Portfolio page and the terminal's
// Portfolio workspace. Recording is not ordering: these only write the owner's record of something already done.
//
// Lifecycle of one entry:
// * editing  -> the owner fills the form; one submission id belongs to it.
// * sending  -> the request is in flight. Before the FIRST send, the submission (id, kind, exact payload and the form values)
//               is kept in this browser's journal for the production home (pendingJournal.ts). If it cannot be kept, it is
//               not sent: a lost response could then not be finished safely after a reload.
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
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { api, ApiError, newSubmissionId } from "./api";
import { addPending, clearUnreadable, type EntryKind, loadJournal, type PendingEntry, removePending, type Scope } from "./pendingJournal";
import type { TLedger } from "./schemas";
import { Note } from "./ui";

/** What both portfolio views say about interrupted entries: exactly the recovery that is implemented and tested. */
export const RECOVERY_NOTE = "If a submit is interrupted (a lost connection, or the page closed or reloaded), this browser "
  + "keeps the entry and its submission until you send it again, so it is recorded at most once. That copy is kept only in "
  + "this browser, for this data folder, at this address; a private window, or clearing this site's data, loses it.";
export type Outcome = { ok: boolean; message: string; effect: string } | null;
export type Phase = "editing" | "sending" | "recorded" | "refused" | "unknown";
export type SecurityOption = { id: string; label: string };

type Body = Record<string, unknown>;
/** One submission as it was sent: its id and its exact payload. */
type Sent = { sid: string; body: Body };

/**
 * The submission of each kind of entry, per production home, lives here outside any component (its id, phase, result, the
 * exact payload that was sent and the form values it came from), so a form that is unmounted and mounted again comes back
 * with the same submission. What survives a reload is the browser's journal; this page reads it once per home.
 */
type Entry = { sid: string; phase: Phase; result: Outcome; sent: Sent | null; snapshot: unknown };
type JournalState = { status: "ok" | "unavailable"; unreadable: number };
const STORE = new Map<string, Entry>();
const JOURNAL = new Map<string, JournalState>();
/** Submissions the server has answered for in this page (they may still be listed if removing them from storage failed). */
const ANSWERED = new Set<string>();
const LISTENERS = new Set<() => void>();
const NO_ENTRY: Entry = { sid: "", phase: "editing", result: null, sent: null, snapshot: undefined };
const NO_JOURNAL: JournalState = { status: "ok", unreadable: 0 };
const key = (s: Scope, kind: string) => `${s.homeId}|${kind}`;
const notify = () => LISTENERS.forEach((l) => l());
const blankEntry = (): Entry => ({ sid: newSubmissionId(), phase: "editing", result: null, sent: null, snapshot: undefined });

const RESTORED = "This entry was being sent when the page was closed or reloaded, so its outcome is not known. Send it again "
  + "(safe): the same submission is used, so it is recorded at most once.";
const OTHER_WINDOW = "Not sent: another window of this program has an entry of this kind whose outcome is unknown. It is shown "
  + "here; send it again (safe) to finish it before starting another. Nothing new was recorded.";
const NOT_KEPT: Record<"unavailable" | "unreadable" | "too_large", string> = {
  unavailable: "Not sent: this browser could not keep a recovery copy of the entry (site storage is blocked or full), so a "
    + "lost response could not be finished safely after a reload. Nothing was recorded. Allow site data for this address, "
    + "or use another browser.",
  unreadable: "Not sent: recovery data kept by this browser could not be read (see the notice above). Nothing was recorded.",
  too_large: "Not sent: this entry could not be kept as a recovery copy (it is too large; shorten the note). Nothing was recorded.",
};
/** Rejections that happen before the entry code runs: the request that got them wrote nothing. */
const BEFORE_ENTRY_CODE = new Set([400, 403, 413, 415, 422]);

function pending(p: PendingEntry, message: string): Entry {
  return { sid: p.sid, phase: "unknown", sent: { sid: p.sid, body: p.body }, snapshot: p.snapshot,
    result: { ok: false, effect: "", message } };
}
function hydrate(scope: Scope): JournalState {
  let j = JOURNAL.get(scope.homeId);
  if (j) return j;
  const loaded = loadJournal(scope);
  j = loaded.status === "ok" ? { status: "ok", unreadable: loaded.unreadable } : { status: "unavailable", unreadable: 0 };
  JOURNAL.set(scope.homeId, j);
  if (loaded.status === "ok") for (const p of loaded.entries) STORE.set(key(scope, p.kind), pending(p, RESTORED));
  return j;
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
  const journal = useSyncExternalStore(subscribe, () => (scope ? hydrate(scope) : NO_JOURNAL));
  /** Send the form's values (``snapshot`` is the form state they came from). While the outcome is unknown this ignores the
   *  form and resends the frozen submission unchanged. Returns another window's unresolved entry of this kind when that
   *  one is shown instead (nothing is sent then), so the form can show its values. */
  const submit = (build: () => Body, snapshot?: unknown): PendingEntry | undefined => {
    if (!scope) return undefined;
    const cur = read(scope, kind);
    if (cur.phase === "sending") return undefined;
    const resend = cur.phase === "unknown" && cur.sent !== null;
    const s: Sent = resend ? cur.sent! : { sid: cur.sid, body: build() };
    const snap = resend ? cur.snapshot : snapshot;
    if (!resend) {
      if (journal.status === "unavailable") { write(scope, kind, { result: { ok: false, effect: "", message: NOT_KEPT.unavailable } }); return undefined; }
      ANSWERED.delete(s.sid);
      const kept = addPending(scope, { kind, sid: s.sid, body: s.body, snapshot: snap }, ANSWERED);
      if (!kept.ok) {
        if (kept.reason === "other_pending") {
          STORE.set(key(scope, kind), pending(kept.other, OTHER_WINDOW));
          notify();
          return kept.other;
        }
        write(scope, kind, { result: { ok: false, effect: "", message: NOT_KEPT[kept.reason] } });
        return undefined;
      }
    }
    write(scope, kind, { phase: "sending", sent: s, snapshot: snap });
    const settled = () => { ANSWERED.add(s.sid); removePending(scope, s.sid); };
    // the outcome is written to the store even if every form has been unmounted meanwhile
    api.action(kind, { ...s.body, submission_id: s.sid }, scope.homeId).then((r) => {
      settled();                                     // the entry code answered for this submission: recorded or refused
      write(scope, kind, { phase: r.data.ok ? "recorded" : "refused", result: r.data });
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["ledger"] });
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
    return undefined;
  };
  /** A new entry with a new submission id; never while the current one is unresolved or in flight. */
  const startNew = () => {
    if (!scope || e.phase === "unknown" || e.phase === "sending") return;
    STORE.set(key(scope, kind), blankEntry()); notify();
  };
  /** The owner confirmed (after checking their records) that the unresolved entry is to be dropped. */
  const discard = (): boolean => {
    if (!scope || e.phase !== "unknown") return false;
    if (!removePending(scope, e.sid)) {
      write(scope, kind, { result: { ok: false, effect: "", message: "It could not be discarded: this browser's site storage "
        + "is not available. It is still unresolved." } });
      return false;
    }
    STORE.set(key(scope, kind), blankEntry()); notify();
    return true;
  };
  const clearUnreadableData = () => {
    if (!scope) return;
    if (clearUnreadable(scope)) { JOURNAL.set(scope.homeId, { status: "ok", unreadable: 0 }); notify(); }
  };
  /** True while the values belong to a submission that was sent (or is being sent): shown, but not editable. */
  const locked = e.phase === "sending" || e.phase === "recorded" || e.phase === "unknown";
  /** The payload of the current submission once it was sent: a form mounted afterwards (or after a reload) shows exactly
   *  these values, so what is shown is what "Send again" sends. */
  const sentBody = e.phase === "editing" ? undefined : e.sent?.body;
  /** The form state it was sent from (used only for what the payload does not carry, such as a correction target's label). */
  const restored = e.phase === "editing" ? undefined : e.snapshot;
  /** New entries are paused while the browser cannot keep a recovery copy or holds unreadable recovery data. */
  const paused = journal.status === "unavailable" || journal.unreadable > 0;
  return { submit, phase: e.phase, result: e.result, startNew, discard, sid: e.sid, locked, sentBody, restored, journal, paused,
    clearUnreadable: clearUnreadableData };
}

type Action = ReturnType<typeof useEntryAction>;

/** Forms wait for the session, which names the production home their recovery copies belong to. */
function Gate({ children }: { children: () => React.ReactNode }) {
  const { scope, error, loaded } = useEntryScope();
  if (scope) return <>{children()}</>;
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
      <Note tone="warn">This browser cannot keep a recovery copy of an entry here (site storage is blocked or unavailable), so
        entries are not sent from this page: after a lost response and a reload, the entry could not be finished safely.
        Allow site data for this address, or use another browser.</Note>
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
      <button className="btn primary" type="submit" disabled={phase === "sending" || (phase !== "unknown" && a.paused)}>
        {phase === "sending" ? "Recording…" : phase === "unknown" ? "Send again (safe)" : label}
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
  return <Gate>{() => <TradeFields {...p} />}</Gate>;
}

function TradeFields({ secs, today, dateNote }: FormProps) {
  const a = useEntryAction("record-fill");
  // No default security: recording against the wrong one is worse than one more click.
  const [f, setF] = useState(() => (a.sentBody ? fromBody(TRADE0, a.sentBody) : { ...TRADE0, trade_date: dateOf(today) }));
  if (!secs.length && a.phase === "editing") return <p className="muted small">No securities in this report to record against.</p>;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const other = a.submit(() => ({ ...f, settlement_date: f.settlement_date || null }), f);
    if (other) setF(fromBody(TRADE0, other.body));
  };
  const fresh = () => { a.startNew(); setF({ ...TRADE0, trade_date: dateOf(today) }); };
  const drop = () => { if (a.discard()) setF({ ...TRADE0, trade_date: dateOf(today) }); };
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
  return <Gate>{() => <CashFields {...p} />}</Gate>;
}

function CashFields({ secs, today, dateNote }: FormProps) {
  const a = useEntryAction("record-cash");
  const [f, setF] = useState(() => (a.sentBody ? fromBody(CASH0, a.sentBody) : { ...CASH0, on: dateOf(today) }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const other = a.submit(() => ({ ...f, security_id: f.security_id || null }), f);
    if (other) setF(fromBody(CASH0, other.body));
  };
  const fresh = () => { a.startNew(); setF({ ...CASH0, on: dateOf(today) }); };
  const drop = () => { if (a.discard()) setF({ ...CASH0, on: dateOf(today) }); };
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
      <DateNote text={dateNote} />
      <Actions a={a} label="Record cash movement" onNew={fresh} onDiscard={drop} />
      <Result r={a.result} />
    </form>
  );
}

const CORR0 = { corrects_event_id: "", on: "", reason: "" };

type CorrectionProps = FormProps & { ledger?: TLedger };

export function CorrectionForm(p: CorrectionProps) {
  return <Gate>{() => <CorrectionFields {...p} />}</Gate>;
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
  const adopt = (p: PendingEntry) => {
    const repl = replOf(p.body);
    setF(fromBody(CORR0, p.body)); setPickedLabel((p.snapshot as Partial<Snap> | undefined)?.pickedLabel ?? "");
    setWithRepl(repl !== null); setR(repl ? fromBody(TRADE0, repl) : { ...TRADE0, trade_date: dateOf(today) });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const other = a.submit(() => ({ ...f, replacement: withRepl ? { ...r, settlement_date: r.settlement_date || null } : null }),
      { f, pickedLabel, withRepl, r } satisfies Snap);
    if (other) adopt(other);
  };
  const reset = () => {
    const d = dateOf(today);
    setF({ ...CORR0, on: d }); setPickedLabel(""); setWithRepl(false); setR({ ...TRADE0, trade_date: d });
  };
  const fresh = () => { a.startNew(); reset(); };
  const drop = () => { if (a.discard()) reset(); };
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
