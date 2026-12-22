// Lakehouse panels (T-149 B18): Perspective grids over the local, read-only research lakehouse. Every view shows the
// RESEARCH_ONLY label and the snapshot id/sha it came from; every grid has CSV and Parquet export links to the server's
// export route with the same filters. Nothing here places an order, recommends anything or writes to the lakehouse.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useContext, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { api, getBinary, invalidateMarketData, invalidatePortfolioState, newSubmissionId, type LakeQuery } from "../../api";
import { parseAmount, parsePositions } from "../../trackerParse";
import { useT } from "../../i18n";
import { TermCtx } from "../context";
import { Chip, Metrics, Pane, TError, TLoading } from "../kit";
import type { TLakehouseAlphaBacktest, TLakehouseAlphaRow, TLakehouseAlphaScanner, TLakehouseRegimePoint, TTrackerPerformanceOut } from "../../schemas";
import { Glossary } from "../glossary";
import { buildFilter, deleteScreen, loadScreens, OPS, saveScreen, type Condition, type Op, type Screen } from "../screener";

const PerspectiveGrid = lazy(() => import("./PerspectiveGrid"));

type Config = Record<string, unknown>;
const NUMERAIRES = [
  { id: "nominal", label: "Nominal", col: "ret_nominal" }, { id: "excess", label: "Excess", col: "ret_excess" },
  { id: "real", label: "Real", col: "ret_real" }, { id: "usd", label: "USD", col: "ret_usd" },
] as const;

/** RESEARCH_ONLY label plus the snapshot the grids read (id, and the sha256 in full on hover and in text). */
export function Banner() {
  const t = useT();
  const q = useQuery({ queryKey: ["lakehouse", "status"], queryFn: api.lakehouseStatus });
  if (q.error) return <TError error={q.error} />;
  const s = q.data?.data;
  return (
    <>
      <Chip kind="warn" title={t("RESEARCH_ONLY: research data, not a recommendation")}>RESEARCH_ONLY</Chip>
      {s ? (s.snapshot_id && s.snapshot_sha256
        ? <Chip kind="snap" title={s.snapshot_sha256}>{t("Snapshot")} {s.snapshot_id} · sha256 {s.snapshot_sha256.slice(0, 12)} · {t("knowledge")} {s.knowledge_ts}</Chip>
        : <Chip kind="warn">{t("No research snapshot yet")}</Chip>) : null}
      {s?.ex_post_columns.length ? <Chip kind="warn" title={t("Known only after the fact: do not use as a signal at the date shown")}>{t("Ex-post")}: {s.ex_post_columns.join(", ")}</Chip> : null}
      <Glossary term="available_at" />
    </>
  );
}

export function ExportLinks({ view, query }: { view: string; query: LakeQuery }) {
  const t = useT();
  return (
    <span className="t-row" role="group" aria-label={t("Export")}>
      {(["csv", "parquet"] as const).map((f) => (
        <a key={f} className="t-iconbtn outline" href={api.lakehouseExportUrl(view, f, query)} download>
          {f === "csv" ? t("Export CSV") : t("Export Parquet")}
        </a>
      ))}
    </span>
  );
}

/** One view as a Perspective grid. */
export function LakeGrid({ view, query, config, label, onSchema }: {
  view: string; query: LakeQuery; config: Config; label: string;
  onSchema?: (types: Record<string, string>) => void;
}) {
  const t = useT();
  const url = api.lakehouseTableUrl(view, query);
  const data = useQuery({ queryKey: ["lakehouse", "table", url], queryFn: () => getBinary(url) });
  return (
    <>
      <ExportLinks view={view} query={query} />
      {data.isLoading ? <TLoading what={t("Loading")} /> :
          data.error || !data.data ? <TError error={data.error} /> :
            <Suspense fallback={<TLoading what={t("Loading")} />}>
              <PerspectiveGrid data={data.data} config={config} label={label} onSchema={onSchema} />
            </Suspense>}
    </>
  );
}

/** ISIN list and from-date, applied on submit (one request per submission, not per keystroke). */
function Filters({ value, onApply, isin = true, children }: {
  value: LakeQuery; onApply: (q: LakeQuery) => void; isin?: boolean; children?: ReactNode;
}) {
  const t = useT();
  const [i, setI] = useState(value.isin ?? "");
  const [f, setF] = useState(value.from ?? "");
  const submit = (e: FormEvent) => { e.preventDefault(); onApply({ ...value, isin: i.trim().toUpperCase(), from: f }); };
  return (
    <form className="t-row t-wrap" onSubmit={submit}>
      {isin ? <label>{t("ISIN codes (comma separated)")} <input value={i} onChange={(e) => setI(e.target.value)} dir="ltr" size={28} /></label> : null}
      <label>{t("From")} <input type="date" value={f} onChange={(e) => setF(e.target.value)} /></label>
      {children}
      <button type="submit" className="t-iconbtn">{t("Load")}</button>
    </form>
  );
}

function Simple({ title, view, config, isin = true }: { title: string; view: string; config: Config; isin?: boolean }) {
  const t = useT();
  const [q, setQ] = useState<LakeQuery>({ limit: "50000" });
  return (
    <Pane ctx={<Banner />} col label={t(title)}>
      <Filters value={q} onApply={setQ} isin={isin} />
      <LakeGrid view={view} query={q} config={config} label={t(title)} />
    </Pane>
  );
}

export const FundamentalsPanel = () => <Simple title="Fundamentals & filings" view="fundamentals" config={{
  plugin: "Datagrid", columns: ["ticker", "fiscal_period_end", "period_type", "statement", "line_item", "value", "currency", "unit_multiplier",
    "check_status", "document_sha256", "page", "source_label", "available_at"] }} />;
export const InsiderPanel = () => <Simple title="Insider dealings" view="insider_trades" config={{
  plugin: "Datagrid", columns: ["session_date", "company_name", "isin", "position_group", "side", "shares", "pct_of_company"] }} />;
export const SentimentPanel = () => <Simple title="Sentiment" view="text_sentiment" config={{
  plugin: "Datagrid", columns: ["published_at", "isin", "language", "label", "score_pos", "score_neg", "score_neu", "model_id"] }} />;

const TIERS = ["A", "B", "C", "D", "X"];

export function UniversePanel() {
  const t = useT();
  const status = useQuery({ queryKey: ["lakehouse", "status"], queryFn: api.lakehouseStatus });
  const [mode, setMode] = useState<"research_consensus" | "securities">("securities");
  const [pivot, setPivot] = useState<"flat" | "status" | "tier" | "flag">("flat");
  const [q, setQ] = useState<LakeQuery>({ limit: "50000" });
  const tiers = status.data?.data.consensus_summary?.tiers;
  const cols = mode === "securities" ? ["ticker", "name", "isin", "status", "first_trade_date", "last_trade_date"]
    : ["isin", "trade_date", "close", "volume", "tier", "n_sources", "agreeing_sources", "outlier_sources", "flags"];
  const pivots = mode === "securities" ? [["flat", "Flat"], ["status", "By status"]] : [["flat", "Flat"], ["tier", "By tier"], ["flag", "By flag"]];
  const group = pivot === "flat" ? [] : [pivot === "flag" ? "flags" : pivot];
  const config: Config = { plugin: "Datagrid", columns: group.length ? [cols[0]!] : cols, group_by: group, aggregates: { [cols[0]!]: "count" } };
  return (
    <Pane ctx={<Banner />} col label={t("Universe & data quality")}>
      {tiers ? (
        <Metrics items={TIERS.filter((k) => tiers[k]).map((k) => ({
          label: `tier ${k}`, value: tiers[k]!.bars.toLocaleString("en-US"), sub: <>{tiers[k]!.isins.toLocaleString("en-US")} <Glossary term={`tier ${k}`} /></>,
        }))} />
      ) : null}
      <div className="t-row">
        <fieldset className="t-fs"><legend>{t("View")} <Glossary term="consensus" /></legend>
          {([["securities", "Securities"], ["research_consensus", "Daily consensus"]] as const).map(([v, l]) => (
            <label key={v}><input type="radio" name="uni-view" checked={mode === v} onChange={() => { setMode(v); setPivot("flat"); }} /> {t(l)}</label>
          ))}
        </fieldset>
        <div role="group" aria-label={t("Display")}>
          {pivots.map(([p, l]) => <button key={p} type="button" className="t-iconbtn outline" aria-pressed={pivot === p}
            onClick={() => setPivot(p as typeof pivot)}>{t(l!)}</button>)}
        </div>
      </div>
      <Filters value={q} onApply={setQ} isin />
      <LakeGrid view={mode} query={q} config={config} label={t("Universe & data quality")} />
    </Pane>
  );
}

export function ReturnsPanel() {
  const t = useT();
  const status = useQuery({ queryKey: ["lakehouse", "status"], queryFn: api.lakehouseStatus });
  const exPost = status.data?.data.ex_post_columns ?? [];
  const [num, setNum] = useState<(typeof NUMERAIRES)[number]>(NUMERAIRES[0]);
  const [shape, setShape] = useState<"grid" | "line">("grid");
  const [q, setQ] = useState<LakeQuery>({});
  const cols = ["trade_date", num.col, "flags", "tier_t"];
  const query = { ...q, columns: ["isin", ...cols].join(",") };
  const config: Config = shape === "grid" ? { plugin: "Datagrid", columns: cols }
    : { plugin: "Y Line", columns: [num.col], group_by: ["trade_date"], split_by: [], aggregates: { [num.col]: "sum" } };
  return (
    <Pane ctx={<Banner />} col label={t("Returns explorer")}>
      <Filters value={q} onApply={setQ} isin>
        <fieldset className="t-fs"><legend>{t("Numeraire")}</legend>
          {NUMERAIRES.map((n) => (
            <label key={n.id}><input type="radio" name="numeraire" checked={num.id === n.id} onChange={() => setNum(n)} /> {t(n.label)}{exPost.includes(n.col) ? ` (${t("ex-post")})` : ""}<Glossary term={n.id} label={t(n.label)} /></label>
          ))}
        </fieldset>
        <label>{t("Display")} <select value={shape} onChange={(e) => setShape(e.target.value as "grid" | "line")}>
          <option value="grid">{t("Grid")}</option><option value="line">{t("Line")}</option></select></label>
      </Filters>
      <LakeGrid view="research_returns" query={query} config={config} label={t("Returns explorer")} />
    </Pane>
  );
}

