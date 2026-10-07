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
// * unknown  -> the response was lost (network/server error). The same id is kept, so "Send again" is safe: if the first
//               send was saved, the server answers "already recorded"; if the values were changed meanwhile, it refuses.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, ApiError, newSubmissionId } from "./api";
import type { TLedger } from "./schemas";
import { Note } from "./ui";

export type Outcome = { ok: boolean; message: string; effect: string } | null;
export type Phase = "editing" | "sending" | "recorded" | "refused" | "unknown";
export type SecurityOption = { id: string; label: string };

export function useEntryAction(kind: string) {
  const qc = useQueryClient();
  const [sid, setSid] = useState(newSubmissionId);
  const [phase, setPhase] = useState<Phase>("editing");
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.action(kind, { ...body, submission_id: sid }),
    onMutate: () => setPhase("sending"),
    onSuccess: (r) => {
      setResult(r.data);
      setPhase(r.data.ok ? "recorded" : "refused");
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["ledger"] });
    },
    onError: (e) => {
      setResult({ ok: false, effect: "", message: (e instanceof ApiError ? e.message : String(e))
        + " The outcome is unknown: send again to check. The same submission is used, so it cannot be recorded twice." });
      setPhase("unknown");
    },
  });
  const startNew = () => { setSid(newSubmissionId()); setResult(null); setPhase("editing"); };
  return { submit: m.mutate, phase, result, startNew, sid };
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

export function TradeForm({ secs, today }: { secs: SecurityOption[]; today: string }) {
  const a = useEntryAction("record-fill");
  // No default security: recording against the wrong one is worse than one more click.
  const [f, setF] = useState({ ...TRADE0, trade_date: today });
  if (!secs.length) return <p className="muted small">No securities in this report to record against.</p>;
  const submit = (e: FormEvent) => { e.preventDefault(); a.submit({ ...f, settlement_date: f.settlement_date || null }); };
  const fresh = () => { a.startNew(); setF({ ...TRADE0, trade_date: today }); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a trade">
      <fieldset disabled={a.phase === "recorded" || a.phase === "sending"} className="bare stack" style={{ gap: 10 }}>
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
      <Actions phase={a.phase} label="Record this trade" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}

const CASH0 = { kind: "DEPOSIT", on: "", amount: "", security_id: "", note: "" };

export function CashForm({ secs, today }: { secs: SecurityOption[]; today: string }) {
  const a = useEntryAction("record-cash");
  const [f, setF] = useState({ ...CASH0, on: today });
  const submit = (e: FormEvent) => { e.preventDefault(); a.submit({ ...f, security_id: f.security_id || null }); };
  const fresh = () => { a.startNew(); setF({ ...CASH0, on: today }); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a cash movement">
      <fieldset disabled={a.phase === "recorded" || a.phase === "sending"} className="bare">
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
      <Actions phase={a.phase} label="Record cash movement" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}

const CORR0 = { corrects_event_id: "", on: "", reason: "" };

export function CorrectionForm({ ledger, secs, today }: { ledger?: TLedger; secs: SecurityOption[]; today: string }) {
  const a = useEntryAction("record-correction");
  const targets = ledger?.correctable ?? [];
  const [f, setF] = useState({ ...CORR0, on: today });
  const [withRepl, setWithRepl] = useState(false);
  const [r, setR] = useState({ ...TRADE0, trade_date: today });
  if (!targets.length && a.phase !== "recorded") return <p className="muted small">No recorded entries to correct yet.</p>;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    a.submit({ ...f, replacement: withRepl ? { ...r, settlement_date: r.settlement_date || null } : null });
  };
  const fresh = () => { a.startNew(); setF({ ...CORR0, on: today }); setWithRepl(false); setR({ ...TRADE0, trade_date: today }); };
  return (
    <form className="stack entry-form" onSubmit={submit} style={{ gap: 10 }} aria-label="Record a correction">
      <fieldset disabled={a.phase === "recorded" || a.phase === "sending"} className="bare stack" style={{ gap: 10 }}>
        <label className="field">Entry to correct
          <select required value={f.corrects_event_id} onChange={(e) => setF({ ...f, corrects_event_id: e.target.value })}>
            <option value="" disabled>Choose the entry to cancel</option>
            {targets.map((t) => <option key={t.event_id} value={t.event_id}>{t.label}</option>)}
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
      <p className="tiny" style={{ margin: 0 }}>The original entry stays visible and is marked as cancelled. A correction that would
        leave a later sale without shares is refused; record the right trade with it instead.</p>
      <Actions phase={a.phase} label="Record correction" onNew={fresh} />
      <Result r={a.result} />
    </form>
  );
}
