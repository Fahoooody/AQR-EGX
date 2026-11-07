import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { agree, day, money, num, pct, qty, share, toNumber } from "../lib";
import type { TCardBrief } from "../schemas";
import { ActionBadge, ArabicName, ContextLine, ErrorBox, Icon, SourceAddress, Loading, Note, PlainList, Section, Tile } from "../ui";
import { SimpleAssistant } from "../simple/SimpleAssistant";
import { CapsuleLegend, Capsules, DotFigure, Sparkline, StreamChart, TickGauge, TickStrip, type Capsule } from "./overview/charts";
import "./overview/bento.css";

// Overview in the Finance Bento composition (T-052). Every figure is a stored value from the Overview, portfolio
// history, securities or price reads, or a derivation this file states next to it. Missing values say why.

const ACTION_ORDER = ["BUY", "HOLD", "WATCH", "REDUCE", "SELL", "AVOID", "ABSTAIN"];
const rank = (k: string) => { const i = ACTION_ORDER.indexOf(k); return i < 0 ? ACTION_ORDER.length : i; };
const PAGE = 3;

/** Whole-percent share, rounded down, so an incomplete part never reads as 100%. */
export function floorPct(part: number, whole: number): number {
  if (whole <= 0) return 0;
  return Math.floor((part / whole) * 100);
}

/** The printed share: rounded down, and "<1%" for a non-zero part below one percent, never "0%" or "1%". */
export function pctLabel(part: number, whole: number): string {
  const p = floorPct(part, whole);
  return part > 0 && p === 0 ? "<1%" : `${p}%`;
}

function AssetRow({ card, rid, onOpen, first }: { card: TCardBrief; rid: string; onOpen: () => void; first: boolean }) {
  const prices = useQuery({ queryKey: ["simple-prices", rid, card.security_id], queryFn: () => api.prices(rid, card.security_id, 30) });
  const closes = (prices.data?.data.points ?? []).map((p) => p.close);
  const status = card.price_status === "CURRENT" ? "Current" : card.price_status === "STALE" ? "Old price" : "No price";
  return <div className={`ob-row ob-asset${first ? "" : " ob-rule"}`}>
    <div className="ob-asset-name"><strong>{card.ticker}</strong><span className="ob-muted" dir="auto" title={card.display_name}>{card.display_name}</span></div>
    {prices.isLoading ? <span className="ob-muted ob-spark-empty" role="status">Loading…</span> : prices.error ? <span className="ob-muted ob-spark-empty">Closes unavailable</span> : <Sparkline values={closes} w={60} />}
    <div className="ob-asset-price"><span className="ob-mono">{money(card.price, card.currency)}</span><span className="ob-mono ob-muted">{status} · {day(card.price_session)}</span></div>
    <button type="button" className="ob-icon-btn" aria-label={`View ${card.ticker} details`} onClick={onOpen}><Icon name="arrow" size={14} /></button>
  </div>;
}

