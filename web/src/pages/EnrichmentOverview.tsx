// Research-only Egypt macro/FX, rule-tagged disclosures, and EGX-vs-EODHD bar reconciliation (T-132, Research page):
// read-only inspection of real-mode external research ledgers with explicit RESEARCH_ONLY, PROVISIONAL, and non-inference labels.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import { stamp, UNAVAILABLE } from "../lib";
import type {
  TAdmissionReadinessOverviewOut,
  TAdmissionReadinessRow,
  TCorporateActionEventRow,
  TCorporateActionsOverviewOut,
  TDisclosuresOverviewOut,
  TFundamentalRow,
  TFundamentalsOverviewOut,
  TMacroOverviewOut,
  TMacroSeriesRow,
  TMeta,
  TReconciliationOverviewOut,
  TReconciliationStockRow,
  TStockAnalysisTickerDividends,
  TTaggedDisclosureRow,
} from "../schemas";
import { ArabicName, ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table, Tile, type Column } from "../ui";

export type MacroLoader = () => Promise<{ meta: TMeta; data: TMacroOverviewOut }>;
export type DisclosuresLoader = (params?: { tag?: string; limit?: number }) => Promise<{ meta: TMeta; data: TDisclosuresOverviewOut }>;
export type ReconciliationLoader = () => Promise<{ meta: TMeta; data: TReconciliationOverviewOut }>;
export type CorporateActionsLoader = (params?: { ticker?: string; section?: string; limit?: number }) => Promise<{ meta: TMeta; data: TCorporateActionsOverviewOut }>;
export type FundamentalsLoader = (params?: { q?: string; limit?: number }) => Promise<{ meta: TMeta; data: TFundamentalsOverviewOut }>;
export type AdmissionReadinessLoader = (params?: { status?: string; limit?: number }) => Promise<{ meta: TMeta; data: TAdmissionReadinessOverviewOut }>;

function fmtCompactNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return UNAVAILABLE;
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  return v.toFixed(digits);
}

const CORP_EVENT_COLS: Column<TCorporateActionEventRow>[] = [
  { key: "date", label: "Date", render: (r) => <span className="small">{r.event_date || UNAVAILABLE}</span> },
  { key: "ticker", label: "Ticker", render: (r) => <strong>{r.ticker || (r.source === "FOUDALENS" ? <Pill tone="neutral">MACRO</Pill> : UNAVAILABLE)}</strong> },
  { key: "type", label: "Action", render: (r) => <Pill tone="info">{r.event_type || r.action_type || r.source}</Pill> },
  {
    key: "details",
    label: "Amount / Details",
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <span dir="auto">{r.amount_text || r.title_en || r.details || UNAVAILABLE}</span>
        {r.details && r.amount_text ? <span className="tiny">{r.details}</span> : null}
        {r.title_ar ? <ArabicName text={r.title_ar} /> : null}
      </div>
    ),
  },
];

const DIVIDEND_LEDGER_COLS: Column<TStockAnalysisTickerDividends>[] = [
  { key: "ticker", label: "Ticker", render: (r) => <strong>{r.ticker}</strong> },
  { key: "annual", label: "Annual / Yield", render: (r) => `${r.annual ?? UNAVAILABLE} (${r.yield ?? UNAVAILABLE})` },
  { key: "exdiv", label: "Latest ex-date", render: (r) => r.exdiv || UNAVAILABLE },
  { key: "freq", label: "Frequency", hidePhone: true, render: (r) => r.frequency || UNAVAILABLE },
  {
    key: "history",
    label: "Multi-year history",
    render: (r) => r.history.length > 0 ? (
      <span className="tiny">
        {r.history_count} payouts ({r.history.slice(0, 3).map((h) => `${h.ex_date ?? "?"}: ${h.amount_raw}`).join(" · ")})
      </span>
    ) : UNAVAILABLE,
  },
];

