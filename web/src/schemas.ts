// Runtime validation of every API response (egx-api/1). Mirrors src/egxlab/api/contracts.py. A response that does not
// match is shown as an error, never half-rendered. Unknown extra keys are dropped.
import { z } from "zod";

export const Num = z.union([z.string(), z.number()]).nullable();
const day = z.string().regex(/^\d{4}-\d{2}-\d{2}$/);

export const Plain = z.object({ category: z.string(), text: z.string(), raw: z.string() });

export const ReportRef = z.object({
  report_id: z.string(),
  as_of_session: day,
  issued_at: z.string(),
  origin: z.string(),
  profile_id: z.string().nullable(),
  profile_label: z.string().nullable(),
  profile_version: z.string().nullable(),
  strategy: z.string().nullable(),
  clock: z.string().nullable(),
  is_latest: z.boolean(),
});

export const Context = z.enum([
  "REPORT_SNAPSHOT", "STORED_HISTORY", "LIVE_RECORDS", "RESEARCH", "SYSTEM", "STAGING_DESCRIPTIVE", "LIBRARY",
  "SESSION", "PREFERENCES", "MARKET_DATA",
]);

export const Meta = z.object({
  api_version: z.string().startsWith("egx-api/1"),
  mode: z.enum(["demo", "real"]),
  demo: z.boolean(),
  origins: z.array(z.string()),
  context: Context,
  generated_at: z.string(),
  report: ReportRef.nullable(),
  notes: z.array(z.string()),
});

export const envelope = <T extends z.ZodTypeAny>(data: T) => z.object({ meta: Meta, data });

export const Session = z.object({
  token: z.string(), mode: z.enum(["demo", "real"]), home_name: z.string(), version: z.string(),
  write_actions: z.array(z.string()),
  // the production home (database, mode, account): what the entry forms' recovery copies belong to (pendingJournal.ts)
  home_id: z.string().default(""), config_id: z.string().default(""),
});

export const ReportList = z.object({
  reports: z.array(ReportRef), profiles: z.array(z.string()), excluded_other_origin: z.number(),
});

export const Counts = z.object({
  in_report: z.number(), universe: z.number(), fresh: z.number(), stale: z.number(), no_price: z.number(),
  abstentions: z.number(), recommendations: z.number(), forecast_supported: z.number(), quarantine_open: z.number(),
});

export const PriceStatus = z.enum(["CURRENT", "STALE", "NONE"]);

export const CardBrief = z.object({
  security_id: z.string(), ticker: z.string(), name_en: z.string().nullable(), name_ar: z.string().nullable(),
  display_name: z.string(), action: z.string(), action_label: z.string(), action_explain: z.string(), price: Num,
  currency: z.string(), price_session: day.nullable(), price_status: PriceStatus, held_shares: Num,
  net_opportunity: Num, forecast_available: z.boolean(), risk_level: z.string().nullable(), reasons: z.array(Plain),
});

export const Book = z.object({
  equity: Num, available_cash: Num, holdings_value: Num, cash_settled: Num, pending_net: Num, receivables: Num,
  realized_pnl: Num, fees_total: Num, positions: z.number(), warnings: z.array(z.string()),
});

export const NewsItem = z.object({
  security_id: z.string(), ticker: z.string(), company: z.string(), fact: z.string(), sources: z.array(z.string()),
  interpretation: z.string().nullable(), available_at: z.string().nullable(),
});

export const Overview = z.object({
  counts: Counts, all_blocked: z.boolean(), notes: z.array(Plain), opportunities: z.array(CardBrief), book: Book,
  holdings_need_attention: z.array(CardBrief), news: z.array(NewsItem), cost_model_label: z.string(),
  narrative: z.string().nullable(), narrative_source: z.string().nullable(), primary_horizon: z.number(),
});

export const SecurityList = z.object({ securities: z.array(CardBrief), total: z.number() });

export const HorizonForecast = z.object({
  horizon: z.number(), kind: z.enum(["90", "50", "median", "none", "abstained"]), median: Num, low90: Num, high90: Num,
  low50: Num, high50: Num, anchor: Num, model: z.string().nullable(), evidence: z.string().nullable(),
  semantics: z.string(), reasons: z.array(Plain),
  /** where the interval comes from; never a measured forecasting record */
  interval_basis: z.enum(["historical_return_quantiles", "lognormal_model", "model_estimate"]).nullable().default(null),
});

export const Calibration = z.object({
  horizon: z.number(), nominal: z.number().nullable(), empirical_coverage: z.number().nullable(), n_scored: z.number(),
  n_effective: Num, sample: z.string(),
  scope: z.string().default("pooled_all_followed_securities"), model: z.string().nullable().default(null),
  interval: z.string().nullable().default(null),
});

export const Risk = z.object({
  level: z.string().nullable(), label: z.string(), explain: z.string(), volatility_ann: Num, downside_q05_20d: Num,
  concentration: Num, days_to_exit: Num, vetoes: z.array(Plain),
});

export const SecurityDetail = z.object({
  card: CardBrief, recommendation_reasons: z.array(Plain), proposed_qty_change: Num,
  modeled_round_trip: z.record(z.string(), z.unknown()).nullable(), cost_model_label: z.string(),
  primary_horizon: z.number(), forecasts: z.array(HorizonForecast), forecast_note: z.string(),
  calibration: Calibration.nullable(), confidence_label: z.string(), confidence_explain: z.string(), risk: Risk,
  exit_conditions: z.array(z.string()), news: z.array(NewsItem), technical: z.record(z.string(), z.unknown()),
});

export const PriceHistory = z.object({
  security_id: z.string(), currency: z.string(), until: day, fields: z.array(z.string()),
  points: z.array(z.object({ session: day, close: z.number() })), origin_label: z.string(), note: z.string(),
});

export const Portfolio = z.object({
  book: Book,
  positions: z.array(z.object({
    security_id: z.string(), ticker: z.string(), display_name: z.string(), shares: Num, last_price: Num,
    price_session: day.nullable(), price_status: PriceStatus,
  })),
  proposal: z.array(z.object({
    security_id: z.string(), ticker: z.string(), current_qty: Num, target_qty: Num, est_price: Num, est_cost: Num,
    reason: z.string(),
    // daily-lane/2 buys: whether settled cash funds the evaluated value target now (absent: not reported)
    funding: z.enum(["FUNDED", "PARTLY_FUNDED", "UNFUNDED"]).nullish(), target_value: Num.optional(),
    unfunded_value: Num.optional(),
  })),
  constraints: z.array(z.string()), cost_model_label: z.string(),
  practice: z.record(z.string(), z.unknown()).nullable(), profile: z.record(z.string(), z.unknown()),
  entries_note: z.string(), conditions: z.array(z.string()).default([]),
});

export const EquityPoints = z.array(z.object({ session: day, equity: z.number(), report_id: z.string() }));

export const Ledger = z.object({
  rows: z.array(z.object({
    event_id: z.string(), date: day, type: z.string(), what: z.string(), amount: Num, fees: Num, status: z.string(),
    note: z.string(), corrects: z.string().nullable(), corrected_by: z.string().nullable(),
  })),
  correctable: z.array(z.object({ event_id: z.string(), label: z.string() })),
  account_id: z.string(), note: z.string(),
});

export const RiskProfiles = z.object({
  profiles: z.array(z.object({
    profile_id: z.string(), label: z.string(), version: z.string(), max_positions: z.number(),
    max_weight_per_name: z.string(), cash_reserve_pct: z.string(), max_days_to_exit: z.string(),
    min_forecast_confidence: z.string(), allow_new_buys: z.boolean(),
  })),
  report_profile: z.record(z.string(), z.unknown()).nullable(), change_supported: z.boolean(), change_note: z.string(),
});

// Engine Settings (T-058/T-059): modeled-fee profiles, read only. ``description`` is the server's FeeProfile.describe(),
// the exact dict the result identity hashes; the page reads known keys from it and never re-derives a term.
const RunPath = z.object({ supported: z.boolean(), note: z.string() });
export const FeeProfiles = z.object({
  profiles: z.array(z.object({
    profile_id: z.string(), kind: z.string(), status: z.string(), label: z.string(), identity: z.string(),
    is_configured_default: z.boolean(), requires_context: z.array(z.string()),
    description: z.record(z.string(), z.unknown()),
    usable_in: z.record(z.string(), RunPath),
    // T-060: "home" = an owner-entered SCENARIO profile saved in this home (editable, append-only versions); anything else
    // is treated as shipped and is never offered for editing
    source: z.string().default("shipped"), versions: z.number().int().nullish(),
  })),
  configured_profile: z.string(), configured_known: z.boolean(), configured_note: z.string(),
  editable: z.boolean(), edit_note: z.string(),
});
export type TFeeProfiles = z.infer<typeof FeeProfiles>;
/** POST /actions/fee-profile-save (T-060 FeeProfileIn): amounts are decimal strings in ``currency`` per executed order,
 * rates are fractions of executed trade value ("0.011" = 1.1 %). Omitted terms are not set. */
export interface FeeProfileBody {
  profile_id: string; label: string; currency: string; effective_from: string;
  fixed_per_order?: string; buy_rate?: string; sell_rate?: string; min_per_order?: string; max_per_order?: string;
  excluded?: string[];
}

export const ExecutionProfiles = z.object({
  profiles: z.array(z.object({
    profile_id: z.string(),
    basis: z.string(),
    label: z.string(),
    identity: z.string(),
    effective_from: z.string(),
    fee_profile: z.string(),
    version: z.string(),
    half_spread_bps: z.string(),
    slippage_bps: z.string(),
    impact_bps_at_full_volume: z.string(),
    linear_impact_bps: z.string(),
    cash_reserve_pct: z.string(),
    min_trade_egp: z.string(),
    settlement_days: z.number().int(),
    excluded: z.array(z.string()),
    provenance: z.string(),
    source: z.string().default("shipped"),
    versions: z.number().int().nullish(),
    description: z.record(z.string(), z.unknown()),
  })),
  default_profile: z.string(),
  editable: z.boolean(),
  edit_note: z.string(),
});
export type TExecutionProfiles = z.infer<typeof ExecutionProfiles>;
export interface ExecutionProfileBody {
  profile_id: string;
  label: string;
  basis: "SCENARIO" | "FIXTURE";
  effective_from: string;
  fee_profile: string;
  half_spread_bps: string;
  slippage_bps: string;
  impact_bps_at_full_volume: string;
  linear_impact_bps: string;
  cash_reserve_pct: string;
  min_trade_egp: string;
  settlement_days: number;
  excluded?: string[];
}

export const ShortingProfiles = z.object({
  profiles: z.array(z.object({
    profile_id: z.string(),
    label: z.string(),
    enabled: z.boolean(),
    basis: z.string(),
    effective_from: z.string(),
    annual_borrow_bps: z.string().nullable(),
    short_rebate_bps_annual: z.string(),
    locate_fee_egp: z.string(),
    initial_cash_margin_pct: z.string(),
    maintenance_coverage_pct: z.string(),
    cure_days: z.number().int(),
    max_short_exposure_pct: z.string(),
    max_single_position_pct: z.string(),
    uptick_rule_required: z.boolean(),
    dividend_in_lieu_multiplier: z.string(),
    eligible_strategies: z.array(z.string()),
    version: z.string(),
    real_market_execution_allowed: z.boolean(),
    rule7_status: z.string(),
    provenance: z.string(),
    source: z.string().default("shipped"),
    versions: z.number().int().nullish(),
    identity: z.string(),
    description: z.record(z.string(), z.unknown()),
  })),
  default_profile: z.string(),
  real_market_blocked: z.boolean(),
  real_market_reason: z.string(),
  editable: z.boolean(),
  edit_note: z.string(),
});
export type TShortingProfiles = z.infer<typeof ShortingProfiles>;

export interface ShortingProfileBody {
  profile_id: string;
  label: string;
  enabled: boolean;
  effective_from: string;
  annual_borrow_bps?: string | null;
  short_rebate_bps_annual: string;
  locate_fee_egp: string;
  initial_cash_margin_pct: string;
  maintenance_coverage_pct: string;
  cure_days: number;
  max_short_exposure_pct: string;
  max_single_position_pct: string;
  uptick_rule_required: boolean;
  dividend_in_lieu_multiplier: string;
  eligible_strategies: string[];
}

