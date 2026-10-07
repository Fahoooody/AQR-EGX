import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";
import type { PageProps } from "../App";
import { api, ApiError, newSubmissionId } from "../api";
import { DatedLine } from "../charts";
import { day, money, num, qty, UNAVAILABLE } from "../lib";
import type { TLedger } from "../schemas";
import { type Column, ContextLine, Empty, ErrorBox, Loading, Note, PriceStatus, Section, Table, Tile } from "../ui";

type FormKind = "trade" | "cash" | "correction";
type Outcome = { ok: boolean; message: string; effect: string } | null;

function useAction(kind: string) {
  const qc = useQueryClient();
  const [sid, setSid] = useState(newSubmissionId);
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.action(kind, { ...body, submission_id: sid }),
    onSuccess: (r) => {
      setResult(r.data);
      if (r.data.ok) {
        setSid(newSubmissionId());           // a later click can never record the same entry again
        void qc.invalidateQueries({ queryKey: ["ledger"] });
      }
    },
    // the same submission id is kept, so retrying after a failure stays idempotent
    onError: (e) => setResult({ ok: false, effect: "", message: e instanceof ApiError ? e.message : String(e) }),
  });
  return { m, result };
}

function Result({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div role="status" aria-live="polite">
      <Note tone={r.ok ? "good" : "bad"}>{r.message}{r.effect ? <><br /><span className="small">{r.effect}</span></> : null}</Note>
    </div>
  );
}

function TradeForm({ secs, today }: { secs: { id: string; label: string }[]; today: string }) {
  const { m, result } = useAction("record-fill");
  // No default security: recording against the wrong one is worse than one more click.
  const [f, setF] = useState({ side: "BUY", security_id: "", trade_date: today, quantity: "", price: "", fees: "0",
    settlement_date: "", note: "" });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    m.mutate({ ...f, settlement_date: f.settlement_date || null });
  };
  if (!secs.length) return <p className="muted small">No securities in this report to record against.</p>;
  return (
    <form className="stack" onSubmit={submit} style={{ gap: 10 }}>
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
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Recording…" : "Record this trade"}</button></div>
      <Result r={result} />
    </form>
  );
}

function CashForm({ secs, today }: { secs: { id: string; label: string }[]; today: string }) {
  const { m, result } = useAction("record-cash");
  const [f, setF] = useState({ kind: "DEPOSIT", on: today, amount: "", security_id: "", note: "" });
  return (
    <form className="stack" style={{ gap: 10 }} onSubmit={(e) => { e.preventDefault(); m.mutate({ ...f, security_id: f.security_id || null }); }}>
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
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Recording…" : "Record cash movement"}</button></div>
      <Result r={result} />
    </form>
  );
}

function CorrectionForm({ ledger, today }: { ledger?: TLedger; today: string }) {
  const { m, result } = useAction("record-correction");
  const targets = ledger?.correctable ?? [];
  const [f, setF] = useState({ corrects_event_id: "", on: today, reason: "" });
  const target = f.corrects_event_id;                  // chosen explicitly: a correction cannot itself be corrected
  if (!targets.length) return <p className="muted small">No recorded entries to correct yet.</p>;
  return (
    <form className="stack" style={{ gap: 10 }} onSubmit={(e) => { e.preventDefault(); m.mutate({ ...f, corrects_event_id: target }); }}>
      <label className="field">Entry to correct
        <select required value={target} onChange={(e) => setF({ ...f, corrects_event_id: e.target.value })}>
          <option value="" disabled>Choose the entry to cancel</option>
          {targets.map((t) => <option key={t.event_id} value={t.event_id}>{t.label}</option>)}
        </select></label>
      <div className="grid2">
        <label className="field">Correction date<input type="date" required value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} /></label>
        <label className="field">Why (required)<input required maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} /></label>
      </div>
      <p className="tiny" style={{ margin: 0 }}>The original entry stays visible and is marked as cancelled. Record the right entry separately.</p>
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Recording…" : "Record correction"}</button></div>
      <Result r={result} />
    </form>
  );
}