const FUNDAMENTAL_COLS: Column<TFundamentalRow>[] = [
  { key: "symbol", label: "Symbol", render: (r) => <><strong>{r.symbol}</strong><br /><span className="tiny">{r.description}</span></> },
  { key: "sector", label: "Sector", hidePhone: true, render: (r) => <span className="small">{r.sector || UNAVAILABLE}</span> },
  { key: "close", label: "Close", num: true, render: (r) => fmtCompactNum(r.close) },
  { key: "mcap", label: "Mkt Cap (EGP)", num: true, hidePhone: true, render: (r) => fmtCompactNum(r.market_cap_basic) },
  { key: "pe", label: "P/E", num: true, render: (r) => fmtCompactNum(r.price_earnings_ttm) },
  { key: "pb", label: "P/B", num: true, hidePhone: true, render: (r) => fmtCompactNum(r.price_book_fq) },
  { key: "roe", label: "ROE %", num: true, hidePhone: true, render: (r) => fmtCompactNum(r.return_on_equity) },
  { key: "dps", label: "DPS", num: true, render: (r) => fmtCompactNum(r.dps_annual_fy) },
  { key: "earn", label: "Next earnings", hidePhone: true, render: (r) => <span className="small">{r.earnings_release_next_date || UNAVAILABLE}</span> },
];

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

interface EodhdSplitDisplayRow {
  ticker: string;
  status: string;
  split_count: number;
  latest_date: string | null;
  latest_split: string | null;
}

const SPLIT_COLS: Column<EodhdSplitDisplayRow>[] = [
  { key: "ticker", label: "Ticker", render: (r) => <strong>{r.ticker}</strong> },
  {
    key: "status",
    label: "Status",
    render: (r) => <Pill tone={r.status === "OK" ? "good" : "neutral"}>{r.status}</Pill>,
  },
  { key: "split_count", label: "Splits", num: true, render: (r) => String(r.split_count) },
  { key: "latest_date", label: "Latest ex-date", render: (r) => r.latest_date ?? UNAVAILABLE },
  { key: "latest_split", label: "Ratio", render: (r) => r.latest_split ?? UNAVAILABLE },
];

const ADMISSION_COLS: Column<TAdmissionReadinessRow>[] = [
  { key: "isin", label: "ISIN", render: (r) => <code>{r.isin}</code> },
  { key: "symbol", label: "Symbol", render: (r) => <strong>{r.symbol || UNAVAILABLE}</strong> },
  {
    key: "status",
    label: "Readiness",
    render: (r) => (
      <Pill tone={r.status === "ELIGIBLE_RESEARCH_ONLY" ? "good" : r.status === "INSUFFICIENT_HISTORY" ? "warn" : "bad"}>
        {r.status}
      </Pill>
    ),
  },
  { key: "bar_count", label: "Bars", num: true, render: (r) => String(r.bar_count || r.official_bars || 0) },
  { key: "latest_date", label: "Last bar", render: (r) => r.latest_date ?? UNAVAILABLE },
  { key: "cross_source_status", label: "Cross-source", render: (r) => r.cross_source_status ?? UNAVAILABLE },
  { key: "reasons", label: "Reasons", render: (r) => (r.reasons.length ? r.reasons.join(", ") : "No blockers (research only)") },
];

function extractEodhdSplitRows(eodhdSplits: Record<string, unknown> | null | undefined, tickerFilter: string): EodhdSplitDisplayRow[] {
  if (!eodhdSplits || typeof eodhdSplits !== "object") return [];
  const rawTickers = (eodhdSplits as { tickers?: unknown }).tickers;
  if (!rawTickers || typeof rawTickers !== "object") return [];
  const needle = tickerFilter.trim().toUpperCase();
  const rows: EodhdSplitDisplayRow[] = [];
  for (const [ticker, payload] of Object.entries(rawTickers as Record<string, unknown>)) {
    if (needle && !ticker.toUpperCase().includes(needle)) continue;
    const rec = (payload && typeof payload === "object" ? payload : {}) as {
      status?: unknown;
      splits?: unknown;
    };
    const splits = Array.isArray(rec.splits) ? (rec.splits as Array<{ date?: unknown; split?: unknown }>) : [];
    const sorted = [...splits].sort((a, b) => String(b.date ?? "").localeCompare(String(a.date ?? "")));
    const latest = sorted[0];
    rows.push({
      ticker,
      status: typeof rec.status === "string" ? rec.status : "UNKNOWN",
      split_count: splits.length,
      latest_date: latest?.date ? String(latest.date) : null,
      latest_split: latest?.split ? String(latest.split) : null,
    });
  }
  return rows.sort((a, b) => b.split_count - a.split_count || a.ticker.localeCompare(b.ticker));
}

