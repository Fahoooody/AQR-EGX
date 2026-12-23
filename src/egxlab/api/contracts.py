"""Typed response contracts of the local API (``egx-api/1``).

Every response is ``{"meta": Meta, "data": ...}``. ``Meta`` says which data origins the home may show, whether the home is
demo, *which context the payload belongs to* and, for report-scoped payloads, which stored report it is a snapshot of.
Contexts are never mixed in one payload:

* ``REPORT_SNAPSHOT``: values copied from one stored ``DailyReport`` body, exactly as written;
* ``STORED_HISTORY``: admitted price bars read up to the report's own session, never later;
* ``LIVE_RECORDS``: the append-only ledger as it is now (new entries change report totals only at the next report);
* ``RESEARCH``, ``SYSTEM``: registry, campaign, run and integrity records;
* ``STAGING_DESCRIPTIVE``: research-only staged history from a separate review home, never admitted for any use;
* ``LIBRARY``: preserved source documents and their search index.

Numbers are passed as stored (decimal strings or floats); ``None`` means unavailable and is never replaced by zero.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, field_validator
from pydantic import model_validator

from egxlab.market.official_notices import NoticeFeed

API_VERSION = "egx-api/1"
Context = Literal["REPORT_SNAPSHOT", "STORED_HISTORY", "LIVE_RECORDS", "RESEARCH", "SYSTEM", "STAGING_DESCRIPTIVE",
                  "LIBRARY", "SESSION", "PREFERENCES", "MARKET_DATA"]
Num = str | float | int | None
T = TypeVar("T")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportRef(Model):
    report_id: str
    as_of_session: date
    issued_at: datetime
    origin: str
    profile_id: str | None = None
    profile_label: str | None = None
    profile_version: str | None = None
    strategy: str | None = None
    clock: str | None = None                  # "recorded", or the retrospective replay clock
    is_latest: bool                           # newest report of the same profile


class Meta(Model):
    api_version: str = API_VERSION
    mode: Literal["demo", "real"]
    demo: bool
    origins: list[str]                        # data origins this home's mode may show
    context: Context
    generated_at: datetime
    report: ReportRef | None = None
    notes: list[str] = Field(default_factory=list)


class Envelope(Model, Generic[T]):
    meta: Meta
    data: T


class Plain(Model):
    """A reason or note in plain words; ``raw`` keeps the stored code."""

    category: str
    text: str
    raw: str


# ----------------------------------------------------------------------------------------------- reports
class ReportList(Model):
    reports: list[ReportRef]
    profiles: list[str]
    excluded_other_origin: int                # stored reports whose origin this mode may not show


class Counts(Model):
    in_report: int                            # securities in this report (the denominator for the counts below)
    universe: int                             # the followed universe as stored (held securities may lie outside it)
    fresh: int
    stale: int
    no_price: int
    abstentions: int
    recommendations: int                      # in_report - abstentions
    forecast_supported: int
    quarantine_open: int


class CardBrief(Model):
    security_id: str
    ticker: str
    name_en: str | None
    name_ar: str | None
    display_name: str                         # English name, else Arabic name, else the ticker
    action: str
    action_label: str
    action_explain: str
    price: Num
    currency: str = "EGP"
    price_session: date | None
    price_status: Literal["CURRENT", "STALE", "NONE"]
    held_shares: Num
    net_opportunity: Num                      # stored middle forecast after modeled fees, primary horizon
    forecast_available: bool
    risk_level: str | None
    reasons: list[Plain]


class Book(Model):
    equity: Num
    available_cash: Num
    holdings_value: Num
    cash_settled: Num
    pending_net: Num
    receivables: Num
    realized_pnl: Num
    fees_total: Num
    positions: int
    warnings: list[str]


class NewsItem(Model):
    security_id: str
    ticker: str
    company: str
    fact: str
    sources: list[str]
    interpretation: str | None                # AI-written scenario when one was stored; None = shown as published
    available_at: str | None = None


class Overview(Model):
    counts: Counts
    all_blocked: bool
    notes: list[Plain]
    opportunities: list[CardBrief]
    book: Book
    holdings_need_attention: list[CardBrief]
    news: list[NewsItem]
    cost_model_label: str
    narrative: str | None
    narrative_source: str | None
    primary_horizon: int


# ----------------------------------------------------------------------------------------------- securities
class HorizonForecast(Model):
    horizon: int
    kind: Literal["90", "50", "median", "none", "abstained"]
    median: Num = None
    low90: Num = None
    high90: Num = None
    low50: Num = None
    high50: Num = None
    anchor: Num = None
    model: str | None = None
    evidence: str | None = None
    semantics: str                            # what the stored numbers mean, in plain words
    reasons: list[Plain] = Field(default_factory=list)
    # where the interval comes from: "historical_return_quantiles" (the security's own past moves, in sample),
    # "lognormal_model" (nominal under that model) or "model_estimate"; never a measured forecasting record
    interval_basis: str | None = None


class Calibration(Model):
    """Observed calibration is shown only when measured on a documented sample; otherwise it is absent."""

    horizon: int                              # the only horizon it was measured for
    nominal: float | None                     # the interval's intended coverage
    empirical_coverage: float | None          # share of matured forecasts whose interval contained the outcome
    n_scored: int
    n_effective: Num
    sample: str
    scope: str = "pooled_all_followed_securities"   # pooled across securities; never a single security's record
    model: str | None = None                  # the forecast model that was scored
    interval: str | None = None               # "90" or "50": which interval's coverage was measured


class Risk(Model):
    level: str | None
    label: str
    explain: str
    volatility_ann: Num
    downside_q05_20d: Num
    concentration: Num
    days_to_exit: Num
    vetoes: list[Plain]


class SecurityDetail(Model):
    card: CardBrief
    recommendation_reasons: list[Plain]
    proposed_qty_change: Num
    modeled_round_trip: dict[str, Any] | None
    cost_model_label: str
    primary_horizon: int
    forecasts: list[HorizonForecast]
    forecast_note: str
    calibration: Calibration | None
    confidence_label: str
    confidence_explain: str
    risk: Risk
    exit_conditions: list[str]
    news: list[NewsItem]
    technical: dict[str, Any]


class SecurityList(Model):
    securities: list[CardBrief]
    total: int


class PricePoint(Model):
    session: date
    close: float


class PriceHistory(Model):
    security_id: str
    currency: str
    until: date                               # the report's session: nothing later is read
    fields: list[str]                         # stored fields present; "close" only means no candles exist
    points: list[PricePoint]
    origin_label: str
    note: str


# ----------------------------------------------------------------------------------------------- portfolio
class PositionRow(Model):
    security_id: str
    ticker: str
    display_name: str
    shares: Num
    last_price: Num
    price_session: date | None
    price_status: Literal["CURRENT", "STALE", "NONE"]


class ProposalRow(Model):
    security_id: str
    ticker: str
    current_qty: Num
    target_qty: Num                             # executable now (a daily-lane/2 buy: the funded quantity)
    est_price: Num
    est_cost: Num
    reason: str
    # daily-lane/2 buys: the evaluated value target and whether settled cash funds it now (None: not reported)
    funding: Literal["FUNDED", "PARTLY_FUNDED", "UNFUNDED"] | None = None
    target_value: Num = None
    unfunded_value: Num = None


class Portfolio(Model):
    book: Book
    positions: list[PositionRow]
    proposal: list[ProposalRow]
    constraints: list[str]
    cost_model_label: str
    practice: dict[str, Any] | None            # simulation only; None when no approved strategy
    profile: dict[str, Any]
    entries_note: str
    conditions: list[str] = []                 # why some suggestions cannot be made or executed now (e.g. FUNDING)


class EquityPoint(Model):
    session: date
    equity: float
    report_id: str


class LedgerRow(Model):
    event_id: str
    date: date
    type: str
    what: str
    amount: Num
    fees: Num
    status: str
    note: str
    corrects: str | None
    corrected_by: str | None


class Ledger(Model):
    rows: list[LedgerRow]
    correctable: list[dict[str, str]]         # {event_id, label}: readable labels for the correction picker
    account_id: str
    note: str


class RiskProfileRow(Model):
    profile_id: str
    label: str
    version: str
    max_positions: int
    max_weight_per_name: str
    cash_reserve_pct: str
    max_days_to_exit: str
    min_forecast_confidence: str
    allow_new_buys: bool


class RiskProfiles(Model):
    profiles: list[RiskProfileRow]
    report_profile: dict[str, Any] | None
    change_supported: bool
    change_note: str


# --------------------------------------------------------------------------- engine settings (read only, T-058)
class RunPathSupport(Model):
    supported: bool
    note: str


class FeeProfileRow(Model):
    """One modeled-fee profile exactly as runs see it. ``description`` is ``FeeProfile.describe()`` unaltered: it is the
    dict ``execution.definition.cost_identity`` hashes, so ``identity`` names the exact terms a result was bound to."""
    profile_id: str
    kind: str
    status: str                               # OWNER_MODEL | RULEBOOK | SCENARIO; never a verified tariff by itself
    label: str
    identity: str                             # <profile_id>@<sha16 of description>
    is_configured_default: bool
    requires_context: list[str]
    description: dict[str, Any]
    usable_in: dict[str, RunPathSupport]      # "replay", "quant_panel"
    source: Literal["shipped", "home"] = "shipped"   # home: an owner-entered profile saved in this home (T-060)
    versions: int | None = None               # home profiles: how many versions are stored (the latest is shown)


class FeeProfiles(Model):
    profiles: list[FeeProfileRow]
    configured_profile: str                   # the home's Settings.cost_profile, as configured
    configured_known: bool
    configured_note: str
    editable: bool                            # home SCENARIO profiles can be saved with POST /api/v1/actions/fee-profile-save
    edit_note: str


class FeeProfileIn(Model):
    """A home SCENARIO fee profile (T-060). Amounts are decimal strings in ``currency`` per executed order; rates are
    fractions of executed trade value (0.011 = 1.1 %). Each save that changes a term adds a new version."""
    profile_id: str = Field(min_length=6, max_length=52)        # must start with "home-"
    label: str = Field(min_length=1, max_length=200)
    currency: str = Field(default="EGP", min_length=3, max_length=3)
    fixed_per_order: str | None = Field(default=None, max_length=32)
    buy_rate: str | None = Field(default=None, max_length=32)
    sell_rate: str | None = Field(default=None, max_length=32)
    min_per_order: str | None = Field(default=None, max_length=32)
    max_per_order: str | None = Field(default=None, max_length=32)
    effective_from: date
    excluded: list[str] = Field(default_factory=list, max_length=30)


class ExecutionProfileRow(Model):
    """One dated execution scenario profile (spread, slippage, impact, reserve, min trade, settlement days)."""
    profile_id: str
    basis: str                                # SCENARIO | FIXTURE
    label: str
    identity: str
    effective_from: str
    fee_profile: str
    version: str
    half_spread_bps: str
    slippage_bps: str
    impact_bps_at_full_volume: str
    linear_impact_bps: str
    cash_reserve_pct: str
    min_trade_egp: str
    settlement_days: int
    excluded: list[str]
    provenance: str
    source: Literal["shipped", "home"] = "shipped"
    versions: int | None = None
    description: dict[str, Any]


class ExecutionProfiles(Model):
    profiles: list[ExecutionProfileRow]
    default_profile: str
    editable: bool
    edit_note: str


class ShortingProfileRow(Model):
    profile_id: str
    label: str
    enabled: bool
    basis: str
    effective_from: str
    annual_borrow_bps: str | None
    short_rebate_bps_annual: str
    locate_fee_egp: str
    initial_cash_margin_pct: str
    maintenance_coverage_pct: str
    cure_days: int
    max_short_exposure_pct: str
    max_single_position_pct: str
    uptick_rule_required: bool
    dividend_in_lieu_multiplier: str
    eligible_strategies: list[str]
    version: str
    real_market_execution_allowed: bool
    rule7_status: str
    provenance: str
    source: Literal["shipped", "home"] = "shipped"
    versions: int | None = None
    identity: str
    description: dict[str, Any]


class ShortingProfiles(Model):
    profiles: list[ShortingProfileRow]
    default_profile: str
    real_market_blocked: bool
    real_market_reason: str
    editable: bool
    edit_note: str


class ExecutionProfileIn(Model):
    """Editable home execution scenario profile (`home-exec-*`, T-100)."""
    profile_id: str = Field(min_length=10, max_length=52)       # must start with "home-exec-"
    label: str = Field(min_length=1, max_length=200)
    basis: Literal["SCENARIO", "FIXTURE"] = "SCENARIO"
    effective_from: date
    fee_profile: str = Field(default="owner-flat-egp2", min_length=1, max_length=52)
    half_spread_bps: str = Field(default="0", max_length=32)
    slippage_bps: str = Field(default="0", max_length=32)
    impact_bps_at_full_volume: str = Field(default="0", max_length=32)
    linear_impact_bps: str = Field(default="0", max_length=32)
    cash_reserve_pct: str = Field(default="0", max_length=32)
    min_trade_egp: str = Field(default="0", max_length=32)
    settlement_days: StrictInt = Field(default=2, ge=0, le=5)
    excluded: list[str] = Field(default_factory=list, max_length=30)


class ShortingProfileIn(Model):
    profile_id: str = Field(min_length=11, max_length=52)       # must start with "home-short-"
    label: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    effective_from: date
    annual_borrow_bps: str | None = Field(default="350", max_length=32)
    short_rebate_bps_annual: str = Field(default="0", max_length=32)
    locate_fee_egp: str = Field(default="25", max_length=32)
    initial_cash_margin_pct: str = Field(default="50", max_length=32)
    maintenance_coverage_pct: str = Field(default="140", max_length=32)
    cure_days: StrictInt = Field(default=2, ge=0, le=10)
    max_short_exposure_pct: str = Field(default="30", max_length=32)
    max_single_position_pct: str = Field(default="10", max_length=32)
    uptick_rule_required: bool = True
    dividend_in_lieu_multiplier: str = Field(default="1", max_length=32)
    eligible_strategies: list[str] = Field(default_factory=lambda: ["pairs", "factors", "hedge"], max_length=10)


class ShortCompareSessionIn(Model):
    session_date: date
    close_price: str = Field(max_length=32)
    target_short_weight: str = Field(default="0", max_length=32)
    dividend_per_share: str = Field(default="0", max_length=32)
    prior_tick_up: bool = True
    force_recall: bool = False


class ShortCompareIn(Model):
    profile_id: str = Field(default="short-competition-fra155", min_length=1, max_length=52)
    strategy: str = Field(default="pairs", min_length=1, max_length=40)
    initial_equity_egp: str = Field(default="100000", max_length=32)
    sessions: list[ShortCompareSessionIn] = Field(min_length=2, max_length=500)


class ShortCompareOut(Model):
    evidence_status: str
    real_market_execution_allowed: bool
    baseline_kind: str
    note: str
    long_only: dict[str, Any]
    short_enabled: dict[str, Any]
    net_return_diff: float


# ---------------------------------------------------------------------- broker fee estimate (read only, T-063)
class FeeEstimateVersion(Model):
    """One rule version behind a component; ``identity`` equals what a saved run pins (``rules_in_force``)."""
    rule_id: str
    identity: str
    origin: str
    verification: str
    scope: str
    value: dict[str, Any]
    effective_from: date
    effective_to: date | None
    primary_source: str | None
    notes: str | None
    amount: str | None                        # None: this version cannot price this order (see reason)
    per_execution: list[str]
    reason: str


class FeeEstimateComponent(Model):
    component: str                            # "COMMISSION:brokerage", "EXCHANGE_FEE:MCDR", "TAX" ...
    rule_type: str
    required: bool
    status: Literal["VERIFIED", "FIXTURE", "UNVERIFIED", "CONFLICT", "MISSING"]
    amount: str | None                        # MISSING and CONFLICT never carry an amount (never zero)
    versions: list[FeeEstimateVersion]
    reason: str


class FeeEstimateExecution(Model):
    quantity: str
    price: str
    session: date
    value: str


class BrokerPlan(Model):
    broker: str
    plan: str | None


class FeeEstimateOut(Model):
    source: Literal["home", "catalogue"]
    source_note: str
    mode: str
    broker: str | None
    plan: str | None
    configured_broker: str | None             # this home's Settings.broker / broker_plan
    configured_plan: str | None
    options: list[BrokerPlan]                 # broker/plan pairs some cost version in this source is scoped to
    trade_date: date
    side: Literal["BUY", "SELL"]
    executions: list[FeeEstimateExecution]
    notional: str
    components: list[FeeEstimateComponent]
    usable_total: str                         # VERIFIED (and, in demo, FIXTURE) components only
    complete: bool                            # every component priced by a usable version
    unresolved: list[str]
    what_if_low: str | None                   # with UNVERIFIED candidates and both ends of each CONFLICT; None if MISSING
    what_if_high: str | None
    identity: str
    unsupported: list[str]                    # adjustments the engine does not represent (shown, never priced)


# ----------------------------------------------------------------------------------------------- actions
class FillIn(Model):
    side: Literal["BUY", "SELL"]
    security_id: str
    trade_date: date
    quantity: str
    price: str
    fees: str = "0"
    settlement_date: date | None = None
    submission_id: str = Field(min_length=8, max_length=64)
    note: str = Field(default="", max_length=500)


class CashIn(Model):
    kind: Literal["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"]
    on: date
    amount: str
    security_id: str | None = None
    submission_id: str = Field(min_length=8, max_length=64)
    note: str = Field(default="", max_length=500)


class ReplacementIn(Model):
    """The right entry, recorded together with a correction (validated and appended atomically)."""
    side: Literal["BUY", "SELL"]
    security_id: str
    trade_date: date
    quantity: str
    price: str
    fees: str = "0"
    settlement_date: date | None = None
    note: str = Field(default="", max_length=500)


class CorrectionIn(Model):
    corrects_event_id: str
    on: date
    reason: str = Field(min_length=1, max_length=500)
    submission_id: str = Field(min_length=8, max_length=64)
    replacement: ReplacementIn | None = None


class ApprovalIn(Model):
    packet_id: str
    approved_by: str = Field(min_length=1, max_length=120)
    statement: str = Field(min_length=1, max_length=2000)
    confirm: bool


class ActionResult(Model):
    ok: bool
    message: str
    effect: str


# ------------------------------------------------------------------------------- research workbench (DR-010)
class MLDatasetIn(Model):
    """Build a DEMO workbench dataset from this home's own DEMO bars. Settings only: no path, file, code or upload."""
    horizon: int = Field(5, ge=1, le=20, strict=True)       # strict: JSON true is not 1 (review finding 4)
    holdout_fraction: float = Field(0.2, ge=0.1, le=0.4, strict=True)
    data_end: date | None = Field(None, strict=True)