export const ShortCompareOut = z.object({
  evidence_status: z.string(),
  real_market_execution_allowed: z.boolean(),
  baseline_kind: z.string(),
  note: z.string(),
  long_only: z.record(z.string(), z.unknown()),
  short_enabled: z.record(z.string(), z.unknown()),
  net_return_diff: z.number(),
});
export type TShortCompareOut = z.infer<typeof ShortCompareOut>;

export const GateRow = z.object({
  name: z.string(), title: z.string(), explain: z.string(), passed: z.boolean(), value: z.unknown(),
  threshold: z.unknown(), note: z.string(),
});

export const Research = z.object({
  strategies: z.array(z.record(z.string(), z.unknown())),
  packets: z.array(z.object({
    packet_id: z.string(), hypothesis_id: z.string(), strategy_version: z.string(), origin: z.string(),
    all_passed: z.boolean(), gates: z.array(GateRow), approved: z.boolean(), approvable: z.boolean(),
    approvable_reason: z.string(),
  })),
  approvals: z.array(z.record(z.string(), z.unknown())),
  campaigns: z.array(z.record(z.string(), z.unknown())),
  current_strategy: z.string().nullable(),
});

export const System = z.object({
  calendar: z.object({
    covered_from: day.nullable(), covered_to: day.nullable(), verification: z.string(),
    coverage_state: z.enum(["COVERED", "RENEW_SOON", "OUTSIDE_COVERAGE", "UNAVAILABLE"]),
  }).nullish(),
  counts: Counts.nullable(),
  blockers: z.array(z.object({ reason: Plain, securities: z.number(), of_abstaining: z.number(), of_in_report: z.number() })),
  notes: z.array(Plain),
  sources: z.array(z.record(z.string(), z.unknown())),
  quarantine_open: z.number(),
  quarantine: z.array(z.record(z.string(), z.unknown())),
  runs: z.array(z.object({
    run_id: z.string(), kind: z.string(), as_of: z.string().nullable(),
    status: z.enum(["COMPLETE", "PARTIAL", "FAILED", "STARTED", "OTHER"]), status_text: z.string(),
    started: z.string().nullable(), finished: z.string().nullable(), flags: z.number(), stage_errors: z.number(),
  })),
  ledger_chain_ok: z.boolean(),
  ledger_broken_at: z.unknown(),
  memory_problems: z.number(),
  backups: z.array(z.record(z.string(), z.unknown())),
  latest_backup_age_days: z.number().nullable(),
  ai: z.record(z.string(), z.unknown()),
  collector: z.object({
    configured: z.boolean(), root_name: z.string().nullable(),
    runs: z.array(z.object({
      stamp: z.string(), finished_at: z.string().nullable(),
      status: z.enum(["COMPLETE", "PARTIAL", "FAILED", "RUNNING_OR_INTERRUPTED"]), status_text: z.string(),
      steps: z.array(z.object({ step: z.string(), exit_code: z.number().nullable(), timed_out: z.boolean(), note: z.string() })),
      admission: z.string().nullable(), production_eligible: z.boolean().nullable(),
    })),
    task: z.object({
      available: z.boolean(), name: z.string(), state: z.string().nullable(), last_run: z.string().nullable(),
      last_result: z.string().nullable(), next_run: z.string().nullable(), note: z.string(),
    }).nullable(),
    note: z.string(),
  }),
  outage_summary: z.record(z.string(), z.unknown()).nullish(),
});

export const Freshness = z.object({
  window_sessions: z.number().nullable(), start: day.nullable(), end: day.nullable(),
  rows: z.array(z.object({
    security_id: z.string(), ticker: z.string(), status: z.enum(["CURRENT", "STALE"]), last_bar: day.nullable(),
    coverage_pct: z.number().nullable(), missing: z.number(), origin: z.string(),
  })),
  note: z.string(),
});

export const StagingSummary = z.object({
  home_name: z.string(), adapter: z.string(), series: z.number(),
  rejected: z.array(z.object({ symbol: z.string().nullable(), code: z.string(), detail: z.string(), isin: z.string().nullable() })),
  first_session: day.nullable(), last_session: day.nullable(), decision: z.record(z.string(), z.unknown()).nullable(),
  warnings: z.array(z.string()),
  master: z.record(z.string(), z.unknown()).nullable().default(null),
  identity_notes: z.array(z.record(z.string(), z.unknown())).default([]),
  unresolved: z.record(z.string(), z.unknown()).default({}),
  uses: z.array(z.object({
    use: z.string(), label: z.string(), decision: z.string(), allowed: z.number(), not_allowed: z.number(),
    not_decided: z.number().optional(), basis: z.string().optional(),
  })).default([]),
  context_only: z.array(z.string()).default([]),
});

export const StagingSeriesRow = z.object({
  series_id: z.string(), symbol: z.string(), isin: z.string().nullable(), currency: z.string().nullable(),
  first_session: day.nullable(), last_session: day.nullable(), n_rows: z.number(), price_basis: z.string(),
  listing_status: z.string().nullable(),
  name_en: z.string().nullable().default(null), name_ar: z.string().nullable().default(null),
  identity_flag: z.string().nullable().default(null),
});

export const UseDecision = z.object({
  use: z.string(), label: z.string(), decision: z.string(), recorded: z.string().nullable().optional(),
  reasons: z.array(z.string()),
});

export const BridgeStatus = z.object({
  available: z.boolean(), reason: z.string().nullable(), status: z.record(z.string(), z.unknown()).nullable(),
});

export const StagingSeries = z.object({
  series_id: z.string(), symbol: z.string(), isin: z.string().nullable(), currency: z.string().nullable(),
  price_basis: z.string(), price_field: z.string(), points: z.array(z.object({ session: day, close: z.number() })),
  first_session: day.nullable(), last_session: day.nullable(), n_rows: z.number(), source_url: z.string().nullable(),
  observations: z.array(z.record(z.string(), z.unknown())), derivation: z.record(z.string(), z.unknown()),
  provider_events: z.array(z.record(z.string(), z.unknown())), notes: z.array(z.string()),
  issues: z.array(z.record(z.string(), z.unknown())), identity: z.record(z.string(), z.unknown()),
  provider_instrument_type: z.string().nullable(), warnings: z.array(z.string()),
  names: z.record(z.string(), z.unknown()).nullable().default(null),
  identity_notes: z.array(z.record(z.string(), z.unknown())).default([]),
  selection: z.record(z.string(), z.unknown()).nullable().default(null),
  uses: z.array(UseDecision).default([]),
  display_blocked: z.string().nullable().default(null),
});

/** Price-candidate histories (research only): ``candidate_status`` entries, the close-only detail and the three actions. */
export const CandidateHistory = z.object({
  series_id: z.string(), symbol: z.string(), isin: z.string().nullable(), source: z.string(), current: z.boolean(),
  derived_from: z.string().nullable(), label: z.string(), first_session: day.nullable(), last_session: day.nullable(),
  rows: z.number(), fields: z.array(z.string()), currency: z.string().nullable(), price_basis: z.string(),
  known_at: z.string().nullable(), capture_id: z.string().nullable(), raw_sha256: z.string().nullable().default(null),
  raw_verified_by_application: z.boolean(),
  raw_verification: z.object({ status: z.string(), verification_id: z.string(), evidence: z.string().nullable() }).nullable(),
  null_volume: z.number(), zero_volume: z.number(), required_return_masks: z.array(z.string()),
  matrix_masks: z.record(z.string(), z.unknown()).nullable(),
  package_eligibility: z.record(z.string(), z.string()),
  application_use: z.record(z.string(), z.string().nullable()),
  application_reasons: z.record(z.string(), z.array(z.string())),
  reconciliation: z.array(z.object({ peer_series_id: z.string(), status: z.string(), overlap: z.number(), equal: z.number(),
    differences: z.number(), lineage: z.string() })),
  issues: z.array(z.object({ kind: z.string(), severity: z.string(), detail: z.string() })),
});

export const CandidateList = z.object({
  imported: z.boolean(), label: z.string(), package_version: z.string(), manifest_sha256: z.string(),
  histories: z.array(CandidateHistory),
  provenance_clarifications: z.array(z.object({ reviewed_service_checkpoint: z.string(), statement: z.string() }).passthrough()),
  forbidden: z.array(z.string()), commands: z.array(z.string()),
});

export const CandidateReturns = z.object({
  series_id: z.string(), use: z.string(), label: z.string(), app_research_gate: z.string(), known_at: z.string().nullable(),
  masked: z.number(), mask_policy: z.string(), dividend_ex_dates_info: z.array(z.string()),
  returns: z.array(z.object({ anchor: day, end: day, gap_sessions: z.number(), masked: z.boolean(),
    mask_reasons: z.array(z.string()), return: z.string().nullable() })),
});

export const CandidateDetail = z.object({
  history: CandidateHistory, chart_label: z.string(), points: z.array(z.object({ session: day, close: z.number() })),
  volume: z.array(z.object({ session: day, volume: z.number().nullable() })),
  returns: CandidateReturns.nullable().default(null), returns_refused: z.string().nullable().default(null),
  uses: z.array(z.object({ use: z.string(), package_decision: z.string(), application_decision: z.string().nullable(),
    reasons: z.array(z.string()) })),
});

export interface CandidateActionBody { action: "import" | "verify-raw" | "reconcile"; confirm: "RESEARCH_ONLY" }

const Assistant = z.object({ available: z.boolean(), reason: z.string() });

export const LibraryDoc = z.object({
  doc_key: z.string(), title: z.string(), version: z.number(),
  versions: z.array(z.object({
    version: z.number(), version_id: z.string(), recorded_at: z.string(), available_at: z.string(),
    revision_reason: z.string().nullable(), original_sha256: z.string(), passages: z.number(),
  })),
  source: z.string(), source_url: z.string().nullable(), language: z.string().nullable(), published_at: z.string().nullable(),
  available_at: z.string(), recorded_at: z.string(), sensitivity: z.enum(["normal", "restricted", "holdout"]),
  file_name: z.string(), media_type: z.string(), passages: z.number(), origin: z.string(), uses: z.array(z.string()),
  permission_basis: z.string().nullable(), permission_by: z.string().nullable(), permission_at: z.string().nullable(),
  original_present: z.boolean(), original_intact: z.boolean(),
});

export const Library = z.object({
  documents: z.array(LibraryDoc), assistant: Assistant,
  campaigns: z.array(z.object({ campaign_id: z.string(), title: z.string(), research_end: day, origin: z.string() })),
  exclusion_text: z.record(z.string(), z.string()), method_version: z.string(),
});

export const Citation = z.object({
  passage_id: z.string(), doc_key: z.string(), version_id: z.string(), version: z.number(), title: z.string(),
  source: z.string(), source_url: z.string().nullable(), language: z.string().nullable(), page: z.number().nullable(),
  start: z.number(), end: z.number(), text: z.string(), available_at: z.string(), recorded_at: z.string(),
  original_sha256: z.string(), revision_reason: z.string().nullable(), matched_terms: z.array(z.string()),
  coverage: z.number(), score: z.number(),
});

export const LibraryAnswer = z.object({
  question: z.string(), outcome: z.enum(["CITED_PASSAGES", "ABSTAIN"]), abstain_reason: z.string().nullable(),
  answer: z.string().nullable(), passages: z.array(Citation), sources: z.number(), conflict_note: z.string().nullable(),
  excluded: z.record(z.string(), z.number()), searched_documents: z.number(), cutoff: z.string(), use: z.string(),
  origin: z.string(), terms: z.array(z.string()), assistant: Assistant, method_version: z.string(),
  campaign_id: z.string().nullable(),
});

export const ActionResult = z.object({ ok: z.boolean(), message: z.string(), effect: z.string() });

// ------------------------------------------------------------------------------------------ the owner's saved questions (T-023)
// Two status vocabularies, kept as two enums because they answer different questions and a screen that merged them into
// one badge would misreport both: ``join_status`` (verified_join) says whether free text names exactly one security,
// ``pointer_status`` (check_ref) says whether a stored reference still reaches a record. ``join_status`` is null when the
// record carries no security line at all; ``pointer_status`` is never null.
export const JoinStatus = z.enum(["JOINED", "AMBIGUOUS", "NOT_A_KEY"]);
export const PointerStatus = z.enum(["RESOLVED", "NOT_FOUND", "NOT_CHECKED"]);
export const QuestionDisposition = z.enum(["OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"]);
export const RefKind = z.enum(["report", "security", "library", "memory", "quant"]);

