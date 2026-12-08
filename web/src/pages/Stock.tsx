import { useQuery } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import type { PageProps } from "../App";
import { StrategyEvidence } from "./strategyEvidence";
import { api } from "../api";
import { DatedLine, ForecastRecord, RangeBars } from "../charts";
import { day, isHttpUrl, matches, money, num, pct, qty, stamp, UNAVAILABLE } from "../lib";
import type { TCardBrief, TConfirmedNumericFactOut, TNumericFactProposalOut, TSecurityDetail } from "../schemas";
import { BCard, BHead, BNa, BPage } from "../shell/Bento";
import { SimplePageNav } from "../simple/SimplePageNav";
import { ScrollRegion } from "../scrollRegion";
import {
  ActionBadge, ArabicName, type Column, ContextLine, Empty, ErrorBox, SourceAddress, Loading, Note, Pill, PlainList, PriceStatus, Table,
} from "../ui";

const ACTIONS = ["BUY", "SELL", "REDUCE", "AVOID", "HOLD", "WATCH", "ABSTAIN"];

export function StockFinder({ cards, selected, onPick }: { cards: TCardBrief[]; selected?: string; onPick: (sid: string) => void }) {
  const [text, setText] = useState("");
  const [action, setAction] = useState("");
  const [status, setStatus] = useState("");
  const [held, setHeld] = useState(false);
  const shown = cards.filter((c) => matches(text, [c.ticker, c.name_en, c.name_ar, c.security_id])
    && (!action || c.action === action) && (!status || c.price_status === status) && (!held || c.held_shares !== null));
  const cols: Column<TCardBrief>[] = [
    { key: "ticker", label: "Ticker", render: (c) => <strong>{c.ticker}</strong> },
    {
      key: "name",
      label: "Company",
      render: (c) => (
        <>
          {c.name_en ? <bdi dir="auto">{c.name_en}</bdi> : null}
          {c.name_en && c.name_ar ? " · " : null}
          {c.name_ar ? <ArabicName text={c.name_ar} /> : !c.name_en ? c.display_name : null}
        </>
      ),
    },
    { key: "action", label: "Recommendation", render: (c) => <ActionBadge action={c.action} label={c.action_label} /> },
    { key: "price", label: "Price (EGP)", num: true, render: (c) => (c.price === null ? UNAVAILABLE : num(c.price)) },
    { key: "date", label: "Price date", render: (c) => day(c.price_session), hidePhone: true },
    { key: "held", label: "Held", render: (c) => (c.held_shares !== null ? qty(c.held_shares) : ""), hidePhone: true },
  ];
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field" style={{ flex: "2 1 220px" }}>
          Search by ticker, English or Arabic name
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. COMI, bank, البنك" dir="auto" />
        </label>
        <label className="field">
          Recommendation
          <select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All</option>
            {ACTIONS.filter((a) => cards.some((c) => c.action === a)).map((a) => (
              <option key={a} value={a}>{cards.find((c) => c.action === a)?.action_label ?? a}</option>
            ))}
          </select>
        </label>
        <label className="field">
          Price
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option><option value="CURRENT">Current</option><option value="STALE">Old</option>
            <option value="NONE">No price</option>
          </select>
        </label>
        <label className="row small" style={{ gap: 6, minHeight: 40 }}>
          <input type="checkbox" checked={held} onChange={(e) => setHeld(e.target.checked)} style={{ minHeight: 0 }} /> Only held
        </label>
        {text || action || status || held ? <button type="button" className="btn small" onClick={() => { setText(""); setAction(""); setStatus(""); setHeld(false); }}>Clear filters</button> : null}
      </div>
      <p className="tiny" style={{ margin: 0 }} aria-live="polite">Showing {shown.length} of {cards.length}. Select a row to open it.</p>
      <ScrollRegion style={{ maxHeight: 360, overflowY: "auto" }} label="Securities">
        <Table columns={cols} rows={shown} rowKey={(c) => c.security_id} onRow={(c) => onPick(c.security_id)} selected={selected}
          empty="No security matches this search." />
      </ScrollRegion>
    </div>
  );
}