const SCREEN_VIEWS = ["securities", "fundamentals", "insider_trades", "text_sentiment", "index_levels", "macro_series", "research_consensus", "research_returns"];

export function ScreenerPanel() {
  const t = useT();
  const [view, setView] = useState("securities");
  const [q, setQ] = useState<LakeQuery>({ limit: "50000" });
  const [conds, setConds] = useState<Condition[]>([]);
  const [op, setOp] = useState<"and" | "or">("and");
  const [types, setTypes] = useState<Record<string, string>>({});
  const [applied, setApplied] = useState<Condition[]>([]);
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<Screen[]>(loadScreens);
  const columns = Object.keys(types);
  const setCond = (i: number, c: Partial<Condition>) => setConds(conds.map((x, j) => (j === i ? { ...x, ...c } : x)));
  const config: Config = { plugin: "Datagrid", filter: buildFilter(applied, types), filter_op: op };
  const open = (s: Screen) => { setView(s.view); setQ({ ...q, isin: s.isin }); setConds(s.conditions); setApplied(s.conditions); setOp(s.op); };
  return (
    <Pane ctx={<Banner />} col label={t("Screener")}>
      <div className="t-row t-wrap">
        <label>{t("View")} <select value={view} onChange={(e) => { setView(e.target.value); setTypes({}); setConds([]); setApplied([]); }}>
          {SCREEN_VIEWS.map((v) => <option key={v} value={v}>{v}</option>)}</select></label>
        <Filters value={q} onApply={setQ} />
      </div>
      <div className="t-row t-wrap" role="group" aria-label={t("Screener")}>
        {conds.map((c, i) => (
          <span key={i} className="t-row t-wrap">
            <select aria-label={t("Column")} value={c.column} onChange={(e) => setCond(i, { column: e.target.value })}>
              <option value="" />{columns.map((n) => <option key={n}>{n}</option>)}</select>
            <select aria-label={t("Operator")} value={c.op} onChange={(e) => setCond(i, { op: e.target.value as Op })}>
              {OPS.map((o) => <option key={o}>{o}</option>)}</select>
            <input aria-label={t("Value")} value={c.value} onChange={(e) => setCond(i, { value: e.target.value })} dir="ltr" />
            <button type="button" className="t-iconbtn outline" onClick={() => setConds(conds.filter((_, j) => j !== i))}>{t("Remove condition")}</button>
          </span>
        ))}
        <button type="button" className="t-iconbtn outline" onClick={() => setConds([...conds, { column: columns[0] ?? "", op: "==", value: "" }])}>{t("Add condition")}</button>
        <select aria-label={t("Match all")} value={op} onChange={(e) => setOp(e.target.value as "and" | "or")}>
          <option value="and">{t("Match all")}</option><option value="or">{t("Match any")}</option></select>
        <button type="button" className="t-iconbtn" onClick={() => setApplied(conds)}>{t("Apply screen")}</button>
        <input aria-label={t("Name")} value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Name")} />
        <button type="button" className="t-iconbtn outline" disabled={!name.trim()}
          onClick={() => setSaved(saveScreen({ name: name.trim(), view, isin: q.isin ?? "", op, conditions: conds }))}>{t("Save screen")}</button>
      </div>
      <div className="t-row t-wrap" role="group" aria-label={t("Saved screens")}>
        <small>{t("Screens are saved in this browser only.")}</small>
        {saved.map((s) => (
          <span key={s.name} className="t-row t-wrap">
            <button type="button" className="t-iconbtn outline" onClick={() => open(s)}>{t("Open")} {s.name}</button>
            <button type="button" className="t-iconbtn outline" aria-label={`${t("Delete")} ${s.name}`} onClick={() => setSaved(deleteScreen(s.name))}>{t("Delete")}</button>
          </span>
        ))}
      </div>
      <LakeGrid view={view} query={q} config={config} label={t("Screener")} onSchema={setTypes} />
    </Pane>
  );
}

const fmtOpt = (v: number | null | undefined, suffix = "") => (v == null ? "—" : `${v.toLocaleString("en-US", { maximumFractionDigits: 2 })}${suffix}`);
const fmtSigned = (v: number | null | undefined, suffix = "") => (v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toLocaleString("en-US", { maximumFractionDigits: 2 })}${suffix}`);

function RegimeChart({ points }: { points: TLakehouseRegimePoint[] }) {
  if (points.length < 2) return null;
  const W = 720, H = 128, PAD_X = 36, PAD_Y = 14;
  const vals = points.flatMap((p) => (p.sma_10m != null ? [p.bm_index, p.sma_10m] : [p.bm_index]));
  const lo = Math.min(...vals) * 0.985;
  const hi = Math.max(...vals) * 1.015;
  const span = Math.max(1e-6, hi - lo);
  const xAt = (i: number) => PAD_X + (i / (points.length - 1)) * (W - PAD_X * 2);
  const yAt = (v: number) => H - PAD_Y - ((v - lo) / span) * (H - PAD_Y * 2);
  const bmPath = points.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.bm_index).toFixed(1)}`).join(" ");
  const smaPts = points.map((p, i) => (p.sma_10m != null ? { i, v: p.sma_10m } : null)).filter(Boolean) as { i: number; v: number }[];
  const smaPath = smaPts.map((pt, k) => `${k === 0 ? "M" : "L"}${xAt(pt.i).toFixed(1)},${yAt(pt.v).toFixed(1)}`).join(" ");
  const last = points[points.length - 1]!;
  return (
    <div className="alpha-card" aria-label="10M SMA Regime Chart">
      <div className="alpha-card-head">
        <strong>Liquid EGX Benchmark vs 10M SMA ({points[0]!.date} to {last.date})</strong>
        <span className="small muted">
          Benchmark {last.bm_index.toFixed(1)} · 10M SMA {last.sma_10m?.toFixed(1) ?? "—"} · Dist {fmtSigned(last.dist_pct, "%")}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} height={128} className="alpha-svg" role="img" aria-label="Benchmark index vs 10 month SMA">
        <path d={bmPath} fill="none" stroke="var(--t-accent, #e8ff1f)" strokeWidth="2.2" />
        {smaPath ? <path d={smaPath} fill="none" stroke="var(--t-info, #3892d9)" strokeWidth="1.8" strokeDasharray="5 4" /> : null}
        {points.map((p, i) => (
          <circle key={p.date} cx={xAt(i)} cy={yAt(p.bm_index)} r={i === points.length - 1 ? 4 : 2.5}
            fill={p.risk_on === false ? "var(--t-warn, #f18a1a)" : "var(--t-good, #59cf6d)"}>
            <title>{`${p.date}: BM ${p.bm_index}${p.sma_10m != null ? ` / SMA10 ${p.sma_10m} (${fmtSigned(p.dist_pct, "%")})` : ""}`}</title>
          </circle>
        ))}
        <text x={PAD_X} y={H - 2} fontSize="10" fill="var(--t-text-3, #8b8b92)">{points[0]!.date}</text>
        <text x={W - PAD_X} y={H - 2} fontSize="10" textAnchor="end" fill="var(--t-text-3, #8b8b92)">{last.date}</text>
      </svg>
    </div>
  );
}

const NOT_LOADED = "Not saved: your saved portfolio has not loaded, so saving now could erase it. Reload the page.";

const HEDGE_LABELS: Record<"sma10_50_50" | "breadth50_tbill" | "none", string> = {
  sma10_50_50: "10M SMA 50/50 T-Bill+Gold",
  breadth50_tbill: "Breadth <50% T-Bill",
  none: "None (100% Equity)",
};

