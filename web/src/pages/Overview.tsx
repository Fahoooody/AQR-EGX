import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { agree, day, money, num, pct, qty, share, toNumber } from "../lib";
import type { TCardBrief } from "../schemas";
import { ActionBadge, ArabicName, ContextLine, Empty, ErrorBox, Icon, PriceStatus, SourceAddress, Loading, Note, PlainList, Section, Tile } from "../ui";
import { SimpleChart } from "../simple/SimpleChart";
import { SimpleAssistant } from "../simple/SimpleAssistant";

function AssetCard({ card, rid, onOpen }: { card: TCardBrief; rid: string; onOpen: () => void }) {
  const prices = useQuery({ queryKey: ["simple-prices", rid, card.security_id], queryFn: () => api.prices(rid, card.security_id, 30) });
  return <article className="card simple-asset">
    <div className="simple-card-heading"><span className="simple-asset-name"><span className="simple-asset-icon">{card.ticker.slice(0, 1)}</span>{card.ticker}<span className="tiny">/ {card.currency}</span></span><button type="button" className="btn small" aria-label={`View ${card.ticker} details`} onClick={onOpen}>Details</button></div>
    <strong className="simple-asset-price">{money(card.price, card.currency)}</strong>
    <div className="simple-asset-meta"><PriceStatus status={card.price_status} /><span className="tiny">{day(card.price_session)}</span></div>
    <p className="tiny simple-asset-company" dir="auto">{card.display_name}</p>
    {prices.isLoading ? <div className="simple-chart-empty compact" role="status">Loading stored closes…</div> : prices.error ? <ErrorBox error={prices.error} /> : <SimpleChart points={(prices.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close }))} label={`${card.ticker} stored closes`} compact currency={card.currency} />}
    <span className="tiny">Stored closing prices</span>
  </article>;
}

