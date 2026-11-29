// Research-only Egypt macro/FX, rule-tagged disclosures, and EGX-vs-EODHD bar reconciliation (T-132, Research page):
// read-only inspection of real-mode external research ledgers with explicit RESEARCH_ONLY, PROVISIONAL, and non-inference labels.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { stamp, UNAVAILABLE } from "../lib";
import type {
  TDisclosuresOverviewOut,
  TMacroOverviewOut,
  TMacroSeriesRow,
  TMeta,
  TReconciliationOverviewOut,
  TReconciliationStockRow,
  TTaggedDisclosureRow,
} from "../schemas";
import { ArabicName, ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table, Tile, type Column } from "../ui";

export type MacroLoader = () => Promise<{ meta: TMeta; data: TMacroOverviewOut }>;
export type DisclosuresLoader = (params?: { tag?: string; limit?: number }) => Promise<{ meta: TMeta; data: TDisclosuresOverviewOut }>;
export type ReconciliationLoader = () => Promise<{ meta: TMeta; data: TReconciliationOverviewOut }>;

const MACRO_COLS: Column<TMacroSeriesRow>[] = [
  { key: "indicator", label: "Indicator", render: (r) => <><code>{r.indicator}</code><br /><span className="tiny">{r.indicator_name}</span></> },
  { key: "source", label: "Source", render: (r) => <span className="small">{r.source}</span>, hidePhone: true },
  { key: "period", label: "Period", render: (r) => <span className="small">{r.source_period}</span> },
  { key: "value", label: "Value", num: true, render: (r) => <strong>{r.value_decimal} {r.unit}</strong> },
  { key: "tier", label: "Source tier", hidePhone: true, render: (r) => <code>{r.source_tier}</code> },
];

const DISCLOSURE_COLS: Column<TTaggedDisclosureRow>[] = [
  { key: "code", label: "Code", render: (r) => <code>{r.code}</code> },
  {
    key: "tag",
    label: "Primary tag",
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <Pill tone="info">{r.primary_tag}</Pill>
        {r.tags.length > 1 ? <span className="tiny">{r.tags.join(", ")}</span> : null}
      </div>
    ),
  },
  { key: "time", label: "Source time label", render: (r) => <span className="small">{r.source_time_label || UNAVAILABLE}</span>, hidePhone: true },
  {
    key: "titles",
    label: "Headline (EN / AR)",
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <span dir="auto">{r.title_en || UNAVAILABLE}</span>
        {r.title_ar ? <ArabicName text={r.title_ar} /> : null}
      </div>
    ),
  },
];

const RECON_COLS: Column<TReconciliationStockRow>[] = [
  { key: "symbol", label: "EGX symbol", render: (r) => <><strong>{r.symbol}</strong>{r.isin ? <><br /><code className="tiny">{r.isin}</code></> : null}</> },
  { key: "eodhd", label: "EODHD", hidePhone: true, render: (r) => <code>{r.eodhd_symbol || UNAVAILABLE}</code> },
  { key: "bars", label: "Official / EODHD", num: true, render: (r) => `${r.official_bars} / ${r.eodhd_bars}` },
  { key: "matches", label: "Match / Rounding", num: true, hidePhone: true, render: (r) => `${r.counts.MATCH ?? 0} / ${r.counts.ROUNDING_DIFF ?? 0}` },
  {
    key: "conflicts",
    label: "Conflicts",
    render: (r) => r.conflict_count > 0 ? (
      <div className="stack" style={{ gap: 2 }}>
        <Pill tone="bad">{r.conflict_count} conflict{r.conflict_count === 1 ? "" : "s"}</Pill>
        {r.sample_conflicts[0] ? (
          <span className="tiny">
            {r.sample_conflicts[0].session_date}: {r.sample_conflicts[0].status} ({r.sample_conflicts[0].primary_close ?? UNAVAILABLE} vs {r.sample_conflicts[0].secondary_close ?? UNAVAILABLE})
          </span>
        ) : null}
      </div>
    ) : r.load_errors.length > 0 ? (
      <div className="stack" style={{ gap: 2 }}>
        <Pill tone="warn">{r.load_errors.length} load error{r.load_errors.length === 1 ? "" : "s"}</Pill>
        <span className="tiny">{r.load_errors[0]}</span>
      </div>
    ) : <Pill tone="good">0 conflicts</Pill>,
  },
];