export function PortfolioPage({ rid, report, theme }: PageProps) {
  const pf = useQuery({ queryKey: ["portfolio", rid], queryFn: () => api.portfolio(rid) });
  const secs = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid) });
  const ledger = useQuery({ queryKey: ["ledger"], queryFn: api.ledger });
  const equity = useQuery({ queryKey: ["equity"], queryFn: api.equity });
  const profiles = useQuery({ queryKey: ["profiles", rid], queryFn: () => api.riskProfiles(rid) });
  const [tab, setTab] = useState<FormKind>("trade");
  const [typeFilter, setTypeFilter] = useState("");
  const options = useMemo(() => (secs.data?.data.securities ?? []).map((c) => ({ id: c.security_id, label: `${c.ticker} · ${c.display_name}` })), [secs.data]);
  const eqPoints = useMemo(() => (equity.data?.data ?? []).map((p) => ({ date: p.session, value: p.equity })), [equity.data]);
  if (pf.isLoading) return <Loading what="Loading the portfolio" />;
  if (pf.error || !pf.data) return <ErrorBox error={pf.error} />;
  const d = pf.data.data;
  const today = report.as_of_session;
  const allRows = ledger.data?.data.rows ?? [];
  const rows = allRows.filter((r) => !typeFilter || r.type === typeFilter);
  type LRow = (typeof allRows)[number];
  const ledgerCols: Column<LRow>[] = [
    { key: "date", label: "Date", render: (r) => day(r.date) },
    { key: "what", label: "What happened", render: (r) => r.what },
    { key: "amount", label: "Amount (EGP)", num: true, render: (r) => (r.amount === null ? "" : num(r.amount)) },
    { key: "fees", label: "Fees (EGP)", num: true, render: (r) => num(r.fees), hidePhone: true },
    { key: "status", label: "Status", render: (r) => r.status || "" },
    { key: "note", label: "Note", render: (r) => r.note, hidePhone: true },
  ];
  return (
    <div className="stack">
      <header>
        <h1>Portfolio</h1>
        <p className="muted" style={{ margin: 0 }}>Your holdings and cash as recorded in the report for <strong>{day(report.as_of_session)}</strong>.</p>
        <ContextLine meta={pf.data.meta} />
      </header>
      <Note tone="info" icon="wallet">
        EGX Quant Lab never places orders. You buy and sell at your broker, then record what happened here so these figures
        stay right. {d.entries_note}
      </Note>
      <div className="tiles">
        <Tile label="Total value" value={money(d.book.equity)} help="Cash plus holdings at the report's prices." />
        <Tile label="Available cash" value={money(d.book.available_cash)} help="Settled cash not reserved for pending trades." />
        <Tile label="Holdings value" value={money(d.book.holdings_value)} />
        <Tile label="Settled cash" value={money(d.book.cash_settled)} />
        <Tile label="Waiting to settle" value={money(d.book.pending_net)} help="Trades recorded but not yet settled." />
        <Tile label="Dividends due" value={money(d.book.receivables)} help="Announced but not yet received." />
        <Tile label="Realised gains or losses" value={money(d.book.realized_pnl)} help="From completed sales." />
        <Tile label="Fees paid" value={money(d.book.fees_total)} help="Fees you recorded." />
      </div>
      {d.book.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>)}

      <Section title="Holdings" id="pf-hold">
        {!d.positions.length ? <Empty title="No holdings recorded" icon="wallet">Record a purchase below. It appears here after the next daily report.</Empty> : (
          <Table rowKey={(p) => p.security_id} rows={d.positions} columns={[
            { key: "t", label: "Security", render: (p) => <><strong>{p.ticker}</strong> · {p.display_name}</> },
            { key: "s", label: "Shares", num: true, render: (p) => qty(p.shares) },
            { key: "p", label: "Last price (EGP)", num: true, render: (p) => (p.last_price === null ? UNAVAILABLE : num(p.last_price)) },
            { key: "d", label: "Price date", render: (p) => day(p.price_session), hidePhone: true },
            { key: "st", label: "Price status", render: (p) => <PriceStatus status={p.price_status} /> },
          ]} />
        )}
      </Section>

      <Section title="Suggested changes" id="pf-prop">
        {!d.proposal.length ? <p className="muted small">No suggested changes in this report.</p> : (
          <>
            <Note tone="order"><strong>Suggestions only, not executed.</strong> They follow the risk profile's limits. You decide, and you place any order yourself at your broker.</Note>
            <Table rowKey={(p) => p.security_id} rows={d.proposal} columns={[
              { key: "t", label: "Security", render: (p) => p.ticker },
              { key: "c", label: "Shares now", num: true, render: (p) => qty(p.current_qty) },
              { key: "g", label: "Suggested shares", num: true, render: (p) => qty(p.target_qty) },
              { key: "e", label: "Estimated price", num: true, render: (p) => num(p.est_price), hidePhone: true },
              { key: "f", label: "Estimated fees", num: true, render: (p) => num(p.est_cost), hidePhone: true },
              { key: "r", label: "Why", render: (p) => p.reason },
            ]} />
            <p className="tiny">{d.cost_model_label} Estimated fees use that model only.</p>
            {d.constraints.length ? <details><summary>Limits applied to these suggestions</summary><div className="inner"><ul className="points">{d.constraints.map((x) => <li key={x}>{x}</li>)}</ul></div></details> : null}
          </>
        )}
      </Section>

      <Section title="Record a transaction you already made" id="pf-forms">
        <div className="card stack">
          <Note tone="order"><strong>Recording is not ordering.</strong> These forms only write your own record of something you already did at your broker. A retry after a failed or interrupted submit never records twice. Mistakes are fixed with a correction; nothing is overwritten.</Note>
          <div className="seg" role="group" aria-label="Kind of record">
            {(["trade", "cash", "correction"] as FormKind[]).map((t) => (
              <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}>
                {t === "trade" ? "Purchase or sale" : t === "cash" ? "Cash" : "Correct an entry"}
              </button>
            ))}
          </div>
          {tab === "trade" ? <TradeForm secs={options} today={today} /> : null}
          {tab === "cash" ? <CashForm secs={options} today={today} /> : null}
          {tab === "correction" ? <CorrectionForm ledger={ledger.data?.data} today={today} /> : null}
        </div>
      </Section>

      <Section title="History" id="pf-hist">
        {eqPoints.length >= 2 ? (
          <>
            <h3>Total value in each stored report</h3>
            <DatedLine points={eqPoints} theme={theme} label="Total value per stored report" valueLabel="Total value (EGP)" />
          </>
        ) : null}
        {ledger.isLoading ? <Loading what="Loading your records" /> : ledger.error ? <ErrorBox error={ledger.error} /> : (
          <>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
              <p className="small muted" style={{ margin: 0 }}>{rows.length} of {allRows.length} recorded entries, newest first. Corrected entries stay visible and are marked.</p>
              <label className="field">Show only
                <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
                  <option value="">All types</option>
                  {[...new Set(allRows.map((r) => r.type))].sort().map((t) => <option key={t} value={t}>{t.replace(/_/g, " ").toLowerCase()}</option>)}
                </select></label>
            </div>
            {ledger.data ? <ContextLine meta={ledger.data.meta} /> : null}
            <Table rowKey={(r) => r.event_id} rows={rows} columns={ledgerCols} empty="No transactions recorded yet." />
          </>
        )}
      </Section>

      <details>
        <summary>Practice portfolio (simulation, not your money)</summary>
        <div className="inner">
          {d.practice ? (
            <p className="small">Simulated trades only, kept apart from your real records. Total value {money(d.practice.equity as string)}; settled cash {money(d.practice.cash_settled as string)}; {String(d.practice.events ?? 0)} simulated events.</p>
          ) : <p className="small muted">No practice portfolio in this report (it runs only for an approved strategy).</p>}
        </div>
      </details>

      <details>
        <summary>Risk profiles (read-only)</summary>
        <div className="inner stack" style={{ gap: 8 }}>
          {profiles.data ? (
            <>
              <p className="small">This report used the <strong>{report.profile_label ?? report.profile_id}</strong> profile (version {report.profile_version ?? UNAVAILABLE}). A profile changes limits, suggested sizes and which buys are allowed; it never changes prices, forecasts or recorded facts.</p>
              <Note tone="neutral">{profiles.data.data.change_note}</Note>
              <Table rowKey={(p) => `${p.profile_id}@${p.version}`} rows={profiles.data.data.profiles} columns={[
                { key: "l", label: "Profile", render: (p) => `${p.label} (v${p.version})` },
                { key: "m", label: "Max holdings", num: true, render: (p) => String(p.max_positions) },
                { key: "w", label: "Max share per company", num: true, render: (p) => p.max_weight_per_name },
                { key: "c", label: "Cash kept aside", num: true, render: (p) => p.cash_reserve_pct },
                { key: "d", label: "Max days to sell", num: true, render: (p) => p.max_days_to_exit, hidePhone: true },
                { key: "t", label: "Minimum track record", render: (p) => p.min_forecast_confidence, hidePhone: true },
                { key: "b", label: "New buys", render: (p) => (p.allow_new_buys ? "Allowed" : "Not allowed") },
              ]} />
            </>
          ) : <Loading />}
        </div>
      </details>
    </div>
  );
}