class MLRunIn(Model):
    """Run an approved model on a stored workbench dataset; ``params`` are checked against that model's catalogue entry
    (unknown keys and out-of-bound values are refused)."""
    dataset_id: str = Field(pattern=r"^mld_[0-9a-f]{20}$")
    model_id: Literal["base_rate", "random_forest", "lightgbm"]
    params: dict[str, StrictInt | StrictFloat | StrictStr] = Field(default_factory=dict, max_length=10)
    n_folds: int = Field(4, ge=2, le=8, strict=True)
    min_train_rows: int = Field(200, ge=50, le=5000, strict=True)
    examine_holdout: StrictBool = False                       # a holdout look only on an explicit JSON true


class MLTuneIn(Model):
    """Bounded training-only tuning: a small grid of one approved model's catalogue parameters (never the seed), scored on
    the research folds only. The holdout is never examined by tuning."""
    dataset_id: str = Field(pattern=r"^mld_[0-9a-f]{20}$")
    model_id: Literal["random_forest", "lightgbm"]
    grid: dict[str, list[StrictInt | StrictFloat | StrictStr]] = Field(max_length=4, min_length=1)
    n_folds: int = Field(4, ge=2, le=8, strict=True)
    min_train_rows: int = Field(200, ge=50, le=5000, strict=True)
    objective: Literal["brier", "log_loss", "auc"] = "brier"

    @field_validator("grid")
    @classmethod
    def _grid(cls, g: dict[str, list[Any]]) -> dict[str, list[Any]]:
        if "seed" in g:
            raise ValueError("seed cannot be tuned")
        for k, v in g.items():
            if not 1 <= len(v) <= 6:
                raise ValueError(f"{k}: one to six values")
        return g