export function EnrichmentOverviewSection({
  loadMacro = api.researchMacro,
  loadDisclosures = api.researchDisclosures,
  loadReconciliation = api.researchReconciliation,
  loadCorporateActions = api.researchCorporateActions,
  loadFundamentals = api.researchFundamentals,
  loadAdmissionReadiness = api.researchAdmissionReadiness,
}: {
  loadMacro?: MacroLoader;
  loadDisclosures?: DisclosuresLoader;
  loadReconciliation?: ReconciliationLoader;
  loadCorporateActions?: CorporateActionsLoader;
  loadFundamentals?: FundamentalsLoader;
  loadAdmissionReadiness?: AdmissionReadinessLoader;
}) {
  const [selectedTag, setSelectedTag] = useState<string>("");
  const [corpTab, setCorpTab] = useState<"upcoming" | "official" | "dividends" | "splits">("upcoming");
  const [corpTicker, setCorpTicker] = useState<string>("");
  const [debouncedCorpTicker, setDebouncedCorpTicker] = useState<string>("");
  const [fundQuery, setFundQuery] = useState<string>("");
  const [debouncedFundQuery, setDebouncedFundQuery] = useState<string>("");
  const [admStatus, setAdmStatus] = useState<string>("");

  useEffect(() => {
    const id = setTimeout(() => setDebouncedCorpTicker(corpTicker.trim()), 250);
    return () => clearTimeout(id);
  }, [corpTicker]);

  useEffect(() => {
    const id = setTimeout(() => setDebouncedFundQuery(fundQuery.trim()), 250);
    return () => clearTimeout(id);
  }, [fundQuery]);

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
  const qCorp = useQuery({
    queryKey: ["research-corporate-actions", debouncedCorpTicker],
    queryFn: () => loadCorporateActions({ ticker: debouncedCorpTicker || undefined, limit: 50 }),
    retry: false,
  });
  const qFund = useQuery({
    queryKey: ["research-fundamentals", debouncedFundQuery],
    queryFn: () => loadFundamentals({ q: debouncedFundQuery || undefined, limit: 50 }),
    retry: false,
  });
  const qAdm = useQuery({
    queryKey: ["research-admission-readiness", admStatus],
    queryFn: () => loadAdmissionReadiness({ status: admStatus || undefined, limit: 100 }),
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

      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>EGX corporate actions &amp; dividend history</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">{qCorp.data?.data.admission ?? "RESEARCH_ONLY"}</Pill>
            <Pill tone="neutral">FoudaLens + Official EGX + StockAnalysis</Pill>
          </div>
        </div>
        {qCorp.isLoading ? <Loading what="Loading corporate actions and dividend history" /> : qCorp.error || !qCorp.data ? (
          <ErrorBox error={qCorp.error} onRetry={() => void qCorp.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qCorp.data.meta} />
            {qCorp.data.data.status === "UNAVAILABLE" ? (
              <Empty title="Corporate actions summary unavailable" icon="doc">
                Run <code>daily_enrichment</code> or Hydrogen <code>corporate_actions_refresh</code> in real mode with <code>--enrichment-home</code> configured.
              </Empty>
            ) : qCorp.data.data.status !== "OK" ? (
              <Note tone="warn">
                The stored <code>corporate_actions_summary.json</code> could not be validated cleanly (<code>status: {qCorp.data.data.status}</code>).
              </Note>
            ) : (
              <>
                <div className="tiles">
                  <Tile label="Upcoming calendar" value={String(qCorp.data.data.upcoming_events.length)} />
                  <Tile label="Official EGX actions" value={String(qCorp.data.data.official_actions.length)} />
                  <Tile label="Dividend stocks tracked" value={String(qCorp.data.data.stockanalysis_summary?.tickers_with_history ?? 0)} />
                  <Tile label="Historical payout rows" value={String(qCorp.data.data.stockanalysis_summary?.total_dividend_rows ?? 0)} />
                </div>
                <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <div className="row" style={{ gap: 6, flexWrap: "wrap" }} role="group" aria-label="Corporate actions view">
                    <button type="button" className={corpTab === "upcoming" ? "btn primary" : "btn"} aria-pressed={corpTab === "upcoming"} onClick={() => setCorpTab("upcoming")}>
                      Upcoming calendar
                    </button>
                    <button type="button" className={corpTab === "official" ? "btn primary" : "btn"} aria-pressed={corpTab === "official"} onClick={() => setCorpTab("official")}>
                      Official EGX disclosures
                    </button>
                    <button type="button" className={corpTab === "dividends" ? "btn primary" : "btn"} aria-pressed={corpTab === "dividends"} onClick={() => setCorpTab("dividends")}>
                      Multi-year dividends
                    </button>
                    <button type="button" className={corpTab === "splits" ? "btn primary" : "btn"} aria-pressed={corpTab === "splits"} onClick={() => setCorpTab("splits")}>
                      Splits (EODHD)
                    </button>
                  </div>
                  <input
                    type="search"
                    aria-label="Filter corporate actions by ticker"
                    placeholder="Filter ticker (e.g. COMI)"
                    value={corpTicker}
                    onChange={(e) => setCorpTicker(e.target.value)}
                    style={{ maxWidth: 180 }}
                  />
                </div>
                {corpTab === "dividends" ? (
                  <Table
                    columns={DIVIDEND_LEDGER_COLS}
                    rows={qCorp.data.data.stockanalysis_summary?.dividends ?? []}
                    rowKey={(r) => r.ticker}
                    caption="Multi-year EGX cash dividend backfill (RESEARCH_ONLY)"
                    empty="No multi-year dividend records matched."
                  />
                ) : corpTab === "splits" ? (
                  <Table
                    columns={SPLIT_COLS}
                    rows={extractEodhdSplitRows(qCorp.data.data.eodhd_splits, debouncedCorpTicker)}
                    rowKey={(r) => r.ticker}
                    caption="Targeted EODHD split records (RESEARCH_ONLY)"
                    empty="No EODHD split records matched."
                  />
                ) : (
                  <Table
                    columns={CORP_EVENT_COLS}
                    rows={(corpTab === "upcoming" ? qCorp.data.data.upcoming_events : qCorp.data.data.official_actions).map((row, idx) => ({
                      ...row,
                      _ukey: `${row.source}:${row.code ?? ""}:${row.recorded_at_utc ?? ""}:${row.content_sha256 ?? ""}:${row.href ?? ""}:${row.ticker ?? ""}:${row.event_date ?? ""}:${row.details ?? ""}:${idx}`,
                    }))}
                    rowKey={(r) => (r as TCorporateActionEventRow & { _ukey: string })._ukey}
                    caption={corpTab === "upcoming" ? "Upcoming EGX events from FoudaLens SSR" : "Structured corporate actions extracted from official EGX disclosures"}
                    empty="No matching corporate action events."
                  />
                )}
              </>
            )}
          </div>
        )}
      </div>

      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>EGX cross-sectional fundamentals (TradingView)</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">{qFund.data?.data.admission ?? "RESEARCH_ONLY"}</Pill>
            <Pill tone="neutral">Scanner snapshot</Pill>
          </div>
        </div>
        {qFund.isLoading ? <Loading what="Loading EGX fundamentals" /> : qFund.error || !qFund.data ? (
          <ErrorBox error={qFund.error} onRetry={() => void qFund.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qFund.data.meta} />
            {qFund.data.data.status === "UNAVAILABLE" ? (
              <Empty title="Fundamentals snapshot unavailable" icon="flask">
                Run <code>daily_enrichment</code> or Hydrogen <code>corporate_actions_refresh</code> to capture TradingView EGX fundamentals.
              </Empty>
            ) : qFund.data.data.status !== "OK" ? (
              <Note tone="warn">
                The stored <code>tradingview_egypt_fundamentals.json</code> could not be validated cleanly (<code>status: {qFund.data.data.status}</code>).
              </Note>
            ) : (
              <>
                <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <div className="tiles">
                    <Tile label="EGX symbols stored" value={String(qFund.data.data.row_count)} />
                    <Tile label="Matched" value={String(qFund.data.data.filtered_count)} />
                  </div>
                  <input
                    type="search"
                    aria-label="Search EGX fundamentals"
                    placeholder="Search symbol or sector..."
                    value={fundQuery}
                    onChange={(e) => setFundQuery(e.target.value)}
                    style={{ maxWidth: 210 }}
                  />
                </div>
                <Table
                  columns={FUNDAMENTAL_COLS}
                  rows={qFund.data.data.rows.map((r, idx) => ({ ...r, _ukey: `${r.symbol}:${idx}` }))}
                  rowKey={(r) => (r as TFundamentalRow & { _ukey: string })._ukey}
                  caption="EGX fundamentals from TradingView Scanner (RESEARCH_ONLY)"
                  empty="No fundamentals rows matched."
                />
              </>
            )}
          </div>
        )}
      </div>

      <div className="card stack" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>Research Admission Readiness</h3>
          <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
            <Pill tone="warn">{qAdm.data?.data.admission ?? "RESEARCH_ONLY"}</Pill>
            <Pill tone="neutral">{qAdm.data?.data.calendar_verified ? "Calendar verified" : "Calendar UNVERIFIED"}</Pill>
            <Pill tone="neutral">{qAdm.data?.data.canonical_admitted ? "Canonical admitted" : "Not canonically admitted"}</Pill>
          </div>
        </div>
        {qAdm.isLoading ? <Loading what="Loading admission readiness" /> : qAdm.error || !qAdm.data ? (
          <ErrorBox error={qAdm.error} onRetry={() => void qAdm.refetch()} />
        ) : (
          <div className="stack" style={{ gap: 8 }}>
            <ContextLine meta={qAdm.data.meta} />
            {qAdm.data.data.status === "UNAVAILABLE" || qAdm.data.data.status === "NO_OFFICIAL_SNAPSHOT" ? (
              <Empty title={qAdm.data.data.status === "NO_OFFICIAL_SNAPSHOT" ? "No official snapshot yet" : "Admission readiness report unavailable"} icon="flask">
                Run <code>daily_enrichment</code> or Hydrogen <code>enrichment_refresh</code> after building a snapshot to evaluate bar &amp; corporate-action readiness.
              </Empty>
            ) : qAdm.data.data.status !== "OK" ? (
              <Note tone="warn">
                The stored <code>ADMISSION_READINESS.json</code> could not be validated cleanly (<code>status: {qAdm.data.data.status}</code>).
              </Note>
            ) : (
              <>
                <div className="tiles">
                  <Tile
                    label="Securities evaluated"
                    value={String(Object.values(qAdm.data.data.counts_by_status).reduce((acc, n) => acc + n, 0) || qAdm.data.data.securities.length)}
                  />
                  <Tile label="Eligible (research)" value={String(qAdm.data.data.counts_by_status.ELIGIBLE_RESEARCH_ONLY ?? 0)} />
                  <Tile label="Quarantined conflict" value={String(qAdm.data.data.counts_by_status.QUARANTINED_CONFLICT ?? 0)} />
                  <Tile
                    label="Insufficient / Non-eq"
                    value={String((qAdm.data.data.counts_by_status.INSUFFICIENT_HISTORY ?? 0) + (qAdm.data.data.counts_by_status.EXCLUDED_NON_EQUITY ?? 0))}
                  />
                </div>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }} role="group" aria-label="Filter admission status">
                  {([
                    ["", "All"],
                    ["ELIGIBLE_RESEARCH_ONLY", "Eligible"],
                    ["QUARANTINED_CONFLICT", "Conflict"],
                    ["INSUFFICIENT_HISTORY", "Insufficient"],
                    ["EXCLUDED_NON_EQUITY", "Non-equity"],
                  ] as const).map(([val, lbl]) => (
                    <button
                      key={lbl}
                      type="button"
                      className={admStatus === val ? "btn primary" : "btn"}
                      aria-pressed={admStatus === val}
                      onClick={() => setAdmStatus(val)}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
                <Table
                  columns={ADMISSION_COLS}
                  rows={qAdm.data.data.securities}
                  rowKey={(r) => r.isin || r.symbol}
                  caption="Per-security research admission readiness (RESEARCH_ONLY)"
                  empty="No admission readiness rows matched."
                />
              </>
            )}
          </div>
        )}
      </div>
    </Section>
  );
}