function BacktestView({
  data, numeraire, onNumeraireChange, hedgeMode, onHedgeModeChange, rtCostBpsStr, onRtCostBpsChange,
  btFeeProfileId, onBtFeeProfileChange, btSlippageStr, onBtSlippageChange,
  sort, topN, maxSectorPct, minAdvEgp, shariahOnly, rtCostBps, slippageBps, maxAdvParticipationPct,
}: {
  data: TLakehouseAlphaBacktest;
  numeraire: "nominal" | "real" | "usd";
  onNumeraireChange: (n: "nominal" | "real" | "usd") => void;
  hedgeMode: "sma10_50_50" | "none" | "breadth50_tbill";
  onHedgeModeChange: (h: "sma10_50_50" | "none" | "breadth50_tbill") => void;
  rtCostBpsStr: string;
  onRtCostBpsChange: (v: string) => void;
  btFeeProfileId: string;
  onBtFeeProfileChange: (v: string) => void;
  btSlippageStr: string;
  onBtSlippageChange: (v: string) => void;
  sort: "mf_hrp" | "hdlv_hrp";
  topN: number;
  maxSectorPct: number;
  minAdvEgp: number;
  shariahOnly: boolean;
  rtCostBps: number;
  slippageBps: number;
  maxAdvParticipationPct: number;
}) {
  const [showCompare, setShowCompare] = useState(false);
  const [showAnnual, setShowAnnual] = useState(true);
  const effFeeParam = btFeeProfileId === "custom_bps" ? undefined : btFeeProfileId;
  const btSmaQ = useQuery({
    queryKey: ["lakehouse", "alpha-backtest", sort, topN, maxSectorPct, minAdvEgp, shariahOnly, "sma10_50_50", rtCostBps, btFeeProfileId, slippageBps, maxAdvParticipationPct],
    queryFn: () => api.lakehouseAlphaBacktest({ sort, topN, maxSectorPct, minAdvEgp, shariahOnly, hedgeMode: "sma10_50_50", rtCostBps, feeProfileId: effFeeParam, slippageBps, maxAdvParticipationPct }),
    enabled: showCompare,
  });
  const btBrdQ = useQuery({
    queryKey: ["lakehouse", "alpha-backtest", sort, topN, maxSectorPct, minAdvEgp, shariahOnly, "breadth50_tbill", rtCostBps, btFeeProfileId, slippageBps, maxAdvParticipationPct],
    queryFn: () => api.lakehouseAlphaBacktest({ sort, topN, maxSectorPct, minAdvEgp, shariahOnly, hedgeMode: "breadth50_tbill", rtCostBps, feeProfileId: effFeeParam, slippageBps, maxAdvParticipationPct }),
    enabled: showCompare,
  });
  const btNoneQ = useQuery({
    queryKey: ["lakehouse", "alpha-backtest", sort, topN, maxSectorPct, minAdvEgp, shariahOnly, "none", rtCostBps, btFeeProfileId, slippageBps, maxAdvParticipationPct],
    queryFn: () => api.lakehouseAlphaBacktest({ sort, topN, maxSectorPct, minAdvEgp, shariahOnly, hedgeMode: "none", rtCostBps, feeProfileId: effFeeParam, slippageBps, maxAdvParticipationPct }),
    enabled: showCompare,
  });

  const m = numeraire === "usd" ? data.usd : numeraire === "real" ? data.real : data.nominal;
  const pts = data.curve;
  const W = 720, H_EQ = 136, H_DD = 64, PAD_X = 36, PAD_Y = 12;
  const stratKey = numeraire === "usd" ? "strat_usd" : numeraire === "real" ? "strat_real" : "strat_nom";
  const bmKey = numeraire === "usd" ? "bm_usd" : "bm_nom";
  const hasBm = numeraire !== "real";
  const vals = pts.flatMap((p) => (hasBm ? [p[stratKey], p[bmKey]] : [p[stratKey]]));
  const lo = Math.min(...vals, 1) * 0.96;
  const hi = Math.max(...vals, 1) * 1.04;
  const span = Math.max(1e-6, hi - lo);
  const xAt = (i: number) => PAD_X + (pts.length > 1 ? (i / (pts.length - 1)) * (W - PAD_X * 2) : 0);
  const yEq = (v: number) => H_EQ - PAD_Y - ((v - lo) / span) * (H_EQ - PAD_Y * 2);
  const stratPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yEq(p[stratKey]).toFixed(1)}`).join(" ");
  const bmPath = hasBm ? pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yEq(p[bmKey]).toFixed(1)}`).join(" ") : "";
  const minDd = Math.min(0, ...pts.map((p) => p.dd_usd_pct));
  const ddSpan = Math.max(5, Math.abs(minDd) * 1.08);
  const yDd = (v: number) => 6 + (Math.abs(Math.min(0, v)) / ddSpan) * (H_DD - 18);
  const ddPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yDd(p.dd_usd_pct).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  const cmpRows = [btSmaQ.data?.data, btBrdQ.data?.data, btNoneQ.data?.data].filter(Boolean) as TLakehouseAlphaBacktest[];

  return (
    <div className="alpha-card" role="region" aria-label="Walk-Forward Backtest">
      <div className="alpha-card-head">
        <strong>Walk-Forward Simulation ({data.start_date} to {data.end_date} · {data.months} mos)</strong>
        <span className="t-row t-wrap">
          <fieldset className="t-fs">
            <legend>Numeraire</legend>
            {([["nominal", "Nominal EGP"], ["real", "Real (CPI)"], ["usd", "USD"]] as const).map(([v, l]) => (
              <label key={v}><input type="radio" name="bt-num" checked={numeraire === v} onChange={() => onNumeraireChange(v)} /> {l}</label>
            ))}
          </fieldset>
          <label>Hedge <select value={hedgeMode} onChange={(e) => onHedgeModeChange(e.target.value as "sma10_50_50" | "none" | "breadth50_tbill")}>
            {(Object.entries(HEDGE_LABELS) as [keyof typeof HEDGE_LABELS, string][]).map(([k, lbl]) => (
              <option key={k} value={k}>{lbl}</option>
            ))}
          </select></label>
          <label>Fee Model <select value={btFeeProfileId} onChange={(e) => onBtFeeProfileChange(e.target.value)}>
            <option value="custom_bps">Custom RT bps</option>
            <option value="statutory_t1">Statutory EGX (T1)</option>
            <option value="owner-flat-egp2">Flat EGP 2</option>
            <option value="scenario-flat-egp3">Scenario EGP 3</option>
            <option value="scenario-pct-1.1">Scenario 1.1%</option>
          </select></label>
          {btFeeProfileId === "custom_bps" ? (
            <label>RT Cost (bps) <input value={rtCostBpsStr} onChange={(e) => onRtCostBpsChange(e.target.value)} dir="ltr" size={4} /></label>
          ) : null}
          <label>Slippage (bps) <input value={btSlippageStr} onChange={(e) => onBtSlippageChange(e.target.value)} dir="ltr" size={4} /></label>
          <button type="button" className="t-iconbtn outline" aria-pressed={showCompare} onClick={() => setShowCompare((v) => !v)}>Compare Hedges</button>
          <button type="button" className="t-iconbtn outline" aria-pressed={showAnnual} onClick={() => setShowAnnual((v) => !v)}>Annual Returns</button>
          <a className="t-iconbtn outline" href={api.lakehouseAlphaBacktestExportUrl({ sort, topN, maxSectorPct, minAdvEgp, shariahOnly, hedgeMode, rtCostBps, feeProfileId: effFeeParam, slippageBps, maxAdvParticipationPct })} download>Export Backtest CSV</a>
        </span>
      </div>
      <Metrics items={[
        { label: `Strategy (${numeraire.toUpperCase()})`, value: `${m.cagr_pct}% CAGR`,
          sub: `Vol ${m.ann_vol_pct}% · Total ${m.total_return_pct}%` },
        { label: "Risk-Adjusted", value: `${m.sharpe} Sharpe`,
          sub: `Calmar ${m.calmar} · MaxDD ${m.max_dd_pct}%` },
        { label: "USD Benchmark", value: `${data.benchmark_usd.cagr_pct}% CAGR`,
          sub: `Sharpe ${data.benchmark_usd.sharpe} · MaxDD ${data.benchmark_usd.max_dd_pct}%` },
        { label: "Turnover & Hedge", value: `${data.pct_months_hedged}% hedged`,
          sub: `Turnover ${data.avg_monthly_turnover_pct}%/mo · ${data.fee_profile_id} · T+${data.settlement_sessions} · ${data.fill_basis}` },
      ]} />
      {data.data_quality_warnings?.length ? (
        <div className="t-row t-wrap" role="status" aria-label="Backtest Data Quality Warnings">
          {data.data_quality_warnings.map((w, idx) => <Chip key={idx} kind="warn">{w}</Chip>)}
        </div>
      ) : null}
      {pts.length >= 2 && last ? (
        <>
          <svg viewBox={`0 0 ${W} ${H_EQ}`} height={H_EQ} className="alpha-svg" role="img" aria-label="Walk-forward cumulative equity curve">
            <path d={stratPath} fill="none" stroke="var(--t-accent, #e8ff1f)" strokeWidth="2.2" />
            {hasBm && bmPath ? <path d={bmPath} fill="none" stroke="var(--t-info, #3892d9)" strokeWidth="1.6" strokeDasharray="5 4" /> : null}
            <text x={PAD_X} y={H_EQ - 2} fontSize="10" fill="var(--t-text-3, #8b8b92)">{pts[0]!.date}</text>
            <text x={W - PAD_X} y={H_EQ - 2} fontSize="10" textAnchor="end" fill="var(--t-text-3, #8b8b92)">
              {`${last.date} · Strat ${last[stratKey].toFixed(2)}x${hasBm ? ` vs BM ${last[bmKey].toFixed(2)}x` : ""}`}
            </text>
          </svg>
          <svg viewBox={`0 0 ${W} ${H_DD}`} height={H_DD} className="alpha-svg" role="img" aria-label="USD Drawdown curve">
            <path d={ddPath} fill="none" stroke="var(--t-warn, #f18a1a)" strokeWidth="1.6" />
            <text x={PAD_X} y={H_DD - 2} fontSize="10" fill="var(--t-text-3, #8b8b92)">USD Drawdown (min {minDd.toFixed(1)}%)</text>
          </svg>
        </>
      ) : null}
      {showCompare ? (
        <div className="t-scroll alpha-scroll-sm" aria-label="Compare Hedge Modes">
          {cmpRows.length < 3 ? <div className="small muted">Comparing all 3 hedge regimes…</div> : (
            <table className="dt">
              <thead><tr><th>Hedge Mode</th><th className="num">USD CAGR</th><th className="num">USD Vol</th><th className="num">USD Sharpe</th><th className="num">USD MaxDD</th><th className="num">Calmar</th><th className="num">Nom CAGR</th><th className="num">% Hedged</th></tr></thead>
              <tbody>
                {cmpRows.map((c) => (
                  <tr key={c.hedge_mode}>
                    <td><strong>{HEDGE_LABELS[c.hedge_mode as keyof typeof HEDGE_LABELS] ?? c.hedge_mode}</strong></td>
                    <td className="num">{c.usd.cagr_pct}%</td>
                    <td className="num">{c.usd.ann_vol_pct}%</td>
                    <td className="num">{c.usd.sharpe}</td>
                    <td className="num">{c.usd.max_dd_pct}%</td>
                    <td className="num">{c.usd.calmar}</td>
                    <td className="num">{c.nominal.cagr_pct}%</td>
                    <td className="num">{c.pct_months_hedged}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}
      {showAnnual && data.annual_returns.length > 0 ? (
        <div className="t-scroll alpha-scroll-md" aria-label="Calendar-Year Returns">
          <table className="dt">
            <thead>
              <tr>
                <th>Year</th><th className="num">Mos</th>
                <th className="num">Strat ({numeraire.toUpperCase()})</th>
                <th className="num">Benchmark</th>
                <th className="num">USD Alpha</th>
                <th className="num">% Hedged</th>
              </tr>
            </thead>
            <tbody>
              {data.annual_returns.map((ar) => {
                const stComplete = numeraire === "usd" ? ar.usd_complete : numeraire === "real" ? ar.real_complete : true;
                const stVal = numeraire === "usd" ? ar.strat_usd_pct : numeraire === "real" ? ar.strat_real_pct : ar.strat_nom_pct;
                const bmVal = numeraire === "usd" ? (ar.usd_complete ? ar.bm_usd_pct : null) : numeraire === "real" ? null : ar.bm_nom_pct;
                return (
                  <tr key={ar.year}>
                    <td><strong>{ar.year}</strong></td>
                    <td className="num">{ar.months}</td>
                    <td className="num">{stComplete ? fmtSigned(stVal, "%") : "N/A"}</td>
                    <td className="num">{bmVal == null ? "—" : fmtSigned(bmVal, "%")}</td>
                    <td className="num">{ar.usd_complete ? fmtSigned(ar.alpha_usd_pct, "%") : "N/A"}</td>
                    <td className="num">{ar.pct_hedged}%</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}

function TrackerJournalView({ data }: { data: TTrackerPerformanceOut }) {
  const pts = data.equity_curve;
  const W = 720, H = 112, PAD_X = 36, PAD_Y = 12;
  const vals = pts.flatMap((p) => (p.bm_indexed_egp != null ? [p.nav_egp, p.bm_indexed_egp] : [p.nav_egp]));
  const lo = vals.length ? Math.min(...vals) * 0.97 : 0;
  const hi = vals.length ? Math.max(...vals) * 1.03 : 1;
  const span = Math.max(1e-6, hi - lo);
  const xAt = (i: number) => PAD_X + (pts.length > 1 ? (i / (pts.length - 1)) * (W - PAD_X * 2) : 0);
  const yAt = (v: number) => H - PAD_Y - ((v - lo) / span) * (H - PAD_Y * 2);
  const navPath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.nav_egp).toFixed(1)}`).join(" ");
  const bmPath = pts
    .map((p, i) => (p.bm_indexed_egp != null ? `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.bm_indexed_egp).toFixed(1)}` : null))
    .filter(Boolean)
    .join(" ");

  return (
    <div className="alpha-card" role="region" aria-label="My Book and Trade Journal">
      <div className="alpha-card-head">
        <span className="t-row t-wrap">
          <strong>My Book Attribution &amp; Trade Journal {data.as_of_date ? `(${data.as_of_date})` : ""}</strong>
          <Chip kind={data.performance_basis === "ACTUAL_TRACKED" ? "live" : "warn"}>
            {data.performance_basis === "ACTUAL_TRACKED" ? "ACTUAL TRACKED" : data.performance_basis === "HYPOTHETICAL_STATIC_HOLDINGS" ? "HYPOTHETICAL STATIC" : "EMPTY"}
          </Chip>
          {data.twrr_pct != null ? <Chip kind="snap">TWRR {fmtSigned(data.twrr_pct, "%")}</Chip> : null}
        </span>
        <a className="t-iconbtn outline" href={api.trackerTradesExportUrl()} download>Export Trades CSV</a>
      </div>
      {data.methodology_note ? <div className="small muted">{data.methodology_note}</div> : null}
      <Metrics items={[
        { label: "Total Tracker Equity", value: `${data.total_equity_egp.toLocaleString("en-US")} EGP`,
          sub: `Holdings ${data.market_value_egp.toLocaleString("en-US")} · Cash ${data.cash_egp.toLocaleString("en-US")}` },
        { label: "Total Book P&L", value: fmtSigned(data.total_pnl_egp, " EGP"),
          sub: `Unrl ${fmtSigned(data.unrealized_pnl_egp, " EGP")} · Realized ${fmtSigned(data.realized_pnl_egp, " EGP")}` },
        { label: "Closed Fills Win Rate", value: data.win_rate_pct != null ? `${data.win_rate_pct}%` : "—",
          sub: `${data.closed_trades_count} closed / ${data.trades_count} fills · Avg W ${fmtOpt(data.avg_win_egp)}` },
        { label: "Fees & Dividends", value: `${data.total_fees_egp.toLocaleString("en-US")} EGP`,
          sub: `Div ${data.dividends_received_egp.toLocaleString("en-US")} · Net CF ${data.net_contributions_egp.toLocaleString("en-US")}` },
      ]} />
      {pts.length >= 2 ? (
        <svg viewBox={`0 0 ${W} ${H}`} height={H} className="alpha-svg" role="img" aria-label="Book NAV vs indexed EGX benchmark">
          <path d={navPath} fill="none" stroke="var(--t-accent, #e8ff1f)" strokeWidth="2.2" />
          {bmPath ? <path d={bmPath} fill="none" stroke="var(--t-info, #3892d9)" strokeWidth="1.6" strokeDasharray="5 4" /> : null}
          <text x={PAD_X} y={H - 2} fontSize="10" fill="var(--t-text-3, #8b8b92)">{pts[0]!.date}</text>
          <text x={W - PAD_X} y={H - 2} fontSize="10" textAnchor="end" fill="var(--t-text-3, #8b8b92)">
            {`${pts[pts.length - 1]!.date} · NAV ${pts[pts.length - 1]!.nav_egp.toLocaleString("en-US")} EGP`}
          </text>
        </svg>
      ) : null}
      <div className="alpha-split">
        <div className="alpha-split-col alpha-scroll-md">
          <div className="small muted"><strong>Per-Ticker P&amp;L Attribution</strong></div>
          {data.rows.length ? (
            <table className="dt">
              <thead><tr><th>Ticker</th><th className="num">Sh</th><th className="num">Wt%</th><th className="num">Avg Cost</th><th className="num">Close</th><th className="num">MV EGP</th><th className="num">Unrl</th><th className="num">Realized</th><th className="num">Fees</th></tr></thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr key={r.ticker}>
                    <td><strong>{r.ticker}</strong></td>
                    <td className="num">{r.shares}</td>
                    <td className="num">{r.weight_pct}%</td>
                    <td className="num">{fmtOpt(r.avg_cost_egp)}</td>
                    <td className="num">{fmtOpt(r.last_close)}</td>
                    <td className="num">{r.market_value_egp.toLocaleString("en-US")}</td>
                    <td className="num">{fmtSigned(r.unrealized_pnl_egp)}</td>
                    <td className="num">{fmtSigned(r.realized_pnl_egp)}</td>
                    <td className="num">{r.fees_egp}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="small muted">No positions or fills logged yet. Use My Holdings &amp; Exclusions or Rebalance Log to record your book.</div>}
        </div>
        <div className="alpha-split-col alpha-scroll-md">
          <div className="small muted"><strong>Trade Journal ({data.trades_count})</strong></div>
          {data.trades.length ? (
            <table className="dt">
              <thead><tr><th>Time</th><th>Side</th><th>Ticker</th><th className="num">Sh</th><th className="num">Price</th><th className="num">Fee</th><th className="num">Realized</th></tr></thead>
              <tbody>
                {data.trades.slice(0, 30).map((tr, i) => (
                  <tr key={`${tr.ts}-${i}`}>
                    <td title={tr.ts}>{tr.ts.slice(0, 10) || "—"}</td>
                    <td><strong>{tr.side}</strong></td>
                    <td><strong>{tr.ticker}</strong></td>
                    <td className="num">{tr.shares}</td>
                    <td className="num">{tr.price}</td>
                    <td className="num">{tr.fees}</td>
                    <td className="num">{tr.realized_pnl == null ? "—" : fmtSigned(tr.realized_pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="small muted">No fills recorded yet.</div>}
        </div>
      </div>
    </div>
  );
}

function StressTestView({ scanner }: { scanner: TLakehouseAlphaScanner }) {
  const [cashDeltaStr, setCashDeltaStr] = useState("50000");
  const [fxShockPct, setFxShockPct] = useState(-20);
  const [stockTicker, setStockTicker] = useState(scanner.rows[0]?.ticker ?? "");
  const [stockShockPct, setStockShockPct] = useState(-20);

  const cashDelta = Number(cashDeltaStr) || 0;
  const baseCap = scanner.tracker_market_value_egp > 0
    ? (scanner.tracker_market_value_egp + scanner.ledger_cash_egp)
    : scanner.capital_egp;
  const newCap = Math.max(0, baseCap + cashDelta);
  const defensiveOn = scanner.regime_bm_above_10m_sma === false;
  const eqFrac = defensiveOn ? 0.0 : 1.0;
  const newEqBudget = newCap * eqFrac;
  const newHedgeSplit = (newCap * (1.0 - eqFrac)) / 2.0;

  // Conservative FX shock model: Gold parity re-rates 1/(1+shock)-1 in EGP; equities absorb ~35% FX pass-through; EGP cash stays nominal 0%.
  const fx = fxShockPct / 100.0;
  const goldEgpRet = fx < 0 && fx > -0.9 ? (1.0 / (1.0 + fx)) - 1.0 : 0.0;
  const eqEgpRet = 0.35 * goldEgpRet;
  const scenarios = [
    { name: `Current Regime (${defensiveOn ? "50/50 T-Bill+Gold" : "100% Equity"})`, wEq: eqFrac, wGold: (1.0 - eqFrac) * 0.5 },
    { name: "Unhedged (100% Equity)", wEq: 1.0, wGold: 0.0 },
    { name: "Defensive (50/50 T-Bill+Gold)", wEq: 0.0, wGold: 0.5 },
  ].map((s) => {
    const nomRet = s.wEq * eqEgpRet + s.wGold * goldEgpRet;
    const usdRet = (1.0 + nomRet) * (1.0 + fx) - 1.0;
    return {
      name: s.name,
      nomPct: Math.round(nomRet * 1000) / 10,
      nomEgp: Math.round(newCap * nomRet),
      usdPct: Math.round(usdRet * 1000) / 10,
    };
  });

  const selRow = scanner.rows.find((r) => r.ticker === stockTicker) ?? scanner.rows[0];
  const heldVal = selRow
    ? (selRow.current_shares > 0 ? selRow.current_shares * selRow.close : (newCap * selRow.hrp_weight_pct) / 100.0)
    : 0;
  const stockImpactEgp = Math.round(heldVal * (stockShockPct / 100.0));
  const stockImpactPct = newCap > 0 ? Math.round((stockImpactEgp / newCap) * 10000) / 100 : 0;

  return (
    <div className="alpha-card" role="region" aria-label="What-If Cash Flow and Stress Tester">
      <div className="alpha-card-head">
        <strong>What-If Cash-Flow &amp; Devaluation Stress Tester (read-only simulation)</strong>
        <span className="small muted">Base Capital {baseCap.toLocaleString("en-US")} EGP → Stress Capital {newCap.toLocaleString("en-US")} EGP</span>
      </div>
      <div className="alpha-controls">
        <label>Cash Flow (EGP) <input value={cashDeltaStr} onChange={(e) => setCashDeltaStr(e.target.value)} dir="ltr" size={9} /></label>
        <span>EGP/USD Shock:</span>
        {[0, -10, -20, -30].map((v) => (
          <button key={v} type="button" className="t-iconbtn outline" aria-pressed={fxShockPct === v} onClick={() => setFxShockPct(v)}>
            {v === 0 ? "0%" : `${v}% USD`}
          </button>
        ))}
        <label>Single-Stock <select value={selRow?.ticker ?? ""} onChange={(e) => setStockTicker(e.target.value)}>
          {scanner.rows.slice(0, 20).map((r) => <option key={r.ticker} value={r.ticker}>{r.ticker} ({r.hrp_weight_pct}%)</option>)}
        </select></label>
        <label>Drop % <select value={stockShockPct} onChange={(e) => setStockShockPct(Number(e.target.value))}>
          {[-10, -20, -30, -50].map((s) => <option key={s} value={s}>{s}%</option>)}
        </select></label>
      </div>
      <div className="alpha-split">
        <div className="alpha-split-col">
          <div className="small muted">
            <strong>New Regime Split:</strong> Eq {Math.round(newEqBudget).toLocaleString("en-US")} · T-Bill {Math.round(newHedgeSplit).toLocaleString("en-US")} · Gold {Math.round(newHedgeSplit).toLocaleString("en-US")} EGP
          </div>
          <div className="small muted alpha-mt-1">
            <strong>Top Cash-Adjusted Tickets:</strong>{" "}
            {scanner.rows.slice(0, 5).map((r, i) => {
              const sh = r.close > 0 ? Math.floor((newEqBudget * (r.hrp_weight_pct / 100)) / r.close) : 0;
              return `${i > 0 ? " · " : ""}${r.ticker} ${sh}sh`;
            })}
          </div>
          {selRow ? (
            <div className="small muted alpha-mt-1">
              <strong>{selRow.ticker} ({stockShockPct}%) Impact:</strong> {fmtSigned(stockImpactEgp, " EGP")} ({fmtSigned(stockImpactPct, "%")} of stressed book)
            </div>
          ) : null}
        </div>
        <div className="alpha-split-col">
          <table className="dt">
            <thead><tr><th>Scenario ({fxShockPct}% EGP Shock)</th><th className="num">Nom EGP %</th><th className="num">Nom EGP Δ</th><th className="num">USD Impact %</th></tr></thead>
            <tbody>
              {scenarios.map((s) => (
                <tr key={s.name}>
                  <td><strong>{s.name}</strong></td>
                  <td className="num">{fmtSigned(s.nomPct, "%")}</td>
                  <td className="num">{fmtSigned(s.nomEgp)}</td>
                  <td className="num">{fmtSigned(s.usdPct, "%")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

type AlphaSubTab = "scanner" | "regime" | "backtest" | "brief" | "journal" | "stress" | "tracker";
const ALPHA_TABS: readonly { id: AlphaSubTab; label: string }[] = [
  { id: "scanner", label: "Scanner Table" },
  { id: "regime", label: "Regime Chart" },
  { id: "backtest", label: "Backtest" },
  { id: "brief", label: "Action Brief" },
  { id: "journal", label: "My Book & Journal" },
  { id: "stress", label: "What-If / Stress" },
  { id: "tracker", label: "My Holdings & Exclusions" },
];

export function AlphaScannerPanel() {
  const t = useT();
  const qc = useQueryClient();
  const term = useContext(TermCtx);
  const [sort, setSort] = useState<"mf_hrp" | "hdlv_hrp">("mf_hrp");
  const [mode, setMode] = useState<"target" | "rebalance">("target");
  const [topN, setTopN] = useState(30);
  const [minAdvM, setMinAdvM] = useState("0.5");
  const [capital, setCapital] = useState("100000");
  const [minTradeStr, setMinTradeStr] = useState("1000");
  const [maxSectorPct, setMaxSectorPct] = useState(30);
  const [feeProfileId, setFeeProfileId] = useState("statutory_t1");
  const [advCapStr, setAdvCapStr] = useState("10");
  const [cashBufStr, setCashBufStr] = useState("0");
  const [exclInsider, setExclInsider] = useState(true);
  const [exclThin, setExclThin] = useState(true);
  const [shariahOnly, setShariahOnly] = useState(false);
  const [maxPeStr, setMaxPeStr] = useState("");
  const [minRoeStr, setMinRoeStr] = useState("");
  const [activeTab, setActiveTab] = useState<AlphaSubTab>("scanner");
  const tabRefs = useRef<Partial<Record<AlphaSubTab, HTMLButtonElement | null>>>({});
  const [btNumeraire, setBtNumeraire] = useState<"nominal" | "real" | "usd">("usd");
  const [btHedgeMode, setBtHedgeMode] = useState<"sma10_50_50" | "none" | "breadth50_tbill">("sma10_50_50");
  const [btCostStr, setBtCostStr] = useState("100");
  const [btFeeProfileId, setBtFeeProfileId] = useState("custom_bps");
  const [btSlipStr, setBtSlipStr] = useState("0");
  const [selectedRow, setSelectedRow] = useState<TLakehouseAlphaRow | null>(null);
  const [pendingLog, setPendingLog] = useState<TLakehouseAlphaRow | null>(null);
  const [logShares, setLogShares] = useState("");
  const [logPrice, setLogPrice] = useState("");
  const [logFees, setLogFees] = useState("");
  const [logTxId, setLogTxId] = useState("");
  const [rawBrief, setRawBrief] = useState(false);
  const [copiedOrders, setCopiedOrders] = useState(false);
  const [trackerMsg, setTrackerMsg] = useState<string | null>(null);
  const [eodMsg, setEodMsg] = useState<string | null>(null);
  const [cashDraft, setCashDraft] = useState("0");
  const [posDraft, setPosDraft] = useState("");
  const [exclDraft, setExclDraft] = useState("");
  const [ddAlertDraft, setDdAlertDraft] = useState("12");
  const [slAlertDraft, setSlAlertDraft] = useState("10");
  const csvInputRef = useRef<HTMLInputElement | null>(null);

  const sp = useQuery({ queryKey: ["scanner-portfolio"], queryFn: api.scannerPortfolio });
  const spData = sp.data?.data;

  useEffect(() => {
    if (!spData) return;
    setCashDraft(String(spData.cash_egp ?? 0));
    setPosDraft(
      Object.entries(spData.positions ?? {})
        .map(([k, v]) => `${k} ${v}${spData.avg_costs?.[k] != null ? ` ${spData.avg_costs[k]}` : ""}`)
        .join("\n"),
    );
    setExclDraft((spData.excluded_tickers ?? []).join(", "));
    setDdAlertDraft(String(spData.alert_drawdown_52w_pct ?? 12));
    setSlAlertDraft(String(spData.alert_stop_loss_pct ?? 10));
  }, [spData]);

  const saveMut = useMutation({
    mutationFn: api.saveScannerPortfolio,
    onSuccess: (res) => {
      setTrackerMsg(res.data.message);
      setPendingLog(null);
      void invalidatePortfolioState(qc);
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : String(err);
      if (!/^Duplicate transaction id/.test(msg)) { setTrackerMsg(msg); return; }
      // The first try was saved but its answer was lost: the same id came back, so nothing is added twice.
      setTrackerMsg("Already recorded by your earlier try. Changes made since then were not saved.");
      setPendingLog(null);
      void invalidatePortfolioState(qc);
    },
  });

  const eodMut = useMutation({
    mutationFn: () => api.runEodRefresh(),
    onSuccess: (res) => {
      setEodMsg(res.data.message);
      void invalidateMarketData(qc);
      void qc.invalidateQueries({ queryKey: ["lakehouse"] });
      void qc.invalidateQueries({ queryKey: ["daily-brief"] });
    },
    onError: (err) => setEodMsg(err instanceof Error ? err.message : String(err)),
  });

  const advEgp = Math.max(0, Number(minAdvM) || 0) * 1_000_000;
  const capitalEgp = Math.max(0, Number(capital) || 0);
  const minTradeEgp = Math.max(0, Number(minTradeStr) || 0);
  const maxPe = maxPeStr.trim() ? Number(maxPeStr) : null;
  const minRoe = minRoeStr.trim() ? Number(minRoeStr) : null;
  const advCapPct = Math.min(100, Math.max(0.5, Number(advCapStr) || 10));
  const cashBufPct = Math.min(95, Math.max(0, Number(cashBufStr) || 0));
  const params = {
    sort, topN, minAdvEgp: advEgp, capitalEgp,
    excludeInsiderSell: exclInsider, excludeThinAdv: exclThin,
    maxSectorPct, maxPe: Number.isFinite(maxPe) ? maxPe : null, minRoe: Number.isFinite(minRoe) ? minRoe : null,
    mode, minTradeEgp, shariahOnly,
    feeProfileId, maxAdvParticipationPct: advCapPct, cashBufferPct: cashBufPct,
  };
  const q = useQuery({
    queryKey: ["lakehouse", "alpha-scanner", params],
    queryFn: () => api.lakehouseAlphaScanner(params),
  });
  const rtCostBps = Math.max(0, Number(btCostStr) || 0);
  const btSlipBps = Math.max(0, Number(btSlipStr) || 0);
  const effBtFee = btFeeProfileId === "custom_bps" ? undefined : btFeeProfileId;
  const btQ = useQuery({
    queryKey: ["lakehouse", "alpha-backtest", sort, topN, maxSectorPct, advEgp, shariahOnly, btHedgeMode, rtCostBps, btFeeProfileId, btSlipBps, advCapPct],
    queryFn: () => api.lakehouseAlphaBacktest({
      sort, topN, maxSectorPct, minAdvEgp: advEgp, shariahOnly, hedgeMode: btHedgeMode, rtCostBps,
      feeProfileId: effBtFee, slippageBps: btSlipBps, maxAdvParticipationPct: advCapPct,
    }),
    enabled: activeTab === "backtest",
  });
  const briefQ = useQuery({
    queryKey: ["daily-brief"],
    queryFn: api.dailyActionBrief,
    enabled: activeTab === "brief",
  });
  const journalQ = useQuery({
    queryKey: ["tracker-performance"],
    queryFn: api.trackerPerformance,
    enabled: activeTab === "journal",
  });
  const savedPosDraft = spData
    ? Object.entries(spData.positions ?? {})
        .map(([k, v]) => `${k} ${v}${spData.avg_costs?.[k] != null ? ` ${spData.avg_costs[k]}` : ""}`)
        .join("\n")
    : "";
  const isTrackerDirty = Boolean(
    spData &&
    (posDraft !== savedPosDraft ||
      cashDraft !== String(spData.cash_egp ?? 0) ||
      exclDraft !== (spData.excluded_tickers ?? []).join(", ") ||
      ddAlertDraft !== String(spData.alert_drawdown_52w_pct ?? 12) ||
      slAlertDraft !== String(spData.alert_stop_loss_pct ?? 10)),
  );
  const selectAlphaTab = (nextTab: AlphaSubTab) => {
    if (
      activeTab === "tracker" &&
      nextTab !== "tracker" &&
      isTrackerDirty &&
      !window.confirm("You have unsaved Holdings & Exclusions edits. Switch tabs and discard your draft?")
    ) {
      return false;
    }
    setActiveTab(nextTab);
    return true;
  };
  const onTabKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const idx = ALPHA_TABS.findIndex((x) => x.id === activeTab);
    let nextIdx = idx;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % ALPHA_TABS.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + ALPHA_TABS.length) % ALPHA_TABS.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = ALPHA_TABS.length - 1;
    else return;
    e.preventDefault();
    const nextTab = ALPHA_TABS[nextIdx]?.id;
    if (!nextTab) return;
    if (selectAlphaTab(nextTab)) tabRefs.current[nextTab]?.focus();
  };
  const d = q.data?.data;
  const topSectors = d ? Object.entries(d.sector_weights).slice(0, 4).map(([s, w]) => `${s} ${w}%`).join(" · ") : "";
  const isRebal = mode === "rebalance";
  const smaDist = d?.regime_bm_sma_dist_pct;
  const regimeLabel = d
    ? (d.regime_bm_above_10m_sma == null
      ? "NOT ENOUGH HISTORY"
      : `${d.regime_bm_above_10m_sma ? "RISK-ON" : "DEFENSIVE"} (${fmtSigned(smaDist, "%")} 10M)`)
    : "—";

  const excludeTicker = (tkr: string) => {
    if (!spData) { setTrackerMsg(NOT_LOADED); return; }
    saveMut.mutate({ excluded_tickers: Array.from(new Set([...spData.excluded_tickers, tkr.toUpperCase()])).sort() });
  };

  const openLogFill = (r: TLakehouseAlphaRow) => {
    setPendingLog(r);
    setLogTxId(`ui_${r.ticker.toUpperCase()}_${newSubmissionId()}`);
    setLogShares(String(Math.abs(r.delta_shares)));
    setLogPrice(String(r.close));
    setLogFees(String(r.trade_fee_egp));
  };

  const confirmLogFill = (r: TLakehouseAlphaRow) => {
    if (!spData) { setTrackerMsg(NOT_LOADED); return; }
    const shares = parseAmount(logShares), price = parseAmount(logPrice), fees = parseAmount(logFees);
    if (!shares || !Number.isInteger(shares) || !price || fees === null) {
      setTrackerMsg("Not saved: enter whole shares, a price above zero, and fees (0 if none).");
      return;
    }
    saveMut.mutate({
      positions: spData.positions,
      cash_egp: spData.cash_egp,
      excluded_tickers: spData.excluded_tickers,
      avg_costs: spData.avg_costs,
      log_fill: {
        tx_id: logTxId,
        ticker: r.ticker.toUpperCase(),
        side: r.delta_shares > 0 ? "BUY" : "SELL",
        shares,
        price,
        fees,
        note: "Alpha Scanner Log",
      },
    });
  };

  const exportTrackerCsv = () => {
    const { positions, avg_costs, errors } = parsePositions(posDraft);
    if (errors.length) { setTrackerMsg(`Not exported. ${errors[0]}`); return; }
    const lines = ["ticker,shares,avg_cost"];
    for (const [tkr, qty] of Object.entries(positions).sort(([a], [b]) => a.localeCompare(b))) {
      lines.push(`${tkr},${qty},${avg_costs[tkr] ?? ""}`);
    }
    const blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "egx_portfolio_tracker.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Pane ctx={<Banner />} col label={t("Alpha & HRP scanner")}>
      {d ? (
        <Metrics items={[
          { label: "Regime Cockpit", value: `${d.as_of_date} · ${regimeLabel}`,
            sub: `${d.universe_count} liquid · ${d.regime_breadth_126_pct ?? 0}% >126d · ${d.regime_bm_above_10m_sma === false ? "50/50 T-Bill+Gold ON" : d.regime_bm_above_10m_sma ? "100% Equity" : "Regime unknown, sized at 100% equity"}` },
          isRebal
            ? { label: "Rebalance Buy / Sell",
                value: `+${d.rebalance_buy_egp.toLocaleString("en-US")} / -${d.rebalance_sell_egp.toLocaleString("en-US")}`,
                sub: `Net cash ${fmtSigned(d.rebalance_net_cash_egp, " EGP")} · Turnover ${d.rebalance_turnover_pct}% · Fees ${d.rebalance_fees_egp.toLocaleString("en-US")}` }
            : { label: "Ticket Allocation", value: `${d.allocated_egp.toLocaleString("en-US")} EGP`,
                sub: `Cash ${d.residual_cash_egp.toLocaleString("en-US")} · T-Bill ${d.tbill_hedge_egp.toLocaleString("en-US")} · Gold ${d.gold_hedge_egp.toLocaleString("en-US")}` },
          { label: "Filters & Shariah (TV)", value: `${d.shariah_pass_count}/${d.top_n} Shariah PASS`,
            sub: `${d.upcoming_events_count} ex-div alerts · ${d.material_news_flagged_count} news · Excl ${d.excluded_tickers.length}` },
          { label: "Sector Mix & Fees", value: `${Object.keys(d.sector_weights).length} sectors · ${d.est_total_fees_egp.toLocaleString("en-US")} EGP`,
            sub: topSectors || "No TV sector map" },
        ]} />
      ) : null}
      {isRebal && d?.ledger_note ? (
        <div className="t-row" style={{ flexWrap: "wrap" }}>
          <Chip kind={d.ledger_positions_count > 0 ? "live" : "warn"}>{d.ledger_note}</Chip>
          {d.tracker_market_value_egp > 0 ? (
            <Chip kind="snap">MV {d.tracker_market_value_egp.toLocaleString("en-US")} EGP · Unrl {fmtSigned(d.tracker_unrealized_pnl_egp, " EGP")} · Realized {fmtSigned(d.tracker_realized_pnl_egp, " EGP")}</Chip>
          ) : null}
        </div>
      ) : null}
      {d?.risk_alerts?.length ? (
        <div className="t-row" style={{ flexWrap: "wrap" }} role="region" aria-label="Portfolio Risk Alerts">
          {d.risk_alerts.map((a, i) => <Chip key={i} kind="warn">{a}</Chip>)}
        </div>
      ) : null}
      {eodMsg ? (
        <div className="t-row"><Chip kind="live">{eodMsg}</Chip></div>
      ) : null}
      {trackerMsg && activeTab !== "tracker" ? (
        <div className="t-row" role="status"><Chip kind="warn">{trackerMsg}</Chip></div>
      ) : null}
      {sp.error ? <TError error={sp.error} /> : null}
      <div className="alpha-controls" role="group" aria-label={t("Alpha & HRP scanner")}>
        <fieldset className="t-fs">
          <legend>{t("Mode")}</legend>
          {([["target", "Target Portfolio"], ["rebalance", "Rebalance vs Ledger"]] as const).map(([v, l]) => (
            <label key={v}><input type="radio" name="alpha-mode" checked={mode === v} onChange={() => setMode(v)} /> {l}</label>
          ))}
        </fieldset>
        <fieldset className="t-fs">
          <legend>{t("Rank")}</legend>
          {([["mf_hrp", "Multi-Factor + HRP"], ["hdlv_hrp", "52W High + DownVol"]] as const).map(([v, l]) => (
            <label key={v}><input type="radio" name="alpha-sort" checked={sort === v} onChange={() => setSort(v)} /> {l}</label>
          ))}
        </fieldset>
        <label>Capital (EGP) <input value={capital} onChange={(e) => setCapital(e.target.value)} dir="ltr" size={8} /></label>
        {isRebal ? <label>Min Trade <input value={minTradeStr} onChange={(e) => setMinTradeStr(e.target.value)} dir="ltr" size={5} /></label> : null}
        <label>Top N <select value={topN} onChange={(e) => setTopN(Number(e.target.value))}>
          {[15, 20, 30, 50].map((n) => <option key={n} value={n}>{n}</option>)}
        </select></label>
        <label>Max Sector <select value={maxSectorPct} onChange={(e) => setMaxSectorPct(Number(e.target.value))}>
          {[25, 30, 40, 100].map((s) => <option key={s} value={s}>{s}%</option>)}
        </select></label>
        <label>Fee Profile <select value={feeProfileId} onChange={(e) => setFeeProfileId(e.target.value)}>
          <option value="statutory_t1">Statutory EGX (T1)</option>
          <option value="owner-flat-egp2">Flat EGP 2 / order</option>
          <option value="scenario-flat-egp3">Scenario EGP 3 / order</option>
          <option value="scenario-flat-egp4">Scenario EGP 4 / order</option>
          <option value="scenario-pct-1.1">Scenario 1.1%</option>
        </select></label>
        <label>Max ADV % <input value={advCapStr} onChange={(e) => setAdvCapStr(e.target.value)} dir="ltr" size={3} /></label>
        <label>Cash Reserve % <input value={cashBufStr} onChange={(e) => setCashBufStr(e.target.value)} dir="ltr" size={3} /></label>
      </div>
      <div className="alpha-controls">
        <label>Min ADV M <input value={minAdvM} onChange={(e) => setMinAdvM(e.target.value)} dir="ltr" size={4} /></label>
        <label>Max P/E <input value={maxPeStr} onChange={(e) => setMaxPeStr(e.target.value)} placeholder="any" dir="ltr" size={4} /></label>
        <label>Min ROE% <input value={minRoeStr} onChange={(e) => setMinRoeStr(e.target.value)} placeholder="any" dir="ltr" size={4} /></label>
        <label><input type="checkbox" checked={exclInsider} onChange={(e) => setExclInsider(e.target.checked)} /> Excl. Insider Sell</label>
        <label><input type="checkbox" checked={exclThin} onChange={(e) => setExclThin(e.target.checked)} /> Excl. Thin ADV (&lt;2M)</label>
        <label><input type="checkbox" checked={shariahOnly} onChange={(e) => setShariahOnly(e.target.checked)} /> Shariah Proxy (TV)</label>
        <button type="button" className="t-iconbtn outline" disabled={eodMut.isPending} onClick={() => eodMut.mutate()}>{eodMut.isPending ? "Refreshing EOD…" : "Refresh EOD"}</button>
        <a className="t-iconbtn outline" href={api.lakehouseAlphaExportUrl(params)} download>{t("Export CSV")}</a>
      </div>
      <div className="alpha-tabs" role="tablist" aria-label={t("Alpha & HRP scanner sections")} onKeyDown={onTabKeyDown}>
        {ALPHA_TABS.map((tab) => (
          <button
            key={tab.id}
            ref={(el) => { tabRefs.current[tab.id] = el; }}
            type="button"
            role="tab"
            id={`alpha-tab-${tab.id}`}
            aria-selected={activeTab === tab.id}
            aria-controls={`alpha-panel-${tab.id}`}
            tabIndex={activeTab === tab.id ? 0 : -1}
            onClick={() => { void selectAlphaTab(tab.id); }}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`alpha-panel-${activeTab}`}
        aria-labelledby={`alpha-tab-${activeTab}`}
        className="fill"
        style={{ display: "flex", flexDirection: "column", minHeight: 0, gap: "var(--sp-2)" }}
      >
      {activeTab === "regime" ? (
        d?.regime_series?.length ? <RegimeChart points={d.regime_series} /> : <TLoading what="Loading regime chart" />
      ) : null}
      {activeTab === "backtest" ? (
        btQ.isLoading ? <TLoading what="Running walk-forward backtest" /> :
          btQ.error || !btQ.data?.data ? <TError error={btQ.error} /> : (
            <BacktestView
              data={btQ.data.data}
              numeraire={btNumeraire}
              onNumeraireChange={setBtNumeraire}
              hedgeMode={btHedgeMode}
              onHedgeModeChange={setBtHedgeMode}
              rtCostBpsStr={btCostStr}
              onRtCostBpsChange={setBtCostStr}
              btFeeProfileId={btFeeProfileId}
              onBtFeeProfileChange={setBtFeeProfileId}
              btSlippageStr={btSlipStr}
              onBtSlippageChange={setBtSlipStr}
              sort={sort}
              topN={topN}
              maxSectorPct={maxSectorPct}
              minAdvEgp={advEgp}
              shariahOnly={shariahOnly}
              rtCostBps={rtCostBps}
              slippageBps={btSlipBps}
              maxAdvParticipationPct={advCapPct}
            />
          )
      ) : null}
      {activeTab === "brief" ? (
        <div className="alpha-card" role="region" aria-label="Daily Action Brief">
          {briefQ.isLoading ? <TLoading what="Generating daily action brief" /> :
            briefQ.error || !briefQ.data?.data ? <TError error={briefQ.error} /> : (() => {
              const br = briefQ.data.data;
              const copyOrders = async () => {
                const lines = br.rebalance_orders.map((o) =>
                  `${o.action} ${Math.abs(o.delta_shares)} ${o.ticker} @ ${o.close} EGP (${o.trade_notional_egp} EGP · HRP ${o.hrp_weight_pct}%)`);
                const text = lines.length ? lines.join("\n") : "No actionable rebalance orders.";
                try {
                  await navigator.clipboard.writeText(text);
                  setCopiedOrders(true);
                  window.setTimeout(() => setCopiedOrders(false), 1800);
                } catch {
                  setCopiedOrders(false);
                }
              };
              return (
                <>
                  <div className="alpha-card-head">
                    <strong>Daily Action Brief ({br.as_of_date})</strong>
                    <span className="t-row t-wrap">
                      <button type="button" className="t-iconbtn outline" onClick={copyOrders}>{copiedOrders ? "Copied!" : "Copy Orders"}</button>
                      <a className="t-iconbtn outline" href={api.dailyActionBriefDownloadUrl()} download>Download .md</a>
                      <button type="button" className="t-iconbtn outline" aria-pressed={rawBrief} onClick={() => setRawBrief((v) => !v)}>Raw Markdown</button>
                    </span>
                  </div>
                  <div className="t-row t-wrap">
                    <Chip kind="snap">{br.regime_note} · SMA {fmtSigned(br.regime_bm_sma_dist_pct, "%")} · Breadth {fmtOpt(br.regime_breadth_126_pct, "%")}</Chip>
                    {br.tracker_market_value_egp > 0 ? (
                      <Chip kind="live">MV {br.tracker_market_value_egp.toLocaleString("en-US")} EGP · Unrl {fmtSigned(br.tracker_unrealized_pnl_egp, " EGP")}</Chip>
                    ) : br.tracker_note ? <Chip kind="warn">{br.tracker_note}</Chip> : null}
                  </div>
                  {br.risk_alerts.length ? (
                    <div className="t-row t-wrap">
                      {br.risk_alerts.map((a, i) => <Chip key={i} kind="warn">{a}</Chip>)}
                    </div>
                  ) : null}
                  {rawBrief ? (
                    <pre className="alpha-pre">{br.markdown}</pre>
                  ) : (
                    <div className="alpha-split">
                      <div className="alpha-split-col">
                        <div className="small muted"><strong>Rebalance Orders</strong></div>
                        {br.rebalance_orders.length ? (
                          <table className="dt">
                            <thead><tr><th>Action</th><th>Ticker</th><th className="num">Delta</th><th className="num">Close</th><th className="num">Notional</th><th className="num">HRP%</th><th>Shariah</th></tr></thead>
                            <tbody>
                              {br.rebalance_orders.map((o) => (
                                <tr key={`${o.action}-${o.ticker}`}>
                                  <td><strong>{o.action}</strong></td><td><strong>{o.ticker}</strong></td>
                                  <td className="num">{fmtSigned(o.delta_shares)}</td><td className="num">{o.close}</td>
                                  <td className="num">{o.trade_notional_egp.toLocaleString("en-US")}</td>
                                  <td className="num">{o.hrp_weight_pct}%</td><td>{o.shariah_proxy}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        ) : <div className="small muted">No actionable delta above threshold.</div>}
                      </div>
                      <div className="alpha-split-col">
                        <div className="small muted"><strong>Top Shariah Proxy Picks (TV)</strong></div>
                        <table className="dt">
                          <thead><tr><th>Ticker</th><th>Sector</th><th className="num">HRP%</th><th className="num">Close</th><th className="num">Q4</th><th>Event</th></tr></thead>
                          <tbody>
                            {br.shariah_picks.map((p) => (
                              <tr key={p.ticker}>
                                <td><strong>{p.ticker}</strong></td><td>{p.sector ?? "—"}</td>
                                <td className="num">{p.hrp_weight_pct}%</td><td className="num">{p.close}</td>
                                <td className="num">{p.quality_score_4 == null ? "—" : `${p.quality_score_4}/4`}</td>
                                <td>{p.upcoming_event ?? "—"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </>
              );
            })()}
        </div>
      ) : null}
      {activeTab === "journal" ? (
        journalQ.isLoading ? <TLoading what="Computing book attribution & journal" /> :
          journalQ.error || !journalQ.data?.data ? <TError error={journalQ.error} /> :
            <TrackerJournalView data={journalQ.data.data} />
      ) : null}
      {activeTab === "stress" ? (d ? <StressTestView scanner={d} /> : <TLoading what="Loading what-if scenarios" />) : null}
      {activeTab === "tracker" ? (
        <form className="alpha-card" onSubmit={(e) => {
          e.preventDefault();
          if (!spData) { setTrackerMsg(NOT_LOADED); return; }
          const { positions, avg_costs, errors } = parsePositions(posDraft);
          const cash_egp = parseAmount(cashDraft);
          if (cash_egp === null) errors.push(`Cash must be a number such as 10000 or 10,000, not "${cashDraft}".`);
          if (cash_egp === null || errors.length) { setTrackerMsg(`Not saved. ${errors.join(" ")}`); return; }
          const excluded_tickers = exclDraft.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean);
          const alert_drawdown_52w_pct = Math.min(50, Math.max(1, Number(ddAlertDraft) || 12));
          const alert_stop_loss_pct = Math.min(50, Math.max(1, Number(slAlertDraft) || 10));
          saveMut.mutate({ positions, cash_egp, excluded_tickers, avg_costs, alert_drawdown_52w_pct, alert_stop_loss_pct });
        }}>
          <div className="alpha-card-head">
            <strong>My Holdings &amp; Exclusions Tracker (feeds Rebalance Diff when Ledger is empty)</strong>
            <span className="small muted">
              Realized P&amp;L {fmtSigned(spData?.realized_pnl_egp, " EGP")} · Fees {fmtOpt(spData?.total_fees_egp, " EGP")}
              {trackerMsg ? ` · ${trackerMsg}` : ""}
            </span>
          </div>
          <div className="alpha-controls">
            <label>Settled Cash (EGP) <input value={cashDraft} onChange={(e) => setCashDraft(e.target.value)} dir="ltr" size={10} /></label>
            <label>Exclude Tickers <input value={exclDraft} onChange={(e) => setExclDraft(e.target.value)} placeholder="e.g. BIOC, ADIB" dir="ltr" size={24} /></label>
            <label>52W Drop Alert % <input type="number" min={1} max={50} step="0.5" value={ddAlertDraft} onChange={(e) => setDdAlertDraft(e.target.value)} dir="ltr" className="alpha-num-sm" /></label>
            <label>Stop-Loss Alert % <input type="number" min={1} max={50} step="0.5" value={slAlertDraft} onChange={(e) => setSlAlertDraft(e.target.value)} dir="ltr" className="alpha-num-sm" /></label>
            <input ref={csvInputRef} type="file" accept=".csv,.tsv,.txt" className="alpha-file-hidden" onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const txt = await f.text();
              e.target.value = "";
              const parsed = parsePositions(txt);
              if (parsed.errors.length) { setTrackerMsg(`${f.name} was not loaded. ${parsed.errors.slice(0, 3).join(" ")}`); return; }
              const lines = Object.entries(parsed.positions).map(([k, v]) => `${k} ${v}${parsed.avg_costs[k] != null ? ` ${parsed.avg_costs[k]}` : ""}`);
              setPosDraft(lines.join("\n"));
              setTrackerMsg(`Loaded ${lines.length} positions from ${f.name} — click Save Tracker to persist.`);
            }} />
            <button type="button" className="t-iconbtn outline" onClick={() => csvInputRef.current?.click()}>Import CSV</button>
            <button type="button" className="t-iconbtn outline" onClick={exportTrackerCsv}>Export Tracker CSV</button>
            <button type="submit" className="btn primary" disabled={saveMut.isPending || !spData}>{saveMut.isPending ? "Saving…" : "Save Tracker"}</button>
          </div>
          <label className="field">Positions (<code>TICKER SHARES [AVG_COST]</code> or CSV/TSV rows)
            <textarea rows={3} value={posDraft} onChange={(e) => setPosDraft(e.target.value)} dir="ltr" placeholder="COMI 500 92.5&#10;ETEL,300,41.0" />
          </label>
          {spData?.trades?.length ? (
            <div className="small muted">
              <strong>Recent Fills:</strong>{" "}
              {spData.trades.slice(-5).reverse().map((tr, i) => (
                <span key={i}>{i > 0 ? " | " : ""}{tr.side} {tr.shares} {tr.ticker} @ {tr.price}{tr.realized_pnl != null ? ` (Rz ${fmtSigned(tr.realized_pnl)})` : ""}</span>
              ))}
            </div>
          ) : null}
        </form>
      ) : null}
      {activeTab === "scanner" ? (
        <>
          {pendingLog ? (
        <div className="alpha-card" role="region" aria-label="Log Fill Confirmation">
          <div className="alpha-card-head">
            <span className="t-row t-wrap">
              <strong>Update Tracker:</strong> {pendingLog.delta_shares > 0 ? "BUY" : "SELL"} <strong>{pendingLog.ticker}</strong>
              <label>Shares <input type="number" min={1} value={logShares} onChange={(e) => setLogShares(e.target.value)} dir="ltr" className="alpha-num-sm" /></label>
              <label>Price (EGP) <input type="number" step="0.01" min={0.01} value={logPrice} onChange={(e) => setLogPrice(e.target.value)} dir="ltr" className="alpha-num-md" /></label>
              <label>Fees (EGP) <input type="number" step="0.01" min={0} value={logFees} onChange={(e) => setLogFees(e.target.value)} dir="ltr" className="alpha-num-sm" /></label>
            </span>
            <span className="t-row">
              <button type="button" className="btn primary" disabled={saveMut.isPending} onClick={() => confirmLogFill(pendingLog)}>Confirm &amp; Update Tracker</button>
              <button type="button" className="t-iconbtn outline" onClick={() => setPendingLog(null)}>Cancel</button>
            </span>
          </div>
        </div>
      ) : null}
      {selectedRow ? (
        <div className="alpha-card" role="region" aria-label="Stock Deep-Dive">
          <div className="alpha-card-head">
            <span><strong>{selectedRow.ticker}</strong> · {selectedRow.name} ({selectedRow.isin}) · {selectedRow.sector ?? "Unclassified"}</span>
            <span className="t-row">
              <button type="button" className="t-iconbtn outline" onClick={() => excludeTicker(selectedRow.ticker)}>Exclude {selectedRow.ticker}</button>
              {term ? <button type="button" className="t-iconbtn outline" onClick={() => term.go({ view: "market", market: selectedRow.isin }, true)}>Open Market Card</button> : null}
              <button type="button" className="t-iconbtn outline" onClick={() => setSelectedRow(null)}>Close</button>
            </span>
          </div>
          <div className="small muted">
            MF {selectedRow.mf_score} · 52W {selectedRow.pct_of_52w_high}% · 12-1M {selectedRow.mom_12_1_pct}% · DnVol {selectedRow.down_vol_ann_pct}% · HRP {selectedRow.hrp_weight_pct}% · P/E {fmtOpt(selectedRow.pe_ttm)} · P/B {fmtOpt(selectedRow.pb_fq)} · ROE {fmtOpt(selectedRow.roe_pct, "%")} · Debt/MCap {fmtOpt(selectedRow.debt_to_mcap_pct, "%")} · Cash/MCap {fmtOpt(selectedRow.cash_to_mcap_pct, "%")} · Shariah {selectedRow.shariah_proxy}
            {selectedRow.upcoming_event ? ` · Upcoming: ${selectedRow.upcoming_event}` : ""}
            {selectedRow.latest_news_headline ? ` · News: ${selectedRow.latest_news_headline}` : ""}
          </div>
        </div>
      ) : null}
      {q.isLoading ? <TLoading what={t("Computing HRP & factors")} /> : q.error || !d ? <TError error={q.error} /> : (
        <div className="t-scroll fill">
          <table className="dt">
            <thead>
              <tr>
                <th>#</th><th>Ticker</th><th>Name</th><th>Sector</th><th className="num">Close</th>
                <th className="num">52W%</th><th className="num">12-1M%</th><th className="num">DnVol%</th>
                <th className="num">ADV M</th><th className="num">P/E</th><th className="num">ROE%</th>
                <th>Shariah (TV)</th><th className="num">Q4</th><th className="num">HRP Wt%</th>
                {isRebal ? (
                  <><th>Action</th><th className="num">Held</th><th className="num">Cur Wt%</th><th className="num">Unrl P&amp;L</th><th className="num">Delta</th><th className="num">Trade EGP</th><th className="num">Fee</th><th>Log</th></>
                ) : (
                  <><th className="num">Shares</th><th className="num">Notional</th><th className="num">Est. Fee</th></>
                )}
                <th>Events / News</th><th>Flags</th>
              </tr>
            </thead>
            <tbody>
              {d.rows.map((r, i) => {
                const shTip = `TradingView proxy (RESEARCH_ONLY): Debt/MCap ${fmtOpt(r.debt_to_mcap_pct, "%")} · Cash/MCap ${fmtOpt(r.cash_to_mcap_pct, "%")}`;
                const evParts = [r.upcoming_event, r.material_news_count > 0 ? `${r.material_news_count} news (${r.latest_news_sentiment ?? "Neutral"})` : null].filter(Boolean);
                const isSel = selectedRow?.isin === r.isin;
                return (
                  <tr key={r.isin} className="clickable" aria-selected={isSel} onClick={() => setSelectedRow(isSel ? null : r)}>
                    <td>{i + 1}</td>
                    <td><strong>{r.ticker}</strong></td>
                    <td title={`${r.isin} (${r.last_bar_date})`}>{r.name}</td>
                    <td>{r.sector ?? "—"}</td>
                    <td className="num">{fmtOpt(r.close)}</td>
                    <td className="num">{fmtOpt(r.pct_of_52w_high, "%")}</td>
                    <td className="num">{fmtOpt(r.mom_12_1_pct, "%")}</td>
                    <td className="num">{fmtOpt(r.down_vol_ann_pct, "%")}</td>
                    <td className="num">{fmtOpt(r.med_adv_egp_m)}</td>
                    <td className="num">{fmtOpt(r.pe_ttm)}</td>
                    <td className="num">{fmtOpt(r.roe_pct, "%")}</td>
                    <td title={shTip}>{r.shariah_proxy}</td>
                    <td className="num">{r.quality_score_4 == null ? "—" : `${r.quality_score_4}/4`}</td>
                    <td className="num"><strong>{fmtOpt(r.hrp_weight_pct, "%")}</strong></td>
                    {isRebal ? (
                      <>
                        <td><strong>{r.action}</strong></td>
                        <td className="num">{r.current_shares.toLocaleString("en-US")}</td>
                        <td className="num">{fmtOpt(r.current_weight_pct, "%")}</td>
                        <td className="num" title={r.avg_cost_egp != null ? `Avg Cost ${r.avg_cost_egp}` : ""}>
                          {r.unrealized_pnl_pct == null ? "—" : `${fmtSigned(r.unrealized_pnl_egp)} (${fmtSigned(r.unrealized_pnl_pct, "%")})`}
                        </td>
                        <td className="num"><strong>{fmtSigned(r.delta_shares)}</strong></td>
                        <td className="num">{fmtOpt(r.trade_notional_egp)}</td>
                        <td className="num">{fmtOpt(r.trade_fee_egp)}</td>
                        <td>
                          {d.ledger_source === "ledger" ? (
                            <span className="small muted" title="These holdings come from the audited ledger. Record the trade on the Portfolio page.">In Portfolio</span>
                          ) : r.delta_shares !== 0 && r.action !== "HOLD" ? (
                            <button type="button" className="t-iconbtn outline" onClick={(e) => { e.stopPropagation(); openLogFill(r); }}>Log</button>
                          ) : "—"}
                        </td>
                      </>
                    ) : (
                      <>
                        <td className="num"><strong>{r.target_shares.toLocaleString("en-US")}</strong></td>
                        <td className="num">{fmtOpt(r.actual_egp)}</td>
                        <td className="num">{fmtOpt(r.est_fee_egp)}</td>
                      </>
                    )}
                    <td title={r.latest_news_headline ?? ""}>{evParts.length ? evParts.join(" · ") : "—"}</td>
                    <td>{r.flags.length ? r.flags.join(", ") : "OK"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
        </>
      ) : null}
      </div>
    </Pane>
  );
}