export const SavedQuestionRefRow = z.object({
  ref_kind: RefKind, ref_id: z.string(), ref_digest: z.string(), pointer_status: PointerStatus,
  pointer_note: z.string().default(""),
});

export const SavedQuestionRow = z.object({
  thread_id: z.string(), record_key: z.string(), revision: z.number(), amends: z.string().nullable(),
  question: z.string(), as_of_session: day, conclusion: z.string(), disposition: QuestionDisposition,
  disposition_reason: z.string(), origin: z.string(),
  recorded_at: z.string(),                 // the store's own insert stamp, not a copy of a payload field
  security_id: z.string().nullable().default(null),      // set only by a verified join, never by the caller
  security_label: z.string().nullable().default(null),
  join_status: JoinStatus.nullable().default(null), join_note: z.string().default(""),
  effect_note: z.string().min(1),        // required and never blank: a row that cannot say what it does not do is a refused
                                         // payload, not an empty note. The service refuses the same shapes upstream
                                         // (min_length=1); this is the second lock, at the boundary the reader sees.
  refs: z.array(SavedQuestionRefRow).default([]),
});

export const SavedQuestionList = z.object({
  questions: z.array(SavedQuestionRow).default([]), excluded_other_origin: z.number().default(0),
});

export const SavedQuestionDetail = z.object({
  question: SavedQuestionRow,                        // the head revision
  history: z.array(SavedQuestionRow).default([]),    // every revision, oldest first
});

/** The write body (api/contracts.py ``SavedQuestionIn``): no ``security_id`` and no ``origin``, because the join is
 *  derived by the service from the pointer lines and the origin is the home's own mode — neither is a caller's claim. */
export interface SavedQuestionBody {
  question: string; as_of_session: string; conclusion: string;
  disposition: "OPEN" | "ANSWERED" | "ABANDONED" | "NOT_ACTIONABLE";
  disposition_reason: string;
  refs: { ref_kind: "report" | "security" | "library" | "memory" | "quant"; ref_id: string }[];
}

export const Layout = z.object({
  name: z.string(), layout: z.record(z.string(), z.unknown()).nullable(), saved_at: z.string().nullable(),
});

// ---------------------------------------------------------------------------------------------------- ML workbench
// The DEMO research workbench (/api/v1/ml). Everything it stores is a research record: a missing or null metric stays
// missing (the panel shows "unavailable" with the server's reason), nested result objects are read leniently, and a
// field the panel does not use is kept rather than rejected.
const Rec = z.record(z.string(), z.unknown());
const Scalar = z.union([z.number(), z.string()]);
const Metric = z.number().nullish();
const Reasons = z.record(z.string(), z.unknown()).nullish();

export const MlParam = z.object({
  name: z.string(), default: Scalar.nullish(), minimum: z.number().nullish(), maximum: z.number().nullish(),
  choices: z.array(Scalar).nullish(),
  type: z.string().nullish(),           // JSON-schema type: "integer" | "number" | "string" (a float default can arrive as 1)
}).passthrough();

export const MlModel = z.object({
  model_id: z.string(), title: z.string(), kind: z.string(), describe: z.string(), params: z.array(MlParam), fixed: Rec.default({}),
}).passthrough();

/** One set of scores (accuracy, Brier, log loss, AUC). A null score has its reason under ``unavailable``. */
export const MlMetrics = z.object({
  n: Metric, up: Metric, up_rate: Metric, accuracy: Metric, brier: Metric, log_loss: Metric, auc: Metric, unavailable: Reasons,
}).passthrough();

export const MlComparison = z.object({
  accuracy_difference: Metric, brier_difference: Metric, log_loss_difference: Metric, auc_difference: Metric, brier_skill: Metric,
  unavailable: Reasons,
}).passthrough();

export const MlScore = z.object({
  model: MlMetrics.nullish(), baseline: MlMetrics.nullish(), comparison: MlComparison.nullish(),
}).passthrough();

/** T-042: one other dataset's research that scored sessions inside this dataset's holdout window. Recorded separately
 *  from holdout looks. `sessions === null` / `unknown` means the measurement could not be made; `upper_bound` means a
 *  contributing run had no completed result and its planned folds were counted instead. Absent keys stay unknown: a
 *  legacy record must never be read as a measured zero. */
export const MlResearchExposure = z.object({
  dataset_id: z.string(),
  sessions: z.number().nullish(),
  run_ids: z.array(z.string()).nullish(),
  tuning_ids: z.array(z.string()).nullish(),
  upper_bound: z.boolean().nullish(),
  unknown: z.boolean().nullish(),
}).passthrough();

export const MlDataset = z.object({
  dataset_id: z.string(), origin: z.string().nullish(), knowledge: z.string().nullish(), cutoff: z.string().nullish(),
  first_session: z.string().nullish(), data_end: z.string().nullish(), horizon: z.number(), holdout_fraction: z.number().nullish(),
  holdout_start: z.string().nullish(), built_at: z.string().nullish(),
  counts: Rec.default({}), exclusions: Rec.default({}),
  source: z.object({ observations: z.array(Rec).default([]) }).passthrough().nullish(),
  rows_sha256: z.string().nullish(), code_sha256: z.string().nullish(), artifact: z.string().nullish(),
  // holdout_looks is the compatibility key (the overlap-aware value in the current API). The T-042 split fields are
  // optional because the backend declares them nullable; absent = legacy/unmeasured, NOT a measured zero.
  holdout_looks: z.number().nullish(),
  holdout_looks_shared: z.number().nullish(),
  holdout_looks_own: z.number().nullish(),
  research_exposure: z.array(MlResearchExposure).nullish(),
  variations: z.number().nullish(),
}).passthrough();

export const MlRunRow = z.object({
  run_id: z.string(), dataset_id: z.string(), model_id: z.string(), params: Rec.default({}), folds: z.number(),
  holdout_examined: z.boolean(), status: z.string(), attempts: z.number(), started_at: z.string().nullish(),
  research: MlScore.nullish(),
}).passthrough();

export const MlTuningRow = z.object({
  tuning_id: z.string(), dataset_id: z.string().nullish(), model_id: z.string(), objective: z.string(), n_trials: z.number(),
  status: z.string(), selected_params: Rec.nullish(), created_at: z.string().nullish(),
}).passthrough();

export const MlWorkbench = z.object({
  pilot: z.string(), available: z.boolean(), refusal: z.string().nullable(),
  datasets: z.array(MlDataset), runs: z.array(MlRunRow), tunings: z.array(MlTuningRow).default([]),
  catalogue: z.array(MlModel), threshold: z.number(),
  feature_definitions: z.array(z.object({ id: z.string(), definition: z.string() })), limitations: z.array(z.string()),
});

export const MlFold = z.object({
  set: z.string(), fold: z.number(), test_start: z.string().nullish(), test_end: z.string().nullish(),
  test_first: z.string().nullish(), test_last: z.string().nullish(),
  train_rows: Metric, purged_rows: Metric, train_first: z.string().nullish(), train_last: z.string().nullish(),
  train_last_label_end: z.string().nullish(), train_last_label_known: z.string().nullish(), train_cutoff: z.string().nullish(),
  train_up_rate: Metric, test_rows: Metric, test_unscored_rows: Metric,
  skipped: z.string().nullish(),
  model: MlMetrics.nullish(), baseline: MlMetrics.nullish(), comparison: MlComparison.nullish(),
  diagnostics: Rec.nullish(),
}).passthrough();

export const MlRunResult = z.object({
  result_id: z.string().nullish(), status: z.string(), finished_at: z.string().nullish(),
  folds: z.array(MlFold).default([]),
  summary: z.object({
    folds_evaluated: Metric, folds_skipped: Metric, research: MlScore.nullish(), holdout: MlScore.nullish(),
  }).passthrough().nullish(),
  artifact: z.string().nullish(), artifact_sha256: z.string().nullish(), error: z.string().nullish(),
  warnings: z.array(z.string()).nullish(),   // T-042: plain-words look / overlap / exposure warnings for a holdout run
}).passthrough();

export const MlAttempt = z.object({
  attempt_id: z.string(), attempt: z.number(), started_at: z.string().nullish(), finished_at: z.string().nullish(),
  status: z.string(), error: z.string().nullish(),
}).passthrough();

export const MlRunDetail = z.object({
  run: z.object({
    run_id: z.string(), dataset_id: z.string(), model_id: z.string(), origin: z.string().nullish(), params: Rec.default({}),
    threshold: z.number().nullish(), min_train_rows: z.number().nullish(), features: z.array(z.string()).default([]),
    label: Rec.nullish(), rows_sha256: z.string().nullish(), folds: z.array(Rec).default([]), holdout: Rec.nullish(),
    implementation: z.record(z.string(), z.string()).nullish(),
  }).passthrough(),
  attempts: z.array(MlAttempt),
  status: z.string(),
  result: MlRunResult.nullable(),
  dataset: MlDataset.nullable(),            // carries dataset.research_exposure (T-042)
  artifact_check: z.string().nullish(),     // "OK", or why the stored predictions no longer match their hash
  holdout_looks: z.number().nullish(),      // compatibility: the overlap-aware shared value
  holdout_looks_shared: z.number().nullish(),   // overlap-aware: own + examined overlapping datasets' own looks
  holdout_looks_own: z.number().nullish(),      // this dataset only
  limitations: z.array(z.string()),
});

/** One tuning trial: a candidate's ordinary workbench run and its pooled research score on the declared objective. */
export const MlTrial = z.object({
  candidate_index: z.number(), params: Rec.default({}), run_id: z.string(), result_id: z.string().nullish(), status: z.string(),
  objective_value: Metric, folds_evaluated: Metric, unavailable_reason: z.string().nullish(),
}).passthrough();

export const MlTuningResult = z.object({
  result_id: z.string(), tuning_id: z.string(), number: z.number(), status: z.string(), finished_at: z.string().nullish(),
  trials: z.array(MlTrial), n_trials: z.number(),
  selected: z.object({ candidate_index: z.number(), params: Rec.default({}), run_id: z.string(), objective_value: Metric,
    comparison: MlComparison.nullish() }).passthrough().nullable(),
  selection_reason: z.string(), objective_range: Rec.nullish(),
  // The saved before/after are OWN counts; T-042 also returns them under these additive, explicitly named keys.
  holdout_looks_before: z.number().nullish(), holdout_looks_after: z.number().nullish(),
  holdout_looks_own_before: z.number().nullish(), holdout_looks_own_after: z.number().nullish(),
  notes: z.array(z.string()).nullish(),
  research_runs_on_dataset: Rec.nullish(), tunings_on_dataset: z.number().nullish(),
  overlapping_examined_holdouts: z.array(Rec).nullish(),
}).passthrough();

export const MlTuningDetail = z.object({
  tuning: z.object({
    tuning_id: z.string(), dataset_id: z.string(), model_id: z.string(), objective: z.string(), direction: z.string(),
    selection_rule: z.string(), grid: Rec.default({}), n_folds: z.number(), min_train_rows: z.number(),
  }).passthrough(),
  results: z.array(MlTuningResult), status: z.string(),
  holdout_looks: z.number().nullish(),             // compatibility: the overlap-aware shared value
  holdout_looks_shared: z.number().nullish(),
  holdout_looks_own: z.number().nullish(),
});

/** The write actions answer with the ids they made, which the plain action result does not carry. */
export const MlActionResult = ActionResult.extend({
  dataset_id: z.string().nullish(), run_id: z.string().nullish(), tuning_id: z.string().nullish(), status: z.string().nullish(),
});

export const CandidateActionResult = ActionResult.extend({ summary: z.record(z.string(), z.unknown()).nullish() });

/** The only keys the two ML write actions accept (the server rejects any other key). */
export interface MlBuildBody { horizon: number; holdout_fraction: number; data_end: string | null }
export interface MlRunBody {
  dataset_id: string; model_id: string; params: Record<string, number | string>; n_folds: number; min_train_rows: number;
  examine_holdout: boolean;
}
/** The only keys the tuning action accepts: a small grid of catalogue parameters (never the seed); no holdout choice. */
export interface MlTuneBody {
  dataset_id: string; model_id: string; grid: Record<string, (number | string)[]>; n_folds: number; min_train_rows: number;
  objective: "brier" | "log_loss" | "auc";
}

// ------------------------------------------------------------------------------------------------ quant workbench
// /api/v1/quant/*: engines described by their own specs, saved experiments and the one RESEARCH_ONLY run action.
export const QuantParam = z.object({
  name: z.string(), kind: z.string(), default: z.unknown().nullish(), help: z.string().default(""),
  min: z.number().nullish(), max: z.number().nullish(), choices: z.array(z.unknown()).default([]),
}).passthrough();

