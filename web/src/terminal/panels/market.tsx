// Daily/Market panels: the report's securities (watchlist), the linked dated close chart and the linked company detail.
// Report panels show what one issued report stored; a staged history is drawn only as research-only historical reported
// closes with its own label. Forecasts are ranges per horizon (never a path), and an abstention stays an abstention.
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../../api";
import { DatedLine, ForecastRecord, RangeBars } from "../../charts";
import { day, matches, money, num, pct, qty, stamp, UNAVAILABLE } from "../../lib";
import type { TCardBrief } from "../../schemas";
import { ActionBadge, ArabicName, Note, PlainList, SourceAddress } from "../../ui";
import {
  describeUnresolved, identityNoteText, type Selection, useReportSecurities, useSelect, useSelection, useSelectionState, useTerm,
} from "../context";
import { Chip, type Col, DTable, Dot, MetaChip, Metrics, Pane, TEmpty, TError, TLoading } from "../kit";

const STATUS: Record<TCardBrief["price_status"], { tone: "good" | "warn" | "none"; word: string }> = {
  CURRENT: { tone: "good", word: "Current" }, STALE: { tone: "warn", word: "Old" }, NONE: { tone: "none", word: "No price" },
};

type Filter = "all" | "held" | "suggested" | "noprice";

export function SecuritiesPanel() {
  const { rid, staging, go } = useTerm();
  const q = useReportSecurities();
  const sel = useSelection();
  const select = useSelect();
  const [text, setText] = useState("");
  const [f, setF] = useState<Filter>("all");
  const cards = q.data?.data.securities ?? [];
  const rows = cards.filter((c) => matches(text, [c.ticker, c.name_en, c.name_ar, c.security_id])
    && (f === "all" || (f === "held" && c.held_shares !== null) || (f === "noprice" && c.price_status === "NONE")
      || (f === "suggested" && !["ABSTAIN", "HOLD", "WATCH"].includes(c.action))));
  if (!rid) {
    return (
      <TEmpty title="No daily report yet">
        The watchlist shows the securities of an issued daily report (<code>egxlab daily</code>, or <code>egxlab --mode demo demo --replay 40</code>{" "}
        for the demo).{staging ? " In REAL mode you can still search or inspect research-only staged histories from the toolbar or Data." : ""}
        <div className="t-row" style={{ justifyContent: "center", marginTop: 8 }}>
          <button type="button" className="t-iconbtn outline" onClick={() => go({ ws: "portfolio", panel: "entry" }, true)}>Record cash / ledger</button>
          <button type="button" className="t-iconbtn outline" onClick={() => go({ ws: "research", panel: "quant" }, true)}>Quant workbench</button>
          <button type="button" className="t-iconbtn outline" onClick={() => go({ ws: "data", panel: "candidates" }, true)}>Candidate histories</button>
        </div>
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading the report's securities" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const cols: Col<TCardBrief>[] = [
    { key: "t", label: "Ticker", cls: "tk", render: (c) => c.ticker },
    { key: "n", label: "Company", render: (c) => <span title={c.name_ar ?? undefined} style={{ display: "inline-block", maxWidth: 190, overflow: "hidden", textOverflow: "ellipsis", verticalAlign: "bottom" }}>{c.name_en ?? c.display_name}</span> },
    { key: "p", label: "Close", num: true, render: (c) => (c.price === null ? <span className="dim">—</span> : num(c.price)) },
    { key: "d", label: "Session", cls: "dim", render: (c) => (c.price_session ? day(c.price_session) : "—") },
    { key: "s", label: "Price", render: (c) => <><Dot tone={STATUS[c.price_status].tone} />{STATUS[c.price_status].word}</> },
    { key: "a", label: "Suggestion", render: (c) => (c.action === "ABSTAIN" ? <span className="dim">{c.action_label}</span> : c.action_label) },
    { key: "h", label: "Held", num: true, render: (c) => (c.held_shares === null ? "" : qty(c.held_shares)) },
  ];
  return (
    <Pane label="Securities in this report" ctx={<><MetaChip meta={q.data.meta} /><span>{rows.length} of {cards.length}</span></>}>
      <div className="t-filter">
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter: ticker, name, الاسم" dir="auto"
          aria-label="Filter securities by ticker or name" />
        <div className="t-seg" role="group" aria-label="Show">
          {([["all", "All"], ["held", "Held"], ["suggested", "Suggested"], ["noprice", "No price"]] as [Filter, string][]).map(([k, l]) => (
            <button key={k} type="button" aria-pressed={f === k} onClick={() => setF(k)}>{l}</button>
          ))}
        </div>
      </div>
      <DTable label="Securities in this report" cols={cols} rows={rows} rowKey={(c) => c.security_id}
        selected={sel?.kind === "REPORT_SNAPSHOT" ? sel.id : undefined} onRow={(c) => select("REPORT_SNAPSHOT", c.security_id)}
        empty="No security matches this filter." />
    </Pane>
  );
}

const RANGES = [["3M", 63], ["6M", 126], ["1Y", 250], ["All", 0]] as const;

function RangePick({ n, setN }: { n: number; setN: (n: number) => void }) {
  return (
    <div className="t-seg" role="group" aria-label="Chart range">
      {RANGES.map(([l, v]) => <button key={l} type="button" aria-pressed={n === v} onClick={() => setN(v)}>{l}</button>)}
    </div>
  );
}

function SelHead({ sel, extra }: { sel: Selection; extra?: React.ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
      <strong style={{ fontSize: 15, color: "var(--t-text-strong)" }}>{sel.ticker}</strong>
      {sel.name ? <span style={{ color: "var(--t-text-2)" }}>{sel.name}</span> : null}
      {sel.nameAr ? <ArabicName text={sel.nameAr} /> : null}
      {extra}
    </div>
  );
}

export function PricePanel() {
  const { rid, staging } = useTerm();
  const s = useSelectionState();
  // an explicit selection that is loading / unavailable / failed stays that way: never another security in its place
  if (s.status === "loading") return <TLoading what={describeUnresolved(s).panel} />;
  if (s.status === "missing" || s.status === "error") return <TEmpty title="Selection not available">{describeUnresolved(s).panel}</TEmpty>;
  if (s.status === "none") {
    return (
      <TEmpty title="Nothing selected">
        {rid
          ? "Pick a security in the watchlist or search."
          : staging
            ? "No daily report is issued yet. Search a staged history in the toolbar (/) or pick one in Data → Staged histories."
            : "Pick a security in the watchlist or search once a daily report is issued."}
      </TEmpty>
    );
  }
  const sel = s.sel;
  return sel.kind === "STAGING_DESCRIPTIVE" ? <StagedChart sel={sel} /> : <ReportChart sel={sel} />;
}

function ReportChart({ sel }: { sel: Selection }) {
  const { rid, theme } = useTerm();
  const [n, setN] = useState(126);
  const q = useQuery({ queryKey: ["prices", rid, sel.id, 2000], queryFn: () => api.prices(rid!, sel.id, 2000), enabled: !!rid });
  const all = useMemo(() => (q.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [q.data]);
  const pts = useMemo(() => (n ? all.slice(-n) : all), [all, n]);
  if (q.isLoading) return <TLoading what="Loading stored closes" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const last = all[all.length - 1];
  const first = pts[0];
  return (
    <Pane col label={`${sel.ticker} stored closing prices`} ctx={<><MetaChip meta={q.data.meta} /><Chip>Close only · no candles</Chip>
      <span style={{ flex: 1 }} /><RangePick n={n} setN={setN} /></>}>
      <SelHead sel={sel} extra={last ? <span className="num" style={{ fontSize: 14, fontWeight: 600, color: "var(--t-text-strong)" }}>
        {money(last.value, q.data.data.currency)} <small style={{ color: "var(--t-text-3)", fontWeight: 500 }}>close {day(last.date)}</small></span> : null} />
      {all.length ? (
        <>
          <div className="fill">
            <DatedLine points={pts} theme={theme} label={`${sel.ticker} stored closing prices`} valueLabel={`Close (${q.data.data.currency})`} height="100%" table={false} />
          </div>
          <p className="foot">
            {first && last ? <>From {num(first.value)} on {day(first.date)} to {num(last.value)} on {day(last.date)}. </> : null}
            {q.data.data.note} Origin: {q.data.data.origin_label}.
          </p>
        </>
      ) : <TEmpty title="No stored closes">This report has no admitted closing prices for {sel.ticker}. Nothing is drawn in their place.</TEmpty>}
    </Pane>
  );
}

function StagedChart({ sel }: { sel: Selection }) {
  const { theme } = useTerm();
  const [n, setN] = useState(250);
  const q = useQuery({ queryKey: ["staging-one", sel.id], queryFn: () => api.stagingSeries(sel.id) });
  const all = useMemo(() => (q.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [q.data]);
  const pts = useMemo(() => (n ? all.slice(-n) : all), [all, n]);
  if (q.isLoading) return <TLoading what="Loading the staged history" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const last = all[all.length - 1];
  return (
    <Pane col label={`${d.symbol} historical reported closes (research-only)`} ctx={<><MetaChip meta={q.data.meta} />
      <Chip kind="warn">Price basis {d.price_basis}</Chip><span style={{ flex: 1 }} /><RangePick n={n} setN={setN} /></>}>
      <SelHead sel={sel} extra={last ? <span className="num" style={{ fontSize: 13, color: "var(--t-text)" }}>
        Historical reported close {num(last.value)} {d.currency ?? ""} <small style={{ color: "var(--t-text-3)" }}>on {day(last.date)}</small></span> : null} />
      {d.display_blocked ? <TEmpty title="This history is not drawn">{d.display_blocked}</TEmpty> : (
        <div className="fill">
          <DatedLine points={pts} theme={theme} label={`${d.symbol} historical reported closes, research-only`} valueLabel={`Reported close (${d.currency ?? "currency unknown"})`} height="100%" table={false} />
        </div>
      )}
      <p className="foot">
        Research-only history from a separate review home: not a report price and not used for returns, forecasts, risk,
        orders or suggestions. {d.n_rows} sessions, {day(d.first_session)} to {day(d.last_session)}.
      </p>
    </Pane>
  );
}

export function CompanyPanel() {
  const { rid, staging } = useTerm();
  const s = useSelectionState();
  if (s.status === "loading") return <TLoading what={describeUnresolved(s).panel} />;
  if (s.status === "missing" || s.status === "error") return <TEmpty title="Selection not available">{describeUnresolved(s).panel}</TEmpty>;
  if (s.status === "none") {
    return (
      <TEmpty title="Nothing selected">
        {rid
          ? "Pick a security in the watchlist or search."
          : staging
            ? "No daily report is issued yet. Search a staged history in the toolbar (/) or pick one in Data → Staged histories."
            : "Pick a security in the watchlist or search once a daily report is issued."}
      </TEmpty>
    );
  }
  const sel = s.sel;
  return sel.kind === "STAGING_DESCRIPTIVE" ? <StagedCompany sel={sel} /> : <ReportCompany sel={sel} />;
}

function ReportCompany({ sel }: { sel: Selection }) {
  const { rid } = useTerm();
  const q = useQuery({ queryKey: ["security", rid, sel.id], queryFn: () => api.security(rid!, sel.id), enabled: !!rid });
  if (q.isLoading) return <TLoading what="Loading the report's detail" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const c = d.card;
  const usable = d.forecasts.some((f) => f.kind !== "none" && f.kind !== "abstained");
  return (
    <Pane label={`${c.ticker} in this report`} ctx={<MetaChip meta={q.data.meta} />}>
      <SelHead sel={sel} extra={<ActionBadge action={c.action} label={c.action_label} />} />
      <Metrics items={[
        { label: "Close", value: c.price === null ? UNAVAILABLE : num(c.price), sub: c.price === null ? undefined : `${c.currency} · ${day(c.price_session)}` },
        { label: "Price", value: <><Dot tone={STATUS[c.price_status].tone} />{STATUS[c.price_status].word}</> },
        { label: `After fees, ${d.primary_horizon} sessions`, value: c.net_opportunity === null ? UNAVAILABLE : pct(c.net_opportunity) },
        { label: "Risk", value: d.risk.label },
        { label: "Held", value: c.held_shares === null ? "None" : qty(c.held_shares) },
      ]} />
      <p style={{ margin: "0 0 4px" }}>{c.action_explain}</p>
      <PlainList items={d.recommendation_reasons} />
      {d.proposed_qty_change !== null ? (
        <Note tone="order">Suggested change: {qty(d.proposed_qty_change)} shares. <strong>Not executed</strong>: you decide and place any order yourself.</Note>
      ) : null}
      <h4>Forecast ranges</h4>
      {usable ? (
        <>
          {c.action === "ABSTAIN" ? <Note tone="warn">No recommendation: required information is missing. The stored ranges are background only.</Note> : null}
          <RangeBars forecasts={d.forecasts} />
          <details style={{ marginTop: 6 }}>
            <summary>What these ranges mean</summary>
            <ul className="points">
              {d.forecasts.map((f) => <li key={f.horizon}><strong>{f.horizon} sessions:</strong> {f.semantics}</li>)}
            </ul>
          </details>
          <p className="foot">{d.forecast_note} {d.cost_model_label}</p>
        </>
      ) : <p style={{ color: "var(--t-text-3)" }}>No forecast is stored for this security in this report; none is made up.</p>}
      <h4>Forecast record</h4>
      <ForecastRecord cal={d.calibration} label={d.confidence_label} explain={d.confidence_explain}
        horizons={d.forecasts.map((f) => f.horizon)} />
      <h4>Risk</h4>
      <dl className="kv-t">
        <dt>Typical yearly swing</dt><dd>{d.risk.volatility_ann === null ? UNAVAILABLE : pct(d.risk.volatility_ann, false)}</dd>
        <dt>Worst 1 in 20 (20 sessions)</dt><dd>{d.risk.downside_q05_20d === null ? UNAVAILABLE : pct(d.risk.downside_q05_20d)}</dd>
        <dt>Share of portfolio</dt><dd>{d.risk.concentration === null ? UNAVAILABLE : pct(d.risk.concentration, false)}</dd>
        <dt>Sessions to exit</dt><dd>{d.risk.days_to_exit === null ? UNAVAILABLE : num(d.risk.days_to_exit)}</dd>
      </dl>
      {d.risk.vetoes.length ? <PlainList items={d.risk.vetoes} showCategory={false} /> : null}
      <p style={{ fontSize: 11, color: "var(--t-text-3)", marginTop: 8 }}>Security ID {c.security_id}</p>
    </Pane>
  );
}

const USE_KIND: Record<string, "stage" | "bad" | "warn"> = {
  ALLOWED_LABELLED: "stage", ALLOWED_LIMITED: "stage", NOT_ALLOWED: "bad", NEVER: "bad", BLOCKED: "bad", NOT_DECIDED: "warn",
};
const USE_WORD: Record<string, string> = {
  ALLOWED_LABELLED: "Allowed, labelled", ALLOWED_LIMITED: "Allowed, limited", NOT_ALLOWED: "Not allowed", NEVER: "Never",
  BLOCKED: "Blocked", NOT_DECIDED: "Not decided",
};
const short = (h: unknown) => (typeof h === "string" && h.length > 16 ? `${h.slice(0, 12)}…` : h ? String(h) : UNAVAILABLE);

function StagedCompany({ sel }: { sel: Selection }) {
  const q = useQuery({ queryKey: ["staging-one", sel.id], queryFn: () => api.stagingSeries(sel.id) });
  if (q.isLoading) return <TLoading what="Loading the staged history" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const ident = d.identity as Record<string, unknown>;
  const names = (d.names ?? {}) as Record<string, string | null>;
  const der = d.derivation as Record<string, unknown>;
  const last = d.points[d.points.length - 1];
  return (
    <Pane label={`${d.symbol} staged history`} ctx={<><MetaChip meta={q.data.meta} /><Chip kind="warn">Not admitted for decisions</Chip></>}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
        <strong style={{ fontSize: 15, color: "var(--t-text-strong)" }}>{d.symbol}</strong>
        {names.name_en ? <span style={{ color: "var(--t-text-2)" }}>{names.name_en}</span> : <span style={{ color: "var(--t-text-3)" }}>Name not available</span>}
        {names.name_ar ? <ArabicName text={names.name_ar} /> : null}
      </div>
      {d.display_blocked ? <Note tone="bad">{d.display_blocked}</Note> : null}
      <Metrics items={[
        { label: "Historical reported close", value: last ? num(last.close) : UNAVAILABLE, sub: last ? `${d.currency ?? ""} · ${day(last.session)}` : undefined },
        { label: "Coverage", value: `${d.n_rows} sessions`, sub: `${day(d.first_session)} – ${day(d.last_session)}` },
        { label: "Price basis", value: d.price_basis },
      ]} />
      {d.identity_notes.map((n, i) => {
        const note = identityNoteText(n);
        return <Note key={i} tone={note.conflict ? "bad" : "warn"}>{note.text}</Note>;
      })}
      <h4>Use in this application</h4>
      <table className="dt" aria-label="Per-use decisions for this staged history">
        <thead><tr><th scope="col">Use</th><th scope="col">Decision</th><th scope="col">Why</th></tr></thead>
        <tbody>
          {d.uses.map((u) => (
            <tr key={u.use}>
              <td>{u.label}</td>
              <td><Chip kind={USE_KIND[u.decision] ?? "plain"}>{USE_WORD[u.decision] ?? u.decision}</Chip></td>
              <td className="wrap" style={{ color: "var(--t-text-2)" }}>{u.reasons.slice(0, 2).join(" ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h4>Identity</h4>
      <dl className="kv-t">
        <dt>ISIN</dt><dd>{d.isin ?? UNAVAILABLE}</dd>
        <dt>Registry ticker</dt><dd>{names.primary_ticker ?? UNAVAILABLE}</dd>
        <dt>Currency</dt><dd>{d.currency ?? UNAVAILABLE} (registry {names.currency_code ?? UNAVAILABLE})</dd>
        <dt>Type</dt><dd>registry {names.instrument_type ?? UNAVAILABLE}; provider says {d.provider_instrument_type ?? UNAVAILABLE}</dd>
        <dt>Listing status</dt><dd>{String(ident.listing_status ?? names.listing_status ?? UNAVAILABLE)}</dd>
        <dt>Identity confidence</dt><dd>{String(ident.identity_confidence ?? names.identity_confidence ?? UNAVAILABLE)}</dd>
      </dl>
      <h4>Source and lineage</h4>
      <dl className="kv-t">
        <dt>Source</dt><dd>{der.source && der.source !== "YAHOO_CHART_VIA_EXPANSION"
          ? `${String(der.source)} (collector staged history; research-only, not admitted for decisions)`
          : "Yahoo chart API via the expansion package (shared upstream; not independent corroboration)"}</dd>
        <dt>Address</dt><dd>{d.source_url ? <SourceAddress href={d.source_url} /> : UNAVAILABLE}</dd>
        <dt>Field</dt><dd>{d.price_field}</dd>
        <dt>Selected derivation</dt><dd>{der.selected_derivation_id
          ? `${short(der.selected_derivation_id)} · parser ${String(der.parser_version ?? UNAVAILABLE)}`
          : der.source ? `Collector source ${String(der.source)} (${String(der.n_rows ?? d.n_rows)} rows)` : `${UNAVAILABLE} · parser ${UNAVAILABLE}`}</dd>
        <dt>Rows hash</dt><dd title={String(der.rows_sha256 ?? "")}>{short(der.rows_sha256)}</dd>
        <dt>Derivation index</dt><dd title={String(d.selection?.derivation_index_sha256 ?? "")}>{short(d.selection?.derivation_index_sha256)}</dd>
        <dt>Selected at</dt><dd>{d.selection?.selected_at ? stamp(String(d.selection.selected_at)) : UNAVAILABLE}</dd>
        <dt>Observations</dt><dd>{d.observations.length} capture{d.observations.length === 1 ? "" : "s"} of the raw bytes</dd>
        <dt>Provider events</dt><dd>{d.provider_events.length} as stated by the provider (never applied)</dd>
      </dl>
      {d.issues.length ? (
        <>
          <h4>Open issues</h4>
          <ul className="points">{d.issues.map((x, i) => <li key={i}>{String(x.kind)}: {String(x.detail)}</li>)}</ul>
        </>
      ) : null}
      <h4>Limitations</h4>
      <ul className="points">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ daily brief, attention, news
function useOverview() {
  const { rid } = useTerm();
  return useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid!), enabled: !!rid });
}

export function BriefPanel() {
  const { rid } = useTerm();
  const q = useOverview();
  const select = useSelect();
  if (!rid) {
    return (
      <TEmpty title="No daily report yet">
        The daily brief summarises an issued daily report (coverage counts, recommendations and abstentions). Without a report, your live
        ledger, cash entry, Research workbenches and Data panels remain usable.
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading the daily brief" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const c = d.counts;
  return (
    <Pane label="Daily brief" ctx={<MetaChip meta={q.data.meta} />}>
      <Metrics items={[
        { label: "In report", value: c.in_report },
        { label: "Current price", value: `${c.fresh} of ${c.in_report}` },
        { label: "Suggestions", value: c.recommendations },
        { label: "No recommendation", value: c.abstentions },
        { label: "Equity", value: num(d.book.equity), sub: "EGP" },
        { label: "Available cash", value: num(d.book.available_cash), sub: "EGP" },
      ]} />
      {d.all_blocked ? <Note tone="warn" icon="block">No recommendations today: every security lacks required information.</Note> : null}
      {d.narrative ? (
        <>
          <h4>Summary</h4>
          <p dir="auto" style={{ whiteSpace: "pre-wrap" }}>{d.narrative}</p>
          <p className="foot">{d.narrative_source ?? "Source of this text not recorded."}</p>
        </>
      ) : null}
      {d.notes.length ? <><h4>Notes</h4><PlainList items={d.notes} /></> : null}
      {d.opportunities.length ? (
        <>
          <h4>Suggestions in this report</h4>
          <DTable<TCardBrief> label="Suggestions in this report" rows={d.opportunities} rowKey={(o) => o.security_id}
            onRow={(o) => select("REPORT_SNAPSHOT", o.security_id)} cols={[
              { key: "t", label: "Ticker", cls: "tk", render: (o) => o.ticker },
              { key: "a", label: "Suggestion", render: (o) => o.action_label },
              { key: "n", label: `After fees, ${d.primary_horizon} sessions`, num: true, render: (o) => (o.net_opportunity === null ? UNAVAILABLE : pct(o.net_opportunity)) },
              { key: "r", label: "Risk", render: (o) => o.risk_level ?? UNAVAILABLE },
            ]} />
        </>
      ) : null}
      <p className="foot">{d.cost_model_label}</p>
    </Pane>
  );
}

export function AttentionPanel() {
  const { rid } = useTerm();
  const q = useOverview();
  const select = useSelect();
  if (!rid) {
    return (
      <TEmpty title="No daily report yet">
        Holdings are checked against price freshness and risk rules in each issued daily report. Your live recorded transactions are in
        Portfolio → Your records.
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading holdings that need attention" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const rows = q.data.data.holdings_need_attention;
  return (
    <Pane label="Holdings that need attention" ctx={<><MetaChip meta={q.data.meta} /><span>{rows.length} holding{rows.length === 1 ? "" : "s"}</span></>}>
      <DTable<TCardBrief> label="Holdings that need attention" rows={rows} rowKey={(c) => c.security_id}
        onRow={(c) => select("REPORT_SNAPSHOT", c.security_id)} empty="No holding needs attention in this report."
        cols={[
          { key: "t", label: "Ticker", cls: "tk", render: (c) => c.ticker },
          { key: "h", label: "Held", num: true, render: (c) => qty(c.held_shares) },
          { key: "a", label: "Suggestion", render: (c) => c.action_label },
          { key: "p", label: "Price", render: (c) => <><Dot tone={STATUS[c.price_status].tone} />{STATUS[c.price_status].word}</> },
          { key: "w", label: "Why", cls: "wrap", render: (c) => c.reasons.slice(0, 2).map((r) => r.text).join(" ") || c.action_explain },
        ]} />
    </Pane>
  );
}

export function NewsPanel() {
  const { rid } = useTerm();
  const q = useOverview();
  const sel = useSelection();
  const [only, setOnly] = useState(false);
  if (!rid) {
    return (
      <TEmpty title="No daily report yet">
        News and disclosures are linked to an issued daily report. Preserved documents remain available in Research → Library.
      </TEmpty>
    );
  }
  if (q.isLoading) return <TLoading what="Loading news" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const linked = sel?.kind === "REPORT_SNAPSHOT" ? sel.id : null;
  const items = q.data.data.news.filter((n) => !only || n.security_id === linked);
  return (
    <Pane label="News and disclosures" ctx={<><MetaChip meta={q.data.meta} /><span style={{ flex: 1 }} />
      <div className="t-seg" role="group" aria-label="Which news">
        <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>All</button>
        <button type="button" aria-pressed={only} onClick={() => setOnly(true)} disabled={!linked}>Linked {linked && sel ? sel.ticker : ""}</button>
      </div></>}>
      {!items.length ? <p style={{ color: "var(--t-text-3)" }}>No news is linked {only ? "to this security " : ""}in this report.</p> : items.map((n, i) => (
        <article key={i} style={{ borderBottom: "1px solid var(--t-divider)", padding: "6px 0" }}>
          <div style={{ display: "flex", gap: 6, alignItems: "baseline" }}><strong style={{ color: "var(--t-text-strong)" }}>{n.ticker}</strong>
            <span style={{ color: "var(--t-text-3)", fontSize: 11 }}>{n.available_at ? stamp(n.available_at) : "time not recorded"}</span></div>
          <div dir="auto">{n.fact}</div>
          <div className="foot">Source: {n.sources.length ? n.sources.map((s, j) => <span key={j}>{j ? ", " : ""}<SourceAddress href={s} /></span>) : "not recorded"}.
            {" "}{n.interpretation ? <>AI-written scenario (may be wrong): {n.interpretation}</> : "Shown as published, without interpretation."}</div>
        </article>
      ))}
    </Pane>
  );
}
