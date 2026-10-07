import { useQuery } from "@tanstack/react-query";
import type { PageProps } from "../App";
import { api } from "../api";
import { agree, day, money, pct, qty, share, stamp } from "../lib";
import type { TCardBrief } from "../schemas";
import { ActionBadge, ArabicName, ContextLine, Empty, ErrorBox, SourceAddress, Loading, Note, PlainList, Section, Tile } from "../ui";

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
      <div><button type="button" className="btn small" onClick={onOpen}>Open details</button></div>
    </div>
  );
}

export function OverviewPage({ rid, report, go }: PageProps) {
  const q = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid) });
  if (q.isLoading) return <Loading what="Loading the report" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const { meta, data: d } = q.data;
  const c = d.counts;
  const open = (sid: string) => go({ view: "stock", stock: sid }, true);
  return (
    <div className="stack">
      <header>
        <h1>Overview</h1>
        <p className="muted" style={{ margin: 0 }}>
          Daily report for <strong>{day(report.as_of_session)}</strong> · issued {stamp(report.issued_at)} · risk profile{" "}
          {report.profile_label ?? report.profile_id}
        </p>
        <ContextLine meta={meta} />
      </header>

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

      <div className="split">
        <Section title="Opportunities" id="ov-opps">
          {!d.opportunities.length ? (
            <Empty title="No buy or sell suggestions" icon="block">
              Nothing in this report reached a buy, sell or reduce suggestion. Securities without enough data get no
              recommendation instead of a guess.
            </Empty>
          ) : d.opportunities.slice(0, 6).map((o) => (
            <OpportunityCard key={o.security_id} c={o} primary={d.primary_horizon} onOpen={() => open(o.security_id)} />
          ))}
          {d.opportunities.length > 6 ? <p className="small muted">{d.opportunities.length - 6} more on Stock details.</p> : null}
          <p className="tiny">Suggestions only. EGX Quant Lab never places orders; you decide and trade at your broker. {d.cost_model_label}</p>
        </Section>

        <Section title="Your portfolio" id="ov-book">
          {!d.book.positions && d.book.equity === null ? (
            <Empty title="No holdings or cash recorded yet" icon="wallet">
              Record trades and cash you already have on the Portfolio page; they appear here after the next daily report.
            </Empty>
          ) : (
            <div className="tiles">
              <Tile label="Total value" value={money(d.book.equity)} help="Cash plus holdings, as recorded in this report." />
              <Tile label="Available cash" value={money(d.book.available_cash)} help="Settled cash you could use." />
              <Tile label="Holdings value" value={money(d.book.holdings_value)} />
              <Tile label="Holdings" value={d.book.positions} />
            </div>
          )}
          {d.book.warnings.map((w, i) => <Note key={i} tone="warn">{w}</Note>)}
        </Section>
      </div>

      {d.holdings_need_attention.length ? (
        <Section title="Check these holdings" id="ov-attn">
          {d.holdings_need_attention.map((h) => (
            <div key={h.security_id} className="card row" style={{ justifyContent: "space-between" }}>
              <div>
                <strong>{h.ticker}</strong> · {h.display_name}: you hold {qty(h.held_shares)} shares
                <PlainList items={h.reasons} max={3} showCategory={false} />
              </div>
              <button type="button" className="btn small" onClick={() => open(h.security_id)}>Open details</button>
            </div>
          ))}
        </Section>
      ) : null}

      <Section title="News about followed companies" id="ov-news">
        {!d.news.length ? <p className="muted small">No news linked to followed companies in this report.</p> : null}
        {d.news.slice(0, 8).map((x, i) => (
          <div key={i} className="card stack" style={{ gap: 4 }}>
            <div><strong>{x.ticker}</strong> · {x.company}</div>
            <div dir="auto">{x.fact}</div>
            <div className="tiny">
              Source: {x.sources.length ? x.sources.map((s, j) => <span key={j}>{j ? ", " : ""}<SourceAddress href={s} /></span>) : "not recorded"}.{" "}
              {x.interpretation ? <>AI-written scenario (may be wrong): {x.interpretation}</> : "Shown as published; the system does not judge whether it is good or bad news."}
            </div>
          </div>
        ))}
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
