// The widget home (T-053): the first screen. One widget per destination, laid out in the approved Overview's bento grid.
// Each widget is a single link that opens its destination as a full page; its preview shows stored values from the same
// reads the destination uses, or says why none is available. Nothing here is interactive except the links themselves.
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../api";
import { day, money, num, share, stamp, toNumber, toSearch, WORKSPACES, type UrlState, type View } from "../lib";
import type { TReportRef } from "../schemas";
import { Icon } from "../ui";
import { floorPct } from "../pages/Overview";
import { Sparkline, TickGauge, TickStrip } from "../pages/overview/charts";
import { changeFigure, changeSentence, valueChange, valueSeries } from "../pages/overview/valueHistory";
import { evidenceFor } from "../pages/strategyEvidence";
import { TERMINAL_PANEL_COUNT, WS_LABEL } from "../terminal/meta";
import type { Tone } from "./Bento";

export interface HomeProps {
  report?: TReportRef;
  reportsReady: boolean;
  /** The reports read failed (its error is shown under the top bar); the home still works. */
  reportsFailed?: boolean;
  mode: "demo" | "real";
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
}

/** The Advanced workspace's saved-layout name (pages/Workspace.tsx); read here only to say whether one is saved. */
const WORKSPACE_LAYOUT = "advanced";

function Widget({ view, tone, span, title, icon, url, go, children, foot, wid }: {
  view: View; wid?: string; tone: Tone; span: string; title: string; icon: string; url: UrlState; go: HomeProps["go"];
  children: ReactNode; foot?: ReactNode;
}) {
  const target: Partial<UrlState> = { view, ws: undefined, panel: undefined };
  const id = wid ?? `w-${view}`;
  const grad = tone !== "glass";
  return (
    <a className={`ob-card ob-${tone} aq-widget ${span}`} href={toSearch({ ...url, ...target })} aria-labelledby={`${id}-t`}
      aria-describedby={`${id}-d`} onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;   // a new tab or window keeps working
        e.preventDefault(); go(target, true);
      }}>
      {grad ? <><div className="ob-g" /><div className="ob-core" /></> : null}
      <div className="ob-in">
        <div className="ob-row ob-between">
          <h2 id={`${id}-t`} className="ob-ttl"><Icon name={icon} size={17} /> {title}</h2>
          <span className="aq-open" aria-hidden="true">Open <Icon name="arrow" size={14} /></span>
        </div>
        <div id={`${id}-d`} className="aq-widget-body">{children}</div>
        {foot ? <div className="ob-kpi-foot aq-widget-foot">{foot}</div> : null}
      </div>
      {grad ? <div className="ob-rim" /> : null}
    </a>
  );
}

function Wait() { return <span className="ob-muted" role="status">Loading…</span>; }
function Why({ title, children }: { title: string; children: ReactNode }) {
  return <div className="ob-na ob-na-left"><b>{title}</b><span>{children}</span></div>;
}
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const NO_REPORT = "Needs an issued daily report; none is stored yet.";

// ------------------------------------------------------------------------------------------------ previews
function OverviewPreview({ report }: { report: TReportRef }) {
  const rid = report.report_id;
  const ov = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid) });
  const eq = useQuery({ queryKey: ["equity"], queryFn: api.equity });
  if (ov.isLoading) return <Wait />;
  if (ov.error || !ov.data) return <Why title="Preview not available">{errText(ov.error)}</Why>;
  const total = toNumber(ov.data.data.book.equity);
  // the same series, window and change as the Overview's default view (pages/overview/valueHistory.ts)
  const pts = valueSeries(eq.data?.data, report.as_of_session, total);
  const vc = valueChange(pts);
  return (
    <>
      <div className="ob-row ob-figrow">
        <span className="ob-big aq-hero-fig">{num(ov.data.data.book.equity)}</span>
        {total !== null ? <span className="ob-unit">EGP</span> : null}
        <span className="ob-muted aq-hero-delta">{total === null ? "No total value is stored in this report."
          : vc === null ? (eq.isLoading ? "Loading recorded values…" : "A change needs two recorded values.")
            : <><span className="ob-acc ob-mono">{changeFigure(vc)}</span> {changeSentence(vc)}</>}</span>
      </div>
      {vc !== null ? <div className="aq-spark-wide"><Sparkline values={pts.map((p) => p.value)} w={640} h={96} /></div> : null}
      <p className="ob-muted">Portfolio value recorded in daily reports · {ov.data.data.counts.in_report} securities in the report of {day(report.as_of_session)}</p>
    </>
  );
}

