import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { api, invalidatePortfolioState } from "../api";
import { DEMO_DATE_NOTE, defaultEntryDate } from "../dates";
import { CashForm, CorrectionForm, RECOVERY_NOTE, TradeForm } from "../entryForms";
import { day, FUNDING_LABEL, money, num, qty, toNumber, UNAVAILABLE, type UrlState } from "../lib";
import type { TReportRef } from "../schemas";
import { type Column, ContextLine, Empty, ErrorBox, Icon, Loading, Note, Pill, PriceStatus, Section, Table, Tile } from "../ui";
import { SimplePageNav } from "../simple/SimplePageNav";
import { BCard, BHead, BPage } from "../shell/Bento";
import { floorPct, pctLabel } from "./Overview";
import { StreamChart, TickGauge } from "./overview/charts";
import { ScrollRegion } from "../scrollRegion";
import { changeFigure, changeSentence, DEFAULT_RANGE, valueChange, valueSeries, type ValueRange } from "./overview/valueHistory";

type FormKind = "trade" | "cash" | "correction";
type PortfolioViewTab = "ledger" | "tracker";

function parseTrackerPositions(raw: string): { positions: Record<string, number>; avg_costs: Record<string, number> } {
  const positions: Record<string, number> = {};
  const avg_costs: Record<string, number> = {};
  for (const line of raw.split(/\r?\n/)) {
    const clean = line.trim();
    if (!clean || clean.startsWith("#")) continue;
    const parts = clean.split(/[\s,;]+/).filter(Boolean);
    if (parts.length < 2) continue;
    const tkr = parts[0]!.toUpperCase();
    if (tkr === "TICKER" || tkr === "SYMBOL") continue;
    const sh = Math.round(Number(parts[1]));
    if (!Number.isFinite(sh) || sh <= 0) continue;
    positions[tkr] = (positions[tkr] ?? 0) + sh;
    if (parts.length >= 3) {
      const c = Number(parts[2]);
      if (Number.isFinite(c) && c > 0) avg_costs[tkr] = c;
    }
  }
  return { positions, avg_costs };
}

export interface PortfolioPageProps {
  rid?: string;
  report?: TReportRef;
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  theme: string;
  mode: "demo" | "real";
}