class MLActionResult(Model):
    ok: bool
    message: str
    effect: str
    dataset_id: str | None = None
    run_id: str | None = None
    tuning_id: str | None = None
    status: str | None = None


class MLWorkbench(Model):
    pilot: str
    available: bool
    refusal: str | None
    datasets: list[dict[str, Any]]            # workbench.MLDataset records plus their holdout look count
    runs: list[dict[str, Any]]
    tunings: list[dict[str, Any]] = []
    catalogue: list[dict[str, Any]]
    threshold: float
    feature_definitions: list[dict[str, str]]
    limitations: list[str]


class MLRunDetail(Model):
    run: dict[str, Any]
    attempts: list[dict[str, Any]]
    status: str
    result: dict[str, Any] | None
    dataset: dict[str, Any] | None
    artifact_check: str | None = None         # "OK", or why the stored predictions no longer match their hash
    holdout_looks: int                        # = holdout_looks_shared (kept for compatibility)
    holdout_looks_shared: int | None = None   # overlap-aware: own looks plus overlapping datasets' examined holdouts
    holdout_looks_own: int | None = None      # this dataset only
    limitations: list[str]


class MLTuningDetail(Model):
    tuning: dict[str, Any]
    results: list[dict[str, Any]]             # append-only, numbered r1, r2, ...
    status: str
    holdout_looks: int                        # = holdout_looks_shared (kept for compatibility)
    holdout_looks_shared: int | None = None
    holdout_looks_own: int | None = None


# ------------------------------------------------------------------------------------- quant workbench (DR-011)
class QuantRunIn(Model):
    """Run one registered quant engine. The engine, panel and parameters are validated against the engine's own spec
    on the server; ``confirm`` must be the literal RESEARCH_ONLY."""
    engine: str = Field(min_length=1, max_length=40)
    panel: dict[str, Any] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    seed: StrictInt | None = None
    costs: dict[str, Any] | None = None
    confirm: Literal["RESEARCH_ONLY"]


class QuantRunResult(Model):
    ok: bool
    message: str
    effect: str
    experiment_id: str | None = None
    status: str | None = None
    new: bool | None = None
    error: str | None = None


class QuantEngines(Model):
    engines: list[dict[str, Any]]             # EngineSpec.describe() plus each engine's available_panels
    available_panels: list[str]
    cost_fields: list[dict[str, Any]]
    capability_columns: list[str]
    # engines the interface declares whose module failed to import, so the method is absent from this installation.
    # An empty list is the only evidence that the catalogue is fully loaded; a missing engine is never silent.
    unavailable: list[dict[str, str]] = Field(default_factory=list)


class QuantExperimentList(Model):
    experiments: list[dict[str, Any]]


class QuantExperimentDetail(Model):
    experiment: dict[str, Any]                # the stored record
    contents: dict[str, dict[str, Any]]       # artifact name -> table (columns, rows, truncated) or json (value)


class QuantCompare(Model):
    experiments: list[dict[str, Any]]
    same_engine: bool
    same_panel: bool
    metrics: dict[str, dict[str, Any]]


# ------------------------------------------------------------------ quant studies and presets (DR-014)
class QuantPresetIn(Model):
    """Save a named selection — data, methods, parameters and seeds — so the owner can reopen and re-run it.
    Nothing executable is stored: a preset is data, validated against each engine's own spec on the server."""
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    panel: dict[str, Any] = Field(default_factory=dict)
    members: list[dict[str, Any]] = Field(min_length=1, max_length=12)
    feeds: list[dict[str, Any]] = Field(default_factory=list)
    costs: dict[str, Any] | None = None
    seed: StrictInt | None = None
    confirm: Literal["RESEARCH_ONLY"]


class QuantPresetSaved(Model):
    ok: bool
    message: str
    preset_id: str | None = None
    new: bool | None = None


class QuantPresetList(Model):
    presets: list[dict[str, Any]]


class QuantStudyIn(Model):
    """Run a saved preset: every member becomes its own experiment, plus one joint report."""
    preset_id: str = Field(min_length=1, max_length=64)
    confirm: Literal["RESEARCH_ONLY"]


class QuantStudyRun(Model):
    ok: bool
    message: str
    effect: str
    study_id: str | None = None
    new: bool | None = None
    members: list[dict[str, Any]] = Field(default_factory=list)


class QuantStudyList(Model):
    studies: list[dict[str, Any]]


class QuantStudyDetail(Model):
    study: dict[str, Any]


# ----------------------------------------------------------------------------------------------- research
class GateRow(Model):
    name: str
    title: str
    explain: str
    passed: bool
    value: Any
    threshold: Any
    note: str


class PacketRow(Model):
    packet_id: str
    hypothesis_id: str
    strategy_version: str
    origin: str
    all_passed: bool
    gates: list[GateRow]
    approved: bool
    approvable: bool
    approvable_reason: str


class Research(Model):
    strategies: list[dict[str, Any]]
    packets: list[PacketRow]
    approvals: list[dict[str, Any]]
    campaigns: list[dict[str, Any]]           # research.findings.campaign_summary, as built there
    current_strategy: str | None


class ScorecardCostOut(Model):
    round_trip_bps: Num
    basis: str
    profile_id: str | None = None
    profile_version: str | None = None


