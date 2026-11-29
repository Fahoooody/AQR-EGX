// Data workspace: what the daily report rests on (blockers, freshness, sources, held-back records, collector runs,
// health), the research-only staged histories with the application's own per-use decisions, and the offline collector
// bridge's status. Everything here is read from the local service; nothing starts a collection, an import or a model.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api";
import { day, matches, share, stamp, UNAVAILABLE } from "../../lib";
import {
  AiSection, BlockersSection, CollectorSection, FreshnessSection, HealthSection, QuarantineSection, SourcesSection,
} from "../../pages/system/sections";
import { identityNoteText, useSelect, useSelection, useTerm } from "../context";
import { Chip, type ChipKind, type Col, DTable, MetaChip, Metrics, Pane, TEmpty, TError, TLoading } from "../kit";
import type { z } from "zod";
import type { StagingSeriesRow } from "../../schemas";

type Rec = Record<string, unknown>;
type StagedRow = z.infer<typeof StagingSeriesRow>;

function useSystem() {
  const { rid } = useTerm();
  return useQuery({ queryKey: ["system", rid ?? null], queryFn: () => api.system(rid), refetchInterval: 60_000 });
}

export function StatusPanel() {
  const { rid, openPanel } = useTerm();
  const q = useSystem();
  if (q.isLoading) return <TLoading what="Loading the daily status" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const c = d.counts;
  return (
    <Pane label="Daily status" ctx={<>
      <MetaChip meta={q.data.meta} />
      <span style={{ flex: 1 }} />
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("candidates")}>Candidate histories</button>
    </>}>
      {c ? (
        <Metrics items={[
          { label: "In report", value: c.in_report },
          { label: "Current price", value: share(c.fresh, c.in_report) },
          { label: "Old price", value: share(c.stale, c.in_report) },
          { label: "No price", value: share(c.no_price, c.in_report) },
          { label: "No recommendation", value: share(c.abstentions, c.in_report) },
          { label: "Held back", value: d.quarantine_open },
        ]} />
      ) : null}
      <BlockersSection d={d} rid={rid} />
    </Pane>
  );
}

export function FreshnessPanel() {
  return <Pane label="Price freshness and coverage"><FreshnessSection /></Pane>;
}

export function SourcesPanel() {
  const q = useSystem();
  if (q.isLoading) return <TLoading what="Loading sources" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return (
    <Pane label="Sources and held-back records" ctx={<MetaChip meta={q.data.meta} />}>
      <SourcesSection d={q.data.data} />
      <QuarantineSection d={q.data.data} />
    </Pane>
  );
}

export function CollectorPanel() {
  const q = useSystem();
  if (q.isLoading) return <TLoading what="Loading collector runs" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return (
    <Pane label="Research collector runs" ctx={<><MetaChip meta={q.data.meta} /><Chip>Read only · never started from here</Chip></>}>
      <CollectorSection col={q.data.data.collector} />
    </Pane>
  );
}

export function HealthPanel() {
  const q = useSystem();
  if (q.isLoading) return <TLoading what="Loading health" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return (
    <Pane label="Program health and model use" ctx={<MetaChip meta={q.data.meta} />}>
      <HealthSection d={q.data.data} />
      <AiSection raw={q.data.data.ai} />
    </Pane>
  );
}

/** Staged data exist only in real mode; demo data are fictional and never share a screen with them. */
function RealOnly({ what }: { what: string }) {
  return (
    <TEmpty title={`Not shown in demo mode: ${what.toLowerCase()}`}>
      They are real research-only data from a separate review home. Start the real interface with --staging-home (and
      --bridge-home for the collector bridge) to see them.
    </TEmpty>
  );
}

function notFound(e: unknown): boolean {
  return !!e && typeof e === "object" && "status" in e && (e as { status: number }).status === 404;
}

