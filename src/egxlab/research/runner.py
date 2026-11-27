"""Research evaluation runner (Quant Evaluator role). See DR-006.

``run_hypothesis`` turns a frozen :class:`~egxlab.contracts.Hypothesis` into TrialRecords:

1. the declarative factor (``Hypothesis.formula = {"expr": ...}``) is validated by
   ``features.spec`` - nothing is executed except whitelisted operators;
2. every grid variant is simulated as a long-only top-k equal-weight strategy over the
   research period. At each rebalance session the factor cross-section is computed from
   ``bars_asof(cutoff = end of that session, Africa/Cairo)``; orders are filled by the
   next-eligible-session replay (costs, participation cap, lots, settled cash); the
   replayed Decimal book is marked to closes each session -> float daily net returns;
3. each variant is recorded as a trial (SUCCEEDED, or ERROR with the exception text);
4. a purged walk-forward selects, per fold, the variant with the best training Sharpe;
   OOS returns are the concatenated test segments of the selected variants;
5. promotion metrics (bootstrap CI, DSR with the family's full trial count, cost stress,
   drawdown, turnover, participation) and gates are computed and recorded on one more
   trial (SUCCEEDED if all gates pass, else FAILED);
6. the optional final holdout is read through a ``HoldoutGuard``; accesses across runs are
   counted from the family's trials (``used_holdout``), so a second look is visible.

Reads go only through ``store_ro`` (may be ``Store.open_readonly``); TrialRecords are
written only through ``writer`` via the registry.
"""
from __future__ import annotations

import math
import traceback
from hashlib import sha256
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab import contracts as C
from egxlab.contracts import canonical_json, content_hash, utcnow
from egxlab.db.store import ReadOnlyStore, Store
from egxlab.execution import definition as DEF
from egxlab.execution.fees import cost_model, get_profile, pin_home_profiles, scale_rulebook_fees
from egxlab.execution.replay import ReplayParams, simulate
from egxlab.execution.rules import LAB_SCOPE, RuleBook, TradeContext
from egxlab.features.spec import expr_from_formula, lookback
from egxlab.identity import master
from egxlab.ledger.book import BookState, SettlementPolicy, derive_corporate_action_events
from egxlab.marketdata import bars_asof
from egxlab.research import registry as REG
from egxlab.research import stats as ST
from egxlab.research.validation import HoldoutGuard, final_holdout, purged_walk_forward

CAIRO = DEF.CAIRO
ACCOUNT = "research"
VARIANT_REPLAY_VERSION = REG.VARIANT_REPLAY_VERSION   # "variant-replay/2": point-in-time decision and interval clocks
CONTEXT_MANIFEST_VERSION = "context-manifest/1"   # content hashes of the rules and universe source a run evaluated under
CA_EVENT_TYPES = (C.LedgerEventType.SHARE_ADJUSTMENT, C.LedgerEventType.DIVIDEND_ENTITLEMENT)

DEFAULT_PARAMS: dict[str, Any] = {
    "top_k": 3, "rebalance": 5, "min_adv_egp": 0.0, "liq_window": 20, "cash_buffer": 0.02,
    "min_trade_frac": 0.005, "price_basis": "open",
}
DEFAULT_CONFIG: dict[str, Any] = {
    "params": {}, "grid": [{}], "initial_cash": "1000000", "origin": "REAL", "knowledge": "recorded",
    "allow_rule_origins": ["REAL"], "required_cost_rules": ["COMMISSION", "EXCHANGE_FEE", "TAX"],
    "n_folds": 4, "min_train": 60, "label_horizon": 1, "embargo": 0, "holdout_sessions": 0,
    "evaluate_holdout": False, "block_len": 10, "n_boot": 1000, "ci_level": 0.90, "cost_stress": 2.0,
    "periods_per_year": 252,
    # modeled order fees (egxlab.execution.fees; default EGP 2 per executed order, other fees excluded); broker and
    # plan matter only to a broker-schedule profile and come from the owner's settings, never guessed
    "cost_profile": "owner-flat-egp2", "broker": None, "broker_plan": None,
}


@dataclass
class RunOutcome:
    hypothesis_id: str
    family: str
    trials: list[C.TrialRecord]                  # every trial written by this run, in order
    selection: C.TrialRecord | None              # the walk-forward evaluation trial
    metrics: dict[str, float | None]
    gates: list[REG.GateResult]
    oos_returns: pd.Series
    holdout_accesses: list[dict[str, Any]]
    notes: list[str] = field(default_factory=list)
    continuous: C.TrialRecord | None = None      # the continuous_policy trial (config ``continuous: true``, DR-009)


@dataclass
class _Run:
    params: dict[str, Any]
    obs: list[date]              # observation sessions: return from obs[t] to the next session
    ret: pd.Series               # indexed by obs session
    turnover: pd.Series          # traded notional on the next session / equity at obs session
    participation: pd.Series     # mean fill qty / bar volume on the next session (NaN: no fills)
    n_fills: int
    n_rejections: int
    unknowns: list[str]
    warnings: list[str]
    rejections: list[str] = field(default_factory=list)
    events: list[C.LedgerEvent] = field(default_factory=list)   # the replayed book's events (deposit, fills, actions)
    equity: pd.Series | None = None                               # marked equity per observation session

    def rejection_summary(self, top: int = 3) -> list[str]:
        cnt: dict[str, int] = {}
        for r in self.rejections:
            key = " ".join([w for w in r.split() if not any(c.isdigit() for c in w)][:4])
            cnt[key] = cnt.get(key, 0) + 1
        return [f"{n}x '{k} ...'" for k, n in sorted(cnt.items(), key=lambda kv: -kv[1])[:top]]