/** The rest of the method contract (DR-014), as ``EngineSpec.describe`` sends it. All of it is optional on the server so
 *  an engine written before the contract stays valid; the defaults here are the server's own defaults. */
export const QuantEngine = z.object({
  name: z.string(), version: z.string(), title: z.string(), summary: z.string(), panel_kinds: z.array(z.string()),
  params: z.array(QuantParam), uses_costs: z.boolean(), limitations: z.array(z.string()),
  capability: z.record(z.string(), z.string()), min_assets: z.number().default(1), available_panels: z.array(z.string()),
  family: z.string().default("core"), purpose: z.string().default(""), inputs: z.array(z.string()).default([]),
  timing: z.string().default(""), produces: z.array(z.string()).default([]),
  requires: z.array(z.string()).default([]), optional_requires: z.array(z.string()).default([]),
  comparable: z.array(z.string()).default([]), evidence: z.string().default("IMPLEMENTED"),
}).passthrough();

export const QuantEngines = z.object({
  engines: z.array(QuantEngine), available_panels: z.array(z.string()),
  cost_fields: z.array(z.object({ name: z.string(), default: z.unknown().nullish(), help: z.string().default("") })),
  capability_columns: z.array(z.string()),
  /** Declared engines whose module failed to import, so the method cannot run in this installation. A non-empty list
   *  means the catalogue on screen is incomplete; the lab never shows a silently shorter one. */
  unavailable: z.array(z.object({ module: z.string(), engine: z.string(), error: z.string() })).default([]),
});

export const QuantExperimentRow = z.object({
  experiment_id: z.string(), engine: z.string(), origin: z.string(), label: z.string(), status: z.string(),
  created_at_utc: z.string(), error: z.string().nullish(),
  summary: z.array(z.object({ key: z.string(), value: z.unknown().nullish() })),
});
export const QuantExperimentList = z.object({ experiments: z.array(QuantExperimentRow) });

export const QuantContent = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("table"), columns: z.array(z.string()), rows: z.array(z.array(z.unknown())),
    rows_total: z.number(), truncated: z.boolean() }),
  z.object({ kind: z.literal("json"), value: z.unknown().nullish() }),
]);

export const QuantExperimentDetail = z.object({
  experiment: z.object({
    experiment_id: z.string(), engine: z.string(), engine_version: z.string(), origin: z.string(), label: z.string(),
    status: z.string(), error: z.string().nullish(), seed: z.number().nullish(), created_at_utc: z.string(),
    summary: z.record(z.string(), z.unknown()), params: z.record(z.string(), z.unknown()),
    costs: z.record(z.string(), z.unknown()).nullish(), limitations: z.array(z.string()),
    capability: z.record(z.string(), z.string()),
  }).passthrough(),
  contents: z.record(z.string(), QuantContent),
});

export const QuantCompare = z.object({
  experiments: z.array(z.object({ experiment_id: z.string(), engine: z.string(), origin: z.string(), label: z.string(),
    status: z.string() }).passthrough()),
  same_engine: z.boolean(), same_panel: z.boolean(), metrics: z.record(z.string(), z.record(z.string(), z.unknown())),
});

export const QuantRunResult = ActionResult.extend({
  experiment_id: z.string().nullish(), status: z.string().nullish(), new: z.boolean().nullish(), error: z.string().nullish(),
});

/** The only keys quant-run accepts (the server rejects any other key). */
export interface QuantRunBody {
  engine: string; panel: Record<string, unknown>; params: Record<string, unknown>; seed: number | null;
  costs: Record<string, number | string> | null; confirm: "RESEARCH_ONLY";
}

// ------------------------------------------------------------------------ quant presets and studies (DR-014)
// A *preset* is a saved, named selection (data, methods, parameters, seeds, costs); a *study* is the record of running
// one, plus the joint report. Mirrors ``QuantPreset``/``QuantStudy``/``joint_report`` in src/egxlab/quant/study.py.
// Everything shown on the study screen comes from these payloads: the browser never derives an agreement, a score or a
// combined number of its own.

export const QuantPresetMember = z.object({
  engine: z.string(), label: z.string().default(""), params: z.record(z.string(), z.unknown()).default({}),
  seed: z.number().nullish(),
}).passthrough();

export const QuantPresetRow = z.object({
  preset_id: z.string(), name: z.string(), description: z.string().default(""), created_at_utc: z.string(),
  panel: z.record(z.string(), z.unknown()).default({}), costs: z.record(z.string(), z.unknown()).nullish(),
  seed: z.number().nullish(), members: z.array(QuantPresetMember).default([]),
  feeds: z.array(z.record(z.string(), z.unknown())).default([]),
}).passthrough();

export const QuantPresetList = z.object({ presets: z.array(QuantPresetRow) });

export const QuantPresetSaved = ActionResult.extend({
  preset_id: z.string().nullish(), new: z.boolean().nullish(),
});

/** ``panel.origin`` is one origin string when every member shared it, and a list when they did not. */
export const QuantJointPanel = z.object({
  digests: z.array(z.string()).default([]),
  origin: z.union([z.string(), z.array(z.string())]).nullish(),
  consistent: z.boolean(),
  note: z.string().default(""),
}).passthrough();

export const QuantJointRun = z.object({
  member: z.number(), engine: z.string(), label: z.string().default(""), title: z.string().default(""),
  family: z.string().default(""), purpose: z.string().default(""), evidence: z.string().default(""),
  engine_version: z.string().nullish(), experiment_id: z.string().nullish(),
  summary: z.record(z.string(), z.unknown()).default({}),
}).passthrough();

/** A member that did NOT succeed. ``status`` is the reason it is not a result: REFUSED, FAILED or NOT_RUN. */
export const QuantJointNotRun = z.object({
  member: z.number(), engine: z.string(), label: z.string().default(""), status: z.string(),
  reason: z.string().nullish(), purpose: z.string().default(""), experiment_id: z.string().nullish(),
}).passthrough();

export const QuantComparisonValue = z.object({
  engine: z.string(), experiment_id: z.string().nullish(), value: z.number(),
}).passthrough();

export const QuantComparison = z.object({
  metric: z.string(), directional: z.boolean().default(false),
  values: z.array(QuantComparisonValue).default([]),
  min: z.number().nullish(), max: z.number().nullish(), spread: z.number().nullish(),
  relative_spread: z.number().nullish(),
  families: z.array(z.string()).default([]), alternatives: z.boolean().default(false),
  verdict: z.string(), note: z.string().default(""),
}).passthrough();

export const QuantDependency = z.object({
  from_member: z.number(), from_engine: z.string(), to_member: z.number(), to_engine: z.string(),
  port: z.string(), declared: z.boolean().default(false), satisfied: z.boolean(),
}).passthrough();

export const QuantCorrelated = z.object({
  engines: z.array(z.string()).default([]), reason: z.string(),
}).passthrough();

export const QuantJoint = z.object({
  version: z.string().default(""),
  preset_id: z.string().nullish(), name: z.string().nullish(),
  panel: QuantJointPanel,
  shared_assumptions: z.object({
    costs: z.record(z.string(), z.unknown()).nullish(), preset_seed: z.number().nullish(),
    note: z.string().default(""),
  }).passthrough().nullish(),
  methods_run: z.array(QuantJointRun).default([]),
  methods_not_run: z.array(QuantJointNotRun).default([]),
  output_dependencies: z.array(QuantDependency).default([]),
  comparisons: z.array(QuantComparison).default([]),
  correlated_evidence: z.array(QuantCorrelated).default([]),
  evidence_states: z.record(z.string(), z.number()).default({}),
  supported_conclusions: z.array(z.string()).default([]),
  unanswered_questions: z.array(z.string()).default([]),
  rules: z.array(z.string()).default([]),
}).passthrough();

export const QuantStudyMember = z.object({
  engine: z.string(), label: z.string().default(""), status: z.string(),
  experiment_id: z.string().nullish(), error: z.string().nullish(),
  params: z.record(z.string(), z.unknown()).default({}), seed: z.number().nullish(),
}).passthrough();

export const QuantStudyRow = z.object({
  study_id: z.string(), preset_id: z.string().nullish(), name: z.string(), created_at_utc: z.string(),
  n_run: z.number().default(0), n_not_run: z.number().default(0), panel_consistent: z.boolean().nullish(),
  members: z.array(z.object({ engine: z.string(), status: z.string(), experiment_id: z.string().nullish() })
    .passthrough()).default([]),
}).passthrough();

export const QuantStudyList = z.object({ studies: z.array(QuantStudyRow) });

export const QuantStudyDetail = z.object({
  study: z.object({
    study_id: z.string(), version: z.string().default(""), preset_id: z.string().nullish(), name: z.string(),
    panel: z.record(z.string(), z.unknown()).nullish(), members: z.array(QuantStudyMember).default([]),
    joint: QuantJoint, created_at_utc: z.string(), code_revision: z.string().default("unknown"),
  }).passthrough(),
});

export const QuantStudyRun = ActionResult.extend({
  study_id: z.string().nullish(), new: z.boolean().nullish(),
  members: z.array(z.object({
    engine: z.string(), label: z.string().default(""), status: z.string(),
    experiment_id: z.string().nullish(), error: z.string().nullish(),
  }).passthrough()).default([]),
});

/** The only keys quant-preset-save accepts. ``feeds`` may be empty: the server infers every edge a ``produces`` port
 *  implies for a ``requires`` port and records whether it was declared or inferred. */
export interface QuantPresetBody {
  name: string; description: string; panel: Record<string, unknown>;
  members: { engine: string; params: Record<string, unknown>; seed: number | null }[];
  feeds: { from: number; to: number; port: string }[];
  costs: Record<string, number> | null; seed: number | null; confirm: "RESEARCH_ONLY";
}

/** The only keys quant-study-run accepts: a saved preset, and the confirm literal. */
export interface QuantStudyBody { preset_id: string; confirm: "RESEARCH_ONLY" }

// --------------------------------------------------------------------------------- market data (collector + Mubasher)
// Descriptive records read from the market snapshot (context ``MARKET_DATA``). Mirrors ``Market*`` in
// src/egxlab/api/contracts.py. Every figure carries its own source, time and state, and a null stays null: nothing here is
// admitted to a report, a forecast, a portfolio value, a backtest or a recommendation. A display label (``display_labels``)
// is never the same field as ``admission.research_admission``; both are kept apart below.

/** The state of the DATA a component produced — never the exit code of the step that produced it. */
export const MarketComponentState = z.enum(["OK", "PARTIAL", "STALE", "FAILED", "BLOCKED", "UNAVAILABLE"]);

export const MarketCoverage = z.object({
  advertised: z.number().nullable().default(null), returned: z.number().nullable().default(null),
  accepted: z.number().nullable().default(null), rejected: z.number().nullable().default(null),
  rejected_reasons: z.record(z.string(), z.number()).default({}),
});

/** One collection component: what it last succeeded at, what it last attempted, and what is wrong with the data. */
export const MarketComponent = z.object({
  component: z.string(), label: z.string(), state: MarketComponentState,
  latest_success: z.record(z.string(), z.unknown()).nullable().default(null),
  latest_attempt: z.record(z.string(), z.unknown()).nullable().default(null),
  freshness_days: z.number().nullable().default(null),
  coverage: MarketCoverage.nullable().default(null),
  recovered: z.record(z.string(), z.unknown()).nullable().default(null),
  errors: z.array(z.object({ code: z.string(), text: z.string(), action: z.string().nullable().default(null) })).default([]),
  notes: z.array(z.string()).default([]),
});

export const MarketCounts = z.object({
  securities: z.number(), equities: z.number(), non_equity_instruments: z.number(), with_quote: z.number(),
  with_history: z.number(), with_financials: z.number(), needing_review: z.number(),
});

/** T-071. The served snapshot's state, from recorded clocks and the build's verdict only. Never a calendar claim:
 *  calendar_verified is false and the note says the EGX calendar is UNVERIFIED. A partial's reasons are verbatim. */
export const MarketDataStatus = z.object({
  state: z.enum(["MISSING", "STALE", "PARTIAL", "RECENT", "UNKNOWN"]),
  as_of_utc: z.string().nullable().default(null), age_days: z.number().nullable().default(null),
  basis: z.string(), reasons: z.array(z.string()).default([]),
  calendar_verified: z.boolean().default(false),
  calendar_note: z.string().default("The EGX trading calendar is UNVERIFIED. No state here asserts that a recorded "
    + "date was a trading session, that a session was missed, or that a quote is calendar-fresh."),
});