function OpportunityCard({ c, primary, onOpen }: { c: TCardBrief; primary: number; onOpen: () => void }) {
  return (
    <div className="card stack" style={{ gap: 6 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <strong>{c.ticker}</strong> · {c.display_name} {c.name_en ? <ArabicName text={c.name_ar} /> : null}
        </div>
        <ActionBadge action={c.action} label={c.action_label} />
      </div>
      {c.action === "BUY" ? (
        <p className="small" style={{ margin: 0 }}>
          {c.net_opportunity !== null
            ? <>Middle forecast after modeled fees: <strong>{pct(c.net_opportunity)}</strong> over {primary} trading sessions. A forecast, not a promise.</>
            : "No after-fee estimate is stored (no trade size)."}
        </p>
      ) : <PlainList items={c.reasons} max={1} showCategory={false} />}
      <div><button type="button" className="btn small" aria-label={`View ${c.ticker} recommendation`} onClick={onOpen}>Open details</button></div>
    </div>
  );
}

export function OverviewPage({ rid, report, go }: PageProps) {
  const q = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid) });
  const securities = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid) });
  const equity = useQuery({ queryKey: ["equity"], queryFn: api.equity });
  const [historyRange, setHistoryRange] = useState("30");
  const [assetPosition, setAssetPosition] = useState({ rid, page: 0 });
  const [allOpportunities, setAllOpportunities] = useState(false);
  const [allNews, setAllNews] = useState(false);
  if (q.isLoading) return <Loading what="Loading the report" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const { meta, data: d } = q.data;
  const c = d.counts;
  const open = (sid: string) => go({ view: "stock", stock: sid }, true);
  // The history endpoint keeps the newest report per session. The selected report supplies its own last point,
  // so a later report for the same session cannot replace the snapshot the owner chose.
  const history = (equity.data?.data ?? []).filter((p) => p.session < report.as_of_session);
  const selectedEquity = toNumber(d.book.equity);
  if (selectedEquity !== null) history.push({ session: report.as_of_session, equity: selectedEquity, report_id: rid });
  const points = (historyRange === "30" ? history.slice(-30) : history).map((p) => ({ date: p.session, value: p.equity }));
  const allAssets = securities.data?.data.securities ?? [];
  const lastAssetPage = Math.max(0, Math.ceil(allAssets.length / 3) - 1);
  const assetPage = assetPosition.rid === rid ? Math.min(assetPosition.page, lastAssetPage) : 0;
  const assets = allAssets.slice(assetPage * 3, assetPage * 3 + 3);
  const coverage = c.in_report ? Math.floor(c.fresh / c.in_report * 100) : 0;
  return (
    <div className="stack simple-overview">
      <header className="simple-welcome">
        <div><p className="muted small">Your investment workspace</p><h1>Overview</h1></div>
        <div className="simple-report-date"><span className="simple-live-dot" /><span>Report · {day(report.as_of_session)}</span></div>
      </header>
      {d.all_blocked ? <Note tone="warn" icon="block"><strong>No recommendations in this report.</strong> Required information is missing. <button type="button" className="btn small" onClick={() => go({ view: "system" }, true)}>Review data & system</button></Note> : null}
      <div className="simple-dashboard">
      <div className="simple-dashboard-main stack">
        <div className="simple-hero-grid">
          <section className="card simple-portfolio" aria-labelledby="simple-portfolio-title">
            <div className="simple-card-heading"><span id="simple-portfolio-title" className="muted small">My portfolio</span><label className="simple-period"><span className="sr-only">Portfolio history range</span><select value={historyRange} onChange={(e) => setHistoryRange(e.target.value)}><option value="30">Last 30 reports</option><option value="all">All history</option></select></label></div>
            <div className="simple-total">{num(d.book.equity)}{selectedEquity !== null ? <span>EGP</span> : null}</div>
            <p className="tiny">Total value as recorded in this daily report</p>
            {equity.isLoading ? <div className="simple-chart-empty" role="status">Loading recorded values…</div> : equity.error ? <ErrorBox error={equity.error} /> : <SimpleChart points={points} label="Recorded portfolio value" />}
            {!d.book.positions && d.book.equity === null ? <p className="small muted">No holdings or cash recorded yet. Record them on the Portfolio page.</p> : null}
          </section>
          <section className="card simple-balance" aria-labelledby="simple-balance-title">
            <div className="simple-card-heading"><span id="simple-balance-title" className="muted small">Available cash</span><Icon name="wallet" size={18} /></div>
            <strong className="simple-balance-total">{money(d.book.available_cash)}</strong>
            <div className="simple-balance-item"><span className="simple-currency-icon">E£</span><div><span className="tiny">Settled cash</span><strong>{money(d.book.cash_settled)}</strong></div></div>
            <div className="simple-balance-item"><span className="simple-currency-icon violet"><Icon name="stock" size={16} /></span><div><span className="tiny">Holdings value</span><strong>{money(d.book.holdings_value)}</strong></div></div>
            <button type="button" className="simple-open-portfolio" onClick={() => go({ view: "portfolio" }, true)}><Icon name="wallet" size={18} /><span>View my portfolio</span><Icon name="arrow" size={16} /></button>
          </section>
        </div>
        <div className="simple-summary-grid">
          <section className="card simple-readiness" aria-labelledby="simple-readiness-title"><div className="simple-card-heading"><span id="simple-readiness-title" className="tiny">Current price coverage</span><button type="button" className="btn small" aria-label="Review price coverage" onClick={() => go({ view: "system" }, true)}>Review</button></div><strong>{share(c.fresh, c.in_report)} <span className="tiny">securities</span></strong><div className="simple-meter" role="meter" aria-label="Securities with a current price" aria-valuemin={0} aria-valuemax={c.in_report || 1} aria-valuenow={c.fresh}><span style={{ width: `${coverage}%` }} /></div><p className="tiny simple-coverage-note">{c.stale} old · {c.no_price} missing price</p></section>
          <section className="card simple-wallet" aria-labelledby="simple-wallet-title"><div><span id="simple-wallet-title" className="tiny">My holdings</span><strong>{d.book.positions} <span className="tiny">positions</span></strong></div><div><span className="tiny">Realised gains / losses</span><strong>{money(d.book.realized_pnl)}</strong></div><div><span className="tiny">Recorded fees</span><strong>{money(d.book.fees_total)}</strong></div></section>
        </div>
        {d.holdings_need_attention.length ? (
          <Section title="Check these holdings" id="ov-attn">
            {d.holdings_need_attention.map((h) => (
              <div key={h.security_id} className="card row" style={{ justifyContent: "space-between" }}>
                <div>
                  <strong>{h.ticker}</strong> · {h.display_name}: you hold {qty(h.held_shares)} shares
                  <PlainList items={h.reasons} max={3} showCategory={false} />
                </div>
                <button type="button" className="btn small" aria-label={`Review ${h.ticker} holding`} onClick={() => open(h.security_id)}>Open details</button>
              </div>
            ))}
          </Section>
        ) : null}

        <Section title="Followed assets" id="ov-assets" actions={<div className="row simple-asset-controls">{allAssets.length > 3 ? <><button type="button" className="btn small" aria-label="Previous assets" disabled={assetPage === 0} onClick={() => setAssetPosition({ rid, page: assetPage - 1 })}>‹</button><button type="button" className="btn small" aria-label="Next assets" disabled={assetPage === lastAssetPage} onClick={() => setAssetPosition({ rid, page: assetPage + 1 })}>›</button></> : null}<button type="button" className="btn small" onClick={() => go({ view: "stock", stock: undefined }, true)}>View all <Icon name="arrow" size={14} /></button></div>}>
          {allAssets.length ? <p className="tiny" role="status" style={{ margin: 0 }}>Showing {assetPage * 3 + 1}–{assetPage * 3 + assets.length} of {allAssets.length} assets</p> : null}
          {securities.isLoading ? <Loading what="Loading assets" /> : securities.error ? <ErrorBox error={securities.error} /> : !assets.length ? <Empty title="No assets in this report" icon="stock" /> : <div className="simple-assets">{assets.map((card) => <AssetCard key={card.security_id} card={card} rid={rid} onOpen={() => open(card.security_id)} />)}</div>}
        </Section>
        <Section title="Opportunities" id="ov-opps">
          {!d.opportunities.length ? <Empty title="No buy or sell suggestions" icon="block">Nothing in this report reached a buy, sell or reduce suggestion. Securities without enough data get no recommendation instead of a guess.</Empty> : <div className="simple-opportunities">{(allOpportunities ? d.opportunities : d.opportunities.slice(0, 6)).map((o) => <OpportunityCard key={o.security_id} c={o} primary={d.primary_horizon} onOpen={() => open(o.security_id)} />)}</div>}
          {d.opportunities.length > 6 ? <button type="button" className="btn small" aria-expanded={allOpportunities} onClick={() => setAllOpportunities(!allOpportunities)}>{allOpportunities ? "Show fewer suggestions" : `Show all ${d.opportunities.length} suggestions`}</button> : null}
          <p className="tiny">Suggestions only. EGX Quant Lab never places orders; you decide and trade at your broker. {d.cost_model_label}</p>
        </Section>
        {d.book.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>)}
      </div>
      <aside className="simple-dashboard-aside stack" aria-label="Report insights and library">
        <section className="card simple-brief" aria-labelledby="simple-brief-title"><span className="simple-brief-badge"><i />Daily research</span><h2 id="simple-brief-title">Your report at a glance</h2><p className="small muted">{d.holdings_need_attention.length ? <a href="#ov-attn">{d.holdings_need_attention.length} {d.holdings_need_attention.length === 1 ? "holding needs" : "holdings need"} a closer look.</a> : "No holdings flagged for review in this report."}</p><div className="simple-brief-counts"><span><strong>{c.in_report}</strong> securities</span><span><strong>{c.recommendations}</strong> recommendations</span></div><button type="button" className="btn primary" onClick={() => go({ view: "research" }, true)}>Explore research <Icon name="arrow" size={16} /></button></section>
        <section className="card simple-coverage" aria-labelledby="simple-coverage-title"><h2 id="simple-coverage-title">Data status</h2><p className="tiny">Current prices in this report</p><div className="simple-gauge"><svg viewBox="0 0 240 145" role="img" aria-label={`${coverage}% of securities have a current price`}><defs><linearGradient id="coverage-gradient"><stop stopColor="var(--accent)" /><stop offset="1" stopColor="var(--accent)" /></linearGradient></defs><path d="M20 125 A100 100 0 0 1 220 125" pathLength="100" fill="none" className="simple-gauge-track" strokeWidth="17" /><path d="M20 125 A100 100 0 0 1 220 125" pathLength="100" fill="none" stroke="url(#coverage-gradient)" strokeWidth="17" strokeDasharray={`${coverage} 100`} /><path d="M42 125 A78 78 0 0 1 198 125" fill="none" className="simple-gauge-ticks" strokeWidth="5" strokeDasharray="1 9" /></svg><div><strong>{coverage}%</strong><span>{share(c.fresh, c.in_report)} current</span></div></div><div className="simple-profile"><span className="tiny">Investment style</span><strong>{report.profile_label ?? report.profile_id ?? "Not recorded"}</strong></div></section>
        <SimpleAssistant onOpenLibrary={() => go({ view: "research" }, true)} />
      </aside>
      </div>
      <ContextLine meta={meta} />
      <details className="simple-data-details"><summary>Report checks & data status</summary><div className="inner stack">
      <Section title="Data status" id="ov-status">
        <div className="tiles">
          <Tile label="Securities in this report" value={c.in_report} help={`Followed universe as stored: ${c.universe}.`} />
          <Tile label="Current price" value={share(c.fresh, c.in_report)} help="Latest price is from the expected session." />
          <Tile label="Old or missing price" value={share(c.stale + c.no_price, c.in_report)} help="Old prices plus no usable price." />
          <Tile label="With a recommendation" value={share(c.recommendations, c.in_report)}
            help={`${c.abstentions} ${agree(c.abstentions, "has", "have")} none: required information is missing.`} />
        </div>
        {d.all_blocked ? (
          <Note tone="warn" icon="block">
            <strong>No recommendations in this report.</strong> Every security is missing information the system needs, so
            it makes no call rather than guessing.{" "}
            <a href="?view=system" onClick={(e) => { e.preventDefault(); go({ view: "system" }, true); }}>Data & system</a> explains what is missing.
          </Note>
        ) : c.abstentions || c.stale || c.no_price ? (
          <Note tone="info">
            {share(c.abstentions, c.in_report)} {c.in_report === 1 ? "security" : "securities"} {agree(c.abstentions, "has", "have")} no recommendation and {c.stale + c.no_price} {agree(c.stale + c.no_price, "has", "have")} an old or
            missing price. Each security's details explain why.
          </Note>
        ) : (
          <Note tone="good">Every security in this report has a current price and a recommendation.</Note>
        )}
        {d.notes.length ? (
          <details>
            <summary>Report notes ({d.notes.length})</summary>
            <div className="inner"><PlainList items={d.notes} /></div>
          </details>
        ) : null}
      </Section>

      </div></details>

      <Section title="News about followed companies" id="ov-news">
        {!d.news.length ? <p className="muted small">No news linked to followed companies in this report.</p> : null}
        {(allNews ? d.news : d.news.slice(0, 8)).map((x, i) => (
          <div key={i} className="card stack" style={{ gap: 4 }}>
            <div><strong>{x.ticker}</strong> · {x.company}</div>
            <div dir="auto">{x.fact}</div>
            <div className="tiny">
              Source: {x.sources.length ? x.sources.map((s, j) => <span key={j}>{j ? ", " : ""}<SourceAddress href={s} /></span>) : "not recorded"}.{" "}
              {x.interpretation ? <>AI-written scenario (may be wrong): {x.interpretation}</> : "Shown as published; the system does not judge whether it is good or bad news."}
            </div>
          </div>
        ))}
        {d.news.length > 8 ? <button type="button" className="btn small" aria-expanded={allNews} onClick={() => setAllNews(!allNews)}>{allNews ? "Show fewer news items" : `Show all ${d.news.length} news items`}</button> : null}
      </Section>

      <details>
        <summary>About this report and export</summary>
        <div className="inner stack" style={{ gap: 10 }}>
          {d.narrative ? <p className="small">{d.narrative} <span className="tiny">({d.narrative_source === "template" ? "standard text" : d.narrative_source})</span></p> : null}
          <p className="small">Strategy: {report.strategy ?? "none approved (baseline forecasts only)"}. {d.cost_model_label}</p>
          <div className="row">
            <a className="btn small" href={api.exportUrl(rid, "md")} download>Download as text (Markdown)</a>
            <a className="btn small" href={api.exportUrl(rid, "html")} download>Download as web page</a>
            <a className="btn small" href={api.exportUrl(rid, "json")} download>Download the stored record (JSON)</a>
          </div>
          <p className="tiny">Exports carry the report's date and its {meta.demo ? "DEMO" : "data-origin"} label in the file name.</p>
        </div>
      </details>
    </div>
  );
}
