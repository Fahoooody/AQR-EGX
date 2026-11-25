// Research-only staging data (real mode only): dated closing prices from a separate review home, with their lineage and
// warnings. Nothing here is admitted for recommendations, forecasts, portfolio values or strategy tests, and nothing is
// drawn as candles. Provider addresses are shown as text, not links, so the page never prompts a request to the provider.
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, ApiError } from "../api";
import { DatedLine } from "../charts";
import { day, matches, stamp } from "../lib";
import { type Column, ContextLine, ErrorBox, Loading, Note, Pill, Section, Table, Tile } from "../ui";
import { ScrollRegion } from "../scrollRegion";

type Rec = Record<string, unknown>;

function UseDecisions({ d }: { d: Rec }) {
  const u = (d.uses ?? {}) as Record<string, Rec>;
  const rc = (u.research_close_only?.decision_counts ?? {}) as Rec;
  const rec = (u.recommendation ?? {}) as Rec;
  const reasons = Object.entries((rec.reasons ?? {}) as Record<string, number>);
  const rows = [
    { use: "Show as dated closing prices in this separate view", decision: "Allowed, with the warnings above", tone: "info" as const },
    { use: "Close-only research (returns, volatility)", decision: `${String(rc.SUITABLE_LIMITED ?? 0)} suitable; ${String(u.research_close_only?.not_suitable ?? "?")} not suitable`, tone: "warn" as const },
    { use: "Research needing open/high/low", decision: "Not allowed: no open, high or low is admitted", tone: "bad" as const },
    { use: "Testing a strategy with simulated trades", decision: `${String(((u.execution_backtest?.decision_counts ?? {}) as Rec).ENABLED ?? 0)} enabled`, tone: "bad" as const },
    { use: "Recommendations", decision: `${String(rec.admitted ?? 0)} admitted; ${String(rec.not_admitted ?? "?")} not admitted`, tone: "bad" as const },
  ];
  return (
    <div className="stack" style={{ gap: 6 }}>
      <Table rowKey={(r) => r.use} rows={rows} columns={[
        { key: "u", label: "Use", render: (r) => r.use },
        { key: "d", label: "This program's own decision", render: (r) => <Pill tone={r.tone}>{r.decision}</Pill> },
      ]} />
      {reasons.length ? <p className="tiny" style={{ margin: 0 }}>Why recommendations stay blocked (series affected): {reasons.map(([k, v]) => `${k.toLowerCase().replace(/_/g, " ")} (${v})`).join(", ")}.</p> : null}
      <p className="tiny" style={{ margin: 0 }}>Decided {stamp(String(d.decided_at ?? ""))} by this program's existing checks, not by the data package's own permission file. {String(d.note ?? "")}</p>
    </div>
  );
}