class ScorecardEntryOut(Model):
    security_id: str
    direction: Literal["LONG", "FLAT", "ABSTAIN"]
    status: Literal["PENDING", "MATURED", "ABSTAINED", "UNAVAILABLE"]
    reason: str | None = None
    abstain_reason: str | None = None
    input_bar_version: int | None = None
    input_recorded_at: datetime | None = None
    entry_bar_version: int | None = None
    exit_bar_version: int | None = None
    gross_return: Num = None
    net_return: Num = None
    forward_status: str | None = None
    forward_reasons: list[str] = Field(default_factory=list)
    forward_version: str | None = None
    bar_origins: list[str] = Field(default_factory=list)
    bars_verified: bool = False


class ScorecardItemOut(Model):
    contract_version: str
    selection_id: str
    scorecard_id: str
    revision: int
    supersedes: str | None = None
    correction_reason: str | None = None
    superseded_by: str | None = None
    origin: str
    process_frozen_at: datetime
    issued_at: datetime
    anchor_session: date
    horizon_sessions: int
    model_id: str
    model_config_hash: str
    engine_version: str
    baseline_model_id: str
    cost: ScorecardCostOut
    as_of: datetime
    entry_session: date
    exit_session: date
    matures_at: datetime
    counts: dict[str, int]
    mean_net_return: Num = None
    baseline_mean_net_return: Num = None
    evidence_class: str
    evidence_reasons: list[str] = Field(default_factory=list)
    historical_evaluation: str
    limitations: list[str] = Field(default_factory=list)
    entries: list[ScorecardEntryOut] = Field(default_factory=list)
    baseline_entries: list[ScorecardEntryOut] = Field(default_factory=list)


class ScorecardsOut(Model):
    scorecards: list[ScorecardItemOut]
    excluded_other_origin: int
    as_of: datetime
    calendar_verification: str
    notes: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- the owner's saved questions (T-023)
# The two status vocabularies below are the service's own words, not new ones, and they never merge into one badge:
# ``join_status`` is ``research.question.JOIN_STATUSES`` (what ``verified_join`` made of the owner's free text) and
# ``pointer_status`` is ``POINTER_STATUSES`` (whether a stored pointer still reaches a record). Neither is research
# eligibility, a gate or a validation (R-36) - there is no field in this group that could say so.
class RefIn(Model):
    """One reference line as the form sends it: the kind, then the id or free text beside it. A ticker or a name typed
    here is not a join; ``question_view`` runs the filter on it and reports what came back."""

    ref_kind: Literal["report", "security", "library", "memory", "quant"]
    ref_id: str = Field(min_length=1, max_length=200)