function PortfolioPreview({ report }: { report?: TReportRef }) {
  const rid = report?.report_id;
  const ov = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid!), enabled: !!rid });
  const ledger = useQuery({ queryKey: ["ledger"], queryFn: api.ledger });
  const rows = ledger.data?.data.rows.length;
  const ledgerLine = ledger.isLoading ? "Loading your records…" : ledger.error ? `Your records could not be read: ${errText(ledger.error)}`
    : `${rows} recorded ${rows === 1 ? "entry" : "entries"} in your ledger`;
  if (!rid) return <><Why title="No report snapshot">{NO_REPORT} You can still record transactions and cash.</Why><p className="ob-muted">{ledgerLine}</p></>;
  if (ov.isLoading) return <Wait />;
  if (ov.error || !ov.data) return <Why title="Preview not available">{errText(ov.error)}</Why>;
  const b = ov.data.data.book;
  const eq = toNumber(b.equity), hv = toNumber(b.holdings_value), cs = toNumber(b.cash_settled);
  const ok = eq !== null && eq > 0 && hv !== null && cs !== null;
  const other = (toNumber(b.pending_net) ?? 0) + (toNumber(b.receivables) ?? 0);
  return (
    <>
      {ok ? <TickGauge ticks={44} segments={[{ share: hv / eq, tone: "a" }, { share: cs / eq, tone: "b" }, { share: Math.max(0, other) / eq, tone: "c" }]}>
        <strong>{floorPct(hv, eq)}<sup>%</sup></strong><span>in holdings</span></TickGauge>
        : <Why title="Allocation not available">{eq === null || eq <= 0 ? "No positive total value is stored in this report." : hv === null ? "A held security has no stored price." : "Settled cash is not stored in this report."}</Why>}
      <div className="ob-list">
        <div className="ob-row ob-li"><i className="ob-sw ob-sw-a" /><span className="ob-li-k">Positions</span><span className="ob-mono ob-li-v">{b.positions}</span></div>
        <div className="ob-row ob-li ob-rule"><i className="ob-sw ob-sw-b" /><span className="ob-li-k">Available cash</span><span className="ob-mono ob-li-v">{money(b.available_cash)}</span></div>
      </div>
      <p className="ob-muted">As stored in the report of {day(report!.as_of_session)} · {ledgerLine}</p>
    </>
  );
}

function StockPreview({ report }: { report?: TReportRef }) {
  const rid = report?.report_id;
  const secs = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid!), enabled: !!rid });
  if (!rid) return <Why title="No securities yet">{NO_REPORT}</Why>;
  if (secs.isLoading) return <Wait />;
  if (secs.error || !secs.data) return <Why title="Preview not available">{errText(secs.error)}</Why>;
  const list = secs.data.data.securities;
  if (!list.length) return <Why title="No securities in this report">The report lists no followed securities.</Why>;
  return (
    <>
      <div className="ob-row ob-between ob-base"><span className="ob-big ob-big-s">{list.length}</span><span className="ob-muted">securities in the report of {day(report!.as_of_session)}</span></div>
      <div className="ob-assets-list">
        {list.slice(0, 2).map((c, i) => (
          <div key={c.security_id} className={`ob-row ob-asset${i ? " ob-rule" : ""}`}>
            <div className="ob-asset-name"><strong>{c.ticker}</strong><span className="ob-muted">{c.action_label}</span></div>
            <div className="ob-asset-price"><span className="ob-mono">{money(c.price, c.currency)}</span>
              <span className="ob-mono ob-muted">{c.price_status === "CURRENT" ? "Current" : c.price_status === "STALE" ? "Old price" : "No price"}</span></div>
          </div>
        ))}
      </div>
    </>
  );
}