function SeriesDetail({ id, theme }: { id: string; theme: string }) {
  const q = useQuery({ queryKey: ["staging-series", id], queryFn: () => api.stagingSeries(id) });
  const points = useMemo(() => (q.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [q.data]);
  if (q.isLoading) return <Loading what="Loading the staged history" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data.data;
  const der = d.derivation as Record<string, string>;
  return (
    <div className="card stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>{d.symbol} · ISIN {d.isin ?? "unknown"}</h3>
        <div className="row"><Pill tone="warn">Research only</Pill><Pill tone="warn">Price basis {d.price_basis}</Pill></div>
      </div>
      <div className="tiles">
        <Tile label="Currency" value={d.currency ?? "Unknown"} />
        <Tile label="First date" value={day(d.first_session)} />
        <Tile label="Last date" value={day(d.last_session)} />
        <Tile label="Dated closing prices" value={d.n_rows} />
      </div>
      <DatedLine points={points} theme={theme} label={`${d.symbol} provider closing prices (basis unknown)`} valueLabel={`Close (${d.currency ?? "?"}, basis unknown)`} />
      <p className="tiny" style={{ margin: 0 }}>Field shown: {d.price_field}. Gaps are left as gaps; nothing is filled in.</p>
      <details>
        <summary>Where this came from (lineage)</summary>
        <div className="inner stack" style={{ gap: 6 }}>
          <p className="small" style={{ margin: 0 }}>Source address (as recorded, not a link): <code style={{ wordBreak: "break-all" }}>{d.source_url ?? "not recorded"}</code></p>
          <ul className="points small">
            {d.observations.map((o, i) => <li key={i}>Captured {stamp(String(o.observed_at_utc ?? ""))}, HTTP {String(o.status ?? "?")}, content hash <code>{String(o.content_sha256 ?? "").slice(0, 16)}…</code> ({String(o.provenance ?? "")})</li>)}
          </ul>
          {der.selected_derivation_id ? (
            <p className="tiny" style={{ margin: 0 }}>Selected derivation <code>{der.selected_derivation_id}</code>; rows hash <code>{String(der.rows_sha256 ?? "").slice(0, 16)}…</code>; parser {der.parser_version}; staged by {der.adapter}.</p>
          ) : (
            <p className="tiny" style={{ margin: 0 }}>Collector source <code>{String(der.source ?? "unknown")}</code> ({String(der.n_rows ?? d.n_rows)} staged rows).</p>
          )}
          <p className="tiny" style={{ margin: 0 }}>Identity: listing status {String(d.identity.listing_status ?? "unknown")} ({String(d.identity.master_source ?? "")}). The provider labels this instrument "{d.provider_instrument_type ?? "unknown"}", which is not used.</p>
          {d.notes.length ? <ul className="points tiny">{d.notes.map((n, i) => <li key={i}>{n}</li>)}</ul> : null}
        </div>
      </details>
      {d.provider_events.length ? (
        <details>
          <summary>Dividends and splits the provider reported ({d.provider_events.length}); never applied</summary>
          <div className="inner">
            <Table rowKey={(e) => `${String(e.date)}-${String(e.kind)}`} rows={d.provider_events} columns={[
              { key: "d", label: "Date", render: (e) => day(String(e.date ?? "")) },
              { key: "k", label: "Kind", render: (e) => String(e.kind ?? "") },
              { key: "a", label: "Amount or ratio", render: (e) => String(e.amount || e.split_ratio || "") },
              { key: "s", label: "Status", render: (e) => String(e.record_status ?? e.provenance ?? "") },
            ]} />
          </div>
        </details>
      ) : null}
      {d.issues.length ? (
        <details>
          <summary>Open issues for this security ({d.issues.length})</summary>
          <div className="inner"><ul className="points small">{d.issues.map((i, k) => <li key={k}><strong>{String(i.kind)}</strong>: {String(i.detail)}</li>)}</ul></div>
        </details>
      ) : null}
    </div>
  );
}

export function StagingSection({ theme, mode }: { theme: string; mode?: "demo" | "real" }) {
  const isDemo = mode === "demo";
  const s = useQuery({ queryKey: ["staging-summary"], queryFn: api.stagingSummary, enabled: !isDemo, retry: false });
  const list = useQuery({ queryKey: ["staging-list"], queryFn: api.stagingSeriesList, enabled: !isDemo && s.isSuccess, retry: false });
  const [text, setText] = useState("");
  const [pick, setPick] = useState<string | null>(null);
  if (isDemo) {
    return (
      <Section title="Research-only staging data" id="sys-staging">
        <Note tone="neutral">Research-only staging data is available in real mode only.</Note>
      </Section>
    );
  }
  if (s.isLoading) return <Loading what="Checking for staged research data" />;
  if (s.error || !s.data) {
    const msg = s.error instanceof ApiError && s.error.status === 404 ? s.error.message : null;
    return (
      <Section title="Research-only staging data" id="sys-staging">
        {msg ? <Note tone="neutral">{msg}</Note> : <ErrorBox error={s.error} />}
      </Section>
    );
  }
  const d = s.data.data;
  type Row = NonNullable<typeof list.data>["data"][number];
  const rows = (list.data?.data ?? []).filter((r) => matches(text, [r.symbol, r.isin]));
  const cols: Column<Row>[] = [
    { key: "s", label: "Symbol", render: (r) => <strong>{r.symbol}</strong> },
    { key: "i", label: "ISIN", render: (r) => r.isin ?? "unknown", hidePhone: true },
    { key: "c", label: "Currency", render: (r) => r.currency ?? "?" },
    { key: "f", label: "From", render: (r) => day(r.first_session), hidePhone: true },
    { key: "t", label: "To", render: (r) => day(r.last_session) },
    { key: "n", label: "Prices", num: true, render: (r) => String(r.n_rows) },
  ];
  return (
    <Section title="Research-only staging data" id="sys-staging">
      <ContextLine meta={s.data.meta} />
      <Note tone="warn" icon="warn">
        <strong>For looking only.</strong>
        <ul className="points">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      </Note>
      <div className="tiles">
        <Tile label="Histories staged" value={d.series} help={`Review folder: ${d.home_name}`} />
        <Tile label="Not staged" value={d.rejected.length} help="Refused by the import checks (reasons below)." />
        <Tile label="Dates covered" value={d.first_session ? `${day(d.first_session)} – ${day(d.last_session)}` : "None"} />
      </div>
      {d.decision ? <UseDecisions d={d.decision as Rec} /> : <Note tone="neutral">No per-use decision has been recorded yet (`egxlab staging review-expansion`).</Note>}
      {d.rejected.length ? (
        <details>
          <summary>Not staged ({d.rejected.length}) and why</summary>
          <div className="inner">
            <Table rowKey={(r) => `${r.symbol}-${r.code}`} rows={d.rejected} columns={[
              { key: "s", label: "Symbol", render: (r) => r.symbol ?? "?" },
              { key: "c", label: "Reason", render: (r) => r.code.toLowerCase().replace(/_/g, " ") },
              { key: "d", label: "Detail", render: (r) => r.detail },
            ]} />
          </div>
        </details>
      ) : null}
      <label className="field" style={{ maxWidth: 360 }}>
        Find a staged history (symbol or ISIN)
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. COMI or EGS6" />
      </label>
      <ScrollRegion style={{ maxHeight: 300, overflowY: "auto" }} label="Staged histories">
        <Table rowKey={(r) => r.series_id} rows={rows} columns={cols} onRow={(r) => setPick(r.series_id)} selected={pick ?? undefined}
          empty={list.isLoading ? "Loading…" : "No staged history matches."} />
      </ScrollRegion>
      {pick ? <SeriesDetail id={pick} theme={theme} /> : <p className="tiny">Select a history to see its dated closing prices and lineage.</p>}
    </Section>
  );
}