class SavedQuestionIn(Model):
    """The whole form. No ``security_id`` and no ``origin``: the join is derived from the pointers by
    ``verified_join``, and the origin is the home's own mode - neither is something a caller may assert."""

    question: str = Field(min_length=1, max_length=200)
    as_of_session: date
    conclusion: str = Field(min_length=1, max_length=2000)
    disposition: Literal["OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"]
    disposition_reason: str = Field("", max_length=500)
    refs: list[RefIn] = Field(default_factory=list, max_length=20)

    @field_validator("question")
    @classmethod
    def _owners_own_words(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be blank; it is never auto-filled from a ticker or a name")
        return v

    @model_validator(mode="after")
    def _a_reason_for_a_closed_question(self) -> "SavedQuestionIn":
        if self.disposition in ("ABANDONED", "NOT_ACTIONABLE") and len(self.disposition_reason.strip()) < 3:
            raise ValueError(f"{self.disposition} needs a disposition_reason of at least 3 characters")
        return self


class SavedQuestionRefRow(Model):
    ref_kind: str
    ref_id: str
    ref_digest: str
    pointer_status: Literal["RESOLVED", "NOT_FOUND", "NOT_CHECKED"]
    pointer_note: str = ""


class SavedQuestionRow(Model):
    """One saved question as stored, plus the two states the page prints beside it."""

    thread_id: str
    record_key: str
    revision: int
    amends: str | None = None
    question: str
    as_of_session: date
    conclusion: str
    disposition: Literal["OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"]
    disposition_reason: str
    origin: str
    recorded_at: datetime                     # the store's own insert stamp, never a payload copy
    security_id: str | None = None            # set only by a verified join
    security_label: str | None = None
    join_status: Literal["JOINED", "AMBIGUOUS", "NOT_A_KEY"] | None = None
    join_note: str = ""
    effect_note: str = Field(min_length=1)    # the service's own sentence on what the record does not do: no default and
                                              # never empty, so a row that cannot say it fails rather than print nothing
    refs: list[SavedQuestionRefRow] = Field(default_factory=list)


class SavedQuestionList(Model):
    questions: list[SavedQuestionRow] = Field(default_factory=list)
    excluded_other_origin: int = 0


class SavedQuestionDetail(Model):
    question: SavedQuestionRow                # the head revision
    history: list[SavedQuestionRow] = Field(default_factory=list)   # every revision, oldest first


# ----------------------------------------------------------------------------------------------- system
class Blocker(Model):
    reason: Plain
    securities: int
    of_abstaining: int
    of_in_report: int


class RunRow(Model):
    run_id: str
    kind: str
    as_of: str | None
    status: Literal["COMPLETE", "PARTIAL", "FAILED", "STARTED", "OTHER"]
    status_text: str
    started: str | None
    finished: str | None
    flags: int
    stage_errors: int


class CollectorStep(Model):
    step: str
    exit_code: int | None
    timed_out: bool
    note: str


class CollectorRun(Model):
    stamp: str
    finished_at: str | None
    status: Literal["COMPLETE", "PARTIAL", "FAILED", "RUNNING_OR_INTERRUPTED"]
    status_text: str
    steps: list[CollectorStep]
    admission: str | None
    production_eligible: bool | None


class ScheduledTask(Model):
    available: bool
    name: str
    state: str | None = None
    last_run: str | None = None
    last_result: str | None = None
    next_run: str | None = None
    note: str


class Collector(Model):
    configured: bool
    root_name: str | None
    runs: list[CollectorRun]
    task: ScheduledTask | None
    note: str


class CalendarHealth(Model):
    covered_from: date | None = None
    covered_to: date | None = None
    verification: str
    coverage_state: Literal["COVERED", "RENEW_SOON", "OUTSIDE_COVERAGE", "UNAVAILABLE"]


class System(Model):
    counts: Counts | None
    blockers: list[Blocker]
    notes: list[Plain]
    sources: list[dict[str, Any]]
    quarantine_open: int
    quarantine: list[dict[str, Any]]
    runs: list[RunRow]
    ledger_chain_ok: bool
    ledger_broken_at: Any
    memory_problems: int
    backups: list[dict[str, Any]]
    latest_backup_age_days: int | None
    ai: dict[str, Any]
    collector: Collector
    calendar: CalendarHealth | None = None
    outage_summary: dict[str, Any] | None = None


class FreshnessRow(Model):
    security_id: str
    ticker: str
    status: Literal["CURRENT", "STALE"]
    last_bar: date | None
    coverage_pct: float | None
    missing: int
    origin: str


class Freshness(Model):
    window_sessions: int | None
    start: date | None
    end: date | None
    rows: list[FreshnessRow]
    note: str


# ----------------------------------------------------------------------------------------------- staging (descriptive)
class StagingSummary(Model):
    home_name: str
    adapter: str
    series: int
    rejected: list[dict[str, Any]]
    first_session: date | None
    last_session: date | None
    decision: dict[str, Any] | None           # the review home's own per-use decision (existing gates), if recorded
    warnings: list[str]
    master: dict[str, Any] | None = None      # provenance of the names document (verified hashes), if imported
    identity_notes: list[dict[str, Any]] = []  # the master's relationships/conflicts, kept as evidence (never merged)
    unresolved: dict[str, Any] = {}           # series lacking a master entry, currency or instrument-type disagreements
    uses: list[dict[str, Any]] = []           # per use: decision, count, basis (the application's own decisions)
    context_only: list[str] = []              # datasets shown as context only (macro values, the FX snapshot)


class StagingSeriesRow(Model):
    series_id: str
    symbol: str
    isin: str | None
    currency: str | None
    first_session: date | None
    last_session: date | None
    n_rows: int
    price_basis: str
    listing_status: str | None
    name_en: str | None = None                # from the verified master document, where available
    name_ar: str | None = None
    identity_flag: str | None = None          # e.g. a same-name pair with another ISIN (not merged)


class StagingSeries(Model):
    series_id: str
    symbol: str
    isin: str | None
    currency: str | None
    price_basis: str
    price_field: str
    points: list[PricePoint]                  # closing prices only
    first_session: date | None
    last_session: date | None
    n_rows: int
    source_url: str | None
    observations: list[dict[str, Any]]
    derivation: dict[str, Any]
    provider_events: list[dict[str, Any]]     # as the provider stated them; never applied
    notes: list[str]
    issues: list[dict[str, Any]]
    identity: dict[str, Any]
    provider_instrument_type: str | None
    warnings: list[str]
    names: dict[str, Any] | None = None       # the master entry (names, ticker, registry currency, type), if available
    identity_notes: list[dict[str, Any]] = []
    selection: dict[str, Any] | None = None   # the recorded selection of this derivation (hash, time)
    uses: list[dict[str, Any]] = []           # per use: decision and reasons, for this series
    display_blocked: str | None = None        # why the dated line is withheld (identity/currency conflict), if it is


class BridgeStatus(Model):
    available: bool
    reason: str | None
    status: dict[str, Any] | None             # the collector bridge's own read-only status document


class VolumePoint(Model):
    session: date
    volume: int | None                        # None = missing (NULL); 0 = zero shares traded


class CandidateList(Model):
    imported: bool                            # any price-candidate history staged in the review home
    label: str
    package_version: str
    manifest_sha256: str
    histories: list[dict[str, Any]]           # ``candidate_status`` entries, as stored
    provenance_clarifications: list[dict[str, Any]]
    forbidden: list[str]
    commands: list[str]                       # the owner's CLI commands (the same steps the actions run)


class CandidateDetail(Model):
    history: dict[str, Any]
    chart_label: str
    points: list[PricePoint]                  # reported closes only: never open, high or low
    volume: list[VolumePoint]
    returns: dict[str, Any] | None = None     # ``research_returns`` (isolated diagnostic), when not refused
    returns_refused: str | None = None
    uses: list[dict[str, Any]]


class CandidateActionIn(Model):
    action: Literal["import", "verify-raw", "reconcile"]
    confirm: Literal["RESEARCH_ONLY"]


class CandidateActionResult(Model):
    ok: bool
    message: str
    effect: str
    summary: dict[str, Any] | None = None


# ----------------------------------------------------------------------------------------------- library
class LibraryVersionRow(Model):
    version: int
    version_id: str
    recorded_at: datetime
    available_at: datetime
    revision_reason: str | None
    original_sha256: str
    passages: int


class LibraryDoc(Model):
    doc_key: str
    title: str
    version: int
    versions: list[LibraryVersionRow]
    source: str
    source_url: str | None                    # text only; the interface never links or fetches it
    language: str | None
    published_at: datetime | None
    available_at: datetime
    recorded_at: datetime
    sensitivity: Literal["normal", "restricted", "holdout"]
    file_name: str
    media_type: str
    passages: int
    origin: str
    uses: list[str]
    permission_basis: str | None
    permission_by: str | None
    permission_at: datetime | None
    original_present: bool
    original_intact: bool                     # the stored original still matches its recorded hash


class AssistantState(Model):
    available: bool
    reason: str


class LibraryCampaign(Model):
    campaign_id: str
    title: str
    research_end: date
    origin: str


class Library(Model):
    documents: list[LibraryDoc]
    assistant: AssistantState
    campaigns: list[LibraryCampaign]
    exclusion_text: dict[str, str]
    method_version: str


class LibraryCitation(Model):
    passage_id: str
    doc_key: str
    version_id: str
    version: int
    title: str
    source: str
    source_url: str | None
    language: str | None
    page: int | None
    start: int
    end: int
    text: str
    available_at: datetime
    recorded_at: datetime
    original_sha256: str
    revision_reason: str | None
    matched_terms: list[str]
    coverage: float
    score: float


class LibraryAnswer(Model):
    question: str
    outcome: Literal["CITED_PASSAGES", "ABSTAIN"]
    abstain_reason: str | None
    answer: str | None                        # never composed in this version
    passages: list[LibraryCitation]
    sources: int
    conflict_note: str | None
    excluded: dict[str, int]                  # documents left out before searching, by reason
    searched_documents: int
    cutoff: datetime
    use: str
    origin: str
    terms: list[str]
    assistant: AssistantState
    method_version: str
    campaign_id: str | None = None


# ----------------------------------------------------------------------------------------------- layouts
class LayoutIn(Model):
    layout: dict[str, Any]


class Layout(Model):
    name: str
    layout: dict[str, Any] | None
    saved_at: datetime | None


class Session(Model):
    token: str
    mode: Literal["demo", "real"]
    home_name: str                            # display label only
    home_id: str                              # opaque identity of the home (resolved database path, mode, account)
    config_id: str = ""                       # opaque identity of all effective data folders and the build
    instance_id: str = ""                     # unique to one server process
    version: str
    write_actions: list[str]


# --------------------------------------------------------------------------- market data (collector + Mubasher)
# Descriptive only: every figure carries its own source, time and state. Nothing here is admitted to a report, a forecast,
# a portfolio value, a backtest or a recommendation, and no endpoint in this group changes an admission status.
class MarketError(Model):
    code: str
    text: str
    action: str | None = None


class MarketCoverage(Model):
    """Advertised, returned, accepted and rejected are separate numbers: a partial universe must never read as complete."""
    advertised: int | None = None
    returned: int | None = None
    accepted: int | None = None
    rejected: int | None = None
    rejected_reasons: dict[str, int] = Field(default_factory=dict)
    partial_universe: bool | None = None       # true when anything was rejected or the result fell short of advertised


class MarketComponent(Model):
    component: str
    label: str
    state: Literal["OK", "PARTIAL", "STALE", "FAILED", "BLOCKED", "UNAVAILABLE"]
    latest_success: dict[str, Any] | None = None      # session_date, collected_at_utc, rows, capture
    latest_attempt: dict[str, Any] | None = None      # session_date, collected_at_utc, status, error, capture
    freshness_days: int | None = None
    coverage: MarketCoverage | None = None
    recovered: dict[str, Any] | None = None
    errors: list[MarketError] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class MarketCounts(Model):
    securities: int
    equities: int
    non_equity_instruments: int
    with_quote: int
    with_history: int
    with_financials: int
    needing_review: int


class MarketDataStatus(Model):
    """The state of the SERVED market data, from recorded clocks and the build's own verdict only.

    This is deliberately not a trading-calendar verdict. The EGX calendar is UNVERIFIED, so no state here asserts that
    a recorded date was a trading session, that a session was missed, or that a quote is calendar-fresh. ``STALE`` is
    elapsed days since the last recorded publication; ``PARTIAL`` carries the build's reasons verbatim, so a legitimate
    partial result is never collapsed into "fine" or "missing".
    """
    state: Literal["MISSING", "STALE", "PARTIAL", "RECENT", "UNKNOWN"]
    as_of_utc: datetime | None = None
    age_days: int | None = None
    basis: str
    reasons: list[str] = Field(default_factory=list)
    calendar_verified: bool = False
    calendar_note: str = ("The EGX trading calendar is UNVERIFIED. No state here asserts that a recorded date was a "
                          "trading session, that a session was missed, or that a quote is calendar-fresh.")


class MarketStatus(Model):
    official_notices: NoticeFeed | None = None
    available: bool
    reason: str | None = None
    built_at_utc: datetime | None = None
    published_at_utc: datetime | None = None
    snapshot_file: str | None = None
    outcome: dict[str, Any] | None = None             # the build's own verdict: state, publishable, exit code, reasons
    data_status: MarketDataStatus | None = None       # T-071: fresh / partial / missing, with every reason
    collection: list[MarketComponent] = Field(default_factory=list)
    counts: MarketCounts | None = None
    notes: list[str] = Field(default_factory=list)


class MarketPulseVolumeRow(Model):
    isin: str
    ticker: str
    volume: str
    median_volume: str
    multiple: str


class MarketPulse(Model):
    snapshot_file: str | None = None
    observed_date: date | None = None
    previous_observed_date: date | None = None
    equities: int
    with_history: int
    breadth_coverage: int
    advancing: int
    declining: int
    unchanged: int
    volume_coverage: int
    baseline_count: int
    volume_threshold: str
    unusual_count: int
    unusual: list[MarketPulseVolumeRow]


class MarketObservedNumber(Model):
    """A number the source returned, with the state of that observation (never a silently substituted zero)."""
    value: Num
    state: str                                # OBSERVED | MISSING | STALE | QUARANTINED
    source: str | None = None


class MarketQuote(Model):
    source: str
    price: Num
    price_field: str
    session_label: date | None
    session_label_state: str                  # VERIFIED | UNVERIFIED | MISSING
    write_time: str | None
    collected_at_utc: datetime | None
    age_days: int | None                      # days from the observation (capture) to the build
    session_label_lag_days: int | None = None  # days from the session label to the observation; the provider's lag
    # FRESHNESS_UNKNOWN is a state, not a fallback: it says the quote's recency cannot be established because the session
    # label is not calendar-verified. Filling that with STALE would assert "this quote is old", which is false for a
    # current quote and, when every row reads the same, stops the field discriminating at all. FRESH is reserved for a
    # calendar-verified builder; this one never emits it, because the calendar it would verify against is itself UNVERIFIED.
    state: Literal["FRESH", "STALE", "MISSING", "FRESHNESS_UNKNOWN"]
    source_url: str | None = None
    raw_sha256: str | None = None
    capture: str | None = None


class MarketTradedValue(Model):
    amount: Num
    currency: str | None
    kind: Literal["ACTUAL_REPORTED", "ESTIMATE", "UNKNOWN"]
    source: str | None = None
    note: str | None = None


class MarketHistory(Model):
    available: bool
    source: str | None = None
    first_session: date | None = None
    last_session: date | None = None
    n_rows: int | None = None
    price_basis: str | None = None
    quality: str | None = None
    series_id: str | None = None
    notes: list[str] = Field(default_factory=list)


class MarketFinancialRecord(Model):
    section: str
    label: str
    value: Num                                 # None stays None: missing is not zero
    value_raw: Num


class MarketFinancialSummary(Model):
    issuer: str
    period_label_source: str
    period_kind: str
    period_kind_basis: str
    fiscal_year: int | None
    currency_label_source: str | None
    currency: str | None
    units: str
    units_basis: str
    units_evidence: dict[str, Any] | None = None
    scope: str
    scope_basis: str
    records: list[MarketFinancialRecord] = Field(default_factory=list)
    document_urls: list[str] = Field(default_factory=list)
    collected_at_utc: datetime | None = None
    state: str                                 # PROVISIONAL | CHECKED | NEEDS_REVIEW
    state_reason: str | None = None


class MarketAnnouncement(Model):
    published_at: date | None
    published_at_basis: str
    title: str
    url: str | None = None
    source: str
    issuer_hint: str | None = None
    classification: str
    verified: bool
    raw_sha256: str | None = None


class MarketCorporateAction(Model):
    kind: Literal["DIVIDEND", "BONUS", "SPLIT", "REVERSE_SPLIT", "RIGHTS", "UNKNOWN"]
    announced_at: date | None = None
    ex_date: date | None = None
    record_date: date | None = None
    payment_date: date | None = None
    entitlement: str | None = None
    ratio: str | None = None
    amount: Num = None
    currency: str | None = None
    source: str | None = None
    url: str | None = None
    state: str = "PROPOSED"                    # PROPOSED | DOCUMENTED | VERIFIED
    note: str | None = None


class MarketSourceRef(Model):
    source: str
    kind: str                                  # quote | statement | announcement | corporate_action | history
    url: str | None = None
    raw_sha256: str | None = None
    fetched_at_utc: datetime | None = None
    verification: str | None = None            # RAW_HASH_MATCH | RAW_NOT_AVAILABLE | ...


class MarketStates(Model):
    missing: list[str] = Field(default_factory=list)
    stale: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    quarantined: list[str] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)