# ----------------------------------------------------------------------- helpers
def _finite(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _cutoff(s: date) -> datetime:
    """Decision time: end of the session day in Cairo (after the close, before the next session)."""
    return DEF.decision_cutoff(s)


def interval_bars(store: Store, cal: list[date], d: date, nxt: date, *, knowledge: str, origin: C.Origin
                  ) -> tuple[datetime, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The bars of the interval from decision session ``d`` to the next decision ``nxt`` as known at ``nxt``'s cutoff:
    (cutoff, bars, close pivot, volume pivot). A revision recorded after that cutoff never changes the fills, volume or marks
    the next decision sees (DR-009 section 10.2). Shared by the continuous replay and the legacy variant replay."""
    cut = _cutoff(nxt)
    b = bars_asof(store, cut, knowledge=knowledge, origins=[origin], start=cal[max(0, cal.index(d) - 1)], end=nxt)
    piv = (lambda col: b.pivot(index="session", columns="security_id", values=col).sort_index()) if len(b) else \
        (lambda col: pd.DataFrame())
    return cut, b, piv("close"), piv("volume")


@dataclass
class IntervalView:
    cut: datetime
    bars: pd.DataFrame
    closes: pd.DataFrame
    vol: pd.DataFrame


def scaled_rulebook(rb: RuleBook, multiplier: float) -> RuleBook:
    """Copy of ``rb`` with every money/rate term of COMMISSION / EXCHANGE_FEE / TAX multiplied (cost stress);
    see :func:`egxlab.execution.fees.scale_rulebook_fees`."""
    return scale_rulebook_fees(rb, multiplier)


def _compounded_return_pct(returns: np.ndarray) -> float | None:
    if returns.size == 0 or not np.isfinite(returns).all() or (returns < -1).any():
        return None
    return _finite((np.prod(1.0 + returns) - 1.0) * 100.0)


def _sharpe(r: np.ndarray) -> float | None:
    r = r[~np.isnan(r)]
    if len(r) < 2 or np.std(r, ddof=1) == 0:
        return None
    return float(np.mean(r) / np.std(r, ddof=1))


def _max_dd(r: np.ndarray) -> float | None:
    r = r[~np.isnan(r)]
    if len(r) == 0:
        return None
    eq = np.concatenate([[1.0], np.cumprod(1 + r)])
    return float(np.max(1 - eq / np.maximum.accumulate(eq)))


def _expand_grid(config: dict[str, Any]) -> list[dict[str, Any]]:
    base = {**DEFAULT_PARAMS, **config.get("params", {})}
    return [{**base, **g} for g in (config.get("grid") or [{}])]


def _check_params(p: dict[str, Any]) -> None:
    for k in ("top_k", "rebalance", "liq_window"):
        if not isinstance(p[k], int) or isinstance(p[k], bool) or p[k] < 1:
            raise ValueError(f"param {k} must be a positive integer, got {p[k]!r}")
    if not 0 <= float(p["cash_buffer"]) < 1:
        raise ValueError("cash_buffer must be in [0, 1)")
    if p["price_basis"] not in ("open", "close"):
        raise ValueError("price_basis must be open or close")
    mf = p.get("min_factor")
    if mf is not None and (isinstance(mf, bool) or not isinstance(mf, (int, float)) or not math.isfinite(mf)):
        raise ValueError(f"min_factor must be a finite number or absent, got {mf!r}")


# ------------------------------------------------------------------- data context
class _Context:
    """Read-only data access for one run; the factor cache is shared across variants. With ``cutoff`` every bar is the
    version recorded (``knowledge``) by that instant: the point-in-time view a decision at that cutoff may use."""

    def __init__(self, store_ro: Store, expr: dict, cfg: dict[str, Any], cutoff: datetime | None = None):
        self.store, self.expr, self.cfg = store_ro, expr, cfg
        self.origin = C.Origin(cfg["origin"])
        self.knowledge = cfg["knowledge"]
        self.lookback = lookback(expr)
        self.cutoff = cutoff
        self.bars = bars_asof(store_ro, cutoff, knowledge=self.knowledge, origins=[self.origin])
        if self.bars.empty:
            raise ValueError(f"no {self.origin.value} bars in store")
        self.calendar: list[date] = sorted(set(self.bars["session"]))
        self.closes = self.bars.pivot(index="session", columns="security_id", values="close").sort_index()
        rules = [r for r in store_ro.query(C.MarketRuleVersion)]
        self.rulebook = RuleBook(rules, allow_origins=frozenset(C.Origin(o) for o in cfg["allow_rule_origins"]))
        self.cost_model = cost_model(cfg["cost_profile"], self.rulebook, store=store_ro)
        self.actions = [a for a in store_ro.query(C.CorporateAction) if a.origin == self.origin]
        self._xs: dict[tuple[date, int], DEF.DecisionInputs] = {}
        self._uni: dict[date, list[str]] = {}
        self._tctx: dict[tuple[str, date], TradeContext] = {}
        self._iv: dict[tuple[date, date], IntervalView] = {}

    def interval_view(self, s: date, nxt: date) -> IntervalView:
        """The interval ``(s, nxt]`` as known at ``nxt``'s cutoff on this run's knowledge clock (cached)."""
        key = (s, nxt)
        if key not in self._iv:
            self._iv[key] = IntervalView(*interval_bars(self.store, self.calendar, s, nxt, knowledge=self.knowledge,
                                                        origin=self.origin))
        return self._iv[key]

    def mark_close(self, view: IntervalView, security_id: str, d: date) -> Decimal:
        """A held security's mark on ``d``: its latest close known at the interval's cutoff; with none, an explicit
        failure (the newest stored bar is never used)."""
        col = (view.closes[security_id].loc[:d] if security_id in view.closes.columns else pd.Series(dtype=float)).dropna()
        if not col.empty:
            return Decimal(str(col.iloc[-1]))
        older = bars_asof(self.store, view.cut, knowledge=self.knowledge, origins=[self.origin], security_ids=[security_id],
                          end=d).dropna(subset=["close"])
        if older.empty:
            raise ValueError(f"no close ever observed for held {security_id} by {d}")
        return Decimal(str(older.iloc[-1]["close"]))

    def trade_context(self, security_id: str, s: date) -> TradeContext:
        """Rule applicability context: lab scope (EGX equities) + the security master's currency on ``s``."""
        key = (security_id, s)
        if key not in self._tctx:
            v = master.version_on(self.store, security_id, s)
            self._tctx[key] = LAB_SCOPE.with_(currency=v.currency if v is not None else None,
                                              broker=self.cfg.get("broker"), plan=self.cfg.get("broker_plan"))
        return self._tctx[key]

    def data_hash(self, end: date) -> str:
        df = self.bars[self.bars["session"] <= end]
        cols = ["security_id", "session", "open", "high", "low", "close", "volume", "version"]
        return content_hash([[str(v) for v in row] for row in df[cols].itertuples(index=False, name=None)])

    def rule_versions(self) -> list[str]:
        return sorted(r.rule_id for r in self.rulebook.rules if r.origin in self.rulebook.allow_origins)

    def availability_hash(self, end: date) -> str:
        """When every stored bar version of the run's origin up to ``end`` was recorded and became available (the bar
        hash covers the latest values only; a point-in-time replay also depends on these times)."""
        rows = self.store.conn.execute(
            "SELECT security_id, session, version, recorded_at, available_at FROM price_bars WHERE origin=? AND session<=? "
            "ORDER BY security_id, session, version", (self.origin.value, end.isoformat())).fetchall()
        return content_hash([[str(v) for v in r] for r in rows])

    def actions_hash(self, end: date) -> str:
        """The run origin's corporate actions with any date (announced, ex, record or payment) on or before ``end``, in
        full (verification status included). Actions wholly after ``end`` cannot affect a replay that stops there, so a
        later dividend does not make two evaluations of the same window incomparable."""
        def dated(a: C.CorporateAction) -> bool:
            days = [a.ex_date, a.record_date, a.payment_date, a.announced_at.date() if a.announced_at else None]
            return any(d is not None and d <= end for d in days)
        return content_hash(sorted((a.model_dump(mode="json") for a in self.actions if dated(a)),
                                   key=lambda d: d["action_id"]))

    def context_manifest(self, end: date) -> dict[str, str]:
        """Content hashes of the evaluation context the bar hash (``data_hash``) does not cover: the full market-rule
        records of the allowed origins (``rule_versions`` lists only their ids) and the security-master versions that
        decide the universe up to ``end`` (``universe_version`` is only a description)."""
        rules = sorted(content_hash(r.model_dump(mode="json")) for r in self.rulebook.rules
                       if r.origin in self.rulebook.allow_origins)
        rows = [r[0] for r in self.store.conn.execute(
            "SELECT payload FROM security_versions WHERE valid_from<=? ORDER BY security_id, valid_from, payload",
            (end.isoformat(),))]
        return {"version": CONTEXT_MANIFEST_VERSION, "rules_sha256": content_hash(rules),
                "universe_source_sha256": content_hash(rows)}

    def universe(self, s: date) -> list[str]:
        if s not in self._uni:
            self._uni[s] = master.universe(self.store, s)
        return self._uni[s]

    def decision_inputs(self, s: date, liq_window: int) -> DEF.DecisionInputs:
        """The shared execution definition's point-in-time inputs at decision session ``s`` (cached)."""
        key = (s, liq_window)
        if key not in self._xs:
            self._xs[key] = DEF.decision_inputs(self.store, self.expr, s, self.calendar, lookback_n=self.lookback,
                                                liq_window=liq_window, knowledge=self.knowledge, origin=self.origin,
                                                cutoff=_cutoff(s))
        return self._xs[key]

    def cross_section(self, s: date, liq_window: int) -> tuple[pd.Series, pd.Series, pd.Series]:
        """(factor, median traded value over liq_window, volume at s) from data known at s's close."""
        x = self.decision_inputs(s, liq_window)
        return x.factor, x.liquidity, x.volume


def competition_input_digest(store: Store, origin: C.Origin, config: dict[str, Any], end: date) -> str:
    """Fingerprint complete bar revisions and replay assumptions, including the sealed dates."""
    pinned = pin_home_profiles(store)
    cfg = {**DEFAULT_CONFIG, **config, "origin": origin.value}
    ctx = _Context(pinned, {"field": "close"}, cfg)
    bars = sha256()
    rows = store.conn.execute(
        "SELECT * FROM price_bars WHERE origin=? AND session<=? ORDER BY security_id, session, version",
        (origin.value, end.isoformat()),
    )
    for row in rows:
        bars.update(canonical_json(list(row)).encode("utf-8") + b"\n")
    return content_hash({
        "bars": bars.hexdigest(), "sessions": [d for d in ctx.calendar if d <= end],
        "actions": ctx.actions_hash(end), "context": ctx.context_manifest(end),
        "cost": DEF.cost_identity(cfg["cost_profile"], store=pinned),
    })


# ------------------------------------------------------------------ strategy run
def simulate_variant(ctx: _Context, p: dict[str, Any], end: date, cost_multiplier: float = 1.0) -> _Run:
    """Top-k equal-weight long-only replay of one variant through ``end`` (inclusive)."""
    _check_params(p)
    cal = [d for d in ctx.calendar if d <= end]
    s0 = max(ctx.lookback, p["liq_window"] - 1)
    if s0 >= len(cal) - 2:
        raise ValueError("not enough sessions after the factor/liquidity warm-up")
    fees = ctx.cost_model if cost_multiplier == 1.0 else ctx.cost_model.scaled(cost_multiplier)
    rb = ctx.rulebook
    policy = SettlementPolicy.from_rulebook(rb, cal)
    params = ReplayParams(account_id=ACCOUNT, price_basis=p["price_basis"], max_wait_sessions=min(5, p["rebalance"]),
                          carry_sessions=0, strict=True,
                          required_cost_rules=tuple(C.RuleType(x) for x in ctx.cfg["required_cost_rules"]),
                          origin=ctx.origin, recorded_at=_cutoff(cal[s0]), cost_model=fees)
    dep = C.LedgerEvent(event_id=f"paper:{ACCOUNT}:deposit", lane=C.Lane.PAPER, account_id=ACCOUNT,
                        event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=cal[s0], recorded_at=_cutoff(cal[s0]),
                        amount=Decimal(str(ctx.cfg["initial_cash"])), origin=ctx.origin, entered_by="system:research")
    events: list[C.LedgerEvent] = [dep]
    book = BookState(settlement=policy)
    book.apply(dep)
    book.advance(cal[s0])
    equity = {cal[s0]: float(book.equity({}))}
    notional = {d: 0.0 for d in cal}
    part: dict[date, list[float]] = {}
    n_fills = n_rej = 0
    unknowns: list[str] = []
    warnings: list[str] = []
    rej_reasons: list[str] = []
    rebal = list(range(s0, len(cal), p["rebalance"]))

    def prices(d: date, view: IntervalView) -> dict[str, Decimal]:
        return {sec: ctx.mark_close(view, sec, d) for sec, q in book.shares.items() if q}

    for j, i in enumerate(rebal):
        s = cal[i]
        seg_end = rebal[j + 1] if j + 1 < len(rebal) else len(cal) - 1
        if seg_end <= i:
            break
        # eligibility, ranking and targets are the shared execution definition's (DEF.DEFINITION_VERSION); this legacy
        # replay keeps its own conventions (fee-exclusive conversion, carry 0) but its clocks are point in time
        # (VARIANT_REPLAY_VERSION): the decision (ranking AND sizing closes) reads what was known at s's cutoff, and the
        # interval's fills, volume and marks read the bars known at the next decision's cutoff (the equity at s is the
        # previous interval's mark, i.e. the same cutoff)
        x = ctx.decision_inputs(s, p["liq_window"])
        ranked = DEF.rank(x, p)
        orders = DEF.target_orders(book.shares, ranked, Decimal(str(equity[s])), x.close, p, s)
        seg_days = cal[i + 1: seg_end + 1]
        view = ctx.interval_view(s, cal[seg_end])
        seg_bars = view.bars[(view.bars["session"] >= s) & (view.bars["session"] <= cal[seg_end])]
        res = simulate(orders, seg_bars, rb, book,
                       replace(params, context_for=lambda sec, s=s: ctx.trade_context(sec, s)))
        n_fills += len(res.fills)
        n_rej += len(res.rejections)
        rej_reasons += [r for _, r in res.rejections]
        unknowns += [u for u in res.unknowns if u not in unknowns]
        events += res.fills
        ca = derive_corporate_action_events([a for a in ctx.actions if a.ex_date and a.ex_date <= cal[seg_end]], events,
                                            C.Lane.PAPER, ACCOUNT, allow_origins=(ctx.origin,), recorded_at=params.recorded_at)
        events += ca
        for d in seg_days:                         # incremental marking (same apply order as rebuild)
            for e in [e for e in ca if e.event_date == d] + [e for e in res.fills if e.event_date == d]:
                book.apply(e)
                if e.event_type in (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL):
                    notional[d] += float(e.quantity * e.price)
                    v = view.vol.at[d, e.security_id]
                    part.setdefault(d, []).append(float(e.quantity) / float(v))
            book.advance(d)
            equity[d] = float(book.equity(prices(d, view)))
        if not ca and {x: q for x, q in book.shares.items() if q} != {x: q for x, q in res.book.shares.items() if q}:
            warnings.append(f"marking book differs from replay book after segment {s}")
        stale = [sec for sec, q in book.shares.items() if q and not (
            sec in view.closes.columns and cal[seg_end] in view.closes.index and pd.notna(view.closes.at[cal[seg_end], sec]))]
        if stale:
            warnings.append(f"{cal[seg_end]}: held {stale} marked at last known close (no bar)")
    warnings += [w for w in book.warnings] + [f"book error: {e}" for e in book.errors]
    obs = cal[s0:]
    eq = pd.Series(equity).reindex(obs)
    ret = (eq.shift(-1) / eq - 1.0)
    turn = pd.Series({d: notional[obs[t + 1]] / eq.iloc[t] if t + 1 < len(obs) else np.nan for t, d in enumerate(obs)})
    pp = pd.Series({d: (np.mean(part[obs[t + 1]]) if t + 1 < len(obs) and obs[t + 1] in part else np.nan)
                    for t, d in enumerate(obs)})
    return _Run(p, obs, ret, turn, pp, n_fills, n_rej, unknowns, warnings, rej_reasons, events, eq)


def _run_metrics(r: np.ndarray, turn: np.ndarray, part: np.ndarray, ppy: int) -> dict[str, float | None]:
    r = r[~np.isnan(r)]
    sh = _sharpe(r)
    return {"sessions": len(r), "net_mean": _finite(np.mean(r)) if len(r) else None,
            "net_vol": _finite(np.std(r, ddof=1)) if len(r) > 1 else None, "sharpe": sh,
            "sharpe_ann": None if sh is None else sh * math.sqrt(ppy), "max_drawdown": _max_dd(r),
            "turnover_ann": _finite(np.nanmean(turn) * ppy) if np.isfinite(turn).any() else None,
            "avg_participation": _finite(np.nanmean(part)) if np.isfinite(part).any() else None,
            "max_participation": _finite(np.nanmax(part)) if np.isfinite(part).any() else None}


# ------------------------------------------------------------------- the runner
def run_hypothesis(store_ro: Store, writer: Store, hypothesis: C.Hypothesis, *, config: dict[str, Any], seed: int,
                   code_revision: str, gate_spec: REG.GateSpec | None = None) -> RunOutcome:
    if not writer.writable:
        raise ReadOnlyStore("run_hypothesis needs a writable writer handle for TrialRecords")
    store_ro = pin_home_profiles(store_ro)      # one home fee-profile version for every pricing and recording site
    cfg = {**DEFAULT_CONFIG, **config}
    gate_spec = gate_spec or REG.GateSpec(gate_spec_id="default", origin=C.Origin(cfg["origin"]))
    fam, hid = hypothesis.family, hypothesis.hypothesis_id
    trials: list[C.TrialRecord] = []
    notes: list[str] = []
    origin = C.Origin(cfg["origin"])
    pit = {"knowledge": cfg["knowledge"], "decision_cutoff": "last 23:59:59 Africa/Cairo of the rebalance session (final occurrence if the wall time repeats)",
           "fills": "next eligible session (execution.replay)",
           "cost_model": get_profile(cfg["cost_profile"], store=store_ro).describe(),
           "labelled_retrospective": cfg["knowledge"] == "available"}
    common = dict(code_revision=code_revision, seed=seed, origin=origin)
    ctx_box: dict[str, Any] = {"data_hash": "unavailable", "rules": [], "universe": "unavailable", "availability": "unavailable"}

    def record(cfg_v: dict[str, Any], split: dict[str, Any], status: C.TrialStatus, metrics: dict[str, Any],
               error: str | None, started: datetime, used_holdout: bool = False) -> C.TrialRecord:
        n = REG.next_trial_number(writer, fam)
        t = C.TrialRecord(trial_id=f"tr_{content_hash([fam, n, hid])[:24]}", hypothesis_id=hid, family=fam, trial_number=n,
                          config=cfg_v, config_hash=content_hash(cfg_v), data_hash=ctx_box["data_hash"],
                          universe_version=ctx_box["universe"], rule_versions=ctx_box["rules"], split_spec=split,
                          used_holdout=used_holdout, status=status, metrics={k: _finite(v) for k, v in metrics.items()},
                          error=error, started_at=started, finished_at=utcnow(), **common)
        REG.record_trial(writer, t)
        trials.append(t)
        return t

    def err(e: BaseException) -> str:
        return f"{type(e).__name__}: {e}\n" + "".join(traceback.format_exception(e)[-3:])[-1500:]

    started = utcnow()
    run_cfg = {k: v for k, v in cfg.items() if k not in ("grid", "params")}
    # ---- preconditions: frozen hypothesis, valid restricted spec, readable data
    try:
        status = REG.hypothesis_status(writer, hid) or REG.hypothesis_status(store_ro, hid) or hypothesis.status
        if status not in (C.HypothesisStatus.FROZEN, C.HypothesisStatus.EVALUATING):
            raise ValueError(f"hypothesis {hid} is {status.value}, not FROZEN")
        expr = expr_from_formula(hypothesis.formula)
        competition_id = cfg.get("competition_campaign_id")
        cutoff = _cutoff(date.fromisoformat(cfg["research_end"])) if competition_id else None
        ctx = _Context(store_ro, expr, cfg, cutoff=cutoff)
        calendar = list(ctx.calendar)
        if cfg.get("research_end"):
            # a date frozen by a research campaign: sessions after it are never part of this run's research period,
            # however much data arrives later (a session count would move the boundary as the calendar grows)
            pinned = date.fromisoformat(str(cfg["research_end"]))
            calendar = [d for d in calendar if d <= pinned]
            if len(calendar) < 2:
                raise ValueError(f"research_end {pinned} leaves fewer than 2 sessions of {origin.value} data")
        if cfg["holdout_sessions"]:
            research_cal, guard = final_holdout(calendar, int(cfg["holdout_sessions"]))
        else:
            research_cal, guard = calendar, None
        research_end = research_cal[-1]
        ctx_box.update(data_hash=ctx.data_hash(research_end), rules=ctx.rule_versions(),
                       availability=ctx.availability_hash(research_end),
                       universe=f"identity.master.universe(LISTED)@rebalance; origin={origin.value}")
        run_cfg["context_manifest"] = ctx.context_manifest(research_end)   # every trial of this run carries it
    except Exception as e:  # noqa: BLE001 - every failure is recorded
        t = record({"stage": "setup", **run_cfg, "formula": hypothesis.formula}, {"kind": "setup", **pit},
                   C.TrialStatus.ERROR, {}, err(e), started)
        return RunOutcome(hid, fam, trials, None, {}, [], pd.Series(dtype=float), [], [f"setup failed: {e}"])
    split_full = {"kind": "full_research_period", "research": [research_cal[0].isoformat(), research_end.isoformat(),
                                                               len(research_cal)], **pit}

    def continuous_stage(obs: list[date], folds: list[Any]) -> C.TrialRecord:
        """DR-009 (opt-in ``continuous: true``): every distinct candidate replayed as one continuous book on the policy's
        basis (``continuous_candidate`` trials: the comparable trial Sharpes), then the frozen schedule (one candidate:
        FIXED_CANDIDATE; several: a point-in-time selection policy) in one base and one cost-stress book
        (``continuous_policy``). The stitched ``walk_forward_selection`` trial above stays a diagnostic."""
        from egxlab.research import continuous as CR

        cands: list[dict[str, Any]] = []
        for g in sorted(variant_cfg):
            body = DEF.definition(expr, variant_cfg[g]["params"], cfg, origin.value)
            if DEF.definition_id(body) not in {DEF.definition_id(c) for c in cands}:
                cands.append(body)
        tested = [f for f in folds if f.test_idx]
        basis = {"version": CR.CONTINUOUS_VERSION, "first_decision": tested[0].training_cutoff.isoformat(),
                 "end": obs[tested[-1].test_idx[-1]].isoformat(), "data_hash": ctx_box["data_hash"],
                 "initial_cash": str(cfg["initial_cash"]), "cadence": CR.CADENCE_RULE}
        common_cfg = {**run_cfg, "formula": hypothesis.formula, "basis": basis, "basis_hash": content_hash(basis)}
        # comparison-context/1 (audit of 2423501, F2): the invariant evaluation context every comparable Sharpe must share,
        # built by the same function approval verification checks it with
        from egxlab.research import strategy_binding as SB
        context = SB.comparison_context(
            origin=origin.value, cfg=common_cfg, data_hash=ctx_box["data_hash"], code_revision=code_revision,
            rule_versions=ctx_box["rules"], universe_version=ctx_box["universe"], research=split_full["research"],
            evidence={"availability_sha256": ctx.availability_hash(research_end),
                      "calendar_sha256": content_hash([d.isoformat() for d in research_cal]),
                      "actions_sha256": ctx.actions_hash(research_end),
                      "cost_identity": DEF.cost_identity(cfg["cost_profile"], store=store_ro)})
        common_cfg.update(comparison_context=context, comparison_context_hash=content_hash(context))

        def diagnostics(r: Any) -> dict[str, Any]:
            """What a continuous book flagged without withholding (unknown rules, untested limit locks, unknown
            settlement, marks at a last known close), kept with the trial; the counts are also metrics."""
            return {"diagnostics": {"unknowns": r.unknowns[:20], "n_unknowns": len(r.unknowns),
                                    "warnings": r.warnings[:20], "n_warnings": len(r.warnings)}}
        split = {"kind": "continuous_replay", "basis": basis, "research": split_full["research"], **pit}
        cand_ids: list[str] = []
        for ci, body in enumerate(cands):
            stc = utcnow()
            ccfg = {"stage": "continuous_candidate", "candidate": ci, "definition": body,
                    "definition_id": DEF.definition_id(body), **common_cfg}
            try:
                sch = CR.fixed_schedule(body, obs, folds)
                run = CR.run_continuous(store_ro, cfg, sch, ctx=ctx)
                why = "; ".join(run.withheld)
                cand_ids.append(record({**ccfg, "schedule_hash": sch.schedule_hash}, {**split, **diagnostics(run)},
                                       C.TrialStatus.FAILED if why else C.TrialStatus.SUCCEEDED,
                                       run.metrics(cfg["periods_per_year"]), f"RESULT_WITHHELD: {why}" if why else None,
                                       stc).trial_id)
            except Exception as e:  # noqa: BLE001 - every attempt is a trial
                cand_ids.append(record(ccfg, split, C.TrialStatus.ERROR, {}, err(e), stc).trial_id)
        pcfg: dict[str, Any] = {"stage": "continuous_policy", "candidates": cands, "candidate_trial_ids": cand_ids,
                                **common_cfg, "gate_spec": gate_spec.model_dump(mode="json"),
                                "variant_trial_ids": [variant_ids[g] for g in sorted(variant_cfg)]}
        stp = utcnow()
        try:
            sched = CR.fixed_schedule(cands[0], obs, folds) if len(cands) == 1 else \
                CR.select_schedule(store_ro, cfg, cands, obs, folds)
            pcfg.update(unit=sched.unit, selection_rule=sched.selection, schedule=sched.body(),
                        schedule_hash=sched.schedule_hash,
                        rules_in_force=DEF.rules_in_force(ctx.rulebook, research_end, DEF.scope_context(cands[0]),
                                                          cost_profile=cfg["cost_profile"], store=store_ro))
            mult = float(cfg["cost_stress"])
            if not math.isfinite(mult) or mult <= 0:
                raise ValueError(f"cost_stress must be a finite positive multiplier, got {cfg['cost_stress']!r}")
            base = CR.run_continuous(store_ro, cfg, sched, ctx=ctx)
            stress = CR.run_continuous(store_ro, cfg, sched, mult, ctx=ctx)     # the same frozen schedule
            m = base.metrics(cfg["periods_per_year"])
            m["oos_sessions"] = m.pop("sessions")
            clean = base.returns.to_numpy(float)
            clean = clean[~np.isnan(clean)]
            ci = ST.bootstrap_ci(clean, "mean", block_len=cfg["block_len"], n_boot=cfg["n_boot"], level=cfg["ci_level"],
                                 seed=seed)
            m.update(net_mean_ci_low=ci.lower, net_mean_ci_high=ci.upper)
            # comparable basis (DR-009 section 8): stored continuous_candidate trials evaluated in exactly this comparison
            # context (comparison-context/1), one Sharpe per distinct definition; caller-supplied Sharpes are not used.
            # The raw attempt count (every family trial, errors and other contexts included) is kept apart; D1 withholds
            # the deflation with fewer than two comparable Sharpes.
            fam_trials = REG.family_trials(writer, fam)
            comparable = SB.comparable_candidates(writer, fam, REG.next_trial_number(writer, fam), context)
            trial_sr = [float(v.metrics["sharpe"]) for v in comparable.values()]
            pcfg["comparable_trial_ids"] = sorted(v.trial_id for v in comparable.values())
            n_trials = len(fam_trials) + 1
            extra = int((cfg.get("search_accounting") or {}).get("extra_trials", 0))
            if extra < 0:
                raise ValueError("search_accounting.extra_trials must be >= 0")
            var_ok = len(trial_sr) > 1
            var_sr = float(np.var(trial_sr, ddof=1)) if var_ok else None
            if m["sharpe"] is not None and not var_ok:
                m.update(dsr=None, dsr_unavailable_few_trials=1.0)
            elif m["sharpe"] is not None:
                d = ST.deflated_sharpe_ratio(m["sharpe"], len(clean), n_trials + extra, var_sr, float(sps.skew(clean)),
                                             float(sps.kurtosis(clean, fisher=False)))
                m.update(dsr=d.dsr, dsr_sr0=d.sr0, oos_skew=d.skew, oos_kurtosis=d.kurtosis)
            else:
                m["dsr"] = None
            m.update(n_trials_family=n_trials, n_trials_search=n_trials + extra, var_trial_sharpes=var_sr,
                     var_trial_sharpes_unavailable=float(not var_ok), n_trial_sharpes=len(trial_sr))
            m["net_mean_cost_stress"] = _finite(np.nanmean(stress.returns.to_numpy(float)))
            m["cost_stress_multiplier"] = mult
            if mult == REG.COST_STRESS_REQUIRED:
                m["net_mean_2x_cost"] = m["net_mean_cost_stress"]
            m.update(stress_fees_total=float(stress.fees_total), holdout_accesses=len(holdout_log))
            gates = REG.evaluate_gates(gate_spec, m, len(holdout_log))
            m.update({f"gate_{g.name}": float(g.passed) for g in gates})
            withheld = base.withheld + [w for w in stress.withheld if w not in base.withheld]
            why = (["RESULT_WITHHELD: " + "; ".join(withheld)] if withheld else []) + \
                  (["gates failed: " + ", ".join(g.name for g in gates if not g.passed)] if not all(g.passed for g in gates) else [])
            notes.append(f"continuous {sched.unit}: {len(sched.decisions)} decisions, {base.switches} switches, fees "
                         f"{base.fees_total} (stress {stress.fees_total}) after modeled fees"
                         + (f"; withheld: {withheld[0]}" if withheld else ""))
            return record(pcfg, {**split, "selections": list(sched.selections), "fold_specs": list(sched.folds),
                                 "decisions": len(sched.decisions), "switches": base.switches, **diagnostics(base),
                                 "stress_diagnostics": diagnostics(stress)["diagnostics"]},
                          C.TrialStatus.FAILED if why else C.TrialStatus.SUCCEEDED, m, "; ".join(why) or None, stp)
        except Exception as e:  # noqa: BLE001 - recorded, never silently dropped
            notes.append(f"continuous stage ERROR: {type(e).__name__}: {e}")
            return record(pcfg, split, C.TrialStatus.ERROR, {}, err(e), stp)

    # ---- every grid variant is a trial
    runs: dict[int, _Run] = {}
    variant_cfg: dict[int, dict[str, Any]] = {}
    variant_ids: dict[int, str] = {}           # this run's variant trials: the exact supporting records of its selection
    for gi, p in enumerate(_expand_grid(cfg)):
        st = utcnow()
        vcfg = {"stage": "variant", "variant": gi, "params": p, **run_cfg, "formula": hypothesis.formula,
                "variant_replay": VARIANT_REPLAY_VERSION, "variant_replay_availability_sha256": ctx_box["availability"]}
        variant_cfg[gi] = vcfg
        try:
            run = simulate_variant(ctx, p, research_end)
            runs[gi] = run
            m = _run_metrics(run.ret.to_numpy(float), run.turnover.to_numpy(float), run.participation.to_numpy(float),
                             cfg["periods_per_year"])
            m.update(n_fills=run.n_fills, n_rejections=run.n_rejections, n_unknown_rules=len(run.unknowns))
            variant_ids[gi] = record(vcfg, split_full, C.TrialStatus.SUCCEEDED, m, None, st).trial_id
            notes += [f"variant {gi}: {u}" for u in run.unknowns[:3]] + [f"variant {gi}: {w}" for w in run.warnings[:3]] \
                + [f"variant {gi} rejections: {x}" for x in run.rejection_summary()]
        except Exception as e:  # noqa: BLE001
            variant_ids[gi] = record(vcfg, split_full, C.TrialStatus.ERROR, {}, err(e), st).trial_id
            notes.append(f"variant {gi} ERROR: {type(e).__name__}: {e}")

    # ---- walk-forward selection + promotion metrics (one more trial)
    st = utcnow()
    net_selection = cfg.get("selection_objective") == "net_return"
    selection_basis = "compounded net return" if net_selection else "Sharpe"
    sel_cfg = {"stage": "walk_forward_selection", "variants": [variant_cfg[g]["params"] for g in sorted(variant_cfg)],
               "selection_rule": f"max training {selection_basis} per fold (ties: lowest variant index)", **run_cfg,
               "formula": hypothesis.formula, "gate_spec": gate_spec.model_dump(mode="json"),
               "variant_trial_ids": [variant_ids[g] for g in sorted(variant_cfg)],
               "variant_replay": VARIANT_REPLAY_VERSION, "variant_replay_availability_sha256": ctx_box["availability"]}
    holdout_log: list[dict[str, Any]] = [{"trial_id": t.trial_id, "trial_number": t.trial_number, "prior": True}
                                         for t in REG.family_trials(writer, fam) if t.used_holdout]
    used = False                       # set as soon as the guard is read, so an error afterwards is still flagged
    try:
        if not runs:
            raise RuntimeError("no variant ran successfully; nothing to select")
        any_run = next(iter(runs.values()))
        obs = any_run.obs
        if any(r.obs != obs for r in runs.values()):
            raise RuntimeError("variants have different observation calendars (warm-up differs); use one liq_window")
        folds = purged_walk_forward(obs, int(cfg["label_horizon"]), int(cfg["n_folds"]), int(cfg["embargo"]),
                                    int(cfg["min_train"]))
        oos_idx, oos_sel, fold_specs = [], [], []
        for f in folds:
            tr = [obs[i] for i in f.train_idx]
            returns = {g: r.ret.loc[tr].to_numpy(float) for g, r in runs.items()}
            sharpes = {g: _sharpe(values) for g, values in returns.items()}
            scores = {g: _compounded_return_pct(values) for g, values in returns.items()} if net_selection else sharpes
            if net_selection and all(score is None for score in scores.values()):
                raise ValueError("no variant has a complete training return series")
            best = max(sorted(scores), key=lambda g: (scores[g] if scores[g] is not None else -np.inf, -g))
            te = [obs[i] for i in f.test_idx]
            oos_idx += te
            oos_sel += [best] * len(te)
            sel_cfg["deployable_params"] = runs[best].params   # latest fold's choice = what the daily lane would run
            fold_specs.append({**f.spec(), "selected_variant": best, "train_sharpe": sharpes[best]})
            if net_selection:
                fold_specs[-1]["train_net_return_pct"] = scores[best]
        pick = lambda attr, sel_runs: np.array([getattr(sel_runs[g], attr).loc[d] for d, g in zip(oos_idx, oos_sel)],  # noqa: E731
                                               dtype=float)
        oos = pick("ret", runs)
        m = _run_metrics(oos, pick("turnover", runs), pick("participation", runs), cfg["periods_per_year"])
        m["oos_sessions"] = m.pop("sessions")
        if net_selection:
            m["development_net_return_pct"] = _compounded_return_pct(oos)
        ci = ST.bootstrap_ci(oos[~np.isnan(oos)], "mean", block_len=cfg["block_len"], n_boot=cfg["n_boot"],
                             level=cfg["ci_level"], seed=seed)
        m.update(net_mean_ci_low=ci.lower, net_mean_ci_high=ci.upper)
        # DSR with the family's full trial count (incl. errors and this trial) and variance of trial Sharpes
        fam_trials = REG.family_trials(writer, fam)
        if competition_id:
            fam_trials = [t for t in fam_trials if (t.config or {}).get("competition_campaign_id") == competition_id]
        end_iso = research_end.isoformat()

        def within(t: C.TrialRecord) -> bool:
            # with a pinned research end, a trial whose own window reaches later sessions must not shape this run's
            # statistics (it would carry information from after the research period)
            r = (t.split_spec or {}).get("research")
            return not cfg.get("research_end") or (isinstance(r, (list, tuple)) and len(r) >= 2 and str(r[1]) <= end_iso)
        # only variant trials replayed under the current point-in-time clocks give a Sharpe to the spread (earlier ones read
        # later revisions); every trial still counts in n_trials
        trial_sr = REG.variant_sharpes([t for t in fam_trials if within(t)])
        n_trials = len(fam_trials) + 1
        # an adaptive search (research campaign) also counts its trials outside this family and earlier trials of the
        # same structure under other names, and takes the spread of trial Sharpes from that whole search; the count only
        # grows, so renaming a family cannot restore credit
        sa = cfg.get("search_accounting") or {}
        extra = int(sa.get("extra_trials", 0))
        if extra < 0:
            raise ValueError("search_accounting.extra_trials must be >= 0")
        trial_sr += [float(x) for x in sa.get("trial_sharpes", []) if x is not None and math.isfinite(float(x))]
        n_search = n_trials + extra
        # the spread of trial Sharpes needs at least two valid ones; with fewer it is UNAVAILABLE (None), which is not the
        # same as an estimated zero, and no value is invented for it
        var_ok = len(trial_sr) > 1
        var_sr = float(np.var(trial_sr, ddof=1)) if var_ok else None
        clean = oos[~np.isnan(oos)]
        if m["sharpe"] is not None and not var_ok:
            # fewer than two trial Sharpes, with or without search accounting: the deflation cannot be estimated, so it
            # is withheld (and the gate fails) rather than silently reduced to an undeflated probability
            m.update(dsr=None, dsr_unavailable_few_trials=1.0)
        elif m["sharpe"] is not None:
            d = ST.deflated_sharpe_ratio(m["sharpe"], len(clean), n_search, var_sr, float(sps.skew(clean)),
                                         float(sps.kurtosis(clean, fisher=False)))
            m.update(dsr=d.dsr, dsr_sr0=d.sr0, oos_skew=d.skew, oos_kurtosis=d.kurtosis)
        else:
            m["dsr"] = None
        m.update(n_trials_family=n_trials, n_trials_search=n_search, var_trial_sharpes=var_sr,
                 var_trial_sharpes_unavailable=float(not var_ok), n_trial_sharpes=len(trial_sr))
        # cost stress: re-run the selected variants (same schedule) with every modeled cost scaled by the multiplier.
        # The gate's metric net_mean_2x_cost means exactly REG.COST_STRESS_REQUIRED x modeled costs; any other multiplier
        # is recorded under its own name and never fills the 2x gate (a reduced stress cannot pass it)
        mult = float(cfg["cost_stress"])
        if not math.isfinite(mult) or mult <= 0:
            raise ValueError(f"cost_stress must be a finite positive multiplier, got {cfg['cost_stress']!r}")
        stress = {g: simulate_variant(ctx, runs[g].params, research_end, mult) for g in set(oos_sel)}
        s_oos = pick("ret", stress)
        m["net_mean_cost_stress"] = _finite(np.nanmean(s_oos))
        m["cost_stress_multiplier"] = mult
        if mult == REG.COST_STRESS_REQUIRED:
            m["net_mean_2x_cost"] = m["net_mean_cost_stress"]
        # final holdout: at most one look; every look is recorded and counted family-wide
        if guard is not None and cfg["evaluate_holdout"]:
            final_g = oos_sel[-1]
            ho_sessions = guard.access("research.runner", f"final holdout of {hid} variant {final_g}")
            used = True
            a = guard.log[-1]
            holdout_log.append({"who": a.who, "purpose": a.purpose, "at": a.at.isoformat(), "prior": False})
            full = simulate_variant(ctx, runs[final_g].params, ctx.calendar[-1])
            ho = full.ret.reindex(list(ho_sessions)).to_numpy(float)
            ho = ho[~np.isnan(ho)]
            m.update(holdout_sessions=len(ho), holdout_net_mean=_finite(np.mean(ho)) if len(ho) else None,
                     holdout_sharpe=_sharpe(ho))
        m["holdout_accesses"] = len(holdout_log)
        gates = REG.evaluate_gates(gate_spec, m, len(holdout_log))
        m.update({f"gate_{g.name}": float(g.passed) for g in gates})
        ok = all(g.passed for g in gates)
        split = {"kind": "purged_walk_forward", "folds": fold_specs, "label_horizon": cfg["label_horizon"],
                 "embargo": cfg["embargo"], "oos_concat": "test segments of the per-fold selected variant",
                 "research": split_full["research"],
                 "holdout": None if guard is None else {"n_sessions": guard.n_sessions, "accessed_this_run": used,
                                                         "family_accesses": len(holdout_log)}, **pit}
        if m.get("avg_participation") is not None:
            notes.append(f"capacity: OOS fills used on average {m['avg_participation']:.2%} of session volume "
                         f"(max {m['max_participation']:.2%}) at initial cash {cfg['initial_cash']}")
        sel = record(sel_cfg, split, C.TrialStatus.SUCCEEDED if ok else C.TrialStatus.FAILED, m,
                     None if ok else "gates failed: " + ", ".join(g.name for g in gates if not g.passed), st, used)
        oos_series = pd.Series(oos, index=oos_idx, name="oos_net_return")
        cont = None
        if cfg.get("continuous"):
            stc = utcnow()
            try:
                cont = continuous_stage(obs, folds)
            except Exception as e:  # noqa: BLE001 - a failure before the stage's own trials is its own ERROR trial
                notes.append(f"continuous stage ERROR: {type(e).__name__}: {e}")
                cont = record({"stage": "continuous_policy", **run_cfg, "formula": hypothesis.formula},
                              {"kind": "continuous_replay", "research": split_full["research"], **pit},
                              C.TrialStatus.ERROR, {}, err(e), stc)
        return RunOutcome(hid, fam, trials, sel, sel.metrics, gates, oos_series, holdout_log, notes, cont)
    except Exception as e:  # noqa: BLE001
        sel = record(sel_cfg, {"kind": "purged_walk_forward", "research": split_full["research"], **pit}, C.TrialStatus.ERROR,
                     {}, err(e), st, used)
        return RunOutcome(hid, fam, trials, sel, {}, [], pd.Series(dtype=float), holdout_log,
                          notes + [f"selection ERROR: {e}"])


__all__ = ["run_hypothesis", "RunOutcome", "simulate_variant", "scaled_rulebook", "DEFAULT_CONFIG", "DEFAULT_PARAMS"]
