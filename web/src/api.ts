// The only way the interface talks to the EGX services. Reads are plain GETs; writes carry the per-launch session token
// and are sent only to this page's own origin. Every response is validated against its schema before use.
import type { QueryClient } from "@tanstack/react-query";
import { z } from "zod";
import * as S from "./schemas";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function parseError(r: Response): Promise<ApiError> {
  try {
    const j = (await r.json()) as { error?: { code?: string; message?: string } };
    return new ApiError(r.status, j.error?.code ?? "error", j.error?.message ?? r.statusText);
  } catch {
    return new ApiError(r.status, "error", `The local service answered ${r.status}.`);
  }
}

export async function get<T extends z.ZodTypeAny>(path: string, schema: T) {
  let r: Response;
  try {
    r = await fetch(`/api/v1${path}`, { headers: { accept: "application/json" }, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "offline", "The local EGX Quant Lab service is not reachable. Start it from the desktop shortcut.");
  }
  if (!r.ok) throw await parseError(r);
  const body = await r.json();
  const parsed = S.envelope(schema).safeParse(body);
  if (!parsed.success) {
    throw new ApiError(200, "contract", `The service sent data in an unexpected shape (${parsed.error.issues[0]?.path.join(".")}).`);
  }
  return parsed.data as { meta: S.TMeta; data: z.infer<T> };
}

let token: string | null = null;
/** The production home of the service that issued the token (a restart may bring another home to the same address). */
let tokenHome = "";

export async function sessionToken(): Promise<string> {
  if (token) return token;
  const s = await get("/session", S.Session);
  token = s.data.token;
  tokenHome = s.data.home_id;
  return token;
}

/** ``expectHome``: the production home this write belongs to; nothing is sent when the service now serves another one. */
export async function send<T extends z.ZodTypeAny>(method: "POST" | "PUT", path: string, body: unknown, schema: T,
  expectHome?: string) {
  const t = await sessionToken();
  if (expectHome !== undefined && tokenHome !== expectHome) {
    throw new ApiError(409, "home_changed", "Not sent: the local service now serves another data folder than this page was "
      + "opened for. Reload the page. Nothing was recorded by this attempt.");
  }
  let r: Response;
  try {
    r = await fetch(`/api/v1${path}`, {
      method, credentials: "same-origin",
      headers: { "content-type": "application/json", accept: "application/json", "x-egx-session": t },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", "No answer from the local service. The entry may or may not have been recorded: check the history before trying again.");
  }
  if (r.status === 403) token = null;
  if (!r.ok) throw await parseError(r);
  const parsed = S.envelope(schema).safeParse(await r.json());
  if (!parsed.success) throw new ApiError(200, "contract", "The service answered in an unexpected shape.");
  return parsed.data as { meta: S.TMeta; data: z.infer<T> };
}

export function newSubmissionId(): string {
  const a = new Uint8Array(16);
  crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}

// T-070: what each run pinned (GET /engine-settings/run-pins). A field is {value, state, note}; "not_pinned" has no value.
export const PinField = z.object({
  value: z.string().nullable(), state: z.enum(["pinned", "derived", "not_pinned", "unknown"]), note: z.string().nullable(),
});
export const ReportPin = z.object({
  report_id: z.string(), run_id: z.string(), as_of_session: z.string(), issued_at: z.string(), mode: z.string(),
  risk_profile: PinField, fee_profile: PinField, fee_identity: PinField, rule_ids: PinField, rule_versions: PinField,
  code_revision: PinField, approval_id: PinField, numeric_hash: PinField,
});
export const TrialPin = z.object({
  trial_id: z.string(), family: z.string(), trial_number: z.number(), started_at: z.string(),
  config_hash: PinField, code_revision: PinField, data_hash: PinField, universe_version: PinField, rule_versions: PinField,
  cost_profile: PinField, broker_plan: PinField, seed: PinField, rules_in_force: PinField,
});
export const RunPins = z.object({ reports: z.array(ReportPin), trials: z.array(TrialPin), notes: z.array(z.string()) });
export type TPinField = z.infer<typeof PinField>;
export type TReportPin = z.infer<typeof ReportPin>;
export type TTrialPin = z.infer<typeof TrialPin>;

export const api = {
  session: () => get("/session", S.Session),
  reports: () => get("/reports", S.ReportList),
  overview: (rid: string) => get(`/reports/${enc(rid)}/overview`, S.Overview),
  securities: (rid: string) => get(`/reports/${enc(rid)}/securities`, S.SecurityList),
  security: (rid: string, sid: string) => get(`/reports/${enc(rid)}/securities/${enc(sid)}`, S.SecurityDetail),
  prices: (rid: string, sid: string, n = 250) =>
    get(`/reports/${enc(rid)}/securities/${enc(sid)}/prices?n=${n}`, S.PriceHistory),
  portfolio: (rid: string) => get(`/reports/${enc(rid)}/portfolio`, S.Portfolio),
  equity: () => get("/portfolio/history", S.EquityPoints),
  ledger: () => get("/ledger", S.Ledger),
  riskProfiles: (rid?: string) => get(`/risk-profiles${rid ? `?report=${enc(rid)}` : ""}`, S.RiskProfiles),
  feeProfiles: () => get("/engine-settings/fee-profiles", S.FeeProfiles),
  executionProfiles: () => get("/engine-settings/execution-profiles", S.ExecutionProfiles),
  shortingProfiles: () => get("/engine-settings/shorting-profiles", S.ShortingProfiles),
  runPins: () => get("/engine-settings/run-pins", RunPins),
  // T-060/T-061: saves a home SCENARIO profile version; not sent when the service now serves another home
  saveFeeProfile: (body: S.FeeProfileBody, expectHome: string) =>
    send("POST", "/actions/fee-profile-save", body, S.ActionResult, expectHome),
  saveExecutionProfile: (body: S.ExecutionProfileBody, expectHome: string) =>
    send("POST", "/actions/execution-profile-save", body, S.ActionResult, expectHome),
  saveShortingProfile: (body: S.ShortingProfileBody, expectHome: string) =>
    send("POST", "/actions/shorting-profile-save", body, S.ActionResult, expectHome),
  compareShorting: (body: { profile_id: string; strategy: string; initial_equity_egp: string; sessions: Array<{ session_date: string; close_price: string; target_short_weight: string }> }) =>
    send("POST", "/research/short-compare", body, S.ShortCompareOut),
  research: () => get("/research", S.Research),
  scorecards: (params?: { scorecard_id?: string; as_of?: string }) => {
    const p = new URLSearchParams();
    if (params?.scorecard_id) p.set("scorecard_id", params.scorecard_id);
    if (params?.as_of) p.set("as_of", params.as_of);
    const qs = p.toString();
    return get(`/research/scorecards${qs ? `?${qs}` : ""}`, S.ScorecardsOut);
  },
  numericFacts: (params?: { security_id?: string; as_of?: string }) => {
    const p = new URLSearchParams();
    if (params?.security_id) p.set("security_id", params.security_id);
    if (params?.as_of) p.set("as_of", params.as_of);
    const qs = p.toString();
    return get(`/research/numeric-facts${qs ? `?${qs}` : ""}`, S.NumericFactsOut);
  },
  researchMacro: () => get("/research/macro", S.MacroOverviewOut),
  researchDisclosures: (params?: { tag?: string; limit?: number }) => {
    const p = new URLSearchParams();
    if (params?.tag) p.set("tag", params.tag);
    if (params?.limit !== undefined) p.set("limit", String(params.limit));
    const qs = p.toString();
    return get(`/research/disclosures${qs ? `?${qs}` : ""}`, S.DisclosuresOverviewOut);
  },
  researchReconciliation: () => get("/research/reconciliation", S.ReconciliationOverviewOut),
  researchCorporateActions: (params?: { ticker?: string; source?: string; section?: string; limit?: number }) => {
    const p = new URLSearchParams();
    if (params?.ticker) p.set("ticker", params.ticker);
    if (params?.source) p.set("source", params.source);
    if (params?.section) p.set("section", params.section);
    if (params?.limit !== undefined) p.set("limit", String(params.limit));
    const qs = p.toString();
    return get(`/research/corporate-actions${qs ? `?${qs}` : ""}`, S.CorporateActionsOverviewOut);
  },
  researchFundamentals: (params?: { q?: string; limit?: number }) => {
    const p = new URLSearchParams();
    if (params?.q) p.set("q", params.q);
    if (params?.limit !== undefined) p.set("limit", String(params.limit));
    const qs = p.toString();
    return get(`/research/fundamentals${qs ? `?${qs}` : ""}`, S.FundamentalsOverviewOut);
  },
  researchAdmissionReadiness: (params?: { status?: string; limit?: number }) => {
    const p = new URLSearchParams();
    if (params?.status) p.set("status", params.status);
    if (params?.limit !== undefined) p.set("limit", String(params.limit));
    const qs = p.toString();
    return get(`/research/admission-readiness${qs ? `?${qs}` : ""}`, S.AdmissionReadinessOverviewOut);
  },
  verifyNumericFact: (body: S.NumericFactVerifyBody) => send("POST", "/actions/numeric-fact-verify", body, S.ActionResult),
  // The owner's saved questions (T-023). The address carries a thread id, never a record key, because a key holds "@".
  questions: () => get("/questions", S.SavedQuestionList),
  question: (threadId: string) => get(`/questions/${enc(threadId)}`, S.SavedQuestionDetail),
  saveQuestion: (body: S.SavedQuestionBody) => send("POST", "/actions/save-question", body, S.ActionResult),
  system: (rid?: string) => get(`/system${rid ? `?report=${enc(rid)}` : ""}`, S.System),
  freshness: (window: number | "all") => get(`/system/freshness?window=${window}`, S.Freshness),
  stagingSummary: () => get("/staging/summary", S.StagingSummary),
  stagingSeriesList: () => get("/staging/series", z.array(S.StagingSeriesRow)),
  stagingSeries: (id: string) => get(`/staging/series/${enc(id)}`, S.StagingSeries),
  stagingBridge: () => get("/staging/bridge", S.BridgeStatus),
  candidates: () => get("/staging/candidates", S.CandidateList),
  candidate: (id: string) => get(`/staging/candidates/${enc(id)}`, S.CandidateDetail),
  candidateAction: (body: S.CandidateActionBody) => send("POST", "/actions/candidate", body, S.CandidateActionResult),
  // Market data (CONTRACT.md §4). Read-only, and never part of a report: these three routes describe collected records.
  marketStatus: () => get("/market/status", S.MarketStatus),
  marketPulse: () => get("/market/pulse", S.MarketPulse),
  collectionCatchUp: () => get("/collection/catch-up", S.CollectionCatchUp),
  marketSecurities: (q = "", limit = 200, offset = 0) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    p.set("limit", String(limit));
    p.set("offset", String(offset));
    return get(`/market/securities?${p.toString()}`, S.MarketSecurityList);
  },
  marketSecurity: (isin: string) => get(`/market/securities/${enc(isin)}`, S.MarketSecurityCard),
  // The dated closes behind a card's `history` block. A 404 means no history was built for this security.
  marketHistory: (isin: string, n = 250) => get(`/market/securities/${enc(isin)}/history?n=${n}`, S.MarketHistorySeries),
  library: () => get("/library", S.Library),
  libraryAsk: (q: string, asOf?: string, campaign?: string) => {
    const p = new URLSearchParams({ q });
    if (asOf) p.set("as_of", asOf);
    if (campaign) p.set("campaign", campaign);
    return get(`/library/ask?${p.toString()}`, S.LibraryAnswer);
  },
  layout: (name: string) => get(`/layouts/${enc(name)}`, S.Layout),
  saveLayout: (name: string, layout: unknown) => send("PUT", `/layouts/${enc(name)}`, { layout }, S.Layout),
  action: (name: string, body: unknown, expectHome?: string) => send("POST", `/actions/${name}`, body, S.ActionResult, expectHome),
  ml: () => get("/ml", S.MlWorkbench),
  mlRun: (id: string) => get(`/ml/runs/${enc(id)}`, S.MlRunDetail),
  mlBuildDataset: (body: S.MlBuildBody) => send("POST", "/actions/ml-build-dataset", body, S.MlActionResult),
  mlRunModel: (body: S.MlRunBody) => send("POST", "/actions/ml-run", body, S.MlActionResult),
  mlTuning: (id: string) => get(`/ml/tunings/${enc(id)}`, S.MlTuningDetail),
  mlTune: (body: S.MlTuneBody) => send("POST", "/actions/ml-tune", body, S.MlActionResult),
  quantEngines: () => get("/quant/engines", S.QuantEngines),
  quantExperiments: () => get("/quant/experiments", S.QuantExperimentList),
  quantExperiment: (id: string) => get(`/quant/experiments/${enc(id)}`, S.QuantExperimentDetail),
  quantCompare: (ids: string[]) => get(`/quant/compare?ids=${ids.map(enc).join(",")}`, S.QuantCompare),
  quantRun: (body: S.QuantRunBody) => send("POST", "/actions/quant-run", body, S.QuantRunResult),
  // Presets and multi-method studies (DR-014): the reads carry no token; both writes carry the session token and the
  // RESEARCH_ONLY confirm literal, exactly like quant-run.
  quantPresets: () => get("/quant/presets", S.QuantPresetList),
  quantStudies: () => get("/quant/studies", S.QuantStudyList),
  quantStudy: (id: string) => get(`/quant/studies/${enc(id)}`, S.QuantStudyDetail),
  quantPresetSave: (body: S.QuantPresetBody) =>
    send("POST", "/actions/quant-preset-save", body, S.QuantPresetSaved),
  quantStudyRun: (body: S.QuantStudyBody) => send("POST", "/actions/quant-study-run", body, S.QuantStudyRun),
  quantExportUrl: (id: string, artifact: string) => `/api/v1/quant/experiments/${enc(id)}/export/${enc(artifact)}`,
  exportUrl: (rid: string, fmt: "md" | "html" | "json") => `/api/v1/reports/${enc(rid)}/export.${fmt}`,
  agentStatus: () => get("/agent/status", S.HydrogenStatus),
  agentChat: (body: {
    message: string;
    session_id?: string | null;
    confirm_live_quota?: boolean;
    ui_context?: Record<string, unknown> | null;
  }) => send("POST", "/agent/chat", body, S.HydrogenChatOut),
  agentReset: (session_id?: string | null) =>
    send("POST", "/agent/reset", { session_id: session_id ?? null }, S.HydrogenResetOut),
  lakehouseStatus: () => get("/lakehouse/status", S.LakehouseStatus),
  lakehouseTableUrl: (view: string, q: LakeQuery = {}) => `/api/v1/lakehouse/table/${enc(view)}${lakeQs(q)}`,
  lakehouseExportUrl: (view: string, format: "csv" | "parquet", q: LakeQuery = {}) =>
    `/api/v1/lakehouse/export/${enc(view)}${lakeQs({ ...q, format })}`,
  lakehouseAlphaScanner: (p: {
    sort?: "mf_hrp" | "hdlv_hrp"; topN?: number; minAdvEgp?: number; capitalEgp?: number;
    excludeInsiderSell?: boolean; excludeThinAdv?: boolean; maxSectorPct?: number;
    maxPe?: number | null; minRoe?: number | null;
    mode?: "target" | "rebalance"; minTradeEgp?: number; shariahOnly?: boolean;
    excludeTickers?: string[];
    feeProfileId?: string;
    maxAdvParticipationPct?: number;
    maxPriceAgeSessions?: number;
    cashBufferPct?: number;
  } = {}) => {
    const q = new URLSearchParams({
      sort: p.sort ?? "mf_hrp", top_n: String(p.topN ?? 30), min_adv_egp: String(p.minAdvEgp ?? 500_000),
      capital_egp: String(p.capitalEgp ?? 100_000),
      exclude_insider_sell: String(p.excludeInsiderSell ?? true),
      exclude_thin_adv: String(p.excludeThinAdv ?? true),
      max_sector_pct: String(p.maxSectorPct ?? 30),
      mode: p.mode ?? "target",
      min_trade_egp: String(p.minTradeEgp ?? 1000),
      shariah_only: String(p.shariahOnly ?? false),
    });
    if (p.maxPe != null && p.maxPe > 0) q.set("max_pe", String(p.maxPe));
    if (p.minRoe != null) q.set("min_roe", String(p.minRoe));
    if (p.excludeTickers !== undefined) q.set("exclude_tickers", p.excludeTickers.join(","));
    if (p.feeProfileId) q.set("fee_profile_id", p.feeProfileId);
    if (p.maxAdvParticipationPct != null) q.set("max_adv_participation_pct", String(p.maxAdvParticipationPct));
    if (p.maxPriceAgeSessions != null) q.set("max_price_age_sessions", String(p.maxPriceAgeSessions));
    if (p.cashBufferPct != null) q.set("cash_buffer_pct", String(p.cashBufferPct));
    return get(`/lakehouse/alpha-scanner?${q}`, S.LakehouseAlphaScanner);
  },
  lakehouseAlphaExportUrl: (p: {
    sort?: "mf_hrp" | "hdlv_hrp"; topN?: number; minAdvEgp?: number; capitalEgp?: number;
    excludeInsiderSell?: boolean; excludeThinAdv?: boolean; maxSectorPct?: number;
    maxPe?: number | null; minRoe?: number | null;
    mode?: "target" | "rebalance"; minTradeEgp?: number; shariahOnly?: boolean;
    excludeTickers?: string[];
    feeProfileId?: string;
    maxAdvParticipationPct?: number;
    maxPriceAgeSessions?: number;
    cashBufferPct?: number;
  } = {}) => {
    const q = new URLSearchParams({
      sort: p.sort ?? "mf_hrp", top_n: String(p.topN ?? 30), min_adv_egp: String(p.minAdvEgp ?? 500_000),
      capital_egp: String(p.capitalEgp ?? 100_000),
      exclude_insider_sell: String(p.excludeInsiderSell ?? true),
      exclude_thin_adv: String(p.excludeThinAdv ?? true),
      max_sector_pct: String(p.maxSectorPct ?? 30),
      mode: p.mode ?? "target",
      min_trade_egp: String(p.minTradeEgp ?? 1000),
      shariah_only: String(p.shariahOnly ?? false),
      format: "csv",
    });
    if (p.maxPe != null && p.maxPe > 0) q.set("max_pe", String(p.maxPe));
    if (p.minRoe != null) q.set("min_roe", String(p.minRoe));
    if (p.excludeTickers !== undefined) q.set("exclude_tickers", p.excludeTickers.join(","));
    if (p.feeProfileId) q.set("fee_profile_id", p.feeProfileId);
    if (p.maxAdvParticipationPct != null) q.set("max_adv_participation_pct", String(p.maxAdvParticipationPct));
    if (p.maxPriceAgeSessions != null) q.set("max_price_age_sessions", String(p.maxPriceAgeSessions));
    if (p.cashBufferPct != null) q.set("cash_buffer_pct", String(p.cashBufferPct));
    return `/api/v1/lakehouse/alpha-scanner?${q}`;
  },
  scannerPortfolio: () => get("/research/scanner-portfolio", S.ScannerPortfolioOut),
  // a field left out keeps its stored value
  saveScannerPortfolio: (body: {
    positions?: Record<string, number>;
    cash_egp?: number;
    excluded_tickers?: string[];
    avg_costs?: Record<string, number>;
    log_fill?: {
      tx_id?: string;
      ticker: string;
      side: "BUY" | "SELL" | "DEPOSIT" | "WITHDRAWAL" | "DIVIDEND" | "SPLIT";
      shares: number;
      price: number;
      fees?: number;
      cash_delta?: number;
      fee_profile_id?: string;
      note?: string;
    } | null;
    alert_drawdown_52w_pct?: number;
    alert_stop_loss_pct?: number;
    fee_profile_id?: string | null;
  }) => send("POST", "/actions/scanner-portfolio", body, S.ScannerPortfolioOut),
  lakehouseAlphaBacktest: (p: {
    sort?: "mf_hrp" | "hdlv_hrp";
    topN?: number;
    maxSectorPct?: number;
    minAdvEgp?: number;
    shariahOnly?: boolean;
    hedgeMode?: "sma10_50_50" | "none" | "breadth50_tbill";
    rtCostBps?: number;
    feeProfileId?: string;
    slippageBps?: number;
    maxAdvParticipationPct?: number;
    settlementSessions?: number;
    excludeTickers?: string[];
  } = {}) => {
    const q = new URLSearchParams();
    if (p.sort) q.set("sort", p.sort);
    if (p.topN != null) q.set("top_n", String(p.topN));
    if (p.maxSectorPct != null) q.set("max_sector_pct", String(p.maxSectorPct));
    if (p.minAdvEgp != null) q.set("min_adv_egp", String(p.minAdvEgp));
    if (p.shariahOnly != null) q.set("shariah_only", String(p.shariahOnly));
    if (p.hedgeMode) q.set("hedge_mode", p.hedgeMode);
    if (p.rtCostBps != null) q.set("rt_cost_bps", String(p.rtCostBps));
    if (p.feeProfileId) q.set("fee_profile_id", p.feeProfileId);
    if (p.slippageBps != null) q.set("slippage_bps", String(p.slippageBps));
    if (p.maxAdvParticipationPct != null) q.set("max_adv_participation_pct", String(p.maxAdvParticipationPct));
    if (p.settlementSessions != null) q.set("settlement_sessions", String(p.settlementSessions));
    if (p.excludeTickers?.length) q.set("exclude_tickers", p.excludeTickers.join(","));
    const qs = q.toString();
    return get(`/lakehouse/alpha-backtest${qs ? `?${qs}` : ""}`, S.LakehouseAlphaBacktest);
  },
  lakehouseAlphaBacktestExportUrl: (p: {
    sort?: "mf_hrp" | "hdlv_hrp";
    topN?: number;
    maxSectorPct?: number;
    minAdvEgp?: number;
    shariahOnly?: boolean;
    hedgeMode?: "sma10_50_50" | "none" | "breadth50_tbill";
    rtCostBps?: number;
    feeProfileId?: string;
    slippageBps?: number;
    maxAdvParticipationPct?: number;
    settlementSessions?: number;
    excludeTickers?: string[];
  } = {}) => {
    const q = new URLSearchParams({ format: "csv" });
    if (p.sort) q.set("sort", p.sort);
    if (p.topN != null) q.set("top_n", String(p.topN));
    if (p.maxSectorPct != null) q.set("max_sector_pct", String(p.maxSectorPct));
    if (p.minAdvEgp != null) q.set("min_adv_egp", String(p.minAdvEgp));
    if (p.shariahOnly != null) q.set("shariah_only", String(p.shariahOnly));
    if (p.hedgeMode) q.set("hedge_mode", p.hedgeMode);
    if (p.rtCostBps != null) q.set("rt_cost_bps", String(p.rtCostBps));
    if (p.feeProfileId) q.set("fee_profile_id", p.feeProfileId);
    if (p.slippageBps != null) q.set("slippage_bps", String(p.slippageBps));
    if (p.maxAdvParticipationPct != null) q.set("max_adv_participation_pct", String(p.maxAdvParticipationPct));
    if (p.settlementSessions != null) q.set("settlement_sessions", String(p.settlementSessions));
    if (p.excludeTickers?.length) q.set("exclude_tickers", p.excludeTickers.join(","));
    return `/api/v1/lakehouse/alpha-backtest?${q}`;
  },
  dailyActionBrief: () => get("/research/daily-brief", S.DailyActionBrief),
  dailyActionBriefDownloadUrl: () => "/api/v1/research/daily-brief?format=md",
  trackerPerformance: () => get("/research/tracker-performance", S.TrackerPerformanceOut),
  trackerTradesExportUrl: () => "/api/v1/research/tracker-performance?format=csv",
  runEodRefresh: (body: { skip_snapshot?: boolean } = {}) =>
    send("POST", "/actions/eod-refresh", body, S.EodRefreshOut),
  aerOverview: () => get("/research/aer", S.AerOverviewOut),
  aerSync: (body: { quotes_only?: boolean; news_only?: boolean; disclosures_only?: boolean } = {}) =>
    send("POST", "/actions/aer-sync", body, S.AerSyncOut),
};

export async function invalidateMarketData(qc: QueryClient): Promise<void> {
  await qc.invalidateQueries({ queryKey: ["market-status"] });
  await Promise.all([
    qc.invalidateQueries({ queryKey: ["market-pulse"] }),
    qc.invalidateQueries({ queryKey: ["market-securities"] }),
    qc.invalidateQueries({ queryKey: ["market-security"] }),
    qc.invalidateQueries({ queryKey: ["market-history"] }),
    qc.invalidateQueries({ queryKey: ["aer"] }),
    qc.invalidateQueries({ queryKey: ["collection-catch-up"] }),
    qc.invalidateQueries({ queryKey: ["research-corporate-actions"] }),
    qc.invalidateQueries({ queryKey: ["research-fundamentals"] }),
    qc.invalidateQueries({ queryKey: ["research-disclosures"] }),
  ]);
}

export async function invalidatePortfolioState(qc: QueryClient): Promise<void> {
  await Promise.all([
    qc.invalidateQueries({ queryKey: ["ledger"] }),
    qc.invalidateQueries({ queryKey: ["portfolio"] }),
    qc.invalidateQueries({ queryKey: ["equity"] }),
    qc.invalidateQueries({ queryKey: ["scanner-portfolio"] }),
    qc.invalidateQueries({ queryKey: ["tracker-performance"] }),
    qc.invalidateQueries({ queryKey: ["lakehouse", "alpha-scanner"] }),
    qc.invalidateQueries({ queryKey: ["daily-brief"] }),
    qc.invalidateQueries({ queryKey: ["aer"] }),
  ]);
}

export const fetchScorecards = api.scorecards;

/** Server-side filters of a lakehouse view (never SQL): isin list, dates, columns and a row cap. */
export type LakeQuery = Partial<Record<"isin" | "from" | "to" | "columns" | "limit" | "format", string>>;
function lakeQs(q: LakeQuery): string {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
  return p.size ? `?${p}` : "";
}

/** A binary read (the Arrow stream of a lakehouse view); errors keep the server's message (for example the 503 hint). */
export async function getBinary(url: string): Promise<ArrayBuffer> {
  let r: Response;
  try {
    r = await fetch(url, { credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "offline", "The local EGX Quant Lab service is not reachable. Start it from the desktop shortcut.");
  }
  if (!r.ok) throw await parseError(r);
  return r.arrayBuffer();
}

function enc(s: string): string {
  return encodeURIComponent(s);
}