function ResearchPreview() {
  const r = useQuery({ queryKey: ["research"], queryFn: api.research });
  const qs = useQuery({ queryKey: ["questions"], queryFn: api.questions });
  if (r.isLoading) return <Wait />;
  if (r.error || !r.data) return <Why title="Preview not available">{errText(r.error)}</Why>;
  const d = r.data.data;
  const passed = d.packets.filter((p) => p.all_passed).length;
  const ev = d.current_strategy ? evidenceFor(d.current_strategy, d) : null;
  // T-054: a strategy in use through a demo approval is never called "approved"
  const kind = !ev ? "" : ev.ownerApproval ? " · owner approval" : ev.demoApproval ? " · demo approval, no gate evidence" : "";
  return (
    <>
      <div className="ob-row ob-between ob-base"><span className="ob-big ob-big-s">{d.campaigns.length}</span><span className="ob-muted">research {d.campaigns.length === 1 ? "campaign" : "campaigns"} recorded</span></div>
      <div className="ob-list ob-list-tight">
        <div className="ob-row ob-li"><i className="ob-tile" aria-hidden="true"><Icon name="flask" size={14} /></i><span className="ob-li-k">Strategy in use</span><span className="ob-li-v aq-li-text">{d.current_strategy ? `${d.current_strategy}${kind}` : "None: baseline forecasts only"}</span></div>
        <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="check" size={14} /></i><span className="ob-li-k">Evidence packets passing every gate</span><span className="ob-mono ob-li-v">{share(passed, d.packets.length)}</span></div>
        <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="search" size={14} /></i><span className="ob-li-k">Saved questions</span><span className="ob-mono ob-li-v">{qs.isLoading ? "…" : qs.error || !qs.data ? "Not available" : qs.data.data.questions.length}</span></div>
      </div>
    </>
  );
}

function MarketPreview() {
  const s = useQuery({ queryKey: ["market-status"], queryFn: api.marketStatus, retry: false });
  if (s.isLoading) return <Wait />;
  if (s.error || !s.data) return <Why title="Preview not available">{errText(s.error)}</Why>;
  const d = s.data.data;
  if (!d.available) return <Why title="No market snapshot yet">{d.reason ?? "No collected market snapshot is available."}</Why>;
  const ok = d.collection.filter((c) => c.state === "OK").length;
  return (
    <>
      <div className="ob-kpi-fig"><span className="ob-big">{d.counts ? num(d.counts.securities, 0) : "Not available"}</span></div>
      <p className="ob-muted">securities collected · {share(ok, d.collection.length)} collection parts OK</p>
      <TickStrip share={d.collection.length ? ok / d.collection.length : 0} />
      <p className="ob-muted">Built {stamp(d.built_at_utc)}</p>
    </>
  );
}

const CAIRO_TIME = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", hour: "2-digit", minute: "2-digit", hour12: false });

