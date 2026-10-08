// Owner entry forms (record a trade, a cash movement or a correction), shared by the Portfolio page and the terminal's
// Portfolio workspace. Recording is not ordering: these only write the owner's record of something already done.
//
// Lifecycle of one entry:
// * editing  -> the owner fills the form; one submission id belongs to it.
// * sending  -> the request is in flight.
// * recorded -> saved. The form is LOCKED (values shown, inputs disabled) until "Record another entry" clears it and
//               starts a NEW submission id. Clicking again therefore cannot record a second copy by accident, and an
//               intentionally identical later trade is entered as a new entry.
// * refused  -> the server wrote nothing (validation, ledger check). The form stays editable with the same id.
// * unknown  -> the response was lost (network/server error). The submission is FROZEN: the same id and the exact payload
//               that was sent are kept (the values stay shown but locked), and "Send again" resends precisely that. If the
//               first send was saved, the server answers "already recorded". This recovery belongs to the submission, not
//               to what the screen could offer afterwards (e.g. a correction's target vanishing once it was applied).
import { useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { api, ApiError, newSubmissionId } from "./api";
import type { TLedger } from "./schemas";
import { Note } from "./ui";

export type Outcome = { ok: boolean; message: string; effect: string } | null;
export type Phase = "editing" | "sending" | "recorded" | "refused" | "unknown";
export type SecurityOption = { id: string; label: string };

type Body = Record<string, unknown>;
/** One submission as it was sent: its id and its exact payload. */
type Sent = { sid: string; body: Body };

/**
 * The submission of each kind of entry lives here, outside any component: its id, phase, result, the exact payload that was
 * sent and the form values it was sent from. A form that is unmounted and mounted again (another tab, a page that shows a
 * loading or error state, another page, a report switch) therefore comes back with the same submission: an unknown
 * outcome keeps its safe resend, and a send still in flight reports its outcome to whichever form is mounted when it
 * ends. Only "Record another entry" / "Start a new entry" replaces it. (A full browser reload starts afresh: then check
 * "Your records" before entering the same trade again.)
 */
type Entry = { sid: string; phase: Phase; result: Outcome; sent: Sent | null; snapshot: unknown };
const STORE = new Map<string, Entry>();
const LISTENERS = new Set<() => void>();
const blankEntry = (): Entry => ({ sid: newSubmissionId(), phase: "editing", result: null, sent: null, snapshot: undefined });
function read(kind: string): Entry {
  let e = STORE.get(kind);
  if (!e) { e = blankEntry(); STORE.set(kind, e); }
  return e;
}
function write(kind: string, patch: Partial<Entry>) {
  STORE.set(kind, { ...read(kind), ...patch });
  LISTENERS.forEach((l) => l());
}
const subscribe = (l: () => void) => { LISTENERS.add(l); return () => { LISTENERS.delete(l); }; };

/** For tests: forget every pending submission (each test starts like a freshly opened page). */
export function resetEntryStateForTests() { STORE.clear(); LISTENERS.forEach((l) => l()); }

export function useEntryAction(kind: string) {
  const qc = useQueryClient();
  const e = useSyncExternalStore(subscribe, () => read(kind));
  /** Send the form's values (``snapshot`` is the form state they came from). While the outcome is unknown this ignores the
   *  form and resends the frozen submission unchanged. Nothing is sent while a send is in flight. */
  const submit = (build: () => Body, snapshot?: unknown) => {
    const cur = read(kind);
    if (cur.phase === "sending") return;
    const resend = cur.phase === "unknown" && cur.sent !== null;
    const s: Sent = resend ? cur.sent! : { sid: cur.sid, body: build() };
    write(kind, { phase: "sending", sent: s, snapshot: resend ? cur.snapshot : snapshot });
    // the outcome is written to the store even if every form has been unmounted meanwhile
    api.action(kind, { ...s.body, submission_id: s.sid }).then((r) => {
      write(kind, { phase: r.data.ok ? "recorded" : "refused", result: r.data });
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["ledger"] });
    }, (err: unknown) => {
      write(kind, { phase: "unknown", result: { ok: false, effect: "", message: (err instanceof ApiError ? err.message : String(err))
        + " The outcome is unknown: send again to check. The same submission is used, so it cannot be recorded twice." } });
    });
  };
  const startNew = () => { STORE.set(kind, blankEntry()); LISTENERS.forEach((l) => l()); };
  /** True while the values belong to a submission that was sent (or is being sent): shown, but not editable. */
  const locked = e.phase === "sending" || e.phase === "recorded" || e.phase === "unknown";
  /** The form values of the current submission, when it was sent from a form that has since been unmounted. */
  const restored = e.phase === "editing" ? undefined : e.snapshot;
  return { submit, phase: e.phase, result: e.result, startNew, sid: e.sid, locked, restored };
}