class MarketFeedFailure(Model):
    """Scoped capture/collection failure for the specific component supplying a card's quote or history."""
    component: str
    label: str
    state: Literal["OK", "PARTIAL", "STALE", "FAILED", "BLOCKED", "UNAVAILABLE"]
    code: str | None = None
    reason: str
    attempt_date: date | None = None
    last_success_date: date | None = None
    last_success_collected_at_utc: datetime | None = None


class MarketDateConflict(Model):
    """Date disagreement between a security's market-watch quote and its staged price history.

    Both readings are preserved verbatim; a matching price on another day or a page writeTime is
    never used to re-date the quote.
    """
    quote_source: str
    quote_price: Num = None
    quote_session_label: date
    quote_session_label_state: str
    history_source: str
    history_last_session: date
    history_last_close: Num = None
    history_close_on_quote_date: Num = None
    note: str


class MarketPriceStatus(Model):
    """Scoped price-date, chart-end, and feed-failure context for one security card (T-106)."""
    snapshot_built_at_utc: datetime | None = None
    quote_feed_component: str | None = None
    quote_feed_failure: MarketFeedFailure | None = None
    history_feed_component: str | None = None
    history_feed_failure: MarketFeedFailure | None = None
    history_lag_behind_quote_days: int | None = None
    date_conflict: MarketDateConflict | None = None
    absence_reason: Literal["CAPTURE_FAILED", "STALE_HISTORY", "NO_TRADES", "SUSPENDED", "UNRESOLVED"] | None = None
    absence_reason_note: str | None = None


class MarketSecurityCard(Model):
    isin: str
    name_en: str | None = None
    name_ar: str | None = None
    instrument_type: str
    instrument_type_basis: str
    currency: str | None = None
    provider_tickers: dict[str, str | None] = Field(default_factory=dict)
    display_labels: list[str] = Field(default_factory=list)      # Observed | Checked | Needs review
    admission: dict[str, Any] = Field(default_factory=dict)      # research admission stays separate from display
    latest_quote: MarketQuote | None = None
    volume: MarketObservedNumber | None = None
    traded_value: MarketTradedValue | None = None
    trade_count: MarketObservedNumber | None = None
    derived: dict[str, Any] = Field(default_factory=dict)
    history: MarketHistory | None = None
    financials: list[MarketFinancialSummary] = Field(default_factory=list)
    announcements: list[MarketAnnouncement] = Field(default_factory=list)
    corporate_actions: list[MarketCorporateAction] = Field(default_factory=list)
    sources: list[MarketSourceRef] = Field(default_factory=list)
    states: MarketStates = Field(default_factory=MarketStates)
    warnings: list[str] = Field(default_factory=list)
    price_status: MarketPriceStatus | None = None


class MarketSecurityRow(Model):
    isin: str
    name_en: str | None = None
    ticker: str | None = None
    instrument_type: str
    currency: str | None = None
    display_labels: list[str] = Field(default_factory=list)
    last_price: Num = None
    session_label: date | None = None
    age_days: int | None = None
    volume: Num = None
    traded_value: Num = None
    traded_value_kind: str | None = None
    history_available: bool = False
    states_count: int = 0


class MarketSecurityList(Model):
    total: int
    returned: int
    rows: list[MarketSecurityRow] = Field(default_factory=list)


class MarketHistoryPoint(Model):
    session: date
    close: Num                                # the source's close; None stays None
    volume: Num = None                        # None = the source gave none; 0 = zero shares traded


class MarketHistorySeries(Model):
    """Dated closes and volumes from one source. Closing prices only: no open/high/low is admitted, so no candle is drawn."""
    isin: str
    source: str
    price_basis: str                          # UNKNOWN unless the source states it
    built_at_utc: datetime | None = None
    points: list[MarketHistoryPoint] = Field(default_factory=list)
    note: str | None = None


# ---------------------------------------------------------------------- what each run pinned (read only, T-070)
class PinField(Model):
    """One thing a stored record pinned. ``pinned``: stored as shown. ``derived``: computed only from stored values (rule in
    ``note``). ``not_pinned``: the record has no such field (``value`` is None, never a zero or a blank). ``unknown``: the
    record holds an explicit unknown."""
    value: str | None
    state: Literal["pinned", "derived", "not_pinned", "unknown"]
    note: str | None = None


class ReportPinRow(Model):
    report_id: str
    run_id: str
    as_of_session: date
    issued_at: datetime
    mode: str
    risk_profile: PinField
    fee_profile: PinField
    fee_identity: PinField
    rule_ids: PinField
    rule_versions: PinField
    code_revision: PinField
    approval_id: PinField
    numeric_hash: PinField


class TrialPinRow(Model):
    trial_id: str
    family: str
    trial_number: int
    started_at: datetime
    config_hash: PinField
    code_revision: PinField
    data_hash: PinField
    universe_version: PinField
    rule_versions: PinField
    cost_profile: PinField
    broker_plan: PinField
    seed: PinField
    rules_in_force: PinField


class RunPinsOut(Model):
    reports: list[ReportPinRow]
    trials: list[TrialPinRow]
    notes: list[str]


# ------------------------------------------------------- source-verified financial figures (T-092)
class NumericFactProposalOut(Model):
    fact_id: str
    issuer_id: str
    security_id: str
    metric_name: str
    period_start: date
    period_end: date
    fiscal_period_label: str
    reporting_basis: Literal["CONSOLIDATED", "STANDALONE"]
    currency: str
    unit_multiplier: int
    raw_numeric_value: float
    sign: Literal[-1, 0, 1]
    extraction_method: str
    document_id: str
    document_revision: int
    page_number: int
    table_or_section_id: str
    row_label: str
    column_label: str
    raw_cell_text: str
    release_ts: datetime | None = None
    source_release_date: date | None = None
    observed_ts: datetime
    source_url: str | None = None
    document_sha256: str | None = None
    revision_number: int
    supersedes_fact_id: str | None = None
    status: Literal["CANDIDATE", "CONFIRMED", "REJECTED"]
    reasons: list[str] = Field(default_factory=list)
    origin: str
    recorded_at: datetime
    benchmark_raw_cell_text: str
    benchmark_expected_signed_value: float
    second_checker_id: str | None = None