export function EnrichmentOverviewSection({
  loadMacro = api.researchMacro,
  loadDisclosures = api.researchDisclosures,
  loadReconciliation = api.researchReconciliation,
}: {
  loadMacro?: MacroLoader;
  loadDisclosures?: DisclosuresLoader;
  loadReconciliation?: ReconciliationLoader;
}) {
  const [selectedTag, setSelectedTag] = useState<string>("");

  const qMacro = useQuery({
    queryKey: ["research-macro"],
    queryFn: () => loadMacro(),
    retry: false,
  });
  const qDisc = useQuery({
    queryKey: ["research-disclosures", selectedTag],
    queryFn: () => loadDisclosures({ tag: selectedTag || undefined, limit: 50 }),
    retry: false,
  });
  const qRecon = useQuery({
    queryKey: ["research-reconciliation"],
    queryFn: () => loadReconciliation(),
    retry: false,
  });

  const tagChoices = qDisc.data ? Object.entries(qDisc.data.data.counts_by_primary_tag).sort(([a], [b]) => a.localeCompare(b)) : [];

  return (
    <Section title="Egypt macro, disclosures & bar reconciliation" id="rs-enrichment">
      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>Egypt macro &amp; FX ledger</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">{qMacro.data?.data.admission ?? "RESEARCH_ONLY"}</Pill>
            <Pill tone="neutral">{qMacro.data?.data.production_eligible ? "Production eligible" : "Not production eligible"}</Pill>
          </div>
        </div>
        {qMacro.isLoading ? <Loading what="Loading macro and FX indicators" /> : qMacro.error || !qMacro.data ? (
          <ErrorBox error={qMacro.error} onRetry={() => void qMacro.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qMacro.data.meta} />
            {qMacro.data.data.status === "UNAVAILABLE" ? (
              <Empty title="Macro ledger unavailable in this mode" icon="flask">
                Start the local app in real mode with <code>--macro-home</code> configured to view World Bank and open FX indicators.
              </Empty>
            ) : (
              <>
                <div className="tiles">
                  <Tile label="Stored observations" value={String(qMacro.data.data.observation_count)} />
                  <Tile label="Latest series" value={String(qMacro.data.data.latest_by_indicator.length)} />
                </div>
                <Table
                  columns={MACRO_COLS}
                  rows={qMacro.data.data.latest_by_indicator}
                  rowKey={(r) => `${r.source}:${r.indicator}:${r.country_or_pair}`}
                  caption="Latest stored Egypt macro and FX observations"
                  empty="No macro observations stored yet."
                />
              </>
            )}
          </div>
        )}
      </div>

      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>Rule-tagged EGX disclosures</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">PROVISIONAL</Pill>
            <Pill tone="neutral">{qDisc.data?.data.admits_financial_figures ? "Admits figures" : "Does not admit financial figures"}</Pill>
          </div>
        </div>
        {qDisc.isLoading ? <Loading what="Loading rule-tagged disclosures" /> : qDisc.error || !qDisc.data ? (
          <ErrorBox error={qDisc.error} onRetry={() => void qDisc.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qDisc.data.meta} />
            {qDisc.data.data.status === "UNAVAILABLE" ? (
              <Empty title="Disclosure recovery ledger unavailable" icon="doc">
                Start in real mode with <code>--disclosure-home</code> configured to inspect rule-tagged EGX disclosure sightings.
              </Empty>
            ) : (
              <>
                <div className="tiles">
                  <Tile label="Total sightings" value={String(qDisc.data.data.total_sightings)} />
                  <Tile label="Shown (filter)" value={`${qDisc.data.data.samples.length}${selectedTag ? ` (${selectedTag})` : ""}`} />
                </div>
                {tagChoices.length > 0 ? (
                  <>
                    <p className="tiny" style={{ margin: 0 }}>
                      Button counts show primary-tag totals across all sightings; filtering matches primary or secondary tags (up to 50 newest shown).
                    </p>
                    <div className="row" style={{ flexWrap: "wrap", gap: 6 }} role="group" aria-label="Filter disclosures by tag">
                      <button type="button" className={selectedTag === "" ? "btn primary" : "btn"} aria-pressed={selectedTag === ""} onClick={() => setSelectedTag("")}>
                        ALL ({qDisc.data.data.total_sightings})
                      </button>
                      {tagChoices.map(([tagName, cnt]) => (
                        <button
                          key={tagName}
                          type="button"
                          className={selectedTag === tagName ? "btn primary" : "btn"}
                          aria-pressed={selectedTag === tagName}
                          onClick={() => setSelectedTag(tagName)}
                        >
                          {tagName} ({cnt})
                        </button>
                      ))}
                    </div>
                  </>
                ) : null}
                <Table
                  columns={DISCLOSURE_COLS}
                  rows={qDisc.data.data.samples}
                  rowKey={(r) => `${r.code}:${r.recorded_at_utc || r.source_time_label}`}
                  caption="Provisional rule-tagged EGX disclosure sightings"
                  empty="No matching disclosure sightings."
                />
              </>
            )}
          </div>
        )}
      </div>

      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>EGX official vs EODHD bar reconciliation</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">{qRecon.data?.data.admission ?? "RESEARCH_ONLY"}</Pill>
            <Pill tone="neutral">{qRecon.data?.data.infers_exchange_closure ? "Infers closure" : "Does not infer exchange closure"}</Pill>
          </div>
        </div>
        {qRecon.isLoading ? <Loading what="Loading cross-source bar reconciliation" /> : qRecon.error || !qRecon.data ? (
          <ErrorBox error={qRecon.error} onRetry={() => void qRecon.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qRecon.data.meta} />
            {qRecon.data.data.status === "UNAVAILABLE" ? (
              <Empty title="Bar reconciliation summary unavailable" icon="flask">
                Start in real mode with <code>--enrichment-home</code> configured to view EGX-vs-EODHD cross-source bar checks.
              </Empty>
            ) : qRecon.data.data.status === "NO_OFFICIAL_SNAPSHOT" ? (
              <Empty title="No official snapshot available for reconciliation" icon="flask">
                Build an official EGX snapshot before running cross-source EODHD bar reconciliation (<code>status: NO_OFFICIAL_SNAPSHOT</code>).
              </Empty>
            ) : qRecon.data.data.status !== "OK" ? (
              <Note tone="warn">
                The stored <code>reconciliation_summary.json</code> file could not be validated cleanly (<code>status: {qRecon.data.data.status}</code>). Regenerate enrichment outputs before relying on these counts.
              </Note>
            ) : (
              <>
                <p className="small" style={{ margin: 0 }}>
                  Official snapshot: <code>{qRecon.data.data.snapshot_file ?? UNAVAILABLE}</code> · Read at: {stamp(qRecon.data.meta.generated_at)}
                </p>
                <div className="tiles">
                  <Tile label="Stocks compared" value={String(qRecon.data.data.stocks_compared)} />
                  <Tile label="Exact MATCH bars" value={qRecon.data.data.totals_by_status.MATCH !== undefined ? String(qRecon.data.data.totals_by_status.MATCH) : UNAVAILABLE} />
                  <Tile label="ROUNDING_DIFF" value={qRecon.data.data.totals_by_status.ROUNDING_DIFF !== undefined ? String(qRecon.data.data.totals_by_status.ROUNDING_DIFF) : UNAVAILABLE} />
                  <Tile label="SPLIT_OR_BASIS_DIFF" value={qRecon.data.data.totals_by_status.SPLIT_OR_BASIS_DIFF !== undefined ? String(qRecon.data.data.totals_by_status.SPLIT_OR_BASIS_DIFF) : UNAVAILABLE} />
                  <Tile label="PRICE_CONFLICT" value={qRecon.data.data.totals_by_status.PRICE_CONFLICT !== undefined ? String(qRecon.data.data.totals_by_status.PRICE_CONFLICT) : UNAVAILABLE} />
                  <Tile label="EODHD-only recovery bars" value={qRecon.data.data.totals_by_status.PRIMARY_MISSING_SECONDARY_PRESENT !== undefined ? String(qRecon.data.data.totals_by_status.PRIMARY_MISSING_SECONDARY_PRESENT) : UNAVAILABLE} />
                </div>
                <Table
                  columns={RECON_COLS}
                  rows={qRecon.data.data.stocks}
                  rowKey={(r) => r.isin || r.symbol}
                  caption="Per-security official EGX vs EODHD reconciliation"
                  empty="No securities compared in reconciliation summary."
                />
              </>
            )}
          </div>
        )}
      </div>
    </Section>
  );
}