export function StagedListPanel() {
  const { staging, openPanel } = useTerm();
  const sel = useSelection();
  const select = useSelect();
  const [text, setText] = useState("");
  const q = useQuery({ queryKey: ["staging-series"], queryFn: api.stagingSeriesList, enabled: staging, retry: false, staleTime: 300_000 });
  if (!staging) return <RealOnly what="Staged histories" />;
  if (q.isLoading) return <TLoading what="Loading staged histories" />;
  if (notFound(q.error)) return <TEmpty title="No staged histories configured">{q.error instanceof Error ? q.error.message : ""}</TEmpty>;
  if (q.error || !q.data) return <TError error={q.error} />;
  const all = q.data.data;
  const rows = all.filter((r) => matches(text, [r.symbol, r.isin, r.name_en, r.name_ar, r.series_id]));
  const cols: Col<StagedRow>[] = [
    { key: "s", label: "Symbol", cls: "tk", render: (r) => r.symbol },
    { key: "n", label: "Name", render: (r) => <span dir="auto" title={r.name_ar ?? undefined}>{r.name_en ?? <span className="dim">{UNAVAILABLE}</span>}</span> },
    { key: "a", label: "الاسم", render: (r) => (r.name_ar ? <span lang="ar" dir="rtl">{r.name_ar}</span> : <span className="dim">—</span>) },
    { key: "i", label: "ISIN", cls: "dim", render: (r) => r.isin ?? UNAVAILABLE },
    { key: "c", label: "Ccy", render: (r) => r.currency ?? UNAVAILABLE },
    { key: "f", label: "From", cls: "dim", render: (r) => day(r.first_session) },
    { key: "t", label: "To", render: (r) => day(r.last_session) },
    { key: "r", label: "Sessions", num: true, render: (r) => r.n_rows },
    { key: "x", label: "Identity", render: (r) => (r.identity_flag ? <span style={{ color: "var(--t-warn)" }} title={r.identity_flag}>Note</span> : "") },
  ];
  return (
    <Pane label="Research-only staged histories" ctx={<>
      <MetaChip meta={q.data.meta} /><Chip kind="warn">Price basis UNKNOWN</Chip>
      <span>{rows.length} of {all.length}</span>
      <span style={{ flex: 1 }} />
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("candidates")}>Candidate histories</button>
    </>}>
      <div className="t-filter">
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} dir="auto"
          placeholder="Filter: symbol, name, ISIN, الاسم" aria-label="Filter staged histories" />
      </div>
      <DTable label="Research-only staged histories" cols={cols} rows={rows} rowKey={(r) => r.series_id}
        selected={sel?.kind === "STAGING_DESCRIPTIVE" ? sel.id : undefined} onRow={(r) => select("STAGING_DESCRIPTIVE", r.series_id)}
        empty="No staged history matches this filter." />
      <p className="foot">Historical reported closes from the staged review home (expansion and collector histories) for reading only: selecting one shows it in the linked chart
        and company panels with its own research-only label. For v4 price-candidate histories and reconciliation masks, open Candidate
        histories. Neither feeds returns, forecasts, risk, portfolio values or suggestions.</p>
    </Pane>
  );
}

const DECISION: Record<string, { kind: ChipKind; word: string }> = {
  ALLOWED_LABELLED: { kind: "stage", word: "Allowed, labelled" },
  ALLOWED_LIMITED: { kind: "stage", word: "Allowed, limited" },
  NOT_ALLOWED: { kind: "bad", word: "Not allowed" },
  NOT_ADMITTED: { kind: "bad", word: "Not admitted" },
  NEVER: { kind: "bad", word: "Never" },
  BLOCKED: { kind: "bad", word: "Blocked" },
  NOT_DECIDED: { kind: "warn", word: "Not decided" },
  ALLOWED_LABELLED_RESEARCH_ONLY_INSPECTION: { kind: "stage", word: "Inspection only" },
};

export function DecisionChip({ d }: { d: string }) {
  const x = DECISION[d] ?? { kind: "plain" as ChipKind, word: d };
  return <Chip kind={x.kind}>{x.word}</Chip>;
}

