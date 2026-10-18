// Portfolio panels. Two different records are kept apart on purpose:
//  * the report snapshot (Holdings, Suggested changes): what one issued daily report stored about the owner's book, and
//  * the owner's live records (Ledger, Record an entry, Value history): what the owner has recorded as of now.
// Suggestions are never executed and the interface never places an order; entries only write the owner's own record.
// Nothing here computes a financial number: every figure is shown as the service stored it, and a missing one reads
// "Not available" (never 0).
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { DatedLine } from "../../charts";
import { DEMO_DATE_NOTE, defaultEntryDate } from "../../dates";
import { CashForm, CorrectionForm, RECOVERY_NOTE, TradeForm } from "../../entryForms";
import { day, FUNDING_LABEL, money, num, qty } from "../../lib";
import type { TLedger, TPortfolio } from "../../schemas";
import { ArabicName, Note } from "../../ui";
import { useReportSecurities, useSelect, useSelection, useTerm } from "../context";
import { Chip, type Col, DTable, Dot, MetaChip, Metrics, Pane, TEmpty, TError, TLoading } from "../kit";

type Pos = TPortfolio["positions"][number];
type Prop = TPortfolio["proposal"][number];
type LRow = TLedger["rows"][number];

const PRICE: Record<Pos["price_status"], { tone: "good" | "warn" | "none"; word: string }> = {
  CURRENT: { tone: "good", word: "Current price" }, STALE: { tone: "warn", word: "Old price" }, NONE: { tone: "none", word: "No price" },
};

/** The report's stored book (shared by the Holdings and Suggested-changes panels; same cache key as the simple page). */
function usePortfolio() {
  const { rid } = useTerm();
  return useQuery({ queryKey: ["portfolio", rid], queryFn: () => api.portfolio(rid!), enabled: !!rid });
}

/** The owner's recorded entries as they are now (shared by the Ledger and Record-an-entry panels). */
function useLedger() {
  return useQuery({ queryKey: ["ledger"], queryFn: api.ledger });
}

const NO_REPORT = "No daily report yet";

