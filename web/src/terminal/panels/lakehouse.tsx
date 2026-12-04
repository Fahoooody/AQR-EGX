// Lakehouse panels (T-149 B18): Perspective grids over the local, read-only research lakehouse. Every view shows the
// RESEARCH_ONLY label and the snapshot id/sha it came from; every grid has CSV and Parquet export links to the server's
// export route with the same filters. Nothing here places an order, recommends anything or writes to the lakehouse.
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useState, type FormEvent, type ReactNode } from "react";
import { api, getBinary, type LakeQuery } from "../../api";
import { useT } from "../../i18n";
import { Chip, Metrics, Pane, TError, TLoading } from "../kit";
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
    <form className="t-row" onSubmit={submit}>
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
      <div className="t-row">
        <label>{t("View")} <select value={view} onChange={(e) => { setView(e.target.value); setTypes({}); setConds([]); setApplied([]); }}>
          {SCREEN_VIEWS.map((v) => <option key={v} value={v}>{v}</option>)}</select></label>
        <Filters value={q} onApply={setQ} />
      </div>
      <div className="t-row" role="group" aria-label={t("Screener")}>
        {conds.map((c, i) => (
          <span key={i} className="t-row">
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
      <div className="t-row" role="group" aria-label={t("Saved screens")}>
        <small>{t("Screens are saved in this browser only.")}</small>
        {saved.map((s) => (
          <span key={s.name} className="t-row">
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

export function AlphaScannerPanel() {
  const t = useT();
  const [sort, setSort] = useState<"mf_hrp" | "hdlv_hrp">("mf_hrp");
  const [mode, setMode] = useState<"target" | "rebalance">("target");
  const [topN, setTopN] = useState(30);
  const [minAdvM, setMinAdvM] = useState("0.5");
  const [capital, setCapital] = useState("100000");
  const [minTradeStr, setMinTradeStr] = useState("1000");
  const [maxSectorPct, setMaxSectorPct] = useState(30);
  const [exclInsider, setExclInsider] = useState(true);
  const [exclThin, setExclThin] = useState(true);
  const [shariahOnly, setShariahOnly] = useState(false);
  const [maxPeStr, setMaxPeStr] = useState("");
  const [minRoeStr, setMinRoeStr] = useState("");

  const advEgp = Math.max(0, Number(minAdvM) || 0) * 1_000_000;
  const capitalEgp = Math.max(0, Number(capital) || 0);
  const minTradeEgp = Math.max(0, Number(minTradeStr) || 0);
  const maxPe = maxPeStr.trim() ? Number(maxPeStr) : null;
  const minRoe = minRoeStr.trim() ? Number(minRoeStr) : null;
  const params = {
    sort, topN, minAdvEgp: advEgp, capitalEgp,
    excludeInsiderSell: exclInsider, excludeThinAdv: exclThin,
    maxSectorPct, maxPe: Number.isFinite(maxPe) ? maxPe : null, minRoe: Number.isFinite(minRoe) ? minRoe : null,
    mode, minTradeEgp, shariahOnly,
  };
  const q = useQuery({
    queryKey: ["lakehouse", "alpha-scanner", params],
    queryFn: () => api.lakehouseAlphaScanner(params),
  });
  const d = q.data?.data;
  const topSectors = d ? Object.entries(d.sector_weights).slice(0, 4).map(([s, w]) => `${s} ${w}%`).join(" · ") : "";
  const isRebal = mode === "rebalance";
  const smaDist = d?.regime_bm_sma_dist_pct;
  const regimeLabel = d
    ? (d.regime_bm_above_10m_sma === false
      ? `DEFENSIVE (${fmtSigned(smaDist, "%")} 10M)`
      : `RISK-ON (${fmtSigned(smaDist, "%")} 10M)`)
    : "—";

  return (
    <Pane ctx={<Banner />} col label={t("Alpha & HRP scanner")}>
      {d ? (
        <Metrics items={[
          { label: "Regime Cockpit", value: `${d.as_of_date} · ${regimeLabel}`,
            sub: `${d.universe_count} liquid · ${d.regime_breadth_126_pct ?? 0}% >126d · ${d.regime_bm_above_10m_sma === false ? "50/50 T-Bill+Gold ON" : "100% Equity"}` },
          isRebal
            ? { label: "Rebalance Buy / Sell",
                value: `+${d.rebalance_buy_egp.toLocaleString("en-US")} / -${d.rebalance_sell_egp.toLocaleString("en-US")}`,
                sub: `Net cash ${fmtSigned(d.rebalance_net_cash_egp, " EGP")} · Turnover ${d.rebalance_turnover_pct}% · Fees ${d.rebalance_fees_egp.toLocaleString("en-US")}` }
            : { label: "Ticket Allocation", value: `${d.allocated_egp.toLocaleString("en-US")} EGP`,
                sub: `Cash ${d.residual_cash_egp.toLocaleString("en-US")} · T-Bill ${d.tbill_hedge_egp.toLocaleString("en-US")} · Gold ${d.gold_hedge_egp.toLocaleString("en-US")}` },
          { label: "Filters & Shariah (TV)", value: `${d.shariah_pass_count}/${d.top_n} Shariah PASS`,
            sub: `${d.upcoming_events_count} ex-div alerts · ${d.material_news_flagged_count} news · Cap ${d.max_sector_pct}%` },
          { label: "Sector Mix & Fees", value: `${Object.keys(d.sector_weights).length} sectors · ${d.est_total_fees_egp.toLocaleString("en-US")} EGP`,
            sub: topSectors || "No TV sector map" },
        ]} />
      ) : null}
      {isRebal && d?.ledger_note ? (
        <div className="t-row">
          <Chip kind={d.ledger_positions_count > 0 ? "live" : "warn"}>{d.ledger_note}</Chip>
        </div>
      ) : null}
      <div className="t-row" role="group" aria-label={t("Alpha & HRP scanner")} style={{ flexWrap: "wrap", gap: "6px 12px", alignItems: "center" }}>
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
      </div>
      <div className="t-row" style={{ flexWrap: "wrap", gap: "6px 12px", alignItems: "center" }}>
        <label>Min ADV M <input value={minAdvM} onChange={(e) => setMinAdvM(e.target.value)} dir="ltr" size={4} /></label>
        <label>Max P/E <input value={maxPeStr} onChange={(e) => setMaxPeStr(e.target.value)} placeholder="any" dir="ltr" size={4} /></label>
        <label>Min ROE% <input value={minRoeStr} onChange={(e) => setMinRoeStr(e.target.value)} placeholder="any" dir="ltr" size={4} /></label>
        <label><input type="checkbox" checked={exclInsider} onChange={(e) => setExclInsider(e.target.checked)} /> Excl. Insider Sell</label>
        <label><input type="checkbox" checked={exclThin} onChange={(e) => setExclThin(e.target.checked)} /> Excl. Thin ADV (&lt;2M)</label>
        <label><input type="checkbox" checked={shariahOnly} onChange={(e) => setShariahOnly(e.target.checked)} /> Shariah Proxy (TV)</label>
        <a className="t-iconbtn outline" href={api.lakehouseAlphaExportUrl(params)} download>{t("Export CSV")}</a>
      </div>
      {q.isLoading ? <TLoading what={t("Computing HRP & factors")} /> : q.error || !d ? <TError error={q.error} /> : (
        <div className="t-scroll fill" style={{ overflow: "auto" }}>
          <table className="dt">
            <thead>
              <tr>
                <th>#</th><th>Ticker</th><th>Name</th><th>Sector</th><th className="num">Close</th>
                <th className="num">52W%</th><th className="num">12-1M%</th><th className="num">DnVol%</th>
                <th className="num">ADV M</th><th className="num">P/E</th><th className="num">ROE%</th>
                <th>Shariah (TV)</th><th className="num">Q4</th><th className="num">HRP Wt%</th>
                {isRebal ? (
                  <><th>Action</th><th className="num">Held</th><th className="num">Delta</th><th className="num">Trade EGP</th><th className="num">Fee</th></>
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
                return (
                  <tr key={r.isin}>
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
                        <td className="num"><strong>{fmtSigned(r.delta_shares)}</strong></td>
                        <td className="num">{fmtOpt(r.trade_notional_egp)}</td>
                        <td className="num">{fmtOpt(r.trade_fee_egp)}</td>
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
    </Pane>
  );
}