export function EligibilityPanel() {
  const { staging, openPanel } = useTerm();
  const q = useQuery({ queryKey: ["staging-summary"], queryFn: api.stagingSummary, enabled: staging, retry: false, staleTime: 300_000 });
  if (!staging) return <RealOnly what="Per-use eligibility of staged data" />;
  if (q.isLoading) return <TLoading what="Loading eligibility" />;
  if (notFound(q.error)) return <TEmpty title="No staged data configured">{q.error instanceof Error ? q.error.message : ""}</TEmpty>;
  if (q.error || !q.data) return <TError error={q.error} />;
  const s = q.data.data;
  const un = s.unresolved as { names_document?: string; series_without_master_entry?: string[]; currency_conflicts?: string[];
    index_levels_withheld?: string[]; identity_conflicts?: string[];
    provider_type_disagreements?: { symbol: string; provider_says: string; master_says: string }[]; not_established?: string[] };
  type U = (typeof s.uses)[number];
  const cols: Col<U>[] = [
    { key: "u", label: "Use", render: (u) => u.label },
    { key: "d", label: "Decision", render: (u) => <DecisionChip d={u.decision} /> },
    { key: "a", label: "Series allowed", num: true, render: (u) => u.allowed },
    { key: "n", label: "Not allowed", num: true, render: (u) => u.not_allowed + (u.not_decided ? ` (+${u.not_decided} undecided)` : "") },
  ];
  const decided = s.decision?.decided_at ? String(s.decision.decided_at) : null;
  return (
    <Pane label="Per-use eligibility of staged histories" ctx={<>
      <MetaChip meta={q.data.meta} /><span>{s.series} staged · {s.rejected.length} refused at import</span>
      <span style={{ flex: 1 }} />
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("candidates")}>Candidate histories</button>
    </>}>
      <DTable label="Per-use decisions" cols={cols} rows={s.uses} rowKey={(u) => u.use} />
      <p className="foot">The application's own decisions{decided ? ` (review decision recorded ${stamp(decided)})` : ""}. The package's
        permission is not an admission. Uses marked Never are not served from staged data at all.</p>
      <h4>Identity and data gaps</h4>
      <dl className="kv-t">
        <dt>Names</dt><dd>{un.names_document ?? UNAVAILABLE}</dd>
        <dt>No master entry</dt><dd>{un.series_without_master_entry?.length ? un.series_without_master_entry.join(", ") : "None"}</dd>
        <dt>Identity conflicts</dt><dd>{un.identity_conflicts?.length ? un.identity_conflicts.join(", ") : "None found"}</dd>
        <dt>Currency conflicts</dt><dd>{un.currency_conflicts?.length ? un.currency_conflicts.join(", ") : "None found"}</dd>
        <dt>Index levels withheld</dt><dd>{un.index_levels_withheld?.length ? un.index_levels_withheld.join(", ") : "None staged"}</dd>
        <dt>Provider type differs</dt><dd>{un.provider_type_disagreements?.length
          ? `${un.provider_type_disagreements.length} series (e.g. ${un.provider_type_disagreements.slice(0, 3).map((x) => `${x.symbol}: provider ${x.provider_says}`).join(", ")})`
          : "None"}</dd>
      </dl>
      {s.identity_notes.length ? (
        <>
          <h4>Kept separate (not merged)</h4>
          <ul className="points">
            {s.identity_notes.map((n, i) => <li key={i}>{identityNoteText(n).text}</li>)}
          </ul>
        </>
      ) : null}
      <h4>Not established</h4>
      <ul className="points">{(un.not_established ?? []).map((x) => <li key={x}>{x}</li>)}</ul>
      <h4>Context only</h4>
      <ul className="points">{s.context_only.map((x) => <li key={x}>{x}</li>)}</ul>
      {s.rejected.length ? (
        <details>
          <summary>Refused at import ({s.rejected.length})</summary>
          <ul className="points">{s.rejected.map((r, i) => <li key={i}>{r.symbol ?? "?"}: {r.code} — {r.detail}</li>)}</ul>
        </details>
      ) : null}
    </Pane>
  );
}

const BRIDGE_USE: Record<string, string> = {
  inspect: "Inspection (labelled, research-only)", close_only_descriptive: "Close-only description",
  ohlc_analysis: "OHLC analysis", backtest: "Backtest", recommendation: "Recommendation",
};