function formatScaledValue(scaled: number, currency: string): string {
  return `${scaled.toLocaleString("en-US")} ${currency}`;
}

function formatUnit(currency: string, mult: number): string {
  if (mult === 1_000) return `${currency} thousands (×1,000)`;
  if (mult === 1_000_000) return `${currency} millions (×1,000,000)`;
  return `${currency} ×${mult.toLocaleString("en-US")}`;
}

function FilingReference({ url, documentId, page }: { url?: string | null; documentId: string; page: number }) {
  if (isHttpUrl(url)) {
    return (
      <a href={url} target="_blank" rel="noopener noreferrer" style={{ overflowWrap: "anywhere", wordBreak: "break-word" }}>
        {url}
      </a>
    );
  }
  return <SourceAddress href={`${documentId} (p.${page})`} />;
}

/** Source-verified earnings figures & provenance drawer inside Stock Detail (T-105).
 *  Supports verified, pending, and unavailable states, full keyboard navigation, and iPhone viewports. */
function EarningsEvidenceCard({ securityId }: { securityId: string }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["numeric-facts", securityId],
    queryFn: () => api.numericFacts({ security_id: securityId }),
    enabled: typeof api.numericFacts === "function",
  });

  const confirmed: TConfirmedNumericFactOut[] = q.data?.data.confirmed ?? [];
  const proposals: TNumericFactProposalOut[] = q.data?.data.proposals ?? [];
  const pending = proposals.filter((p) => p.status === "CANDIDATE");
  const rejected = proposals.filter((p) => p.status === "REJECTED");

  const statusPill = q.isLoading ? (
    <Pill tone="neutral">Loading</Pill>
  ) : confirmed.length > 0 ? (
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      <Pill tone="good">Verified</Pill>
      {pending.length > 0 ? <Pill tone="warn">{pending.length} revision pending</Pill> : null}
    </div>
  ) : pending.length > 0 ? (
    <Pill tone="warn">Pending verification</Pill>
  ) : (
    <Pill tone="neutral">Unavailable</Pill>
  );

  const toggle = (id: string) => setOpenId((cur) => (cur === id ? null : id));

  return (
    <BCard tone="glass" span="aq-span-12" id="st-earnings" title="Earnings evidence" flow>
      <BHead
        id="st-earnings"
        title="Earnings evidence"
        sub="Source-verified financial figures. Select a figure to inspect its filing provenance."
        side={statusPill}
      />
      {q.isLoading ? (
        <p className="ob-muted small" role="status">Loading earnings evidence…</p>
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : confirmed.length > 0 ? (
        <div className="stack" style={{ gap: 10, minWidth: 0 }}>
          {confirmed.map((f) => {
            const isOpen = openId === f.fact_id;
            const panelId = `st-prov-${f.fact_id}`;
            return (
              <div key={f.fact_id} className="stack" style={{ gap: 8, minWidth: 0 }}>
                <button
                  type="button"
                  className="btn"
                  aria-expanded={isOpen}
                  aria-controls={panelId}
                  onClick={() => toggle(f.fact_id)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" && isOpen) setOpenId(null);
                  }}
                  style={{
                    width: "100%",
                    minHeight: 48,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: 8,
                    textAlign: "left",
                    padding: "10px 14px",
                  }}
                >
                  <span className="stack" style={{ gap: 2, minWidth: 0 }}>
                    <strong>{f.row_label}</strong>
                    <span className="small" style={{ color: "inherit" }}>
                      {f.fiscal_period_label} · {f.reporting_basis} · Page {f.page_number} · Verified (rev {f.revision_number})
                    </span>
                  </span>
                  <span className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <strong className="ob-mono">{formatScaledValue(f.scaled_value, f.currency)}</strong>
                    <span className="small" style={{ color: "inherit" }}>{isOpen ? "Hide provenance" : "Show provenance"}</span>
                  </span>
                </button>
                {isOpen ? (
                  <div
                    id={panelId}
                    role="region"
                    aria-label={`Provenance for ${f.row_label}`}
                    className="card stack"
                    style={{ gap: 8, minWidth: 0 }}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setOpenId(null);
                    }}
                  >
                    <dl className="aq-kv">
                      <dt>Verification status</dt>
                      <dd>
                        <Pill tone="good">Verified</Pill>{" "}
                        <span className="tiny">
                          CONFIRMED · rev {f.revision_number} · checker {f.second_checker_id ?? "n/a"}
                        </span>
                      </dd>
                      <dt>Filing link</dt>
                      <dd><FilingReference url={f.source_url} documentId={f.document_id} page={f.page_number} /></dd>
                      <dt>Page &amp; row</dt>
                      <dd>Page {f.page_number} · {f.row_label} ({f.column_label})</dd>
                      <dt>Period</dt>
                      <dd>{f.fiscal_period_label} ({f.period_start} to {f.period_end})</dd>
                      <dt>Basis</dt>
                      <dd>{f.reporting_basis}</dd>
                      <dt>Unit &amp; printed value</dt>
                      <dd className="ob-mono">
                        {f.raw_cell_text} · {formatUnit(f.currency, f.unit_multiplier)} → {formatScaledValue(f.scaled_value, f.currency)}
                      </dd>
                      <dt>Clocks</dt>
                      <dd className="tiny">
                        Published {f.release_ts ? stamp(f.release_ts) : f.source_release_date
                          ? `${f.source_release_date} (time unavailable)` : "date unavailable"} · Observed {stamp(f.observed_ts)}
                        {f.verified_at ? ` · Verified ${stamp(f.verified_at)}` : ""}
                      </dd>
                      <dt>Evidence &amp; document hash</dt>
                      <dd className="tiny">
                        Evidence <code>{f.evidence_sha256.slice(0, 16)}</code> ·{" "}
                        {f.document_sha256 ? <>Document <code>{f.document_sha256.slice(0, 16)}</code></> : "Document bytes not retained"}
                      </dd>
                    </dl>
                  </div>
                ) : null}
              </div>
            );
          })}
          {pending.length > 0 ? (
            <Note tone="warn">
              {pending.length} newer revision{pending.length === 1 ? " is" : "s are"} pending independent second check; the previously verified figure remains active until confirmed.
            </Note>
          ) : null}
        </div>
      ) : pending.length > 0 ? (
        <div className="stack" style={{ gap: 10, minWidth: 0 }}>
          <Note tone="warn">
            Pending independent second check. Unverified candidate figures are shown for provenance inspection only and are excluded from confirmed results.
          </Note>
          {pending.map((p) => {
            const isOpen = openId === p.fact_id;
            const panelId = `st-prov-${p.fact_id}`;
            const scaled = p.raw_numeric_value === 0 || p.sign === 0
              ? 0
              : Math.abs(p.raw_numeric_value) * p.sign * p.unit_multiplier;
            return (
              <div key={p.fact_id} className="stack" style={{ gap: 8, minWidth: 0 }}>
                <button
                  type="button"
                  className="btn"
                  aria-expanded={isOpen}
                  aria-controls={panelId}
                  onClick={() => toggle(p.fact_id)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" && isOpen) setOpenId(null);
                  }}
                  style={{
                    width: "100%",
                    minHeight: 48,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: 8,
                    textAlign: "left",
                    padding: "10px 14px",
                  }}
                >
                  <span className="stack" style={{ gap: 2, minWidth: 0 }}>
                    <strong>{p.row_label}</strong>
                    <span className="small" style={{ color: "inherit" }}>
                      {p.fiscal_period_label} · {p.reporting_basis} · Page {p.page_number} · Pending verification
                    </span>
                  </span>
                  <span className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <span className="ob-mono">{formatScaledValue(scaled, p.currency)}</span>
                    <span className="small" style={{ color: "inherit" }}>{isOpen ? "Hide provenance" : "Show provenance"}</span>
                  </span>
                </button>
                {isOpen ? (
                  <div
                    id={panelId}
                    role="region"
                    aria-label={`Provenance for ${p.row_label}`}
                    className="card stack"
                    style={{ gap: 8, minWidth: 0 }}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setOpenId(null);
                    }}
                  >
                    <dl className="aq-kv">
                      <dt>Verification status</dt>
                      <dd>
                        <Pill tone="warn">Pending verification</Pill>{" "}
                        <span className="tiny">CANDIDATE ({p.reasons.join(", ") || "SECOND_CHECK_REQUIRED"})</span>
                      </dd>
                      <dt>Filing link</dt>
                      <dd><FilingReference url={p.source_url} documentId={p.document_id} page={p.page_number} /></dd>
                      <dt>Page &amp; row</dt>
                      <dd>Page {p.page_number} · {p.row_label} ({p.column_label})</dd>
                      <dt>Period</dt>
                      <dd>{p.fiscal_period_label} ({p.period_start} to {p.period_end})</dd>
                      <dt>Basis</dt>
                      <dd>{p.reporting_basis}</dd>
                      <dt>Unit &amp; printed value</dt>
                      <dd className="ob-mono">
                        {p.raw_cell_text} · {formatUnit(p.currency, p.unit_multiplier)} (unconfirmed)
                      </dd>
                    </dl>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : (
        <BNa left title="Unavailable">
          {rejected.length > 0
            ? `No verified earnings figures are available. Prior candidate rejected/quarantined (${rejected[0]?.reasons.join(", ") || "gate rejected"}).`
            : "No source-verified or pending earnings figures are stored for this security."}
        </BNa>
      )}
    </BCard>
  );
}

/** One security in the Overview's card system (T-053): the price chart leads, the recommendation sits beside it, then
 *  key figures, the forecast and review conditions, risk and news. Full width on Stock details; inside a narrow panel of
 *  the Advanced workspace a container query stacks the cards. Every figure is the stored one, or says it is missing. */
export function SecurityPanel({ d, rid, theme, mode, evidence }: { d: TSecurityDetail; rid: string; theme: string; mode?: "demo" | "real"; evidence?: ReactNode }) {
  const c = d.card;
  const primary = d.forecasts.find((f) => f.horizon === d.primary_horizon);
  const hasPrimary = !!primary && primary.kind !== "none" && primary.kind !== "abstained";
  const prices = useQuery({ queryKey: ["prices", rid, c.security_id], queryFn: () => api.prices(rid, c.security_id, 250) });
  const liveFeed = useQuery({
    queryKey: ["aer"],
    queryFn: api.aerOverview,
    enabled: mode === "real",
    retry: false,
  });
  const baseTicker = c.ticker.trim().toUpperCase().split(".")[0] ?? "";
  const liveData = liveFeed.data?.data;
  const liveQuote = liveData?.status === "AVAILABLE"
    ? liveData.quotes.find((q) => q.ticker.trim().toUpperCase().split(".")[0] === baseTicker)
    : undefined;
  const liveEvents = liveData?.status === "AVAILABLE"
    ? liveData.events.filter((ev) => ev.ticker.trim().toUpperCase().split(".")[0] === baseTicker)
    : [];
  const liveNews = liveData?.status === "AVAILABLE"
    ? liveData.news.filter((n) => (n.ticker ?? "").trim().toUpperCase().split(".")[0] === baseTicker)
    : [];
  const points = useMemo(() => (prices.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [prices.data]);
  const lastPlotted = points.length ? points[points.length - 1]!.date : null;
  const chartLaggingPrice = Boolean(lastPlotted && c.price_session && lastPlotted < c.price_session);
  const chartAheadOfPrice = Boolean(lastPlotted && c.price_session && lastPlotted > c.price_session);
  const rt = d.modeled_round_trip as { fees?: string; orders?: number } | null;
  return (
    <div className="aq-sec stack">
      <SimplePageNav links={[["st-price", "Price history"], ["st-earnings", "Earnings evidence"], ["st-fc", "Forecast"], ["st-risk", "Risk"], ["st-exit", "When to review"], ["st-news", "News"]]} />
      <div className="ob-grid">
        {/* the price chart leads */}
        <BCard tone="blue" span="aq-span-8 aq-on-grad" tall={1} id="st-price" title="Price history">
          <div className="ob-row ob-between ob-wrap">
            <div className="aq-head-l">
              <h2 id="st-price-t" className="ob-ttl">{c.ticker} · <span dir="auto">{c.name_en ?? c.display_name}</span></h2>
              <p className="ob-muted ob-sub">{c.name_ar ? <><ArabicName text={c.name_ar} /> · </> : null}Price history · Security ID {c.security_id}</p>
            </div>
            <span className="ob-legend"><i />Stored closes · {c.currency}</span>
          </div>
          <div className="ob-row ob-figrow">
            <div className="ob-total"><span className="aq-fig-l">{c.price === null ? UNAVAILABLE : num(c.price)}</span>
              {c.price !== null ? <span className="ob-unit">{c.currency}</span> : null}</div>
            <div className="ob-delta">
              <span><PriceStatus status={c.price_status} /></span>
              <span className="ob-muted">
                {c.price !== null
                  ? <>Last price: closing price on {day(c.price_session)}.</>
                  : "No usable price is stored (reason unresolved without affirmative dated exchange evidence)."}
                {c.price_status === "STALE"
                  ? " Newer prices are missing before the report session; without affirmative dated exchange evidence, the reason (no trades, suspension, or missing capture) is unresolved."
                  : ""}
                {lastPlotted ? <> Chart ends on {day(lastPlotted)}.</> : null}
              </span>
            </div>
          </div>
          {chartLaggingPrice && lastPlotted && c.price_session ? (
            <p className="small" role="alert" style={{ margin: "6px 0" }}>
              Chart ends on {day(lastPlotted)}; the stored price date ({day(c.price_session)}) is outside the plotted history.
            </p>
          ) : null}
          {chartAheadOfPrice && lastPlotted && c.price_session ? (
            <p className="small" role="alert" style={{ margin: "6px 0" }}>
              Date disagreement: stored price is dated {day(c.price_session)}, while the plotted history ends on {day(lastPlotted)}. Both dates are preserved.
            </p>
          ) : null}
          {prices.isLoading ? <div className="ob-empty-chart" role="status">Loading prices…</div> : prices.error ? <ErrorBox error={prices.error} /> : (
            <div className="aq-chart">
              <DatedLine points={points} theme={theme} label={`${c.ticker} closing prices`} height={250} />
              <div className="ob-muted ob-fine">{prices.data ? <ContextLine meta={prices.data.meta} /> : null}
                <p>
                  {lastPlotted ? <>Last plotted close: {day(lastPlotted)}. </> : null}
                  {prices.data?.data.note} Data origin: {prices.data?.data.origin_label}.
                </p></div>
            </div>
          )}
        </BCard>

        {/* the recommendation beside it */}
        <BCard tone="graph" span="aq-span-4" tall={1} id="st-rec" title="Recommendation">
          <BHead id="st-rec" title="Recommendation" side={<span className="ob-chip ob-chip-soft">{c.held_shares !== null ? `You hold ${qty(c.held_shares)} shares` : "Not held"}</span>} />
          <div><ActionBadge action={c.action} label={c.action_label} /></div>
          <p className="aq-fig">{c.action_label}</p>
          <p className="ob-muted">{c.action_explain}</p>
          <PlainList items={d.recommendation_reasons} />
          {d.proposed_qty_change !== null ? (
            <Note tone="order">
              Suggested change: {qty(d.proposed_qty_change)} shares. <strong>Not executed</strong>: you decide and place
              any order yourself at your broker.
            </Note>
          ) : null}
          {rt?.fees ? <p className="ob-muted ob-fine">Modeled fees for buying and later selling this size: {rt.fees} EGP ({rt.orders ?? "?"} orders). {d.cost_model_label}</p> : null}
          {evidence}
        </BCard>

        {/* key figures */}
        <BCard tone="lime" span="ob-kpi" tall={2} id="st-k-fc" title="Middle forecast">
          <BHead id="st-k-fc" cap title={`Middle forecast · ${d.primary_horizon} sessions`} />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{hasPrimary ? num(primary!.median) : UNAVAILABLE}</span></div>
          <p className="ob-kpi-foot">{hasPrimary && primary!.low90 !== null && primary!.high90 !== null
            ? `Central 90% interval ${num(primary!.low90)} – ${num(primary!.high90)}` : "No forecast is stored for the main horizon."}</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="st-k-net" title="After modeled fees">
          <BHead id="st-k-net" cap title="After modeled fees" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{c.net_opportunity === null ? UNAVAILABLE : pct(c.net_opportunity)}</span></div>
          <p className="ob-kpi-foot">{c.net_opportunity === null ? "No after-fee estimate is stored for this security." : `Middle forecast after modeled fees over ${d.primary_horizon} sessions. A forecast, not a promise.`}</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="st-k-risk" title="Risk level">
          <BHead id="st-k-risk" cap title="Risk level" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.risk.label}</span></div>
          <p className="ob-kpi-foot">Typical yearly swing: {d.risk.volatility_ann === null ? UNAVAILABLE : pct(d.risk.volatility_ann, false)}</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="st-k-share" title="Share of your portfolio">
          <BHead id="st-k-share" cap title="Share of your portfolio" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.risk.concentration === null ? UNAVAILABLE : pct(d.risk.concentration, false)}</span></div>
          <p className="ob-kpi-foot">Sessions to sell within the volume limit: {d.risk.days_to_exit === null ? UNAVAILABLE : num(d.risk.days_to_exit)}</p>
        </BCard>

        {/* earnings evidence & provenance (T-105) */}
        <EarningsEvidenceCard securityId={c.security_id} />

        {/* forecast and review conditions */}
        <BCard tone="glass" span="aq-span-12" id="st-fc" title="Forecast" flow>
          <BHead id="st-fc" title="Forecast" sub="Ranges per horizon, never a path into the future" />
          {!d.forecasts.some((f) => f.kind !== "none" && f.kind !== "abstained") ? (
            <Note tone="neutral" icon="block">No forecast is available for this security in this report. The system does not make one up when data is missing.</Note>
          ) : (
            <>
              {c.action === "ABSTAIN" ? (
                <Note tone="warn">This security has no recommendation because required information is missing. The forecast below is stored but unverified: treat it as background only.</Note>
              ) : null}
              <RangeBars forecasts={d.forecasts} />
              <ScrollRegion className="table-wrap" label="Forecast by horizon">
                <table>
                  <thead>
                    <tr><th scope="col">Horizon</th><th scope="col">What is stored</th><th scope="col" className="num">Middle</th>
                      <th scope="col" className="num">Central 50% interval</th><th scope="col" className="num">Central 90% interval</th></tr>
                  </thead>
                  <tbody>
                    {d.forecasts.map((f) => (
                      <tr key={f.horizon}>
                        <td>{f.horizon} sessions{f.horizon === d.primary_horizon ? " (main)" : ""}</td>
                        <td className="small">{f.semantics}{f.reasons.length ? <PlainList items={f.reasons} showCategory={false} /> : null}</td>
                        <td className="num">{f.kind === "none" || f.kind === "abstained" ? UNAVAILABLE : num(f.median)}</td>
                        <td className="num">{f.low50 !== null && f.high50 !== null ? `${num(f.low50)} – ${num(f.high50)}` : UNAVAILABLE}</td>
                        <td className="num">{f.low90 !== null && f.high90 !== null ? `${num(f.low90)} – ${num(f.high90)}` : UNAVAILABLE}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollRegion>
              <p className="tiny">{d.forecast_note}{primary && primary.anchor !== null ? ` Compared with the last price used (${money(primary.anchor)}).` : ""}{" "}
                Prices can and do end outside these ranges, and the past may not repeat.</p>
              {c.net_opportunity !== null ? <p className="small">Middle forecast after modeled fees ({d.primary_horizon} sessions): <strong>{pct(c.net_opportunity)}</strong>. {d.cost_model_label}</p> : null}
            </>
          )}
          <div className="card stack" style={{ gap: 6 }}>
            <ForecastRecord cal={d.calibration} label={d.confidence_label} explain={d.confidence_explain}
              horizons={d.forecasts.map((f) => f.horizon)} />
            {d.calibration ? <p className="tiny" style={{ margin: 0 }}>{d.calibration.sample}</p> : null}
          </div>
        </BCard>

        <BCard tone="pink" span="aq-span-4" id="st-exit" title="When to look again" flow>
          <BHead id="st-exit" title="When to look again" />
          {d.exit_conditions.length ? <ul className="points">{d.exit_conditions.map((e, i) => <li key={i}>{e}</li>)}</ul>
            : <div className="ob-na ob-na-left"><b>None stored</b><span>No reevaluation conditions were stored.</span></div>}
        </BCard>

        {/* risk and news */}
        <BCard tone="glass" span="aq-span-4" id="st-risk" title="Risk" flow>
          <BHead id="st-risk" title="Risk" />
          <div><strong>{d.risk.label}</strong> <span className="small muted">{d.risk.explain}</span></div>
          <dl className="aq-kv">
            <dt>Typical yearly swing (volatility)</dt><dd className="ob-mono">{d.risk.volatility_ann === null ? UNAVAILABLE : pct(d.risk.volatility_ann, false)}</dd>
            <dt>Worst 1 in 20 past 20-session moves</dt><dd className="ob-mono">{d.risk.downside_q05_20d === null ? UNAVAILABLE : `${pct(d.risk.downside_q05_20d)} or worse`}</dd>
            <dt>Share of your portfolio</dt><dd className="ob-mono">{d.risk.concentration === null ? UNAVAILABLE : pct(d.risk.concentration, false)}</dd>
            <dt>Sessions to sell within the volume limit</dt><dd className="ob-mono">{d.risk.days_to_exit === null ? UNAVAILABLE : num(d.risk.days_to_exit)}</dd>
          </dl>
          {d.risk.vetoes.length ? <><strong className="small">Risk limits that apply</strong><PlainList items={d.risk.vetoes} showCategory={false} /></> : null}
        </BCard>

        <BCard tone="copper" span="aq-span-4" id="st-news" title="News and sources" flow>
          <BHead id="st-news" title="News and sources" sub={`${d.news.length + liveNews.length} ${d.news.length + liveNews.length === 1 ? "item" : "items"} linked to this security`} />
          {liveQuote || liveEvents.length ? (
            <div className="ob-opp" style={{ paddingTop: 0 }}>
              {liveQuote ? (
                <div className="ob-muted ob-fine">
                  Live market snapshot: {liveQuote.close !== null ? `${num(liveQuote.close)} EGP` : UNAVAILABLE}
                  {liveQuote.change_pct !== null ? ` (${liveQuote.change_pct >= 0 ? "+" : ""}${liveQuote.change_pct.toFixed(2)}%)` : ""}
                  {liveQuote.pe_ttm !== null ? ` · P/E ${liveQuote.pe_ttm.toFixed(1)}` : ""}
                  {liveQuote.div_yield !== null ? ` · Div ${liveQuote.div_yield.toFixed(2)}%` : ""}
                </div>
              ) : null}
              {liveEvents.slice(0, 2).map((ev) => (
                <div key={ev.event_id} className="ob-muted ob-fine">
                  {ev.event_type} · {ev.event_date ?? "Date TBD"}{ev.amount_egp ? ` · EGP ${ev.amount_egp}` : ""}
                </div>
              ))}
            </div>
          ) : null}
          {!d.news.length && !liveNews.length ? (
            <div className="ob-na ob-na-left"><b>No news</b><span>No news linked to this security in this report or live feed.</span></div>
          ) : (
            <>
              {d.news.map((n, i) => (
                <div key={`rep-${i}`} className={`ob-opp${i ? " ob-rule" : ""}`}>
                  <div dir="auto">{n.fact}</div>
                  <div className="ob-muted ob-fine">Source: {n.sources.length ? n.sources.map((s, j) => <span key={j}>{j ? ", " : ""}<SourceAddress href={s} /></span>) : "not recorded"}.{" "}
                    {n.interpretation ? <>AI-written scenario (may be wrong): {n.interpretation}</> : "Shown as published, without interpretation."}</div>
                </div>
              ))}
              {liveNews.slice(0, 4).map((n, i) => (
                <div key={`live-${n.article_hash}`} className={`ob-opp${d.news.length || i ? " ob-rule" : ""}`}>
                  <div dir="auto">
                    {isHttpUrl(n.url)
                      ? <a href={n.url} target="_blank" rel="noopener noreferrer">{n.headline}</a>
                      : n.headline}
                  </div>
                  <div className="ob-muted ob-fine">
                    {n.source} · {n.sentiment}{n.is_material ? " · Material" : ""}
                    {n.takeaway ? ` — ${n.takeaway}` : ""}
                  </div>
                </div>
              ))}
            </>
          )}
        </BCard>
      </div>

      <details>
        <summary>Technical details</summary>
        <div className="inner"><pre className="small" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{JSON.stringify(d.technical, null, 1)}</pre></div>
      </details>
    </div>
  );
}

export function StockPage({ rid, report, url, go, theme, mode }: PageProps) {
  const list = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid) });
  const cards = list.data?.data.securities ?? [];
  // The security the address names, or (only when it names none) the first one. A named security that is not in this
  // report, or a value that is not a valid identifier, is shown as unavailable: another security is never put in its place.
  const badAddress = !url.stock && !!url.invalid?.includes("stock");
  const unavailable = badAddress ? "The security in the address is not a valid identifier."
    : url.stock && list.data && !cards.some((c) => c.security_id === url.stock)
      ? `${url.stock} is not in this report (${report.as_of_session}).` : null;
  const sid = unavailable ? undefined : url.stock ?? cards[0]?.security_id;
  // the detail is read only once the report's list has confirmed the security is in it
  const detail = useQuery({ queryKey: ["security", rid, sid], queryFn: () => api.security(rid, sid!), enabled: !!sid && !!list.data });
  const pick = (s: string) => {
    const invalid = url.invalid?.filter((x) => x !== "stock");
    go({ stock: s, invalid: invalid?.length ? invalid : undefined }, true);
  };
  if (list.isLoading) return <Loading what="Loading securities" />;
  if (list.error || !list.data) return <ErrorBox error={list.error} />;
  if (!cards.length) return <div className="ob aq-page"><Empty title="No securities in this report">Run the daily report to see securities here.</Empty></div>;
  return (
    <BPage title="Stock details" sub={`Report ${day(report.as_of_session)} · ${list.data.meta.demo ? "DEMO data, fictional companies" : "your recorded data"}`}
      ctrls={<span className="ob-ccy" title="Prices are shown in the currency stored with each security. The app does not convert currencies.">Values as stored</span>}>
      <ContextLine meta={list.data.meta} />
      {unavailable ? <Note tone="warn">{unavailable} Choose a security below; no other security is shown in its place.</Note> : null}
      {/* The price chart leads (T-054): the finder stays closed whenever a security is shown, the first one included, and
          opens only when there is none to show. Its summary names the shown security so the choice stays visible. */}
      <details className="aq-finder" open={!sid || !!unavailable}>
        <summary>{sid ? <>Showing <strong>{cards.find((c) => c.security_id === sid)?.ticker ?? sid}</strong> · Find another security ({cards.length} in this report)</>
          : <>Find a security ({cards.length} in this report)</>}</summary>
        <div className="inner"><StockFinder cards={cards} selected={sid} onPick={pick} /></div>
      </details>
      {detail.isLoading ? <Loading what="Loading the security" /> : detail.error ? <ErrorBox error={detail.error} />
        : detail.data ? <SecurityPanel d={detail.data.data} rid={rid} theme={theme} mode={mode} evidence={<StrategyEvidence report={report} url={url} go={go} />} /> : null}
    </BPage>
  );
}