class ConfirmedNumericFactOut(Model):
    fact_id: str
    issuer_id: str
    security_id: str
    metric_name: str
    period_start: date
    period_end: date
    fiscal_period_label: str
    reporting_basis: Literal["CONSOLIDATED", "STANDALONE"]
    currency: str
    unit_multiplier: int
    raw_numeric_value: float
    sign: Literal[-1, 0, 1]
    signed_value: float
    scaled_value: float
    extraction_method: str
    document_id: str
    document_revision: int
    page_number: int
    table_or_section_id: str
    row_label: str
    column_label: str
    raw_cell_text: str
    release_ts: datetime | None = None
    source_release_date: date | None = None
    observed_ts: datetime
    verified_at: datetime | None = None
    source_url: str | None = None
    document_sha256: str | None = None
    revision_number: int
    supersedes_fact_id: str | None = None
    second_checker_id: str | None = None
    evidence_sha256: str
    origin: str
    recorded_at: datetime


class NumericDecisionEventOut(Model):
    event_id: str
    fact_id: str
    security_id: str
    origin: str
    recorded_at: datetime
    status: Literal["CANDIDATE", "CONFIRMED", "REJECTED"]
    reasons: list[str] = Field(default_factory=list)
    checker_id: str | None = None


class NumericFactsOut(Model):
    as_of: datetime | None = None
    excluded_other_origin: int
    notes: list[str]
    confirmed: list[ConfirmedNumericFactOut]
    proposals: list[NumericFactProposalOut]
    events: list[NumericDecisionEventOut]


class PaperReadinessOut(Model):
    packet_version: str
    manifest_sha256: str
    code_revision: str
    methods_count: int
    experiments_count: int
    trials_count: int
    promotion_packets_count: int
    scorecards_count: int
    synthetic_or_demo_count: int
    manual_records_count: int = 0
    staged_research_count: int
    real_records_count: int
    real_market_validated: bool
    origin_counts: dict[str, int]
    non_equivalence_statement: str
    disclosed_limitations: list[str]


class NumericFactVerifyIn(Model):
    fact_id: str = Field(min_length=1, max_length=120)
    checker_id: str = Field(min_length=2, max_length=120)
    verified_value: float
    verified_currency: str = Field(min_length=1, max_length=16)
    verified_unit_multiplier: int = Field(gt=0)
    verified_sign: Literal[-1, 0, 1]
    verified_period_end: date
    verified_reporting_basis: Literal["CONSOLIDATED", "STANDALONE"]
    confirmed: bool = False


# --------------------------------------------------------------------------- T-112 collection catch-up
class CollectionRun(Model):
    session_date: date | None = None
    collected_at_utc: datetime | None = None
    capture: str
    status: Literal["succeeded", "failed"] | None = None      # last attempt only
    error: str | None = None


class MissedSession(Model):
    session_date: date
    attempted: bool = False          # a failed snapshot capture exists that day; False means no attempt was recorded
    closing_snapshot: Literal["NOT_RECOVERABLE"]
    history_securities: int
    universe: int | None = None
    history_state: Literal["PENDING", "PARTIAL"]


class CollectionCatchUp(Model):
    state: Literal["UNAVAILABLE", "UP_TO_DATE", "PENDING"]
    reason: str | None = None
    today: date
    today_session: bool
    today_collected: bool
    lookback_days: int
    last_success: CollectionRun | None = None
    last_attempt: CollectionRun | None = None
    missed_sessions: list[MissedSession] = Field(default_factory=list)
    beyond_calendar_dates: list[date] = Field(default_factory=list)
    calendar_covers_through: date | None = None
    calendar_verification: str | None = None
    problems: list[dict[str, str]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- T-134 Gemini Hydrogen embedded agent
class HydrogenToolSpec(Model):
    name: str
    category: str
    description: str
    mutates_state: bool = False
    local_only: bool = False


class HydrogenStatus(Model):
    agent_name: str
    model: str
    mode: Literal["gemini", "local_command"]
    gemini_configured: bool
    key_source: str | None = None
    app_mode: Literal["demo", "real"]
    private_cloud_tools_enabled: bool = False
    tools: list[HydrogenToolSpec] = Field(default_factory=list)


class HydrogenChatIn(Model):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=80)
    confirm_live_quota: bool = False
    ui_context: dict[str, Any] | None = None


class HydrogenToolTrace(Model):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    summary: str = ""
    duration_ms: int = 0


class HydrogenUIAction(Model):
    kind: Literal["navigate", "set_theme", "refresh_ui"]
    label: str
    params: dict[str, Any] = Field(default_factory=dict)


class HydrogenChatOut(Model):
    ok: bool
    session_id: str
    model: str
    mode: Literal["gemini", "local_command"]
    reply: str
    interaction_id: str | None = None
    tool_traces: list[HydrogenToolTrace] = Field(default_factory=list)
    ui_actions: list[HydrogenUIAction] = Field(default_factory=list)


class HydrogenResetIn(Model):
    session_id: str | None = Field(default=None, max_length=80)


class HydrogenResetOut(Model):
    ok: bool
    session_id: str
    message: str



class LakehouseTable(Model):
    name: str
    rows: int


class LakehouseExclusion(Model):
    batch_id: str
    reason: str
    excluded_at: str


class LakehouseSnapshotExclusion(Model):
    batch_id: str
    reason: str


class LakehouseStatus(Model):
    """T-149 B18 / T-150: the research lakehouse behind the terminal grids. The snapshot fields come from the latest
    research snapshot's manifest and are null until one exists; ``batches``/``exclusions`` cover the stored tables; ``ex_post_columns`` are known only after the fact."""
    label: str
    home: str
    schema_version: str
    tables: list[LakehouseTable]
    views: list[str]
    snapshot_id: str | None = None
    snapshot_sha256: str | None = None
    knowledge_ts: str | None = None
    batches: int
    exclusions: list[LakehouseExclusion]
    excluded_batches: list[LakehouseSnapshotExclusion] = []
    ex_post_columns: list[str] = []
    consensus_summary: dict[str, Any] | None = None


class LakehouseAlphaRow(Model):
    isin: str
    ticker: str
    name: str
    last_bar_date: str
    sector: str | None = None
    close: float
    pct_of_52w_high: float
    mom_12_1_pct: float
    vol_60d_ann_pct: float
    down_vol_ann_pct: float
    med_adv_egp_m: float
    market_cap_egp_b: float | None = None
    pe_ttm: float | None = None
    pb_fq: float | None = None
    roe_pct: float | None = None
    div_yield_pct: float | None = None
    mf_score: float
    hdlv_score: float
    hrp_weight_pct: float
    insider_net_shares: float | None = None
    sent_tilt: float | None = None
    flags: list[str] = []
    target_shares: int = 0
    actual_egp: float = 0.0
    est_fee_egp: float = 0.0
    held_in_aer: bool = False
    current_shares: int = 0
    delta_shares: int = 0
    action: str = "TARGET"
    trade_notional_egp: float = 0.0
    trade_fee_egp: float = 0.0
    upcoming_event: str | None = None
    upcoming_event_date: str | None = None
    material_news_count: int = 0
    latest_news_headline: str | None = None
    latest_news_sentiment: str | None = None
    debt_to_mcap_pct: float | None = None
    cash_to_mcap_pct: float | None = None
    shariah_proxy: str = "UNKNOWN"
    quality_score_4: int | None = None
    avg_cost_egp: float | None = None
    unrealized_pnl_egp: float | None = None
    unrealized_pnl_pct: float | None = None
    current_weight_pct: float = 0.0
    price_age_sessions: int = 0
    stale_blocked: bool = False
    liquidity_capped: bool = False
    cash_constrained: bool = False


class LakehouseRegimePoint(Model):
    date: str
    bm_index: float
    sma_10m: float | None = None
    dist_pct: float | None = None
    risk_on: bool | None = None


class TrackerFill(Model):
    tx_id: str | None = None
    ts: str = ""
    ticker: str
    side: Literal["BUY", "SELL", "DEPOSIT", "WITHDRAWAL", "DIVIDEND", "SPLIT"]
    shares: StrictInt = 1
    price: float
    fees: float | None = None
    realized_pnl: float | None = None
    cash_delta: float | None = None
    fee_profile_id: str | None = None
    note: str = ""


class ScannerPortfolioIn(Model):
    positions: dict[str, StrictInt] = Field(default_factory=dict)
    cash_egp: float = 0.0
    excluded_tickers: list[str] = Field(default_factory=list)
    avg_costs: dict[str, float] = Field(default_factory=dict)
    log_fill: TrackerFill | None = None
    alert_drawdown_52w_pct: float = 12.0
    alert_stop_loss_pct: float = 10.0
    fee_profile_id: str | None = None