/** ``available: false`` is a state of the world (no snapshot built yet), not an error page.
 *  ``outcome`` used to be absent here, so zod silently stripped the build's PARTIAL verdict and its reasons; both it
 *  and ``data_status`` must reach the page. */
const OfficialNoticeFeed = z.object({
  sources: z.array(z.object({
    publisher: z.enum(["EGX", "FRA"]), index_url: z.string().startsWith("https://"),
    state: z.enum(["READ", "PARTIAL", "REFUSED", "FAILED", "MISSING", "STALE"]),
    checked_at: z.string().nullable(), last_notice_check: z.string().nullable(), detail: z.string(),
  })),
  notices: z.array(z.object({
    publisher: z.enum(["EGX", "FRA"]), notice_id: z.string(), title: z.string(),
    kind: z.enum(["CLOSURE", "REOPENING", "MARKET_HALT", "SUSPENSION", "RESUMPTION", "HOURS_CHANGE", "RULE_CHANGE"]),
    source_url: z.string().startsWith("https://"), isin: z.string().nullable(),
    published_on: z.string().nullable(), effective_on: z.string().nullable(),
    effective_at: z.string().nullable(), ends_at: z.string().nullable(),
    checked_at: z.string(), recorded_at: z.string(), revision: z.number().int().positive(), replaces: z.string().nullable(),
  })),
  unreadable_batches: z.number().int().nonnegative(),
  conflicting_notices: z.number().int().nonnegative(),
});
export type TOfficialNoticeFeed = z.infer<typeof OfficialNoticeFeed>;

export const MarketStatus = z.object({
  official_notices: OfficialNoticeFeed.nullable().default(null),
  available: z.boolean(), reason: z.string().nullable().default(null),
  built_at_utc: z.string().nullable().default(null), published_at_utc: z.string().nullable().default(null),
  snapshot_file: z.string().nullable().default(null),
  outcome: z.record(z.string(), z.unknown()).nullable().default(null),
  data_status: MarketDataStatus.nullable().default(null),
  collection: z.array(MarketComponent).default([]), counts: MarketCounts.nullable().default(null),
  notes: z.array(z.string()).default([]),
});

export const MarketPulse = z.object({
  snapshot_file: z.string().nullable(), observed_date: day.nullable(), previous_observed_date: day.nullable(),
  equities: z.number().int().nonnegative(), with_history: z.number().int().nonnegative(),
  breadth_coverage: z.number().int().nonnegative(), advancing: z.number().int().nonnegative(),
  declining: z.number().int().nonnegative(), unchanged: z.number().int().nonnegative(),
  volume_coverage: z.number().int().nonnegative(), baseline_count: z.number().int().positive(),
  volume_threshold: z.string(), unusual_count: z.number().int().nonnegative(),
  unusual: z.array(z.object({
    isin: z.string(), ticker: z.string(), volume: z.string(), median_volume: z.string(), multiple: z.string(),
  })),
});

export const MarketQuote = z.object({
  source: z.string(), price: Num, price_field: z.string(), session_label: day.nullable().default(null),
  session_label_state: z.string().default("MISSING"), write_time: z.string().nullable().default(null),
  collected_at_utc: z.string().nullable().default(null), age_days: z.number().nullable().default(null),
  session_label_lag_days: z.number().nullable().default(null),
  // FRESHNESS_UNKNOWN is an absence of a claim, not a bad value: the session label is never calendar-verified in this
  // builder, so recency cannot be established. STALE remains for a quote known to be old.
  state: z.enum(["FRESH", "STALE", "MISSING", "FRESHNESS_UNKNOWN"]).default("MISSING"),
  source_url: z.string().nullable().default(null), raw_sha256: z.string().nullable().default(null),
  capture: z.string().nullable().default(null),
});

export const MarketObservedNumber = z.object({
  value: Num, state: z.string().default("MISSING"), source: z.string().nullable().default(null),
});

export const MarketTradedValue = z.object({
  amount: Num, currency: z.string().nullable().default(null),
  kind: z.enum(["ACTUAL_REPORTED", "ESTIMATE", "UNKNOWN"]).default("UNKNOWN"),
  source: z.string().nullable().default(null), note: z.string().nullable().default(null),
});

export const MarketHistory = z.object({
  available: z.boolean(), source: z.string().nullable().default(null),
  first_session: day.nullable().default(null), last_session: day.nullable().default(null),
  n_rows: z.number().nullable().default(null), price_basis: z.string().nullable().default(null),
  quality: z.string().nullable().default(null), series_id: z.string().nullable().default(null),
  notes: z.array(z.string()).default([]),
});

export const MarketFinancialRecord = z.object({
  section: z.string(), label: z.string(), value: Num, value_raw: Num,
});

/** A statement: period, currency, units and scope each carry the basis they were established on. */
export const MarketFinancialSummary = z.object({
  issuer: z.string(), period_label_source: z.string(), period_kind: z.string(), period_kind_basis: z.string(),
  fiscal_year: z.number().nullable().default(null), currency_label_source: z.string().nullable().default(null),
  currency: z.string().nullable().default(null), units: z.string(), units_basis: z.string(),
  units_evidence: z.record(z.string(), z.unknown()).nullable().default(null),
  scope: z.string(), scope_basis: z.string(), records: z.array(MarketFinancialRecord).default([]),
  document_urls: z.array(z.string()).default([]), collected_at_utc: z.string().nullable().default(null),
  state: z.string(), state_reason: z.string().nullable().default(null),
});

export const MarketAnnouncement = z.object({
  published_at: day.nullable().default(null), published_at_basis: z.string().default("UNKNOWN"), title: z.string(),
  url: z.string().nullable().default(null), source: z.string(), issuer_hint: z.string().nullable().default(null),
  classification: z.string(), verified: z.boolean().default(false), raw_sha256: z.string().nullable().default(null),
});

/** One corporate action. A date the source does not state stays null and is shown as "not stated", never inferred. */
export const MarketCorporateAction = z.object({
  kind: z.enum(["DIVIDEND", "BONUS", "SPLIT", "REVERSE_SPLIT", "RIGHTS", "UNKNOWN"]),
  announced_at: day.nullable().default(null), ex_date: day.nullable().default(null),
  record_date: day.nullable().default(null), payment_date: day.nullable().default(null),
  entitlement: z.string().nullable().default(null),
  ratio: z.union([z.string(), z.number()]).nullable().default(null), amount: Num,
  currency: z.string().nullable().default(null), source: z.string().nullable().default(null),
  url: z.string().nullable().default(null), state: z.string().default("PROPOSED"), note: z.string().nullable().default(null),
});

export const MarketSourceRef = z.object({
  source: z.string(), kind: z.string(), url: z.string().nullable().default(null),
  raw_sha256: z.string().nullable().default(null), fetched_at_utc: z.string().nullable().default(null),
  verification: z.string().nullable().default(null),
});

export const MarketStates = z.object({
  missing: z.array(z.string()).default([]), stale: z.array(z.string()).default([]),
  conflicts: z.array(z.string()).default([]), quarantined: z.array(z.string()).default([]),
  failed: z.array(z.string()).default([]),
});

export const MarketFeedFailure = z.object({
  component: z.string(),
  label: z.string(),
  state: MarketComponentState,
  code: z.string().nullable().default(null),
  reason: z.string(),
  attempt_date: day.nullable().default(null),
  last_success_date: day.nullable().default(null),
  last_success_collected_at_utc: z.string().nullable().default(null),
});

export const MarketDateConflict = z.object({
  quote_source: z.string(),
  quote_price: Num.default(null),
  quote_session_label: day,
  quote_session_label_state: z.string(),
  history_source: z.string(),
  history_last_session: day,
  history_last_close: Num.default(null),
  history_close_on_quote_date: Num.default(null),
  note: z.string(),
});

export const MarketPriceStatus = z.object({
  snapshot_built_at_utc: z.string().nullable().default(null),
  quote_feed_component: z.string().nullable().default(null),
  quote_feed_failure: MarketFeedFailure.nullable().default(null),
  history_feed_component: z.string().nullable().default(null),
  history_feed_failure: MarketFeedFailure.nullable().default(null),
  history_lag_behind_quote_days: z.number().nullable().default(null),
  date_conflict: MarketDateConflict.nullable().default(null),
  absence_reason: z.enum(["CAPTURE_FAILED", "STALE_HISTORY", "NO_TRADES", "SUSPENDED", "UNRESOLVED"]).nullable().default(null),
  absence_reason_note: z.string().nullable().default(null),
});

/** The whole record for one security. ``derived`` is kept loose so a figure the screen does not know is not lost. */
export const MarketSecurityCard = z.object({
  isin: z.string(), name_en: z.string().nullable().default(null), name_ar: z.string().nullable().default(null),
  instrument_type: z.string(), instrument_type_basis: z.string().default("UNRESOLVED"),
  currency: z.string().nullable().default(null),
  provider_tickers: z.record(z.string(), z.string().nullable()).default({}),
  display_labels: z.array(z.string()).default([]), admission: z.record(z.string(), z.unknown()).default({}),
  latest_quote: MarketQuote.nullable().default(null), volume: MarketObservedNumber.nullable().default(null),
  traded_value: MarketTradedValue.nullable().default(null), trade_count: MarketObservedNumber.nullable().default(null),
  derived: z.record(z.string(), z.unknown()).default({}), history: MarketHistory.nullable().default(null),
  financials: z.array(MarketFinancialSummary).default([]), announcements: z.array(MarketAnnouncement).default([]),
  corporate_actions: z.array(MarketCorporateAction).default([]), sources: z.array(MarketSourceRef).default([]),
  states: MarketStates.default({ missing: [], stale: [], conflicts: [], quarantined: [], failed: [] }),
  warnings: z.array(z.string()).default([]),
  price_status: MarketPriceStatus.nullable().default(null),
});

export const MarketSecurityRow = z.object({
  isin: z.string(), name_en: z.string().nullable().default(null), ticker: z.string().nullable().default(null),
  instrument_type: z.string(), currency: z.string().nullable().default(null),
  display_labels: z.array(z.string()).default([]), last_price: Num.default(null), session_label: day.nullable().default(null),
  age_days: z.number().nullable().default(null), volume: Num.default(null), traded_value: Num.default(null),
  traded_value_kind: z.string().nullable().default(null), history_available: z.boolean().default(false),
  states_count: z.number().default(0),
});

/** ``available: false`` is a state of the world (no snapshot built yet), not an error page. */
export const MarketSecurityList = z.object({
  total: z.number().nullish(), returned: z.number().nullish(), available: z.boolean().nullish(),
  reason: z.string().nullish(), rows: z.array(MarketSecurityRow).default([]),
});

/** One dated close. Closing prices only: the source admits no open, high or low, so no candle is drawn. */
export const MarketHistoryPoint = z.object({
  session: day, close: Num, volume: Num.default(null),
});

/** The dated series behind one security's ``history`` block. A 404 means no history was built for this security. */
export const MarketHistorySeries = z.object({
  isin: z.string(), source: z.string(), price_basis: z.string().default("UNKNOWN"),
  built_at_utc: z.string().nullable().default(null), points: z.array(MarketHistoryPoint).default([]),
  note: z.string().nullable().default(null),
});

export const ScorecardCostOut = z.object({
  round_trip_bps: Num,
  basis: z.string(),
  profile_id: z.string().nullable().default(null),
  profile_version: z.string().nullable().default(null),
});

export const ScorecardEntryOut = z.object({
  security_id: z.string(),
  direction: z.enum(["LONG", "FLAT", "ABSTAIN"]),
  status: z.enum(["PENDING", "MATURED", "ABSTAINED", "UNAVAILABLE"]),
  reason: z.string().nullable().default(null),
  abstain_reason: z.string().nullable().default(null),
  input_bar_version: z.number().nullable().default(null),
  input_recorded_at: z.string().nullable().default(null),
  entry_bar_version: z.number().nullable().default(null),
  exit_bar_version: z.number().nullable().default(null),
  gross_return: Num.default(null),
  net_return: Num.default(null),
  forward_status: z.string().nullable().default(null),
  forward_reasons: z.array(z.string()).default([]),
  forward_version: z.string().nullable().default(null),
  bar_origins: z.array(z.string()).default([]),
  bars_verified: z.boolean().default(false),
});