function CollectionPreview() {
  const q = useQuery({ queryKey: ["collection-catch-up"], queryFn: api.collectionCatchUp, retry: false });
  if (q.isLoading) return <Wait />;
  if (q.error || !q.data) return <Why title="Preview not available">{errText(q.error)}</Why>;
  const d = q.data.data;
  if (d.state === "UNAVAILABLE") return <Why title="Collection status unavailable">{d.reason ?? "No collector captures can be read."}</Why>;
  const last = d.last_success;
  const missed = d.missed_sessions;
  const shown = missed.slice(0, 5).map((m) => day(m.session_date)).join(", ");
  const latest = missed[missed.length - 1];      // the newest gap is the one catch-up is still waiting on
  const tried = missed.filter((m) => m.attempted).length;
  return (
    <>
      <p className="ob-muted">Last successful snapshot</p>
      <div className="ob-kpi-fig"><span className="ob-big">{last?.session_date ? day(last.session_date) : "None yet"}</span></div>
      {last?.collected_at_utc ? <p className="ob-muted">collected {CAIRO_TIME.format(new Date(last.collected_at_utc))} Cairo time</p> : null}
      <p className="ob-muted">Missed sessions (last {d.lookback_days} days): {missed.length ? `${missed.length}, ${shown}${missed.length > 5 ? ` +${missed.length - 5} more` : ""}` : "None"}</p>
      {missed.length ? <p className="ob-muted">{tried} with an attempt recorded, {missed.length - tried} with no attempt recorded (PC off or task not run)</p> : null}
      {d.today_session ? <p className="ob-muted">Today's session: {d.today_collected ? "collected" : "not collected yet"}</p> : null}
      <p className="ob-muted">Catch-up: {d.state === "UP_TO_DATE" ? "Up to date" : "Pending"}</p>
      {d.state === "PENDING" && latest ? <p className="ob-muted">History requests recorded after {day(latest.session_date)} for {latest.history_securities} securities. Price coverage is unverified.</p> : null}
      {missed.length > 0 ? <p className="ob-muted">Closing snapshots of missed days cannot be recovered</p> : null}
      {d.beyond_calendar_dates.length ? <p className="ob-muted">{d.beyond_calendar_dates.length} recent date(s) are past the calendar's coverage and were not judged</p> : null}
      {d.calendar_verification && d.calendar_verification !== "VERIFIED" ? <p className="ob-muted">Calendar unverified: provisional</p> : null}
    </>
  );
}

function SystemPreview({ report }: { report?: TReportRef }) {
  const rid = report?.report_id;
  const q = useQuery({ queryKey: ["system", rid ?? null], queryFn: () => api.system(rid), refetchInterval: 60_000 });
  if (q.isLoading) return <Wait />;
  if (q.error || !q.data) return <Why title="Preview not available">{errText(q.error)}</Why>;
  const d = q.data.data;
  const last = d.runs[0];
  return (
    <div className="ob-list ob-list-tight">
      <div className="ob-row ob-li"><i className="ob-tile" aria-hidden="true"><Icon name="check" size={14} /></i><span className="ob-li-k">Ledger chain</span><span className="ob-li-v">{d.ledger_chain_ok ? "✓ Intact" : "⚠ Broken"}</span></div>
      <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="warn" size={14} /></i><span className="ob-li-k">Open quarantine</span><span className="ob-mono ob-li-v">{d.quarantine_open}</span></div>
      <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="overview" size={14} /></i><span className="ob-li-k">Latest run</span><span className="ob-li-v aq-li-text">{last ? last.status_text : "None recorded"}</span></div>
      <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="server" size={14} /></i><span className="ob-li-k">Latest backup</span><span className="ob-li-v">{d.latest_backup_age_days === null ? "None recorded" : `${num(d.latest_backup_age_days, 0)} ${d.latest_backup_age_days === 1 ? "day" : "days"} old`}</span></div>
    </div>
  );
}

function WorkspacePreview({ report }: { report?: TReportRef }) {
  const l = useQuery({ queryKey: ["layout", WORKSPACE_LAYOUT], queryFn: () => api.layout(WORKSPACE_LAYOUT), staleTime: Infinity, enabled: !!report });
  if (!report) return <Why title="Needs a daily report">{NO_REPORT}</Why>;
  return (
    <>
      <p className="ob-muted">Report panels side by side, linked to one selected security.</p>
      <p className="ob-kpi-side aq-mt-auto">{l.isLoading ? "…" : l.error ? "Saved layout not read" : l.data?.data.saved_at ? `Layout saved ${stamp(l.data.data.saved_at)}` : "Default layout"}</p>
    </>
  );
}

function TerminalPreview() {
  return (
    <>
      <div className="ob-row ob-between ob-base"><span className="ob-big ob-big-s">{TERMINAL_PANEL_COUNT}</span><span className="ob-muted">dense working panels</span></div>
      <ul className="aq-chips" aria-label="Terminal workspaces">{WORKSPACES.map((w) => <li key={w}>{WS_LABEL[w]}</li>)}</ul>
      <p className="ob-muted">Movable panels linked to one selection, with the quant and ML workbenches.</p>
    </>
  );
}

function AlphaScannerBanner({ url, go }: { url: UrlState; go: HomeProps["go"] }) {
  const q = useQuery({
    queryKey: ["lakehouse", "alpha-scanner", "home-preview"],
    queryFn: () => api.lakehouseAlphaScanner({ topN: 5 }),
    retry: false,
  });
  const d = q.data?.data;
  const target: Partial<UrlState> = { view: "terminal", ws: "research", panel: "alpha" };
  const riskOn = d?.regime_bm_above_10m_sma ?? null;                    // null = too little history to say
  const oldData = d && d.data_lag_sessions >= 2 ? d.risk_alerts.find((a) => a.startsWith("OLD DATA")) : undefined;
  const distTxt = d?.regime_bm_sma_dist_pct != null ? `${d.regime_bm_sma_dist_pct >= 0 ? "+" : ""}${d.regime_bm_sma_dist_pct}% 10M` : null;
  const topTicks = d ? d.rows.slice(0, 3).map((r) => `${r.ticker} ${r.hrp_weight_pct}%`).join(" · ") : "";

  return (
    <section className="ob-card ob-glass aq-alpha-strip" aria-label="Alpha & HRP Scanner">
      <div className="aq-alpha-strip-meta">
        <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <Icon name="flask" size={16} /> Alpha &amp; HRP Scanner
        </strong>
        {d ? (
          <>
            <span className={`aq-alpha-pill ${riskOn && !oldData ? "ok" : "warn"}`}>
              {riskOn === null ? "REGIME UNKNOWN" : riskOn ? "RISK-ON" : "DEFENSIVE"}{distTxt ? ` (${distTxt})` : ""}
            </span>
            <span className="aq-alpha-pill">{d.as_of_date} · {d.universe_count} liquid</span>
            {topTicks ? <span className="ob-muted">{topTicks}</span> : null}
            {d.risk_alerts.length > 0 ? <span className="aq-alpha-pill warn">{d.risk_alerts.length} risk alert(s)</span> : null}
          </>
        ) : q.error ? (
          <span className="ob-muted">Not available: {errText(q.error)}</span>
        ) : (
          <span className="ob-muted">Multi-Factor + HRP ranking, 10M SMA hedge cockpit, walk-forward backtester, and My Holdings &amp; Exclusions tracker.</span>
        )}
        {oldData ? <p role="alert" className="small" style={{ margin: 0, flexBasis: "100%", color: "var(--bad)", fontWeight: 600 }}>{oldData}</p> : null}
        {d?.background_note ? <p className="small ob-muted" style={{ margin: 0, flexBasis: "100%" }}>{d.background_note}</p> : null}
      </div>
      <a
        className="aq-alpha-cta"
        href={toSearch({ ...url, ...target })}
        onClick={(e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
          e.preventDefault();
          go(target, true);
        }}
      >
        Open Alpha &amp; HRP Scanner <Icon name="arrow" size={14} />
      </a>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ home
export function Home({ report, reportsReady, reportsFailed, mode, url, go }: HomeProps) {
  const w = { url, go };
  return (
    <div className="ob aq-page aq-home">
      <header className="ob-top">
        <div className="ob-title"><h1>Home</h1>
          <span>{report ? `Report ${day(report.as_of_session)}` : reportsFailed ? "Daily reports could not be read" : reportsReady ? "No daily report yet" : "Loading reports…"} · {mode === "demo" ? "DEMO data, fictional companies" : "your recorded data"}</span></div>
        <span className="ob-ccy" title="All values are in Egyptian pounds as stored. The app does not convert currencies.">Values in EGP</span>
      </header>
      <AlphaScannerBanner url={url} go={go} />
      <div className="ob-grid">
        <Widget view="overview" tone="blue" span="ob-hero aq-w-tall" title="Overview" icon="overview" {...w}
          foot={report ? "Open for allocation, opportunities and followed assets" : undefined}>
          {report ? <OverviewPreview report={report} /> : <Why title="No daily report yet">{NO_REPORT} Reports appear after the daily job runs.</Why>}
        </Widget>
        <Widget view="portfolio" tone="graph" span="ob-alloc aq-w-tall" title="Portfolio" icon="wallet" {...w}>
          <PortfolioPreview report={report} />
        </Widget>
        {/* T-054: Stock details and Research come right after the portfolio (in reading, keyboard and phone order alike);
            the data, workspace and terminal widgets follow. Desktop rows stay full: 3 + 6 + 3, then 3 + 3 + 6 columns. */}
        <Widget view="stock" tone="copper" span="ob-kpi" title="Stock details" icon="stock" {...w}><StockPreview report={report} /></Widget>
        <Widget view="research" tone="pink" span="aq-w-half" title="Research" icon="flask" {...w}><ResearchPreview /></Widget>
        <Widget view="market" tone="lime" span="ob-kpi" title="Market data" icon="doc" {...w}>
          <MarketPreview />
          <div className="ob-rule" style={{ marginTop: 8, paddingTop: 8 }}>
            <h3 className="ob-cap" style={{ margin: "0 0 4px" }}>Collection</h3>
            <CollectionPreview />
          </div>
        </Widget>
        <Widget view="system" tone="glass" span="ob-kpi" title="Data & system" icon="server" {...w}><SystemPreview report={report} /></Widget>
        <Widget view="workspace" tone="glass" span="ob-kpi" title="Advanced workspace" icon="grid" {...w}><WorkspacePreview report={report} /></Widget>
        <Widget view="terminal" tone="green" span="aq-w-half" title="Terminal" icon="grid" {...w}><TerminalPreview /></Widget>
      </div>
      <p className="ob-muted aq-home-foot">Suggestions only. EGX Quant Lab never places orders; you decide and trade at your broker.</p>
    </div>
  );
}