export function BridgePanel() {
  const { staging } = useTerm();
  const q = useQuery({ queryKey: ["staging-bridge"], queryFn: api.stagingBridge, enabled: staging, retry: false, staleTime: 120_000 });
  if (!staging) return <RealOnly what="Collector bridge results" />;
  if (q.isLoading) return <TLoading what="Reading the bridge status" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const b = q.data.data;
  if (!b.available || !b.status) return <TEmpty title="No collector bridge results">{b.reason ?? ""}</TEmpty>;
  const s = b.status as Rec;
  const counts = (s.counts ?? {}) as Rec;
  const last = (((s.runs ?? {}) as Rec).last ?? {}) as Rec;
  const inputs = (s.inputs ?? {}) as Rec;
  const cmp = (inputs.comparison ?? {}) as Rec;
  const elig = (s.eligibility ?? {}) as Record<string, Rec>;
  const perSource = (s.per_source ?? {}) as Record<string, Rec>;
  const mapping = (s.mapping ?? {}) as Rec;
  const gaps = (counts.gaps_by_kind ?? {}) as Record<string, number>;
  const tr = (s.transformation ?? {}) as Rec;
  type E = { use: string } & Rec;
  const erows: E[] = Object.entries(elig).map(([use, e]) => ({ use, ...e }));
  type P = { src: string } & Rec;
  const prows: P[] = Object.entries(perSource).map(([src, p]) => ({ src, ...p }));
  const n = (v: unknown) => (typeof v === "number" ? v : UNAVAILABLE);
  return (
    <Pane label="Offline collector bridge" ctx={<><MetaChip meta={q.data.meta} /><Chip kind={s.state === "OK" ? "stage" : "warn"}>State {String(s.state)}</Chip>
      <Chip>No live collection</Chip></>}>
      <Metrics items={[
        { label: "Observations", value: n(counts.observations) },
        { label: "Blobs verified", value: n(counts.blobs_verified), sub: `${n(counts.blobs_missing)} missing · ${n(counts.blobs_hash_mismatch)} mismatched` },
        { label: "Parsed", value: n(counts.derivations_parsed), sub: `${n(counts.derivations_parse_failed)} failed` },
        { label: "Quarantined", value: n(counts.quarantined) },
        { label: "Gaps", value: n(counts.gaps) },
      ]} />
      <dl className="kv-t">
        <dt>Imported</dt><dd>{stamp(String(last.imported_at_utc ?? ""))}</dd>
        <dt>Finished</dt><dd>{stamp(String(last.finished_at_utc ?? ""))}</dd>
        <dt>Inputs unchanged</dt><dd>{cmp.unchanged === true ? "Yes: collector files hashed identical before and after" : cmp.unchanged === false ? "No: see the evidence file" : UNAVAILABLE}</dd>
        <dt>Mapping</dt><dd>{Object.entries((mapping.by_status ?? {}) as Record<string, number>).map(([k, v]) => `${v} ${k.toLowerCase().replace(/_/g, " ")}`).join(" · ") || UNAVAILABLE}; {String(mapping.ambiguous ?? 0)} ambiguous, {String(mapping.unresolved ?? 0)} unresolved</dd>
        <dt>Gaps by kind</dt><dd>{Object.entries(gaps).map(([k, v]) => `${k} ${v}`).join(" · ") || "None"}</dd>
        <dt>Transformation</dt><dd title={String(tr.id ?? "")}>{String(tr.bridge_module_version ?? UNAVAILABLE)} · id {String(tr.id ?? "").slice(0, 12)}…</dd>
      </dl>
      <h4>Eligibility by use (bridge-checkable only)</h4>
      <DTable<E> label="Bridge eligibility by use" rows={erows} rowKey={(r) => r.use} cols={[
        { key: "u", label: "Use", render: (r) => BRIDGE_USE[r.use] ?? r.use },
        { key: "d", label: "Decision", render: (r) => <DecisionChip d={String(r.decision)} /> },
        { key: "e", label: "Eligible", num: true, render: (r) => n(r.eligible_count) },
        { key: "b", label: "Blocked", num: true, render: (r) => n(r.blocked_count) },
        { key: "w", label: "Main blockers", render: (r) => Object.entries((r.blocked_by ?? {}) as Record<string, number>).slice(0, 3).map(([k, v]) => `${k} ${v}`).join(", ") || "—" },
      ]} />
      <h4>By source</h4>
      <DTable<P> label="Bridge results by source" rows={prows} rowKey={(r) => r.src} cols={[
        { key: "s", label: "Source", cls: "tk", render: (r) => r.src },
        { key: "o", label: "Observations", num: true, render: (r) => n(r.observations) },
        { key: "p", label: "Parsed", num: true, render: (r) => n(r.derivations_parsed) },
        { key: "q", label: "Quarantined", num: true, render: (r) => n(r.quarantined) },
        { key: "u", label: "Upstream", cls: "dim", render: (r) => String(r.upstream ?? UNAVAILABLE) },
        { key: "i", label: "Independence", render: (r) => String(r.independence_status ?? UNAVAILABLE) },
      ]} />
      <h4>Statements</h4>
      <ul className="points">{((s.statements ?? []) as string[]).map((x) => <li key={x}>{x}</li>)}</ul>
    </Pane>
  );
}