function OpportunityRow({ c, primary, onOpen, first }: { c: TCardBrief; primary: number; onOpen: () => void; first: boolean }) {
  return <div className={`ob-opp${first ? "" : " ob-rule"}`}>
    <div className="ob-opp-head">
      <span className="ob-opp-name"><strong>{c.ticker}</strong> <span dir="auto">{c.display_name}</span>{c.name_en ? <> <ArabicName text={c.name_ar} /></> : null}</span>
      <ActionBadge action={c.action} label={c.action_label} />
    </div>
    <div className="ob-opp-body">
      {c.action === "BUY"
        ? <p>{c.net_opportunity !== null ? <>Middle forecast after modeled fees: <strong className="ob-mono">{pct(c.net_opportunity)}</strong> over {primary} trading sessions. A forecast, not a promise.</> : "No after-fee estimate is stored (no trade size)."}</p>
        : <PlainList items={c.reasons} max={1} showCategory={false} />}
      <button type="button" className="ob-pill-btn" aria-label={`View ${c.ticker} recommendation`} onClick={onOpen}>Open details</button>
    </div>
  </div>;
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
  const c = d.counts, b = d.book;
  const open = (sid: string) => go({ view: "stock", stock: sid }, true);
  const asOf = day(report.as_of_session);

  // The history endpoint keeps the newest report per session. The selected report supplies its own last point,
  // so a later report for the same session cannot replace the snapshot the owner chose.
  const history = (equity.data?.data ?? []).filter((p) => p.session < report.as_of_session);
  const selectedEquity = toNumber(b.equity);
  if (selectedEquity !== null) history.push({ session: report.as_of_session, equity: selectedEquity, report_id: rid });
  const points = (historyRange === "30" ? history.slice(-30) : history).map((p) => ({ date: p.session, value: p.equity }));
  const first = points[0], last = points[points.length - 1];
  // No change is stated when the chosen report stores no total: the series would end at an earlier report.
  const change = selectedEquity !== null && first && last && points.length > 1 ? last.value - first.value : null;
  const changePct = change !== null && first && first.value > 0 ? change / first.value : null;

  // Allocation: the stored book components of the stored total (equity = settled cash + pending + receivables + holdings).
  const hv = toNumber(b.holdings_value), cs = toNumber(b.cash_settled), pn = toNumber(b.pending_net), rc = toNumber(b.receivables);
  const canSplit = selectedEquity !== null && selectedEquity > 0 && hv !== null && cs !== null;
  const other = (pn ?? 0) + (rc ?? 0);
  const segs = canSplit ? [{ share: hv / selectedEquity, tone: "a" as const }, { share: cs / selectedEquity, tone: "b" as const }, { share: Math.max(0, other) / selectedEquity, tone: "c" as const }] : [];
  const holdingsPct = canSplit ? floorPct(hv, selectedEquity) : null;
  const partPct = (v: number | null) => (canSplit && v !== null && v >= 0 ? pctLabel(v, selectedEquity) : "");
  const splitReason = selectedEquity === null || selectedEquity <= 0 ? "No positive total value is stored in this report."
    : hv === null ? "Holdings could not be valued: a held security has no stored price." : "Settled cash is not stored in this report.";

  const allAssets = securities.data?.data.securities ?? [];
  const lastAssetPage = Math.max(0, Math.ceil(allAssets.length / PAGE) - 1);
  const assetPage = assetPosition.rid === rid ? Math.min(assetPosition.page, lastAssetPage) : 0;
  const assets = allAssets.slice(assetPage * PAGE, assetPage * PAGE + PAGE);
  const coverage = floorPct(c.fresh, c.in_report);
  const recPct = floorPct(c.recommendations, c.in_report), fcPct = floorPct(c.forecast_supported, c.in_report);

  // Recommendation actions across the report's securities, counted from the stored cards; labels are the stored ones.
  const byAction = new Map<string, Capsule>();
  for (const s of allAssets) {
    const key = s.action || "UNKNOWN";
    const cur = byAction.get(key) ?? { key, label: s.action_label || "Not stated", count: 0, accent: key === "BUY" };
    cur.count += 1; byAction.set(key, cur);
  }
  const capsules = [...byAction.values()].sort((x, y) => rank(x.key) - rank(y.key));
  const shownOpps = allOpportunities ? d.opportunities : d.opportunities.slice(0, 3);

  return (
    <div className="ob">
      <header className="ob-top">
        <div className="ob-title"><h1>Overview</h1><span>Report {asOf} · {meta.demo ? "DEMO data, fictional companies" : "your recorded data"}</span></div>
        <div className="ob-ctrls">
          <div className="ob-seg" role="group" aria-label="Portfolio history range">
            <button type="button" aria-pressed={historyRange === "30"} onClick={() => setHistoryRange("30")}>30 reports</button>
            <button type="button" aria-pressed={historyRange === "all"} onClick={() => setHistoryRange("all")}>All</button>
          </div>
          <span className="ob-ccy" title="All values are in Egyptian pounds as stored. The app does not convert currencies.">Values in EGP</span>
        </div>
      </header>
      {d.all_blocked ? <Note tone="warn" icon="block"><strong>No recommendations in this report.</strong> Required information is missing. <button type="button" className="btn small" onClick={() => go({ view: "system" }, true)}>Review data & system</button></Note> : null}

      <div className="ob-grid">
        {/* hero: recorded portfolio value */}
        <section className="ob-card ob-h1 ob-blue ob-hero" aria-labelledby="ob-hero-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in">
            <div className="ob-row ob-between ob-wrap"><h2 id="ob-hero-t" className="ob-ttl">Portfolio value</h2><span className="ob-legend"><i />Recorded in daily reports · EGP</span></div>
            <div className="ob-row ob-figrow">
              <div className="ob-total">{selectedEquity !== null ? <><span className="sr-only">{money(b.equity)}</span><DotFigure text={Math.round(selectedEquity).toLocaleString("en-US").replace("-", "−")} /><span className="ob-unit" aria-hidden="true">EGP</span></> : <span className="ob-na-big">{num(b.equity)}</span>}</div>
              <div className="ob-delta">
                {change !== null ? <><span className="ob-mono ob-acc">{change >= 0 ? "↑" : "↓"} {money(Math.abs(change))}{changePct !== null ? ` (${pct(changePct)})` : ""}</span>
                  <span className="ob-muted">Change in recorded value, {day(first!.date)} to {day(last!.date)}. Includes deposits and withdrawals.</span></>
                  : <span className="ob-muted">{selectedEquity === null ? "No total value is stored in this report." : "A change needs two recorded values."}</span>}
              </div>
            </div>
            {equity.isLoading ? <div className="ob-empty-chart" role="status">Loading recorded values…</div> : equity.error ? <ErrorBox error={equity.error} /> : <StreamChart points={points} label="Recorded portfolio value" />}
          </div><div className="ob-rim" />
        </section>

        {/* allocation of the stored total */}
        <section className="ob-card ob-h1 ob-graph ob-alloc" aria-labelledby="ob-alloc-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in">
            <div className="ob-row ob-between"><h2 id="ob-alloc-t" className="ob-ttl">Allocation</h2><span className="ob-chip ob-chip-soft">{qty(b.positions)} {b.positions === 1 ? "position" : "positions"}</span></div>
            {canSplit ? <TickGauge segments={segs}><strong>{holdingsPct}<sup>%</sup></strong><span>in holdings</span></TickGauge>
              : <div className="ob-na"><b>Not available</b><span>{splitReason}</span></div>}
            <div className="ob-list">
              {([["Holdings value", hv, "a"], ["Settled cash", cs, "b"], ["Pending, net", pn, "c"], ["Receivables", rc, "c"]] as const).map(([k, v, t], i) => (
                <div key={k} className={`ob-row ob-li${i ? " ob-rule" : ""}`}><i className={`ob-sw ob-sw-${t}`} /><span className="ob-li-k">{k}</span><span className="ob-mono ob-muted ob-li-p">{partPct(v)}</span><span className="ob-mono ob-li-v">{money(v)}</span></div>
              ))}
            </div>
            {canSplit ? <p className="ob-muted ob-fine">Shares of the stored total, whole percent rounded down.</p> : null}
            <button type="button" className="ob-wide-btn" onClick={() => go({ view: "portfolio" }, true)}><Icon name="wallet" size={16} /><span>View my portfolio</span><Icon name="arrow" size={14} /></button>
          </div><div className="ob-rim" />
        </section>

        {/* key figures */}
        <section className="ob-card ob-h2 ob-kpi ob-lime" aria-labelledby="ob-cash-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in">
            <div className="ob-row ob-between"><h2 id="ob-cash-t" className="ob-cap">Available cash</h2><span className="ob-chip">EGP</span></div>
            <div className="ob-kpi-fig"><Icon name="wallet" size={26} /><span className="ob-big">{num(b.available_cash)}</span></div>
            <p className="ob-kpi-foot">Settled cash {money(b.cash_settled)} · as of {asOf}</p>
          </div><div className="ob-rim" />
        </section>

        <section className="ob-card ob-h2 ob-kpi ob-glass" aria-labelledby="ob-cov-t">
          <div className="ob-in">
            <div className="ob-row ob-between"><h2 id="ob-cov-t" className="ob-cap">Current prices</h2><button type="button" className="ob-link-btn" aria-label="Review price coverage" onClick={() => go({ view: "system" }, true)}>Review</button></div>
            <div className="ob-row ob-between ob-base"><span className="ob-big ob-big-s">{share(c.fresh, c.in_report)}</span><span className="ob-mono ob-kpi-side">{coverage}%</span></div>
            <div className="ob-strip-wrap" role="meter" aria-label="Securities with a current price" aria-valuemin={0} aria-valuemax={c.in_report || 1} aria-valuenow={c.fresh}>
              <svg role="img" aria-label={`${coverage}% of securities have a current price`} className="sr-only" />
              <TickStrip share={c.in_report ? c.fresh / c.in_report : 0} />
            </div>
            <p className="ob-kpi-foot">{c.stale} old · {c.no_price} missing price</p>
          </div>
        </section>

        <section className="ob-card ob-h2 ob-kpi ob-glass" aria-labelledby="ob-hold-t">
          <div className="ob-in">
            <div className="ob-row ob-between"><h2 id="ob-hold-t" className="ob-cap">My holdings</h2><span className="ob-mono ob-muted">{money(b.holdings_value)}</span></div>
            <div className="ob-list ob-list-tight">
              {([["P", "Positions", qty(b.positions)], ["R", "Realised gains / losses", money(b.realized_pnl)], ["F", "Recorded fees", money(b.fees_total)]] as const).map(([l, k, v], i) => (
                <div key={k} className={`ob-row ob-li${i ? " ob-rule" : ""}`}><i className="ob-tile">{l}</i><span className="ob-li-k">{k}</span><span className="ob-mono ob-li-v">{v}</span></div>
              ))}
            </div>
          </div>
        </section>

        <section className="ob-card ob-h2 ob-kpi ob-glass" aria-labelledby="ob-res-t">
          <div className="ob-in">
            <div className="ob-row ob-between"><h2 id="ob-res-t" className="ob-cap">At a glance</h2><span className="ob-muted">{c.in_report} securities</span></div>
            {([["With a recommendation", c.recommendations, recPct], ["Forecast supported", c.forecast_supported, fcPct]] as const).map(([k, v, p]) => (
              <div key={k} className="ob-goal" title={`${p}% of securities in this report`}>
                <div className="ob-row ob-between"><span>{k}</span><span className="ob-mono">{share(v, c.in_report)}</span></div>
                <TickStrip share={c.in_report ? v / c.in_report : 0} ticks={40} tall={8} />
              </div>
            ))}
            <div className="ob-row ob-between ob-kpi-foot"><span>{d.holdings_need_attention.length ? <a href="#ov-attn">{d.holdings_need_attention.length} {d.holdings_need_attention.length === 1 ? "holding needs" : "holdings need"} a closer look</a> : "No holdings flagged"}</span><button type="button" className="ob-link-btn" onClick={() => go({ view: "research" }, true)}>Explore research</button></div>
          </div>
        </section>

        {/* supporting cards */}
        <section className="ob-card ob-h3 ob-pink ob-opps" id="ov-opps" aria-labelledby="ob-opps-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in ob-flow">
            <div className="ob-row ob-between"><div><h2 id="ob-opps-t" className="ob-ttl">Opportunities</h2><p className="ob-muted ob-sub">{d.opportunities.length} buy, sell or reduce {d.opportunities.length === 1 ? "suggestion" : "suggestions"} · horizon {d.primary_horizon} sessions</p></div></div>
            {!d.opportunities.length ? <div className="ob-na ob-na-left"><b>No buy or sell suggestions</b><span>Nothing in this report reached a buy, sell or reduce suggestion. Securities without enough data get no recommendation instead of a guess.</span></div>
              : <div className="ob-opps-list">{shownOpps.map((o, i) => <OpportunityRow key={o.security_id} c={o} primary={d.primary_horizon} first={i === 0} onOpen={() => open(o.security_id)} />)}</div>}
            {d.opportunities.length > 3 ? <button type="button" className="ob-pill-btn ob-more" aria-expanded={allOpportunities} onClick={() => setAllOpportunities(!allOpportunities)}>{allOpportunities ? "Show fewer suggestions" : `Show all ${d.opportunities.length} suggestions`}</button> : null}
            <p className="ob-muted ob-fine">Suggestions only. EGX Quant Lab never places orders; you decide and trade at your broker. {d.cost_model_label}</p>
          </div><div className="ob-rim" />
        </section>

        <section className="ob-card ob-h3 ob-copper ob-assets" id="ov-assets" aria-labelledby="ob-assets-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in ob-flow">
            <div className="ob-row ob-between"><h2 id="ob-assets-t" className="ob-ttl">Followed assets</h2><span className="ob-muted">Last 30 stored closes</span></div>
            <div className="ob-row ob-between ob-base"><span className="ob-big">{allAssets.length}</span><span className="ob-muted">securities in this report · {c.universe} in the followed universe</span></div>
            {c.in_report ? <div className="ob-split" aria-hidden="true">
              <div className="ob-split-bar">{[c.fresh, c.stale, c.no_price].map((v, i) => v ? <span key={i} style={{ flexGrow: v }} className={`ob-split-${i}`} /> : null)}</div>
              <div className="ob-split-l ob-mono"><span>Current {c.fresh}</span><span>Old {c.stale}</span><span>Missing {c.no_price}</span></div>
            </div> : null}
            {securities.isLoading ? <Loading what="Loading assets" /> : securities.error ? <ErrorBox error={securities.error} /> : !assets.length
              ? <div className="ob-na ob-na-left"><b>No assets in this report</b><span>The report lists no followed securities.</span></div>
              : <div className="ob-assets-list">{assets.map((card, i) => <AssetRow key={card.security_id} card={card} rid={rid} first={i === 0} onOpen={() => open(card.security_id)} />)}</div>}
            <div className="ob-row ob-between ob-pager">
              <span className="ob-muted" role="status">{allAssets.length ? `Showing ${assetPage * PAGE + 1}–${assetPage * PAGE + assets.length} of ${allAssets.length}` : ""}</span>
              <span className="ob-row">{allAssets.length > PAGE ? <><button type="button" className="ob-icon-btn" aria-label="Previous assets" disabled={assetPage === 0} onClick={() => setAssetPosition({ rid, page: assetPage - 1 })}>‹</button><button type="button" className="ob-icon-btn" aria-label="Next assets" disabled={assetPage === lastAssetPage} onClick={() => setAssetPosition({ rid, page: assetPage + 1 })}>›</button></> : null}
                <button type="button" className="ob-pill-btn" onClick={() => go({ view: "stock", stock: undefined }, true)}>View all</button></span>
            </div>
          </div><div className="ob-rim" />
        </section>

        <section className="ob-card ob-h3 ob-green ob-actions" aria-labelledby="ob-act-t">
          <div className="ob-g" /><div className="ob-core" />
          <div className="ob-in ob-flow">
            <h2 id="ob-act-t" className="ob-ttl">Recommendations</h2>
            <div className="ob-base"><span className="ob-big ob-big-s">{share(c.recommendations, c.in_report)}</span></div>
            <p className="ob-muted ob-sub">Securities by stored action in this report</p>
            {securities.isLoading ? <Loading what="Counting actions" /> : capsules.length ? <>
              <Capsules items={capsules} />
              <CapsuleLegend items={capsules} />
              <p className="sr-only">{capsules.map((x) => `${x.label}: ${x.count}`).join(", ")}</p>
            </> : <div className="ob-na ob-na-left"><b>Not available</b><span>No securities are listed in this report.</span></div>}
          </div><div className="ob-rim" />
        </section>
      </div>

      {points.length ? <details className="ob-details"><summary>View recorded portfolio values ({points.length})</summary><div className="table-wrap"><table><thead><tr><th scope="col">Date</th><th scope="col" className="num">Value (EGP)</th></tr></thead><tbody>{points.map((p) => <tr key={p.date}><td>{day(p.date)}</td><td className="num">{money(p.value)}</td></tr>)}</tbody></table></div></details> : null}
      {!b.positions && b.equity === null ? <p className="small muted">No holdings or cash recorded yet. Record them on the Portfolio page.</p> : null}

      {d.holdings_need_attention.length ? (
        <Section title="Check these holdings" id="ov-attn">
          {d.holdings_need_attention.map((h) => (
            <div key={h.security_id} className="ob-card ob-glass ob-plain ob-row ob-between">
              <div>
                <strong>{h.ticker}</strong> · <span dir="auto">{h.display_name}</span>: you hold {qty(h.held_shares)} shares
                <PlainList items={h.reasons} max={3} showCategory={false} />
              </div>
              <button type="button" className="btn small" aria-label={`Review ${h.ticker} holding`} onClick={() => open(h.security_id)}>Open details</button>
            </div>
          ))}
        </Section>
      ) : null}
      {b.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>)}

      <div className="ob-lower">
        <div className="ob-card ob-glass ob-plain"><SimpleAssistant onOpenLibrary={() => go({ view: "research" }, true)} /></div>
        <div className="ob-card ob-glass ob-plain ob-profile"><span className="ob-cap">Investment style</span><strong>{report.profile_label ?? report.profile_id ?? "Not recorded"}</strong><p className="ob-muted">{report.strategy ? `Strategy: ${report.strategy}` : "No strategy approved: baseline forecasts only."}</p></div>
      </div>

      <ContextLine meta={meta} />
      <details className="ob-details"><summary>Report checks & data status</summary><div className="inner stack">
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
          <div key={i} className="ob-card ob-glass ob-plain stack" style={{ gap: 4 }}>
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

      <details className="ob-details">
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