// ------------------------------------------------------------------------------------------------ holdings
export function HoldingsPanel() {
  const { rid, openPanel } = useTerm();
  const q = usePortfolio();
  const secs = useReportSecurities();
  const sel = useSelection();
  const select = useSelect();
  const arabic = useMemo(
    () => new Map((secs.data?.data.securities ?? []).map((c): [string, string | null] => [c.security_id, c.name_ar])),
    [secs.data],
  );
  if (!rid) {
    return (
      <TEmpty title={NO_REPORT}>
        Holdings and valuations are shown as recorded in an issued daily report (<code>REPORT_SNAPSHOT</code>). Your live recorded
        entries and cash movements remain available without a report.
        <div className="t-row" style={{ justifyContent: "center", marginTop: 8 }}>
          <button type="button" className="t-iconbtn outline" onClick={() => openPanel("ledger")}>Your records</button>
          <button type="button" className="t-iconbtn outline" onClick={() => openPanel("entry")}>Record cash / entry</button>
        </div>
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading the report's holdings" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  const b = d.book;
  const asOf = meta.report?.as_of_session;
  const cols: Col<Pos>[] = [
    { key: "t", label: "Ticker", cls: "tk", render: (p) => p.ticker },
    {
      key: "n", label: "Company",
      render: (p) => {
        const ar = arabic.get(p.security_id);
        return (
          <>
            <span style={{ display: "inline-block", maxWidth: 190, overflow: "hidden", textOverflow: "ellipsis", verticalAlign: "bottom" }}>
              {p.display_name}
            </span>
            {ar && ar !== p.display_name ? <> <ArabicName text={ar} /></> : null}
          </>
        );
      },
    },
    { key: "s", label: "Shares", num: true, render: (p) => qty(p.shares) },
    { key: "p", label: "Last price (EGP)", num: true, render: (p) => num(p.last_price) },
    { key: "d", label: "Price session", cls: "dim", render: (p) => day(p.price_session) },
    { key: "st", label: "Price status", render: (p) => <><Dot tone={PRICE[p.price_status].tone} />{PRICE[p.price_status].word}</> },
  ];
  return (
    <Pane label="Holdings in this report"
      ctx={<><MetaChip meta={meta} /><span>{d.positions.length} {d.positions.length === 1 ? "holding" : "holdings"}</span></>}>
      <Metrics items={[
        { label: "Total value", value: money(b.equity) },
        { label: "Available cash", value: money(b.available_cash) },
        { label: "Holdings value", value: money(b.holdings_value) },
        { label: "Waiting to settle", value: money(b.pending_net) },
        { label: "Fees paid", value: money(b.fees_total) },
        { label: "Settled cash", value: money(b.cash_settled) },
        { label: "Dividends due", value: money(b.receivables) },
        { label: "Realised gains or losses", value: money(b.realized_pnl) },
      ]} />
      {b.warnings.length ? (
        <div className="stack" style={{ gap: 4, marginBottom: 6 }}>
          {b.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>)}
        </div>
      ) : null}
      <h4>Holdings</h4>
      <DTable label="Holdings in this report" cols={cols} rows={d.positions} rowKey={(p) => p.security_id}
        selected={sel?.kind === "REPORT_SNAPSHOT" ? sel.id : undefined} onRow={(p) => select("REPORT_SNAPSHOT", p.security_id)}
        empty="No holdings are recorded in this report. A purchase you record appears here after the next daily report." />
      <p className="foot">
        Report snapshot{asOf ? <> for {day(asOf)}</> : null}: your holdings and cash as stored when this report was issued, not your
        records as they are now (the Ledger panel shows those). EGX Quant Lab never places orders. {d.entries_note} Select a row to
        link the other panels to that security.
      </p>
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ suggested changes
export function ProposalPanel() {
  const { rid, openPanel, go } = useTerm();
  const q = usePortfolio();
  const sel = useSelection();
  const select = useSelect();
  if (!rid) {
    return (
      <TEmpty title={NO_REPORT}>
        Suggested changes come from an issued daily report. You can still inspect your live records, record cash movements, or open
        Research and Data.
        <div className="t-row" style={{ justifyContent: "center", marginTop: 8 }}>
          <button type="button" className="t-iconbtn outline" onClick={() => openPanel("ledger")}>Your records</button>
          <button type="button" className="t-iconbtn outline" onClick={() => openPanel("entry")}>Record cash / entry</button>
          <button type="button" className="t-iconbtn outline" onClick={() => go({ ws: "research", panel: "quant" }, true)}>Quant workbench</button>
        </div>
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading the report's suggested changes" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  const r = meta.report;
  const cols: Col<Prop>[] = [
    { key: "t", label: "Ticker", cls: "tk", render: (p) => p.ticker },
    { key: "c", label: "Shares now", num: true, render: (p) => qty(p.current_qty) },
    { key: "g", label: "Suggested shares", num: true, render: (p) => qty(p.target_qty) },
    { key: "fu", label: "Funding", render: (p) => FUNDING_LABEL[p.funding ?? ""] ?? "" },
    { key: "e", label: "Estimated price (EGP)", num: true, render: (p) => num(p.est_price) },
    { key: "f", label: "Estimated fees (EGP)", num: true, render: (p) => num(p.est_cost) },
    { key: "r", label: "Why", cls: "wrap", render: (p) => p.reason || "No reason is stored." },
  ];
  return (
    <Pane label="Suggested changes in this report"
      ctx={<><MetaChip meta={meta} />{r ? <span>Risk profile {r.profile_label ?? r.profile_id ?? "not recorded"}</span> : null}</>}>
      <Note tone="order">
        <strong>Suggestions only. Nothing is executed.</strong> No order has been placed or sent anywhere, and EGX Quant Lab never
        places orders. They follow the risk profile's limits. You decide, and you place any order yourself at your broker.
      </Note>
      <h4>Suggested changes</h4>
      <DTable label="Suggested changes in this report" cols={cols} rows={d.proposal} rowKey={(p) => p.security_id}
        selected={sel?.kind === "REPORT_SNAPSHOT" ? sel.id : undefined} onRow={(p) => select("REPORT_SNAPSHOT", p.security_id)}
        empty="No suggested changes in this report." />
      {d.conditions.map((x) => <Note key={x} tone="warn">{x}</Note>)}
      <h4>Cost model behind the estimated fees</h4>
      <p style={{ margin: "0 0 4px" }}>{d.cost_model_label || "No cost model label is stored with this report."}</p>
      <p className="foot">
        Estimated fees are stored with the report and use only the model above; this panel does not calculate or change them.
      </p>
      {d.constraints.length ? (
        <>
          <h4>Limits applied to these suggestions</h4>
          <ul className="points">{d.constraints.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </>
      ) : null}
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ ledger (live records)
const typeWords = (t: string) => {
  const s = t.replace(/_/g, " ").trim().toLowerCase();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : t;
};

export function LedgerPanel() {
  const q = useLedger();
  const [type, setType] = useState("");
  const types = useMemo(() => [...new Set((q.data?.data.rows ?? []).map((r) => r.type))].sort(), [q.data]);
  if (q.isLoading) return <TLoading what="Loading your records" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  const rows = d.rows.filter((r) => !type || r.type === type);
  const cols: Col<LRow>[] = [
    { key: "d", label: "Date", render: (r) => day(r.date) },
    { key: "ty", label: "Type", render: (r) => typeWords(r.type) },
    { key: "w", label: "What happened", cls: "wrap", render: (r) => r.what },
    { key: "a", label: "Amount (EGP)", num: true, render: (r) => num(r.amount) },
    { key: "f", label: "Fees (EGP)", num: true, render: (r) => num(r.fees) },
    { key: "s", label: "Status", render: (r) => r.status || "No status is recorded" },
    {
      key: "c", label: "Correction",
      render: (r) => (r.corrected_by ? <span title={r.corrected_by}>Corrected by {r.corrected_by}</span>
        : r.corrects ? <span title={r.corrects}>Corrects {r.corrects}</span> : ""),
    },
    { key: "n", label: "Note", cls: "wrap", render: (r) => r.note },
  ];
  return (
    <Pane label="Your recorded ledger entries"
      ctx={<><MetaChip meta={meta} /><span>{rows.length} of {d.rows.length} entries, newest first</span></>}>
      <div className="t-filter">
        <select value={type} onChange={(e) => setType(e.target.value)} aria-label="Show only one type of entry">
          <option value="">All types</option>
          {types.map((t) => <option key={t} value={t}>{typeWords(t)}</option>)}
        </select>
        <span className="foot" style={{ margin: 0 }}>Read-only: use the Record an entry panel to add or correct one.</span>
      </div>
      <DTable label="Your recorded ledger entries" cols={cols} rows={rows} rowKey={(r) => r.event_id}
        empty={d.rows.length ? "No entry matches this filter." : "No transactions recorded yet."} />
      <p className="foot">
        Your own records as they are now, not a report snapshot: they can be newer than the latest report. Corrected entries stay
        visible and are marked; nothing is overwritten. {d.note} {meta.notes.join(" ")} Account {d.account_id}.
      </p>
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ record an entry
type Kind = "trade" | "cash" | "correction";
const KINDS: [Kind, string][] = [["trade", "Trade"], ["cash", "Cash"], ["correction", "Correction"]];

export function EntryPanel() {
  const { rid, report, mode, reportsReady } = useTerm();
  const secs = useReportSecurities();
  const ledger = useLedger();
  const [tab, setTab] = useState<Kind>("trade");
  useEffect(() => {
    if (reportsReady && !rid) setTab("cash");
  }, [reportsReady, rid]);
  const loaded = useMemo(
    () => secs.data?.data.securities.map((c) => ({ id: c.security_id, label: `${c.ticker} · ${c.display_name}` })) ?? null,
    [secs.data],
  );
  // The last loaded list is kept while another report's securities load, so the forms (and any submission whose outcome
  // is unknown, with its id and frozen values) are never unmounted by a report switch or a refetch.
  const [kept, setKept] = useState<typeof loaded>(null);
  useEffect(() => { if (loaded) setKept(loaded); }, [loaded]);
  const options = loaded ?? kept;
  const secList = options ?? [];
  // New entries start on today's date in Cairo (real) or the demo report's session (demo), never on a past report's date.
  const today = () => defaultEntryDate(mode, report?.as_of_session);
  const dateNote = mode === "demo" && report?.as_of_session ? DEMO_DATE_NOTE : undefined;
  // All three forms stay mounted (the inactive ones hidden) so a half-filled form, or one waiting on an unknown outcome
  // with its submission id, is not lost by looking at another tab. Cash entry never waits on report securities.
  return (
    <Pane label="Record your own trades and cash" ctx={<><MetaChip meta={ledger.data?.meta} /><span>Writes your own records only</span></>}>
      <Note tone="order">
        <strong>Recording is not ordering.</strong> These forms only write your own record of something you already did at your
        broker. Nothing is sent to a broker and no order is placed. {RECOVERY_NOTE}
        Mistakes are fixed with a correction; nothing is overwritten. New entries change the report totals only at the next daily report.
      </Note>
      <div className="t-seg" role="group" aria-label="Kind of record" style={{ margin: "8px 0" }}>
        {KINDS.map(([k, l]) => <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      <div hidden={tab !== "trade"}>
        {rid && !options ? (
          secs.isLoading ? <TLoading what="Loading the report's securities" /> : <TError error={secs.error} />
        ) : (
          <TradeForm secs={secList} today={today} dateNote={dateNote} />
        )}
      </div>
      <div hidden={tab !== "cash"}><CashForm secs={secList} today={today} dateNote={dateNote} /></div>
      <div hidden={tab !== "correction"}>
        {/* A failed or pending ledger read never removes the form: a correction whose outcome is unknown keeps its
            frozen submission and safe resend, and the last ledger that was read stays the list of targets. */}
        {ledger.isLoading ? <TLoading what="Loading your records" /> : (
          <>
            {ledger.error ? <Note tone="warn">Your records could not be read just now ({ledger.error instanceof Error
              ? ledger.error.message : String(ledger.error)}). The list below is the last one read.</Note> : null}
            <CorrectionForm ledger={ledger.data?.data} secs={secList} today={today} dateNote={dateNote} />
          </>
        )}
      </div>
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ value history
export function EquityPanel() {
  const { theme } = useTerm();
  const q = useQuery({ queryKey: ["equity"], queryFn: api.equity });
  const pts = useMemo(() => (q.data?.data ?? []).map((p) => ({ date: p.session, value: p.equity })), [q.data]);
  if (q.isLoading) return <TLoading what="Loading the recorded value history" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta } = q.data;
  const first = pts[0];
  const last = pts[pts.length - 1];
  return (
    <Pane col label="Recorded portfolio value at each report"
      ctx={<><MetaChip meta={meta} /><Chip>Recorded values · not a forecast</Chip></>}>
      {first && last && pts.length >= 2 ? (
        <>
          <div className="fill">
            <DatedLine points={pts} theme={theme} label="Recorded portfolio value at each stored report" valueLabel="Total value (EGP)"
              height="100%" table={false} />
          </div>
          <p className="foot">
            Total value (cash plus holdings) exactly as recorded in each issued report: {pts.length} reports, from {money(first.value)} on{" "}
            {day(first.date)} to {money(last.value)} on {day(last.date)}. A record of the past at each report, not a forecast and not
            a live balance. {meta.notes.join(" ")}
          </p>
        </>
      ) : (
        <TEmpty title="Not enough history to draw a line">
          {first ? `Only one report is stored (${money(first.value)} on ${day(first.date)}). ` : "No report with a recorded total value is stored. "}
          A line needs at least two; nothing is drawn in its place.
        </TEmpty>
      )}
    </Pane>
  );
}