export const ScorecardItemOut = z.object({
  contract_version: z.string(),
  selection_id: z.string(),
  scorecard_id: z.string(),
  revision: z.number(),
  supersedes: z.string().nullable().default(null),
  correction_reason: z.string().nullable().default(null),
  superseded_by: z.string().nullable().default(null),
  origin: z.string(),
  process_frozen_at: z.string(),
  issued_at: z.string(),
  anchor_session: day,
  horizon_sessions: z.number(),
  model_id: z.string(),
  model_config_hash: z.string(),
  engine_version: z.string(),
  baseline_model_id: z.string(),
  cost: ScorecardCostOut,
  as_of: z.string(),
  entry_session: day,
  exit_session: day,
  matures_at: z.string(),
  counts: z.record(z.string(), z.number()),
  mean_net_return: Num.default(null),
  baseline_mean_net_return: Num.default(null),
  evidence_class: z.string(),
  evidence_reasons: z.array(z.string()).default([]),
  historical_evaluation: z.string(),
  limitations: z.array(z.string()).default([]),
  entries: z.array(ScorecardEntryOut).default([]),
  baseline_entries: z.array(ScorecardEntryOut).default([]),
});

export const ScorecardsOut = z.object({
  scorecards: z.array(ScorecardItemOut).default([]),
  excluded_other_origin: z.number(),
  as_of: z.string(),
  calendar_verification: z.string(),
  notes: z.array(z.string()).default([]),
});

export type TScorecardCostOut = z.infer<typeof ScorecardCostOut>;
export type TScorecardEntryOut = z.infer<typeof ScorecardEntryOut>;
export type TScorecardItemOut = z.infer<typeof ScorecardItemOut>;
export type TScorecardsOut = z.infer<typeof ScorecardsOut>;

export type TMarketStatus = z.infer<typeof MarketStatus>;
export type TMarketDataStatus = z.infer<typeof MarketDataStatus>;
export type TMarketComponent = z.infer<typeof MarketComponent>;
export type TMarketCounts = z.infer<typeof MarketCounts>;
export type TMarketSecurityList = z.infer<typeof MarketSecurityList>;
export type TMarketSecurityRow = z.infer<typeof MarketSecurityRow>;
export type TMarketSecurityCard = z.infer<typeof MarketSecurityCard>;
export type TMarketHistorySeries = z.infer<typeof MarketHistorySeries>;
export type TMarketFinancialSummary = z.infer<typeof MarketFinancialSummary>;
export type TMarketCorporateAction = z.infer<typeof MarketCorporateAction>;
export type TMarketAnnouncement = z.infer<typeof MarketAnnouncement>;
export type TMarketStates = z.infer<typeof MarketStates>;

export type TMeta = z.infer<typeof Meta>;
export type TPlain = z.infer<typeof Plain>;
export type TReportRef = z.infer<typeof ReportRef>;
export type TCardBrief = z.infer<typeof CardBrief>;
export type TOverview = z.infer<typeof Overview>;
export type TSecurityDetail = z.infer<typeof SecurityDetail>;
export type THorizon = z.infer<typeof HorizonForecast>;
export type TPriceHistory = z.infer<typeof PriceHistory>;
export type TPortfolio = z.infer<typeof Portfolio>;
export type TLedger = z.infer<typeof Ledger>;
export type TResearch = z.infer<typeof Research>;
export type TSavedQuestionRow = z.infer<typeof SavedQuestionRow>;
export type TSavedQuestionRefRow = z.infer<typeof SavedQuestionRefRow>;
export type TSystem = z.infer<typeof System>;
export type TFreshness = z.infer<typeof Freshness>;
export type TActionResult = z.infer<typeof ActionResult>;
export type TNum = z.infer<typeof Num>;

export const NumericFactProposalOut = z.object({
  fact_id: z.string(),
  issuer_id: z.string(),
  security_id: z.string(),
  metric_name: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  fiscal_period_label: z.string(),
  reporting_basis: z.enum(["CONSOLIDATED", "STANDALONE"]),
  currency: z.string(),
  unit_multiplier: z.number(),
  raw_numeric_value: z.number(),
  sign: z.union([z.literal(-1), z.literal(0), z.literal(1)]),
  extraction_method: z.string(),
  document_id: z.string(),
  document_revision: z.number(),
  page_number: z.number(),
  table_or_section_id: z.string(),
  row_label: z.string(),
  column_label: z.string(),
  raw_cell_text: z.string(),
  release_ts: z.string().nullable(),
  source_release_date: day.nullable().optional(),
  observed_ts: z.string(),
  source_url: z.string().nullable().optional(),
  document_sha256: z.string().nullable().optional(),
  revision_number: z.number(),
  supersedes_fact_id: z.string().nullable(),
  status: z.enum(["CANDIDATE", "CONFIRMED", "REJECTED"]),
  reasons: z.array(z.string()),
  origin: z.string(),
  recorded_at: z.string(),
  benchmark_raw_cell_text: z.string(),
  benchmark_expected_signed_value: z.number(),
  second_checker_id: z.string().nullable(),
});

export const ConfirmedNumericFactOut = z.object({
  fact_id: z.string(),
  issuer_id: z.string(),
  security_id: z.string(),
  metric_name: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  fiscal_period_label: z.string(),
  reporting_basis: z.enum(["CONSOLIDATED", "STANDALONE"]),
  currency: z.string(),
  unit_multiplier: z.number(),
  raw_numeric_value: z.number(),
  sign: z.union([z.literal(-1), z.literal(0), z.literal(1)]),
  signed_value: z.number(),
  scaled_value: z.number(),
  extraction_method: z.string(),
  document_id: z.string(),
  document_revision: z.number(),
  page_number: z.number(),
  table_or_section_id: z.string(),
  row_label: z.string(),
  column_label: z.string(),
  raw_cell_text: z.string(),
  release_ts: z.string().nullable(),
  source_release_date: day.nullable().optional(),
  observed_ts: z.string(),
  verified_at: z.string().nullable().optional(),
  source_url: z.string().nullable().optional(),
  document_sha256: z.string().nullable().optional(),
  revision_number: z.number(),
  supersedes_fact_id: z.string().nullable(),
  second_checker_id: z.string().nullable(),
  evidence_sha256: z.string(),
  origin: z.string(),
  recorded_at: z.string(),
});

export const NumericDecisionEventOut = z.object({
  event_id: z.string(),
  fact_id: z.string(),
  security_id: z.string(),
  origin: z.string(),
  recorded_at: z.string(),
  status: z.enum(["CANDIDATE", "CONFIRMED", "REJECTED"]),
  reasons: z.array(z.string()),
  checker_id: z.string().nullable(),
});

export const NumericFactsOut = z.object({
  as_of: z.string().nullable(),
  excluded_other_origin: z.number(),
  notes: z.array(z.string()),
  confirmed: z.array(ConfirmedNumericFactOut),
  proposals: z.array(NumericFactProposalOut),
  events: z.array(NumericDecisionEventOut),
});

export type TNumericFactProposalOut = z.infer<typeof NumericFactProposalOut>;
export type TConfirmedNumericFactOut = z.infer<typeof ConfirmedNumericFactOut>;
export type TNumericDecisionEventOut = z.infer<typeof NumericDecisionEventOut>;
export type TNumericFactsOut = z.infer<typeof NumericFactsOut>;

export interface NumericFactVerifyBody {
  fact_id: string;
  checker_id: string;
  verified_value: number;
  verified_currency: string;
  verified_unit_multiplier: number;
  verified_sign: -1 | 0 | 1;
  verified_period_end: string;
  verified_reporting_basis: "CONSOLIDATED" | "STANDALONE";
  confirmed: boolean;
}

// T-112: collection catch-up (src/egxlab/api/contracts.py, CollectionCatchUp)
export const CollectionRun = z.object({
  session_date: day.nullable().default(null), collected_at_utc: z.string().nullable().default(null), capture: z.string(),
  status: z.enum(["succeeded", "failed"]).nullable().default(null), error: z.string().nullable().default(null),
});
export const MissedSession = z.object({
  session_date: day, attempted: z.boolean().default(false), closing_snapshot: z.literal("NOT_RECOVERABLE"), history_securities: z.number(),
  universe: z.number().nullable().default(null), history_state: z.enum(["PENDING", "PARTIAL"]),
});
export const CollectionCatchUp = z.object({
  state: z.enum(["UNAVAILABLE", "UP_TO_DATE", "PENDING"]), reason: z.string().nullable().default(null),
  today: day, today_session: z.boolean(), today_collected: z.boolean(), lookback_days: z.number(),
  last_success: CollectionRun.nullable().default(null), last_attempt: CollectionRun.nullable().default(null),
  missed_sessions: z.array(MissedSession).default([]), beyond_calendar_dates: z.array(day).default([]),
  calendar_covers_through: day.nullable().default(null), calendar_verification: z.string().nullable().default(null),
  problems: z.array(z.record(z.string(), z.string())).default([]), notes: z.array(z.string()).default([]),
});
export type TCollectionCatchUp = z.infer<typeof CollectionCatchUp>;

// T-132: research-only Egypt macro, tagged disclosures, and bar reconciliation views (src/egxlab/api/enrichment_view.py)
export const MacroSeriesRow = z.object({
  source: z.string(),
  source_tier: z.string(),
  indicator: z.string(),
  indicator_name: z.string(),
  country_or_pair: z.string(),
  source_period: z.string(),
  value_decimal: z.string(),
  unit: z.string(),
  recorded_at_utc: z.string(),
  available_at_utc: z.string().nullable().default(null),
  raw_sha256: z.string(),
});
export const MacroOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  production_eligible: z.boolean().default(false),
  observation_count: z.number().default(0),
  latest_by_indicator: z.array(MacroSeriesRow).default([]),
});

export const TaggedDisclosureRow = z.object({
  code: z.number(),
  primary_tag: z.string(),
  tags: z.array(z.string()).default([]),
  source_time_label: z.string(),
  title_en: z.string(),
  title_ar: z.string(),
  recorded_at_utc: z.string().nullable().default(null),
  status: z.string().default("PROVISIONAL"),
  admits_financial_figures: z.boolean().default(false),
});
export const DisclosuresOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  admits_financial_figures: z.boolean().default(false),
  total_sightings: z.number().default(0),
  counts_by_primary_tag: z.record(z.string(), z.number()).default({}),
  samples: z.array(TaggedDisclosureRow).default([]),
});

export const ReconciliationConflictRow = z.object({
  session_date: z.string(),
  status: z.string(),
  primary_close: z.string().nullable().default(null),
  secondary_close: z.string().nullable().default(null),
  ratio: z.string().nullable().default(null),
});
export const ReconciliationStockRow = z.object({
  isin: z.string().default(""),
  symbol: z.string(),
  eodhd_symbol: z.string().default(""),
  official_bars: z.number().default(0),
  eodhd_bars: z.number().default(0),
  total_dates: z.number().default(0),
  counts: z.record(z.string(), z.number()).default({}),
  conflict_count: z.number().default(0),
  sample_conflicts: z.array(ReconciliationConflictRow).default([]),
  load_errors: z.array(z.string()).default([]),
});
export const ReconciliationOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  infers_exchange_closure: z.boolean().default(false),
  snapshot_file: z.string().nullable().default(null),
  stocks_compared: z.number().default(0),
  totals_by_status: z.record(z.string(), z.number()).default({}),
  stocks: z.array(ReconciliationStockRow).default([]),
});

export type TMacroSeriesRow = z.infer<typeof MacroSeriesRow>;
export type TMacroOverviewOut = z.infer<typeof MacroOverviewOut>;
export type TTaggedDisclosureRow = z.infer<typeof TaggedDisclosureRow>;
export type TDisclosuresOverviewOut = z.infer<typeof DisclosuresOverviewOut>;
export type TReconciliationConflictRow = z.infer<typeof ReconciliationConflictRow>;
export type TReconciliationStockRow = z.infer<typeof ReconciliationStockRow>;
export type TReconciliationOverviewOut = z.infer<typeof ReconciliationOverviewOut>;