class ScannerPortfolioOut(Model):
    ok: bool = True
    message: str = ""
    positions: dict[str, int] = Field(default_factory=dict)
    cash_egp: float = 0.0
    excluded_tickers: list[str] = Field(default_factory=list)
    avg_costs: dict[str, float] = Field(default_factory=dict)
    realized_pnl_egp: float = 0.0
    total_fees_egp: float = 0.0
    dividends_received_egp: float = 0.0
    trades: list[TrackerFill] = Field(default_factory=list)
    alert_drawdown_52w_pct: float = 12.0
    alert_stop_loss_pct: float = 10.0
    fee_profile_id: str | None = None
    storage_path: str | None = None


class EodRefreshIn(Model):
    skip_snapshot: bool = False


class EodRefreshOut(Model):
    ok: bool
    message: str
    tv_rows: int = 0
    tv_eod_bars: int = 0
    snapshot_id: str | None = None
    as_of_date: str | None = None
    regime_note: str | None = None
    elapsed_s: float = 0.0


class BacktestMetricSet(Model):
    cagr_pct: float
    ann_vol_pct: float
    sharpe: float
    max_dd_pct: float
    calmar: float
    total_return_pct: float


class BacktestCurvePoint(Model):
    date: str
    strat_nom: float
    bm_nom: float
    strat_real: float
    strat_usd: float
    bm_usd: float
    dd_usd_pct: float
    eq_weight: float


class BacktestAnnualRow(Model):
    year: int
    months: int
    strat_nom_pct: float
    bm_nom_pct: float
    strat_real_pct: float
    strat_usd_pct: float
    bm_usd_pct: float
    alpha_usd_pct: float
    pct_hedged: float
    real_complete: bool = True
    usd_complete: bool = True


class LakehouseAlphaBacktest(Model):
    label: str
    snapshot_id: str
    start_date: str
    end_date: str
    months: int
    sort: str
    top_n: int
    max_sector_pct: float
    shariah_only: bool
    hedge_mode: str
    rt_cost_bps: float
    fee_profile_id: str = "statutory_t1"
    slippage_bps: float = 0.0
    max_adv_participation_pct: float = 10.0
    settlement_sessions: int = 2
    fill_basis: str = "next_close"
    total_fees_egp: float = 0.0
    unfilled_orders_count: int = 0
    liquidity_capped_orders_count: int = 0
    real_data_available: bool = True
    usd_data_available: bool = True
    gold_data_available: bool = True
    tbill_data_available: bool = True
    missing_cpi_months: int = 0
    missing_fx_months: int = 0
    missing_gold_months: int = 0
    missing_tbill_months: int = 0
    data_quality_warnings: list[str] = Field(default_factory=list)
    avg_monthly_turnover_pct: float
    pct_months_hedged: float
    nominal: BacktestMetricSet
    real: BacktestMetricSet
    usd: BacktestMetricSet
    benchmark_usd: BacktestMetricSet
    curve: list[BacktestCurvePoint]
    annual_returns: list[BacktestAnnualRow] = Field(default_factory=list)


class BriefOrderItem(Model):
    ticker: str
    action: str
    delta_shares: int
    close: float
    trade_notional_egp: float
    hrp_weight_pct: float
    shariah_proxy: str


class BriefPickItem(Model):
    ticker: str
    sector: str | None = None
    hrp_weight_pct: float
    close: float
    quality_score_4: int | None = None
    upcoming_event: str | None = None


class TrackerAttributionRow(Model):
    ticker: str
    shares: int
    avg_cost_egp: float | None = None
    last_close: float | None = None
    market_value_egp: float = 0.0
    unrealized_pnl_egp: float = 0.0
    unrealized_pnl_pct: float | None = None
    realized_pnl_egp: float = 0.0
    fees_egp: float = 0.0
    total_pnl_egp: float = 0.0
    trades_count: int = 0
    weight_pct: float = 0.0


class TrackerEquityPoint(Model):
    date: str
    nav_egp: float
    cum_pnl_egp: float
    bm_indexed_egp: float | None = None


class TrackerPerformanceOut(Model):
    as_of_date: str
    cash_egp: float = 0.0
    market_value_egp: float = 0.0
    total_equity_egp: float = 0.0
    unrealized_pnl_egp: float = 0.0
    realized_pnl_egp: float = 0.0
    total_pnl_egp: float = 0.0
    total_fees_egp: float = 0.0
    dividends_received_egp: float = 0.0
    net_contributions_egp: float = 0.0
    twrr_pct: float | None = None
    performance_basis: Literal["ACTUAL_TRACKED", "HYPOTHETICAL_STATIC_HOLDINGS", "EMPTY"] = "EMPTY"
    inception_date: str | None = None
    corporate_actions_applied: list[str] = Field(default_factory=list)
    methodology_note: str = ""
    trades_count: int = 0
    closed_trades_count: int = 0
    win_rate_pct: float | None = None
    avg_win_egp: float | None = None
    avg_loss_egp: float | None = None
    rows: list[TrackerAttributionRow] = Field(default_factory=list)
    equity_curve: list[TrackerEquityPoint] = Field(default_factory=list)
    trades: list[TrackerFill] = Field(default_factory=list)


class DailyActionBrief(Model):
    generated_at: str
    as_of_date: str
    snapshot_id: str
    regime_note: str
    regime_bm_sma_dist_pct: float | None = None
    regime_breadth_126_pct: float | None = None
    data_lag_sessions: int = 0                  # completed sessions after the newest price; 0 = current
    newest_session: str | None = None
    background_note: str | None = None          # tables other than prices that are older than they should be
    tracker_note: str = ""
    tracker_market_value_egp: float = 0.0
    tracker_unrealized_pnl_egp: float = 0.0
    risk_alerts: list[str] = Field(default_factory=list)
    rebalance_orders: list[BriefOrderItem] = Field(default_factory=list)
    shariah_picks: list[BriefPickItem] = Field(default_factory=list)
    markdown: str
    file_path: str | None = None


class LakehouseAlphaScanner(Model):
    label: str
    snapshot_id: str
    snapshot_sha256: str
    as_of_date: str
    universe_count: int
    top_n: int
    sort: str
    min_adv_egp: float
    capital_egp: float = 100_000.0
    equity_budget_egp: float = 100_000.0
    tbill_hedge_egp: float = 0.0
    gold_hedge_egp: float = 0.0
    allocated_egp: float = 0.0
    residual_cash_egp: float = 0.0
    est_total_fees_egp: float = 0.0
    max_sector_pct: float = 30.0
    exclude_insider_sell: bool = True
    exclude_thin_adv: bool = True
    excluded_insider_count: int = 0
    excluded_thin_count: int = 0
    sector_weights: dict[str, float] = {}
    regime_bm_above_10m_sma: bool | None = None
    regime_bm_sma_dist_pct: float | None = None
    regime_breadth_126_pct: float | None = None
    regime_note: str
    insider_flagged_count: int
    thin_adv_count: int
    tv_matched_count: int
    mode: str = "target"
    min_trade_egp: float = 1000.0
    shariah_only: bool = False
    ledger_positions_count: int = 0
    ledger_equity_egp: float = 0.0
    ledger_cash_egp: float = 0.0
    ledger_note: str | None = None
    rebalance_buy_egp: float = 0.0
    rebalance_sell_egp: float = 0.0
    rebalance_net_cash_egp: float = 0.0
    rebalance_fees_egp: float = 0.0
    rebalance_turnover_pct: float = 0.0
    upcoming_events_count: int = 0
    material_news_flagged_count: int = 0
    shariah_pass_count: int = 0
    excluded_tickers: list[str] = Field(default_factory=list)
    ledger_source: str = "ledger"
    regime_series: list[LakehouseRegimePoint] = Field(default_factory=list)
    tracker_market_value_egp: float = 0.0
    tracker_unrealized_pnl_egp: float = 0.0
    tracker_realized_pnl_egp: float = 0.0
    tracker_fees_paid_egp: float = 0.0
    fee_profile_id: str = "statutory_t1"
    max_adv_participation_pct: float = 10.0
    max_price_age_sessions: int = 5
    data_lag_sessions: int = 0                  # completed sessions after the newest price; 0 = current
    newest_session: str | None = None
    background_note: str | None = None          # tables other than prices that are older than they should be
    cash_buffer_pct: float = 0.0
    rebalance_cash_budget_egp: float = 0.0
    cash_constrained: bool = False
    stale_blocked_count: int = 0
    liquidity_capped_count: int = 0
    risk_alerts: list[str] = Field(default_factory=list)
    rows: list[LakehouseAlphaRow]