function Result({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div role="status" aria-live="polite">
      <Note tone={r.ok ? "good" : "bad"}>{r.message}{r.effect ? <><br /><span className="small">{r.effect}</span></> : null}</Note>
    </div>
  );
}

function Actions({ phase, label, onNew }: { phase: Phase; label: string; onNew: () => void }) {
  if (phase === "recorded") {
    return <div><button className="btn" type="button" onClick={onNew}>Record another entry</button></div>;
  }
  return (
    <div className="row">
      <button className="btn primary" type="submit" disabled={phase === "sending"}>
        {phase === "sending" ? "Recording…" : phase === "unknown" ? "Send again (safe)" : label}
      </button>
      {phase === "refused" || phase === "unknown"
        ? <button className="btn" type="button" onClick={onNew}>Start a new entry</button> : null}
    </div>
  );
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

export function TradeForm({ secs, today, dateNote }: { secs: SecurityOption[]; today: DefaultDate; dateNote?: string }) {
  const a = useEntryAction("record-fill");
  // No default security: recording against the wrong one is worse than one more click.
  const [f, setF] = useState(() => (a.restored as typeof TRADE0 | undefined) ?? { ...TRADE0, trade_date: dateOf(today) });
  if (!secs.length) return <p className="muted small">No securities in this report to record against.</p>;
  const submit = (e: FormEvent) => { e.preventDefault(); a.submit(() => ({ ...f, settlement_date: f.settlement_date || null }), f); };
  const fresh = () => { a.startNew(); setF({ ...TRADE0, trade_date: dateOf(today) }); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a trade">
      <fieldset disabled={a.locked} className="bare stack" style={{ gap: 10 }}>
        <div className="grid3">
          <label className="field">Security
            <select required value={f.security_id} onChange={(e) => setF({ ...f, security_id: e.target.value })}>
              <option value="" disabled>Choose the security</option>
              {secs.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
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
      <Actions phase={a.phase} label="Record this trade" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}

const CASH0 = { kind: "DEPOSIT", on: "", amount: "", security_id: "", note: "" };

export function CashForm({ secs, today, dateNote }: { secs: SecurityOption[]; today: DefaultDate; dateNote?: string }) {
  const a = useEntryAction("record-cash");
  const [f, setF] = useState(() => (a.restored as typeof CASH0 | undefined) ?? { ...CASH0, on: dateOf(today) });
  const submit = (e: FormEvent) => { e.preventDefault(); a.submit(() => ({ ...f, security_id: f.security_id || null }), f); };
  const fresh = () => { a.startNew(); setF({ ...CASH0, on: dateOf(today) }); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a cash movement">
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
              <option value="">None</option>{secs.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select></label>
          <label className="field" style={{ gridColumn: "1 / -1" }}>Note (optional)<input value={f.note} maxLength={500} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
        </div>
      </fieldset>
      <DateNote text={dateNote} />
      <Actions phase={a.phase} label="Record cash movement" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}

const CORR0 = { corrects_event_id: "", on: "", reason: "" };

export function CorrectionForm({ ledger, secs, today, dateNote }: {
  ledger?: TLedger; secs: SecurityOption[]; today: DefaultDate; dateNote?: string;
}) {
  const a = useEntryAction("record-correction");
  const targets = ledger?.correctable ?? [];
  type Snap = { f: typeof CORR0; pickedLabel: string; withRepl: boolean; r: typeof TRADE0 };
  const back = a.restored as Snap | undefined;              // the values of a submission sent from an earlier mount
  const [f, setF] = useState(() => back?.f ?? { ...CORR0, on: dateOf(today) });
  const [pickedLabel, setPickedLabel] = useState(() => back?.pickedLabel ?? "");
  const [withRepl, setWithRepl] = useState(() => back?.withRepl ?? false);
  const [r, setR] = useState(() => back?.r ?? { ...TRADE0, trade_date: dateOf(today) });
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
  const fresh = () => {
    const d = dateOf(today);
    a.startNew(); setF({ ...CORR0, on: d }); setPickedLabel(""); setWithRepl(false); setR({ ...TRADE0, trade_date: d });
  };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a correction">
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
                {secs.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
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
      <Actions phase={a.phase} label="Record correction" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}