export function PortfolioPage({ rid, report, mode, go }: PortfolioPageProps) {
  const qc = useQueryClient();
  const [viewTab, setViewTab] = useState<PortfolioViewTab>("ledger");
  const tabRefs = useRef<Partial<Record<PortfolioViewTab, HTMLButtonElement | null>>>({});
  const pf = useQuery({ queryKey: ["portfolio", rid], queryFn: () => api.portfolio(rid!), enabled: !!rid });
  const secs = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid!), enabled: !!rid });
  const ledger = useQuery({ queryKey: ["ledger"], queryFn: api.ledger });
  const equity = useQuery({ queryKey: ["equity"], queryFn: api.equity });
  const profiles = useQuery({ queryKey: ["profiles", rid], queryFn: () => api.riskProfiles(rid) });
  const sp = useQuery({
    queryKey: ["scanner-portfolio"],
    queryFn: api.scannerPortfolio,
    enabled: viewTab === "tracker",
    retry: false,
  });
  const journalQ = useQuery({
    queryKey: ["tracker-performance"],
    queryFn: api.trackerPerformance,
    enabled: viewTab === "tracker",
    retry: false,
  });
  const spData = sp.data?.data;
  const [cashDraft, setCashDraft] = useState("0");
  const [posDraft, setPosDraft] = useState("");
  const [exclDraft, setExclDraft] = useState("");
  const [trackerMsg, setTrackerMsg] = useState<string | null>(null);
  const savedPosDraft = useMemo(
    () => (spData
      ? Object.entries(spData.positions ?? {})
          .map(([k, v]) => `${k} ${v}${spData.avg_costs?.[k] != null ? ` ${spData.avg_costs[k]}` : ""}`)
          .join("\n")
      : ""),
    [spData],
  );
  useEffect(() => {
    if (!spData) return;
    setCashDraft(String(spData.cash_egp ?? 0));
    setPosDraft(savedPosDraft);
    setExclDraft((spData.excluded_tickers ?? []).join(", "));
  }, [spData, savedPosDraft]);
  const isTrackerDirty = Boolean(
    spData &&
    (posDraft !== savedPosDraft ||
      cashDraft !== String(spData.cash_egp ?? 0) ||
      exclDraft !== (spData.excluded_tickers ?? []).join(", ")),
  );
  const saveTrackerMut = useMutation({
    mutationFn: api.saveScannerPortfolio,
    onSuccess: (res) => {
      setTrackerMsg(res.data.message);
      void invalidatePortfolioState(qc);
    },
    onError: (err) => setTrackerMsg(err instanceof Error ? err.message : String(err)),
  });
  const switchPortfolioTab = (next: PortfolioViewTab) => {
    if (
      viewTab === "tracker" &&
      next !== "tracker" &&
      isTrackerDirty &&
      !window.confirm("You have unsaved Tracked Book edits. Discard draft and switch tabs?")
    ) {
      return false;
    }
    setViewTab(next);
    return true;
  };
  const onViewTabKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const order: PortfolioViewTab[] = ["ledger", "tracker"];
    const idx = order.indexOf(viewTab);
    let nextIdx = idx;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") nextIdx = (idx + 1) % order.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = order.length - 1;
    else return;
    e.preventDefault();
    const target = order[nextIdx];
    if (target && switchPortfolioTab(target)) tabRefs.current[target]?.focus();
  };
  const [tab, setTab] = useState<FormKind>(() => (rid ? "trade" : "cash"));
  useEffect(() => {
    if (!rid) setTab("cash");
  }, [rid]);
  const [typeFilter, setTypeFilter] = useState("");
  const loaded = useMemo(
    () => secs.data?.data.securities.map((c) => ({ id: c.security_id, label: `${c.ticker} · ${c.display_name}` })) ?? null,
    [secs.data],
  );
  // The last list is kept only for the report it came from: after a report switch the forms wait for the new list.
  const [kept, setKept] = useState<{ rid?: string; list: NonNullable<typeof loaded> } | null>(null);
  useEffect(() => { if (loaded) setKept({ rid, list: loaded }); }, [loaded, rid]);
  const options = loaded ?? (kept && kept.rid === rid ? kept.list : null);
  const secList = options ?? [];
  const [range, setRange] = useState<ValueRange>(DEFAULT_RANGE);
  if (rid && pf.isLoading) return <Loading what="Loading the portfolio" />;
  const d = pf.data?.data;
  // New entries start on today's date in Cairo (real) or the demo report's session (demo), never on a past report's date.
  const today = () => defaultEntryDate(mode, report?.as_of_session);
  const dateNote = mode === "demo" && report?.as_of_session ? DEMO_DATE_NOTE : undefined;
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
  // Allocation: the stored parts of the stored total (equity = settled cash + pending + receivables + holdings).
  const b = d?.book;
  const tv = toNumber(b?.equity), hv = toNumber(b?.holdings_value), cs = toNumber(b?.cash_settled);
  // Performance: the same series, window and change as the Overview and the widget home (overview/valueHistory.ts),
  // ending at the selected report. The change includes deposits and withdrawals, so it is not an investment return.
  const eqPoints = report ? valueSeries(equity.data?.data, report.as_of_session, tv, range) : [];
  const vc = valueChange(eqPoints);
  const pn = toNumber(b?.pending_net), rc = toNumber(b?.receivables);
  const canSplit = tv !== null && tv > 0 && hv !== null && cs !== null;
  const part = (v: number | null) => (canSplit && v !== null && v >= 0 ? pctLabel(v, tv) : "");
  const splitReason = !b ? "Allocation is a report snapshot; no daily report is open." : tv === null || tv <= 0 ? "No positive total value is stored in this report."
    : hv === null ? "Holdings could not be valued: a held security has no stored price." : "Settled cash is not stored in this report.";
  return (
    <BPage title="Portfolio" sub={report ? `Report ${day(report.as_of_session)} · ${mode === "demo" ? "DEMO data, fictional companies" : "your recorded data"}` : "Live records · no daily report yet"}
      ctrls={<>{report ? <div className="ob-seg" role="group" aria-label="Portfolio history range">
        <button type="button" aria-pressed={range === "30"} onClick={() => setRange("30")}>30 reports</button>
        <button type="button" aria-pressed={range === "all"} onClick={() => setRange("all")}>All</button>
      </div> : null}<span className="ob-ccy" title="All values are in Egyptian pounds as stored. The app does not convert currencies.">Values in EGP</span></>}>
      <p className="ob-muted">
        {report
          ? <>Your holdings and cash as recorded in the report for <strong>{day(report.as_of_session)}</strong>.</>
          : "Your live recorded ledger, cash entry and risk profiles. Report-based holdings and suggestions appear after a daily report is issued."}
      </p>
      <div className="ob-row ob-wrap">
        <div className="seg ob-seg" role="tablist" aria-label="Portfolio sections" onKeyDown={onViewTabKeyDown}>
          <button
            ref={(el) => { tabRefs.current.ledger = el; }}
            type="button"
            role="tab"
            id="pf-tab-ledger"
            aria-selected={viewTab === "ledger"}
            aria-controls="pf-panel-ledger"
            tabIndex={viewTab === "ledger" ? 0 : -1}
            onClick={() => { void switchPortfolioTab("ledger"); }}
          >
            Audited Ledger &amp; Holdings
          </button>
          <button
            ref={(el) => { tabRefs.current.tracker = el; }}
            type="button"
            role="tab"
            id="pf-tab-tracker"
            aria-selected={viewTab === "tracker"}
            aria-controls="pf-panel-tracker"
            tabIndex={viewTab === "tracker" ? 0 : -1}
            onClick={() => { void switchPortfolioTab("tracker"); }}
          >
            Tracked Book &amp; Journal
          </button>
        </div>
      </div>
      {viewTab === "tracker" ? (
        <div role="tabpanel" id="pf-panel-tracker" aria-labelledby="pf-tab-tracker" className="stack">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <h2 style={{ margin: 0 }}>Tracked Book Attribution &amp; Trade Journal</h2>
            <a className="btn small" href={api.trackerTradesExportUrl()} download>Export Trades CSV</a>
          </div>
          {journalQ.isLoading ? <Loading what="Loading tracked book attribution" /> : journalQ.error ? (
            <ErrorBox error={journalQ.error} />
          ) : journalQ.data?.data ? (() => {
            const j = journalQ.data.data;
            return (
              <>
                <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
                  <Pill tone={j.performance_basis === "ACTUAL_TRACKED" ? "good" : "warn"}>
                    {j.performance_basis === "ACTUAL_TRACKED" ? "ACTUAL TRACKED" : j.performance_basis === "HYPOTHETICAL_STATIC_HOLDINGS" ? "HYPOTHETICAL STATIC" : "EMPTY"}
                  </Pill>
                  {j.twrr_pct != null ? <Pill tone="info">TWRR {j.twrr_pct >= 0 ? "+" : ""}{j.twrr_pct}%</Pill> : null}
                  {j.as_of_date ? <span className="tiny">As of {day(j.as_of_date)}</span> : null}
                </div>
                {j.methodology_note ? <Note tone="neutral">{j.methodology_note}</Note> : null}
                <div className="tiles">
                  <Tile label="Total Tracker Equity" value={`${num(j.total_equity_egp)} EGP`} help={`Holdings ${num(j.market_value_egp)} · Cash ${num(j.cash_egp)}`} />
                  <Tile label="Total Book P&L" value={`${j.total_pnl_egp >= 0 ? "+" : ""}${num(j.total_pnl_egp)} EGP`} help={`Unrl ${num(j.unrealized_pnl_egp)} · Realized ${num(j.realized_pnl_egp)}`} />
                  <Tile label="Closed Win Rate" value={j.win_rate_pct != null ? `${j.win_rate_pct}%` : UNAVAILABLE} help={`${j.closed_trades_count} closed / ${j.trades_count} fills`} />
                  <Tile label="Fees & Dividends" value={`${num(j.total_fees_egp)} EGP`} help={`Dividends ${num(j.dividends_received_egp)} · Net CF ${num(j.net_contributions_egp)}`} />
                </div>
                <Section title="Per-Ticker P&L Attribution" id="pf-trk-attr">
                  <Table rowKey={(r) => r.ticker} rows={j.rows} empty="No tracked positions recorded yet." columns={[
                    { key: "t", label: "Ticker", render: (r) => <strong>{r.ticker}</strong> },
                    { key: "sh", label: "Shares", num: true, render: (r) => qty(r.shares) },
                    { key: "wt", label: "Weight", num: true, render: (r) => `${r.weight_pct}%` },
                    { key: "ac", label: "Avg Cost", num: true, render: (r) => (r.avg_cost_egp == null ? UNAVAILABLE : num(r.avg_cost_egp)) },
                    { key: "cl", label: "Close", num: true, render: (r) => (r.last_close == null ? UNAVAILABLE : num(r.last_close)) },
                    { key: "mv", label: "Value (EGP)", num: true, render: (r) => num(r.market_value_egp) },
                    { key: "un", label: "Unrealized", num: true, render: (r) => num(r.unrealized_pnl_egp) },
                    { key: "rz", label: "Realized", num: true, render: (r) => num(r.realized_pnl_egp) },
                  ]} />
                </Section>
                <Section title={`Trade Journal (${j.trades_count})`} id="pf-trk-journal">
                  <Table
                    rowKey={(r) => r._k}
                    rows={j.trades.slice(0, 30).map((r, i) => ({ ...r, _k: `${r.ts}-${r.ticker}-${i}` }))}
                    empty="No tracked fills recorded yet."
                    columns={[
                    { key: "ts", label: "Date", render: (r) => r.ts.slice(0, 10) || UNAVAILABLE },
                    { key: "s", label: "Side", render: (r) => <strong>{r.side}</strong> },
                    { key: "t", label: "Ticker", render: (r) => <strong>{r.ticker}</strong> },
                    { key: "q", label: "Shares", num: true, render: (r) => qty(r.shares) },
                    { key: "p", label: "Price", num: true, render: (r) => num(r.price) },
                    { key: "f", label: "Fees", num: true, render: (r) => num(r.fees) },
                    { key: "rz", label: "Realized", num: true, render: (r) => (r.realized_pnl == null ? UNAVAILABLE : num(r.realized_pnl)) },
                  ]} />
                </Section>
              </>
            );
          })() : null}
          <Section title="Holdings & Exclusions Draft" id="pf-trk-edit">
            <form className="card stack" style={{ gap: 10 }} onSubmit={(e) => {
              e.preventDefault();
              const { positions, avg_costs } = parseTrackerPositions(posDraft);
              const cash_egp = Math.max(0, Number(cashDraft) || 0);
              const excluded_tickers = exclDraft.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean);
              saveTrackerMut.mutate({
                positions, cash_egp, excluded_tickers, avg_costs,
                alert_drawdown_52w_pct: spData?.alert_drawdown_52w_pct ?? 12,
                alert_stop_loss_pct: spData?.alert_stop_loss_pct ?? 10,
              });
            }}>
              <div className="grid2">
                <label className="field">Settled Cash (EGP)
                  <input value={cashDraft} onChange={(e) => setCashDraft(e.target.value)} dir="ltr" />
                </label>
                <label className="field">Excluded Tickers (comma separated)
                  <input value={exclDraft} onChange={(e) => setExclDraft(e.target.value)} placeholder="e.g. BIOC, ADIB" dir="ltr" />
                </label>
              </div>
              <label className="field">Positions (<code>TICKER SHARES [AVG_COST]</code>)
                <textarea rows={4} value={posDraft} onChange={(e) => setPosDraft(e.target.value)} dir="ltr" placeholder="COMI 500 92.5" />
              </label>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <span className="tiny">{trackerMsg ?? (isTrackerDirty ? "Unsaved changes in draft." : "Matches saved tracker snapshot.")}</span>
                <button type="submit" className="btn primary" disabled={saveTrackerMut.isPending}>
                  {saveTrackerMut.isPending ? "Saving…" : "Save Tracker"}
                </button>
              </div>
            </form>
          </Section>
        </div>
      ) : (
        <div role="tabpanel" id="pf-panel-ledger" aria-labelledby="pf-tab-ledger" className="stack">
      {pf.data ? <ContextLine meta={pf.data.meta} /> : ledger.data ? <ContextLine meta={ledger.data.meta} /> : null}
      {rid && pf.error ? <ErrorBox error={pf.error} /> : null}

      <div className="ob-grid">
        {/* performance leads */}
        <BCard tone="blue" span="ob-hero" tall={1} id="pf-perf" title="Total value">
          <BHead id="pf-perf" title="Total value" side={<span className="ob-legend"><i />Recorded in daily reports · EGP</span>} />
          <div className="ob-row ob-figrow">
            <div className="ob-total"><span className="aq-fig-l">{b ? num(b.equity) : UNAVAILABLE}</span>{tv !== null ? <span className="ob-unit">EGP</span> : null}</div>
            <div className="ob-delta">
              {vc !== null ? <span className="ob-mono ob-acc">{changeFigure(vc)}</span> : null}
              <span className="ob-muted">{b ? "Cash plus holdings at the report's prices." : "No report snapshot is open."}
                {vc !== null ? ` ${changeSentence(vc)}` : ""}</span>
            </div>
          </div>
          {equity.isLoading ? <div className="ob-empty-chart" role="status">Loading recorded values…</div> : equity.error ? <ErrorBox error={equity.error} />
            : eqPoints.length >= 2 ? <StreamChart points={eqPoints} label="Total value in each stored report" />
            : <div className="ob-empty-chart"><b>Value history not available</b><span>{eqPoints.length === 1
              ? `Only one report with a recorded total value is stored (${money(eqPoints[0]!.value)} on ${day(eqPoints[0]!.date)}); at least two reports are needed to draw a value-history line.`
              : report && tv === null ? "This report stores no total value, so no value-history line can end at it."
              : "No daily report with a recorded total value is stored yet; value history is drawn once at least two reports have been issued."}</span></div>}
        </BCard>

        <BCard tone="graph" span="ob-alloc" tall={1} id="pf-alloc" title="Allocation">
          <BHead id="pf-alloc" title="Allocation" side={b ? <span className="ob-chip ob-chip-soft">{qty(b.positions)} {b.positions === 1 ? "position" : "positions"}</span> : null} />
          {canSplit ? <TickGauge segments={[{ share: hv / tv, tone: "a" }, { share: cs / tv, tone: "b" }, { share: Math.max(0, (pn ?? 0) + (rc ?? 0)) / tv, tone: "c" }]}>
            <strong>{floorPct(hv, tv)}<sup>%</sup></strong><span>in holdings</span></TickGauge>
            : <div className="ob-na"><b>Not available</b><span>{splitReason}</span></div>}
          <div className="ob-list">
            {([["Holdings value", b?.holdings_value, hv, "a", ""], ["Settled cash", b?.cash_settled, cs, "b", ""],
              ["Waiting to settle", b?.pending_net, pn, "c", "Trades recorded but not yet settled."], ["Dividends due", b?.receivables, rc, "c", "Announced but not yet received."]] as const).map(([k, raw, v, t, help], i) => (
              <div key={k} className={`ob-row ob-li${i ? " ob-rule" : ""}`} title={help || undefined}><i className={`ob-sw ob-sw-${t}`} /><span className="ob-li-k">{k}</span>
                <span className="ob-mono ob-muted ob-li-p">{part(v)}</span><span className="ob-mono ob-li-v">{b ? money(raw) : UNAVAILABLE}</span></div>
            ))}
          </div>
          {canSplit ? <p className="ob-muted ob-fine">Shares of the stored total, whole percent rounded down.</p> : null}
        </BCard>

        <BCard tone="lime" span="ob-kpi" tall={2} id="pf-cash" title="Available cash">
          <BHead id="pf-cash" cap title="Available cash" side={<span className="ob-chip">EGP</span>} />
          <div className="ob-kpi-fig"><Icon name="wallet" size={26} /><span className="ob-big">{b ? num(b.available_cash) : UNAVAILABLE}</span></div>
          <p className="ob-kpi-foot">Settled cash not reserved for pending trades.</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="pf-pnl" title="Realised gains or losses">
          <BHead id="pf-pnl" cap title="Realised gains or losses" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{b ? num(b.realized_pnl) : UNAVAILABLE}</span></div>
          <p className="ob-kpi-foot">EGP, from completed sales.</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="pf-fees" title="Fees paid">
          <BHead id="pf-fees" cap title="Fees paid" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{b ? num(b.fees_total) : UNAVAILABLE}</span></div>
          <p className="ob-kpi-foot">EGP, fees you recorded.</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="pf-led" title="Recorded entries">
          <BHead id="pf-led" cap title="Recorded entries" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{ledger.isLoading ? "…" : ledger.error ? UNAVAILABLE : allRows.length}</span></div>
          <p className="ob-kpi-foot">Your live ledger, read now. Works without a daily report.</p>
        </BCard>
      </div>
      {d ? d.book.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>) : null}
      <SimplePageNav links={[["pf-hold", "Holdings"], ["pf-prop", "Suggestions"], ["pf-forms", "Record a transaction"], ["pf-hist", "History"]]} />
      <Note tone="info" icon="wallet">
        EGX Quant Lab never places orders. You buy and sell at your broker, then record what happened here so these figures
        stay right. {d?.entries_note ?? "Your recorded cash and ledger entries are stored immediately in your local records."}
      </Note>

      <Section title="Holdings" id="pf-hold">
        {!rid ? (
          <Empty title="No daily report yet" icon="wallet">
            Holdings valuations, available-cash totals and suggested changes are report snapshots (<code>REPORT_SNAPSHOT</code>) from an
            issued daily report. Your live recorded transactions, cash entry, value history and risk profiles below work without a daily report.
          </Empty>
        ) : !d ? null : (
          <>
            {d.positions.length ? <p className="tiny" style={{ margin: 0 }}>Select a holding to see its prices, risks and recommendation.</p> : null}
            {!d.positions.length ? <Empty title="No holdings recorded" icon="wallet">Record a purchase below. It appears here after the next daily report.</Empty> : (
              <Table rowKey={(p) => p.security_id} rows={d.positions} onRow={(p) => go({ view: "stock", stock: p.security_id }, true)} columns={[
                { key: "t", label: "Security", render: (p) => <><strong>{p.ticker}</strong> · {p.display_name}</> },
                { key: "s", label: "Shares", num: true, render: (p) => qty(p.shares) },
                { key: "p", label: "Last price (EGP)", num: true, render: (p) => (p.last_price === null ? UNAVAILABLE : num(p.last_price)) },
                { key: "d", label: "Price date", render: (p) => day(p.price_session), hidePhone: true },
                { key: "st", label: "Price status", render: (p) => <PriceStatus status={p.price_status} /> },
              ]} />
            )}
          </>
        )}
      </Section>

      <Section title="Suggested changes" id="pf-prop">
        {!rid ? (
          <p className="muted small">Suggested changes come from an issued daily report.</p>
        ) : !d ? null : !d.proposal.length ? <p className="muted small">No suggested changes in this report.</p> : (
          <>
            <Note tone="order"><strong>Suggestions only, not executed.</strong> They follow the risk profile's limits. You decide, and you place any order yourself at your broker.</Note>
            <Table rowKey={(p) => p.security_id} rows={d.proposal} columns={[
              { key: "t", label: "Security", render: (p) => p.ticker },
              { key: "c", label: "Shares now", num: true, render: (p) => qty(p.current_qty) },
              { key: "g", label: "Suggested shares", num: true, render: (p) => qty(p.target_qty) },
              { key: "fu", label: "Funding", render: (p) => FUNDING_LABEL[p.funding ?? ""] ?? "" },
              { key: "e", label: "Estimated price", num: true, render: (p) => num(p.est_price), hidePhone: true },
              { key: "f", label: "Estimated fees", num: true, render: (p) => num(p.est_cost), hidePhone: true },
              { key: "r", label: "Why", render: (p) => p.reason },
            ]} />
            {d.conditions.map((x) => <Note key={x} tone="warn">{x}</Note>)}
            <p className="tiny">{d.cost_model_label} Estimated fees use that model only.</p>
            {d.constraints.length ? <details><summary>Limits applied to these suggestions</summary><div className="inner"><ul className="points">{d.constraints.map((x) => <li key={x}>{x}</li>)}</ul></div></details> : null}
          </>
        )}
      </Section>

      <Section title="Record a transaction you already made" id="pf-forms">
        <div className="card stack">
          <Note tone="order"><strong>Recording is not ordering.</strong> These forms only write your own record of something you already did at your broker. {RECOVERY_NOTE} Mistakes are fixed with a correction; nothing is overwritten.</Note>
          <div className="seg" role="group" aria-label="Kind of record">
            {(["trade", "cash", "correction"] as FormKind[]).map((t) => (
              <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}>
                {t === "trade" ? "Purchase or sale" : t === "cash" ? "Cash" : "Correct an entry"}
              </button>
            ))}
          </div>
          {/* All three stay mounted (the inactive ones hidden): a half-filled form, or a submission whose outcome is
              unknown with its id and frozen values, must not be lost by looking at another form. Cash entry never waits on report securities. */}
          <div hidden={tab !== "trade"}>
            {rid && !options ? (
              secs.isLoading ? <Loading what="Loading the report's securities" /> : <ErrorBox error={secs.error} />
            ) : (
              <TradeForm secs={secList} today={today} dateNote={dateNote} />
            )}
          </div>
          <div hidden={tab !== "cash"}><CashForm secs={secList} today={today} dateNote={dateNote} /></div>
          <div hidden={tab !== "correction"}>
            <CorrectionForm ledger={ledger.data?.data} secs={secList} today={today} dateNote={dateNote} />
          </div>
        </div>
      </Section>

      <Section title="History" id="pf-hist">
        {eqPoints.length ? (
          <details>
            <summary>Total value in each stored report ({eqPoints.length})</summary>
            <ScrollRegion className="inner table-wrap" style={{ maxHeight: 280, overflowY: "auto" }} label="Total value in each stored report">
              <table>
                <thead><tr><th scope="col">Date</th><th scope="col" className="num">Total value (EGP)</th></tr></thead>
                <tbody>{[...eqPoints].reverse().map((p) => <tr key={p.date}><td>{day(p.date)}</td><td className="num">{money(p.value)}</td></tr>)}</tbody>
              </table>
            </ScrollRegion>
          </details>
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
          {!rid ? (
            <p className="small muted">Practice portfolio snapshots are attached to issued daily reports when an approved strategy is running.</p>
          ) : d?.practice ? (
            <p className="small">Simulated trades only, kept apart from your real records. Total value {money(d.practice.equity as string)}; settled cash {money(d.practice.cash_settled as string)}; {String(d.practice.events ?? 0)} simulated events.</p>
          ) : <p className="small muted">No practice portfolio in this report (it runs only for an approved strategy).</p>}
        </div>
      </details>

      <details>
        <summary>Risk profiles (read-only)</summary>
        <div className="inner stack" style={{ gap: 8 }}>
          {profiles.error ? <ErrorBox error={profiles.error} /> : profiles.data ? (
            <>
              <p className="small">
                {report
                  ? <>This report used the <strong>{report.profile_label ?? report.profile_id}</strong> profile (version {report.profile_version ?? UNAVAILABLE}). </>
                  : "Configured risk profiles (no daily report has been issued yet). "}
                A profile changes limits, suggested sizes and which buys are allowed; it never changes prices, forecasts or recorded facts.
              </p>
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
      )}
    </BPage>
  );
}
