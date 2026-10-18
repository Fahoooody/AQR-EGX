import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { DatedLine, ForecastRecord, RangeBars } from "../charts";
import { day, matches, money, num, pct, qty, UNAVAILABLE } from "../lib";
import type { TCardBrief, TSecurityDetail } from "../schemas";
import { SimplePageNav } from "../simple/SimplePageNav";
import {
  ActionBadge, ArabicName, type Column, ContextLine, Empty, ErrorBox, SourceAddress, Loading, Note, PlainList, PriceStatus,
  Section, Table,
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
    { key: "name", label: "Company", render: (c) => <>{c.name_en ?? <ArabicName text={c.name_ar} />}</> },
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
      <div style={{ maxHeight: 360, overflowY: "auto" }}>
        <Table columns={cols} rows={shown} rowKey={(c) => c.security_id} onRow={(c) => onPick(c.security_id)} selected={selected}
          empty="No security matches this search." />
      </div>
    </div>
  );
}

export function SecurityPanel({ d, rid, theme }: { d: TSecurityDetail; rid: string; theme: string }) {
  const c = d.card;
  const primary = d.forecasts.find((f) => f.horizon === d.primary_horizon);
  const prices = useQuery({ queryKey: ["prices", rid, c.security_id], queryFn: () => api.prices(rid, c.security_id, 250) });
  const points = useMemo(() => (prices.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [prices.data]);
  const rt = d.modeled_round_trip as { fees?: string; orders?: number } | null;
  return (
    <div className="stack">
      <div className="card stack" style={{ gap: 10 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2 style={{ margin: 0 }}>{c.ticker} · {c.name_en ?? c.display_name}</h2>
            {c.name_ar ? <div><ArabicName text={c.name_ar} /></div> : null}
            <div className="tiny">Security ID {c.security_id}</div>
          </div>
          <div className="row">
            <ActionBadge action={c.action} label={c.action_label} />
            {c.held_shares !== null ? <span className="pill info">You hold {qty(c.held_shares)} shares</span> : null}
          </div>
        </div>
        <div className="grid2">
          <div>
            <div className="tile-label">Last price</div>
            <div className="big-price">{c.price === null ? UNAVAILABLE : money(c.price, c.currency)}</div>
            <div className="price-line small">
              {c.price !== null ? <>Closing price on <strong>{day(c.price_session)}</strong></> : "No usable price is stored."}
              <PriceStatus status={c.price_status} />
            </div>
            {c.price_status === "STALE" ? <p className="tiny">Newer prices are missing, so treat this one with care.</p> : null}
          </div>
          <div>
            <div className="tile-label">Recommendation: {c.action_label}</div>
            <p className="small" style={{ margin: "2px 0" }}>{c.action_explain}</p>
            <PlainList items={d.recommendation_reasons} />
            {d.proposed_qty_change !== null ? (
              <Note tone="order">
                Suggested change: {qty(d.proposed_qty_change)} shares. <strong>Not executed</strong>: you decide and place
                any order yourself at your broker.
              </Note>
            ) : null}
            {rt?.fees ? <p className="tiny">Modeled fees for buying and later selling this size: {rt.fees} EGP ({rt.orders ?? "?"} orders). {d.cost_model_label}</p> : null}
          </div>
        </div>
      </div>
      <SimplePageNav links={[["st-price", "Price history"], ["st-fc", "Forecast"], ["st-risk", "Risk"], ["st-exit", "When to review"], ["st-news", "News"]]} />
      <Section title="Price history" id="st-price">
        {prices.isLoading ? <Loading what="Loading prices" /> : prices.error ? <ErrorBox error={prices.error} /> : (
          <>
            {prices.data ? <ContextLine meta={prices.data.meta} /> : null}
            <DatedLine points={points} theme={theme} label={`${c.ticker} closing prices`} />
            <p className="tiny">{prices.data?.data.note} Data origin: {prices.data?.data.origin_label}.</p>
          </>
        )}
      </Section>

      <Section title="Forecast" id="st-fc">
        {!d.forecasts.some((f) => f.kind !== "none" && f.kind !== "abstained") ? (
          <Note tone="neutral" icon="block">No forecast is available for this security in this report. The system does not make one up when data is missing.</Note>
        ) : (
          <>
            {c.action === "ABSTAIN" ? (
              <Note tone="warn">This security has no recommendation because required information is missing. The forecast below is stored but unverified: treat it as background only.</Note>
            ) : null}
            <RangeBars forecasts={d.forecasts} />
            <div className="table-wrap">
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
            </div>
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
      </Section>

      <div className="grid2">
        <Section title="Risk" id="st-risk">
          <div className="card stack" style={{ gap: 6 }}>
            <div><strong>{d.risk.label}</strong> <span className="small muted">{d.risk.explain}</span></div>
            <dl className="kv small">
              <dt>Typical yearly swing (volatility)</dt><dd>{d.risk.volatility_ann === null ? UNAVAILABLE : pct(d.risk.volatility_ann, false)}</dd>
              <dt>Worst 1 in 20 past 20-session moves</dt><dd>{d.risk.downside_q05_20d === null ? UNAVAILABLE : `${pct(d.risk.downside_q05_20d)} or worse`}</dd>
              <dt>Share of your portfolio</dt><dd>{d.risk.concentration === null ? UNAVAILABLE : pct(d.risk.concentration, false)}</dd>
              <dt>Sessions to sell within the volume limit</dt><dd>{d.risk.days_to_exit === null ? UNAVAILABLE : num(d.risk.days_to_exit)}</dd>
            </dl>
            {d.risk.vetoes.length ? <><strong className="small">Risk limits that apply</strong><PlainList items={d.risk.vetoes} showCategory={false} /></> : null}
          </div>
        </Section>
        <Section title="When to look again" id="st-exit">
          <div className="card">
            {d.exit_conditions.length ? <ul className="points">{d.exit_conditions.map((e, i) => <li key={i}>{e}</li>)}</ul>
              : <p className="muted small">No reevaluation conditions were stored.</p>}
          </div>
        </Section>
      </div>

      <Section title="News and sources" id="st-news">
        {!d.news.length ? <p className="muted small">No news linked to this security in this report.</p> : d.news.map((n, i) => (
          <div key={i} className="card stack" style={{ gap: 4 }}>
            <div dir="auto">{n.fact}</div>
            <div className="tiny">Source: {n.sources.length ? n.sources.map((s, j) => <span key={j}>{j ? ", " : ""}<SourceAddress href={s} /></span>) : "not recorded"}.{" "}
              {n.interpretation ? <>AI-written scenario (may be wrong): {n.interpretation}</> : "Shown as published, without interpretation."}</div>
          </div>
        ))}
      </Section>

      <details>
        <summary>Technical details</summary>
        <div className="inner"><pre className="small" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{JSON.stringify(d.technical, null, 1)}</pre></div>
      </details>
    </div>
  );
}

export function StockPage({ rid, report, url, go, theme }: PageProps) {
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
  if (!cards.length) return <Empty title="No securities in this report">Run the daily report to see securities here.</Empty>;
  return (
    <div className="stack">
      <header>
        <h1>Stock details</h1>
        <ContextLine meta={list.data.meta} />
      </header>
      {unavailable ? <Note tone="warn">{unavailable} Choose a security below; no other security is shown in its place.</Note> : null}
      <details open={!url.stock || !!unavailable}>
        <summary>Find a security ({cards.length} in this report)</summary>
        <div className="inner"><StockFinder cards={cards} selected={sid} onPick={pick} /></div>
      </details>
      {detail.isLoading ? <Loading what="Loading the security" /> : detail.error ? <ErrorBox error={detail.error} />
        : detail.data ? <SecurityPanel d={detail.data.data} rid={rid} theme={theme} /> : null}
    </div>
  );
}