export const CorporateActionEventRow = z.object({
  source: z.string(),
  section: z.string().nullable().default(null),
  event_date: z.string().nullable().default(null),
  status_label: z.string().nullable().default(null),
  event_type: z.string().nullable().default(null),
  action_type: z.string().nullable().default(null),
  ticker: z.string().nullable().default(null),
  amount_text: z.string().nullable().default(null),
  amount_decimal: z.string().nullable().default(null),
  currency: z.string().nullable().default(null),
  details: z.string().nullable().default(null),
  title_en: z.string().nullable().default(null),
  title_ar: z.string().nullable().default(null),
  coupon_number: z.number().nullable().default(null),
  code: z.number().nullable().default(null),
  egx_news_code: z.number().nullable().default(null),
  href: z.string().nullable().default(null),
  recorded_at_utc: z.string().nullable().default(null),
  content_sha256: z.string().nullable().default(null),
});

export const StockAnalysisDividendRow = z.object({
  ex_date: z.string().nullable().default(null),
  amount_raw: z.string().default(""),
  amount_decimal: z.string().nullable().default(null),
  currency: z.string().nullable().default(null),
  declared_date: z.string().nullable().default(null),
  record_date: z.string().nullable().default(null),
  pay_date: z.string().nullable().default(null),
});

export const StockAnalysisTickerDividends = z.object({
  ticker: z.string(),
  yield: z.string().nullable().default(null),
  annual: z.string().nullable().default(null),
  exdiv: z.string().nullable().default(null),
  frequency: z.string().nullable().default(null),
  payout_ratio: z.string().nullable().default(null),
  growth: z.string().nullable().default(null),
  history_count: z.number().default(0),
  history: z.array(StockAnalysisDividendRow).default([]),
});

export const CorporateActionsOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  production_eligible: z.boolean().default(false),
  admits_financial_figures: z.boolean().default(false),
  generated_at_utc: z.string().nullable().default(null),
  sources: z.record(z.string(), z.unknown()).default({}),
  upcoming_events: z.array(CorporateActionEventRow).default([]),
  past_events: z.array(CorporateActionEventRow).default([]),
  official_actions: z.array(CorporateActionEventRow).default([]),
  stockanalysis_summary: z.object({
    status: z.string().nullable().default(null),
    updated_at_utc: z.string().nullable().default(null),
    tickers_tracked: z.number().default(0),
    tickers_with_history: z.number().default(0),
    total_dividend_rows: z.number().default(0),
    dividends: z.array(StockAnalysisTickerDividends).default([]),
  }).passthrough().default({
    status: null,
    updated_at_utc: null,
    tickers_tracked: 0,
    tickers_with_history: 0,
    total_dividend_rows: 0,
    dividends: [],
  }),
  eodhd_splits: z.record(z.string(), z.unknown()).default({}),
});

export const FundamentalRow = z.object({
  symbol: z.string(),
  description: z.string().default(""),
  close: z.number().nullable().default(null),
  change_pct: z.number().nullable().default(null),
  volume: z.number().nullable().default(null),
  market_cap_basic: z.number().nullable().default(null),
  dividend_yield_recent: z.number().nullable().default(null),
  dps_annual_fy: z.number().nullable().default(null),
  earnings_release_date: z.string().nullable().default(null),
  earnings_release_next_date: z.string().nullable().default(null),
  price_earnings_ttm: z.number().nullable().default(null),
  price_book_fq: z.number().nullable().default(null),
  return_on_equity: z.number().nullable().default(null),
  shares_outstanding: z.number().nullable().default(null),
  sector: z.string().nullable().default(null),
  industry: z.string().nullable().default(null),
});

export const FundamentalsOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  production_eligible: z.boolean().default(false),
  admits_financial_figures: z.boolean().default(false),
  fetched_at_utc: z.string().nullable().default(null),
  row_count: z.number().default(0),
  filtered_count: z.number().default(0),
  rows: z.array(FundamentalRow).default([]),
});

export const AdmissionReadinessRow = z.object({
  symbol: z.string(),
  isin: z.string(),
  status: z.string(),
  reasons: z.array(z.string()).default([]),
  bar_count: z.number().default(0),
  official_bars: z.number().default(0),
  earliest_date: z.string().nullable().default(null),
  latest_date: z.string().nullable().default(null),
  cross_source_status: z.string().nullable().default(null),
  calendar_verified: z.boolean().default(false),
}).passthrough();

export const AdmissionReadinessOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  production_eligible: z.boolean().default(false),
  calendar_verified: z.boolean().default(false),
  canonical_admitted: z.boolean().default(false),
  generated_at_utc: z.string().nullable().default(null),
  snapshot_file: z.string().nullable().default(null),
  counts_by_status: z.record(z.string(), z.number()).default({}),
  securities: z.array(AdmissionReadinessRow).default([]),
});

export type TCorporateActionEventRow = z.infer<typeof CorporateActionEventRow>;
export type TStockAnalysisTickerDividends = z.infer<typeof StockAnalysisTickerDividends>;
export type TCorporateActionsOverviewOut = z.infer<typeof CorporateActionsOverviewOut>;
export type TFundamentalRow = z.infer<typeof FundamentalRow>;
export type TFundamentalsOverviewOut = z.infer<typeof FundamentalsOverviewOut>;
export type TAdmissionReadinessRow = z.infer<typeof AdmissionReadinessRow>;
export type TAdmissionReadinessOverviewOut = z.infer<typeof AdmissionReadinessOverviewOut>;

// --------------------------------------------------------------------------- T-134 Gemini Hydrogen agent
export const HydrogenToolSpec = z.object({
  name: z.string(),
  category: z.string(),
  description: z.string(),
  mutates_state: z.boolean().default(false),
  local_only: z.boolean().default(false),
});
export const HydrogenStatus = z.object({
  agent_name: z.string(),
  model: z.string(),
  mode: z.enum(["gemini", "local_command"]),
  gemini_configured: z.boolean(),
  key_source: z.string().nullable().default(null),
  app_mode: z.enum(["demo", "real"]),
  private_cloud_tools_enabled: z.boolean().default(false),
  tools: z.array(HydrogenToolSpec).default([]),
});
export const HydrogenToolTrace = z.object({
  tool: z.string(),
  arguments: z.record(z.string(), z.unknown()).default({}),
  ok: z.boolean(),
  summary: z.string().default(""),
  duration_ms: z.number().default(0),
});
export const HydrogenUIAction = z.object({
  kind: z.enum(["navigate", "set_theme", "refresh_ui"]),
  label: z.string(),
  params: z.record(z.string(), z.unknown()).default({}),
});
export const HydrogenChatOut = z.object({
  ok: z.boolean(),
  session_id: z.string(),
  model: z.string(),
  mode: z.enum(["gemini", "local_command"]),
  reply: z.string(),
  interaction_id: z.string().nullable().default(null),
  tool_traces: z.array(HydrogenToolTrace).default([]),
  ui_actions: z.array(HydrogenUIAction).default([]),
});
export const HydrogenResetOut = z.object({
  ok: z.boolean(),
  session_id: z.string(),
  message: z.string(),
});

export type THydrogenStatus = z.infer<typeof HydrogenStatus>;
export type THydrogenToolTrace = z.infer<typeof HydrogenToolTrace>;
export type THydrogenUIAction = z.infer<typeof HydrogenUIAction>;
export type THydrogenChatOut = z.infer<typeof HydrogenChatOut>;
export type THydrogenResetOut = z.infer<typeof HydrogenResetOut>;

// --------------------------------------------------------------------------- AER DuckDB Read-Only Integration
export const AerQuoteRow = z.object({
  ticker: z.string(),
  name: z.string(),
  sector: z.string().nullable().default(null),
  close: z.number().nullable().default(null),
  change_pct: z.number().nullable().default(null),
  volume: z.number().nullable().default(null),
  market_cap: z.number().nullable().default(null),
  pe_ttm: z.number().nullable().default(null),
  div_yield: z.number().nullable().default(null),
  updated_at: z.string().nullable().default(null),
  obsidian_uri: z.string(),
});

export const AerEventRow = z.object({
  event_id: z.string(),
  ticker: z.string(),
  company_name: z.string(),
  event_type: z.string(),
  event_date: z.string().nullable().default(null),
  amount_egp: z.string().nullable().default(null),
  notes: z.string().default(""),
  obsidian_uri: z.string(),
});

export const AerNewsRow = z.object({
  article_hash: z.string(),
  published_at: z.string().nullable().default(null),
  source: z.string(),
  ticker: z.string().nullable().default(null),
  headline: z.string(),
  sentiment: z.string(),
  is_material: z.boolean().default(false),
  takeaway: z.string().default(""),
  url: z.string().default(""),
  obsidian_uri: z.string().nullable().default(null),
});

export const AerHoldings = z.object({
  portfolio: z.array(z.string()).default([]),
  watchlist: z.array(z.string()).default([]),
  portfolio_source: z.string().default("aer_config"),
});

export const AerOverviewOut = z.object({
  status: z.string(),
  admission: z.string().default("RESEARCH_ONLY"),
  production_eligible: z.boolean().default(false),
  db_path: z.string().nullable().default(null),
  updated_at: z.string().nullable().default(null),
  vault_name: z.string().default("AER"),
  uri_scheme: z.string().default("obsidian"),
  holdings: AerHoldings.default({ portfolio: [], watchlist: [], portfolio_source: "aer_config" }),
  quotes: z.array(AerQuoteRow).default([]),
  events: z.array(AerEventRow).default([]),
  news: z.array(AerNewsRow).default([]),
});

export const AerSyncOut = z.object({
  ok: z.boolean(),
  message: z.string(),
  quotes: z.number().default(0),
  news: z.number().default(0),
  events: z.number().default(0),
});

export type TAerQuoteRow = z.infer<typeof AerQuoteRow>;
export type TAerEventRow = z.infer<typeof AerEventRow>;
export type TAerNewsRow = z.infer<typeof AerNewsRow>;
export type TAerHoldings = z.infer<typeof AerHoldings>;
export type TAerOverviewOut = z.infer<typeof AerOverviewOut>;
export type TAerSyncOut = z.infer<typeof AerSyncOut>;

// T-149 B18: the research lakehouse behind the terminal grids (read only, RESEARCH_ONLY).
export const LakehouseStatus = z.object({
  label: z.string(), home: z.string(), schema_version: z.string(),
  tables: z.array(z.object({ name: z.string(), rows: z.number() })), views: z.array(z.string()),
  snapshot_id: z.string().nullable(), snapshot_sha256: z.string().nullable(), knowledge_ts: z.string().nullable(),
  batches: z.number(),
  exclusions: z.array(z.object({ batch_id: z.string(), reason: z.string(), excluded_at: z.string() })),
  excluded_batches: z.array(z.object({ batch_id: z.string(), reason: z.string() })), ex_post_columns: z.array(z.string()),
  consensus_summary: z.object({
    rule_version: z.string().optional(), as_of: z.string().optional(),
    tiers: z.record(z.string(), z.object({ bars: z.number(), isins: z.number() })).optional(),
  }).passthrough().nullable(),
});
export type TLakehouseStatus = z.infer<typeof LakehouseStatus>;

export const LakehouseAlphaRow = z.object({
  isin: z.string(),
  ticker: z.string(),
  name: z.string(),
  last_bar_date: z.string(),
  sector: z.string().nullable().optional(),
  close: z.number(),
  pct_of_52w_high: z.number(),
  mom_12_1_pct: z.number(),
  vol_60d_ann_pct: z.number(),
  down_vol_ann_pct: z.number(),
  med_adv_egp_m: z.number(),
  market_cap_egp_b: z.number().nullable().optional(),
  pe_ttm: z.number().nullable().optional(),
  pb_fq: z.number().nullable().optional(),
  roe_pct: z.number().nullable().optional(),
  div_yield_pct: z.number().nullable().optional(),
  mf_score: z.number(),
  hdlv_score: z.number(),
  hrp_weight_pct: z.number(),
  insider_net_shares: z.number().nullable().optional(),
  sent_tilt: z.number().nullable().optional(),
  flags: z.array(z.string()).default([]),
  target_shares: z.number().default(0),
  actual_egp: z.number().default(0),
  est_fee_egp: z.number().default(0),
  held_in_aer: z.boolean().default(false),
  current_shares: z.number().default(0),
  delta_shares: z.number().default(0),
  action: z.string().default("TARGET"),
  trade_notional_egp: z.number().default(0),
  trade_fee_egp: z.number().default(0),
  upcoming_event: z.string().nullable().optional(),
  upcoming_event_date: z.string().nullable().optional(),
  material_news_count: z.number().default(0),
  latest_news_headline: z.string().nullable().optional(),
  latest_news_sentiment: z.string().nullable().optional(),
  debt_to_mcap_pct: z.number().nullable().optional(),
  cash_to_mcap_pct: z.number().nullable().optional(),
  shariah_proxy: z.string().default("UNKNOWN"),
  quality_score_4: z.number().nullable().optional(),
  avg_cost_egp: z.number().nullable().optional(),
  unrealized_pnl_egp: z.number().nullable().optional(),
  unrealized_pnl_pct: z.number().nullable().optional(),
  current_weight_pct: z.number().default(0),
  price_age_sessions: z.number().default(0),
  stale_blocked: z.boolean().default(false),
  liquidity_capped: z.boolean().default(false),
  cash_constrained: z.boolean().default(false),
});

export const LakehouseRegimePoint = z.object({
  date: z.string(),
  bm_index: z.number(),
  sma_10m: z.number().nullable().optional(),
  dist_pct: z.number().nullable().optional(),
  risk_on: z.boolean().nullable().optional(),
});

export const TrackerFill = z.object({
  tx_id: z.string().nullable().optional(),
  ts: z.string().default(""),
  ticker: z.string(),
  side: z.enum(["BUY", "SELL", "DEPOSIT", "WITHDRAWAL", "DIVIDEND", "SPLIT"]),
  shares: z.number().default(1),
  price: z.number(),
  fees: z.number().nullable().optional(),
  realized_pnl: z.number().nullable().optional(),
  cash_delta: z.number().nullable().optional(),
  fee_profile_id: z.string().nullable().optional(),
  note: z.string().default(""),
});

export const ScannerPortfolioOut = z.object({
  ok: z.boolean().default(true),
  message: z.string().default(""),
  positions: z.record(z.string(), z.number()).default({}),
  cash_egp: z.number().default(0),
  excluded_tickers: z.array(z.string()).default([]),
  avg_costs: z.record(z.string(), z.number()).default({}),
  realized_pnl_egp: z.number().default(0),
  total_fees_egp: z.number().default(0),
  dividends_received_egp: z.number().default(0),
  trades: z.array(TrackerFill).default([]),
  alert_drawdown_52w_pct: z.number().default(12),
  alert_stop_loss_pct: z.number().default(10),
  fee_profile_id: z.string().nullable().optional(),
  storage_path: z.string().nullable().optional(),
});

export const EodRefreshOut = z.object({
  ok: z.boolean(),
  message: z.string(),
  tv_rows: z.number().default(0),
  tv_eod_bars: z.number().default(0),
  snapshot_id: z.string().nullable().optional(),
  as_of_date: z.string().nullable().optional(),
  regime_note: z.string().nullable().optional(),
  elapsed_s: z.number().default(0),
});

export const BacktestMetricSet = z.object({
  cagr_pct: z.number(),
  ann_vol_pct: z.number(),
  sharpe: z.number(),
  max_dd_pct: z.number(),
  calmar: z.number(),
  total_return_pct: z.number(),
});

export const BacktestCurvePoint = z.object({
  date: z.string(),
  strat_nom: z.number(),
  bm_nom: z.number(),
  strat_real: z.number(),
  strat_usd: z.number(),
  bm_usd: z.number(),
  dd_usd_pct: z.number(),
  eq_weight: z.number(),
});

export const BacktestAnnualRow = z.object({
  year: z.number(),
  months: z.number(),
  strat_nom_pct: z.number(),
  bm_nom_pct: z.number(),
  strat_real_pct: z.number(),
  strat_usd_pct: z.number(),
  bm_usd_pct: z.number(),
  alpha_usd_pct: z.number(),
  pct_hedged: z.number(),
  real_complete: z.boolean().default(true),
  usd_complete: z.boolean().default(true),
});

export const LakehouseAlphaBacktest = z.object({
  label: z.string(),
  snapshot_id: z.string(),
  start_date: z.string(),
  end_date: z.string(),
  months: z.number(),
  sort: z.string(),
  top_n: z.number(),
  max_sector_pct: z.number(),
  shariah_only: z.boolean(),
  hedge_mode: z.string(),
  rt_cost_bps: z.number(),
  fee_profile_id: z.string().default("statutory_t1"),
  slippage_bps: z.number().default(0),
  max_adv_participation_pct: z.number().default(10),
  settlement_sessions: z.number().default(2),
  fill_basis: z.string().default("next_close"),
  total_fees_egp: z.number().default(0),
  unfilled_orders_count: z.number().default(0),
  liquidity_capped_orders_count: z.number().default(0),
  real_data_available: z.boolean().default(true),
  usd_data_available: z.boolean().default(true),
  gold_data_available: z.boolean().default(true),
  tbill_data_available: z.boolean().default(true),
  missing_cpi_months: z.number().default(0),
  missing_fx_months: z.number().default(0),
  missing_gold_months: z.number().default(0),
  missing_tbill_months: z.number().default(0),
  data_quality_warnings: z.array(z.string()).default([]),
  avg_monthly_turnover_pct: z.number(),
  pct_months_hedged: z.number(),
  nominal: BacktestMetricSet,
  real: BacktestMetricSet,
  usd: BacktestMetricSet,
  benchmark_usd: BacktestMetricSet,
  curve: z.array(BacktestCurvePoint),
  annual_returns: z.array(BacktestAnnualRow).default([]),
});

export const BriefOrderItem = z.object({
  ticker: z.string(),
  action: z.string(),
  delta_shares: z.number(),
  close: z.number(),
  trade_notional_egp: z.number(),
  hrp_weight_pct: z.number(),
  shariah_proxy: z.string(),
});

export const BriefPickItem = z.object({
  ticker: z.string(),
  sector: z.string().nullable().optional(),
  hrp_weight_pct: z.number(),
  close: z.number(),
  quality_score_4: z.number().nullable().optional(),
  upcoming_event: z.string().nullable().optional(),
});

export const DailyActionBrief = z.object({
  generated_at: z.string(),
  as_of_date: z.string(),
  snapshot_id: z.string(),
  regime_note: z.string(),
  regime_bm_sma_dist_pct: z.number().nullable().optional(),
  regime_breadth_126_pct: z.number().nullable().optional(),
  data_lag_sessions: z.number().default(0),
  newest_session: z.string().nullable().optional(),
  background_note: z.string().nullable().optional(),
  tracker_note: z.string().default(""),
  tracker_market_value_egp: z.number().default(0),
  tracker_unrealized_pnl_egp: z.number().default(0),
  risk_alerts: z.array(z.string()).default([]),
  rebalance_orders: z.array(BriefOrderItem).default([]),
  shariah_picks: z.array(BriefPickItem).default([]),
  markdown: z.string(),
  file_path: z.string().nullable().optional(),
});

export const TrackerAttributionRow = z.object({
  ticker: z.string(),
  shares: z.number(),
  avg_cost_egp: z.number().nullable().optional(),
  last_close: z.number().nullable().optional(),
  market_value_egp: z.number().default(0),
  unrealized_pnl_egp: z.number().default(0),
  unrealized_pnl_pct: z.number().nullable().optional(),
  realized_pnl_egp: z.number().default(0),
  fees_egp: z.number().default(0),
  total_pnl_egp: z.number().default(0),
  trades_count: z.number().default(0),
  weight_pct: z.number().default(0),
});

export const TrackerEquityPoint = z.object({
  date: z.string(),
  nav_egp: z.number(),
  cum_pnl_egp: z.number(),
  bm_indexed_egp: z.number().nullable().optional(),
});

export const TrackerPerformanceOut = z.object({
  as_of_date: z.string(),
  cash_egp: z.number().default(0),
  market_value_egp: z.number().default(0),
  total_equity_egp: z.number().default(0),
  unrealized_pnl_egp: z.number().default(0),
  realized_pnl_egp: z.number().default(0),
  total_pnl_egp: z.number().default(0),
  total_fees_egp: z.number().default(0),
  dividends_received_egp: z.number().default(0),
  net_contributions_egp: z.number().default(0),
  twrr_pct: z.number().nullable().optional(),
  performance_basis: z.enum(["ACTUAL_TRACKED", "HYPOTHETICAL_STATIC_HOLDINGS", "EMPTY"]).default("EMPTY"),
  inception_date: z.string().nullable().optional(),
  corporate_actions_applied: z.array(z.string()).default([]),
  methodology_note: z.string().default(""),
  trades_count: z.number().default(0),
  closed_trades_count: z.number().default(0),
  win_rate_pct: z.number().nullable().optional(),
  avg_win_egp: z.number().nullable().optional(),
  avg_loss_egp: z.number().nullable().optional(),
  rows: z.array(TrackerAttributionRow).default([]),
  equity_curve: z.array(TrackerEquityPoint).default([]),
  trades: z.array(TrackerFill).default([]),
});

export const LakehouseAlphaScanner = z.object({
  label: z.string(),
  snapshot_id: z.string(),
  snapshot_sha256: z.string(),
  as_of_date: z.string(),
  universe_count: z.number(),
  top_n: z.number(),
  sort: z.string(),
  min_adv_egp: z.number(),
  capital_egp: z.number().default(100_000),
  equity_budget_egp: z.number().default(100_000),
  tbill_hedge_egp: z.number().default(0),
  gold_hedge_egp: z.number().default(0),
  allocated_egp: z.number().default(0),
  residual_cash_egp: z.number().default(0),
  est_total_fees_egp: z.number().default(0),
  max_sector_pct: z.number().default(30),
  exclude_insider_sell: z.boolean().default(true),
  exclude_thin_adv: z.boolean().default(true),
  excluded_insider_count: z.number().default(0),
  excluded_thin_count: z.number().default(0),
  sector_weights: z.record(z.string(), z.number()).default({}),
  regime_bm_above_10m_sma: z.boolean().nullable().optional(),
  regime_bm_sma_dist_pct: z.number().nullable().optional(),
  regime_breadth_126_pct: z.number().nullable().optional(),
  regime_note: z.string(),
  insider_flagged_count: z.number(),
  thin_adv_count: z.number(),
  tv_matched_count: z.number(),
  mode: z.string().default("target"),
  min_trade_egp: z.number().default(1000),
  shariah_only: z.boolean().default(false),
  ledger_positions_count: z.number().default(0),
  ledger_equity_egp: z.number().default(0),
  ledger_cash_egp: z.number().default(0),
  ledger_note: z.string().nullable().optional(),
  rebalance_buy_egp: z.number().default(0),
  rebalance_sell_egp: z.number().default(0),
  rebalance_net_cash_egp: z.number().default(0),
  rebalance_fees_egp: z.number().default(0),
  rebalance_turnover_pct: z.number().default(0),
  upcoming_events_count: z.number().default(0),
  material_news_flagged_count: z.number().default(0),
  shariah_pass_count: z.number().default(0),
  excluded_tickers: z.array(z.string()).default([]),
  ledger_source: z.string().default("ledger"),
  regime_series: z.array(LakehouseRegimePoint).default([]),
  tracker_market_value_egp: z.number().default(0),
  tracker_unrealized_pnl_egp: z.number().default(0),
  tracker_realized_pnl_egp: z.number().default(0),
  tracker_fees_paid_egp: z.number().default(0),
  fee_profile_id: z.string().default("statutory_t1"),
  max_adv_participation_pct: z.number().default(10),
  max_price_age_sessions: z.number().default(5),
  cash_buffer_pct: z.number().default(0),
  rebalance_cash_budget_egp: z.number().default(0),
  cash_constrained: z.boolean().default(false),
  stale_blocked_count: z.number().default(0),
  data_lag_sessions: z.number().default(0),
  newest_session: z.string().nullable().optional(),
  background_note: z.string().nullable().optional(),
  liquidity_capped_count: z.number().default(0),
  risk_alerts: z.array(z.string()).default([]),
  rows: z.array(LakehouseAlphaRow),
});
export type TLakehouseAlphaRow = z.infer<typeof LakehouseAlphaRow>;
export type TLakehouseRegimePoint = z.infer<typeof LakehouseRegimePoint>;
export type TTrackerFill = z.infer<typeof TrackerFill>;
export type TScannerPortfolioOut = z.infer<typeof ScannerPortfolioOut>;
export type TEodRefreshOut = z.infer<typeof EodRefreshOut>;
export type TLakehouseAlphaBacktest = z.infer<typeof LakehouseAlphaBacktest>;
export type TDailyActionBrief = z.infer<typeof DailyActionBrief>;
export type TTrackerPerformanceOut = z.infer<typeof TrackerPerformanceOut>;
export type TLakehouseAlphaScanner = z.infer<typeof LakehouseAlphaScanner>;
