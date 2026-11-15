"""Director: the daily-operation lane.

dated evidence → approved features/models → portfolio and risk checks → source-backed report →
owner's decision → manual fill ledger.

Properties:
* **Idempotent.** The run id is derived from (mode, session, profile, strategy). If a COMPLETE
  run exists, its stored report is returned, and a retry neither duplicates records nor
  re-issues forecasts.
* **Knowledge-time safe.** Everything is read as of ``issued_at``, using the ``recorded`` clock.
* **Recoverable.** Each stage is guarded. A failure becomes a coverage flag and the run ends
  PARTIAL with whatever was produced. A provider outage or exhausted budget only removes
  interpretation.
* **Mode separation.** Real mode admits only REAL/MANUAL records and REAL rules, with no
  synthetic fallback. Demo mode admits DEMO/FIXTURE records only, and every output is
  labelled.
"""
from __future__ import annotations

import json
import subprocess
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from egxlab import contracts as C
from egxlab.agents.attempts import StoreJournal, attempts_where, usage_summary
from egxlab.agents.providers import MockProvider, RunBudget, make_provider, ProviderUnavailable
from egxlab.agents.roles import analyse_news, write_narrative
from egxlab.config import ROOT, Settings
from egxlab.contracts import canonical_json, content_hash, utcnow
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.execution.fees import cost_model_for, round_trip
from egxlab.execution.rules import LAB_SCOPE, RuleBook, TradeContext, UnknownRule
from egxlab.features.baseline import baseline_feature_set
from egxlab.features.ops import evaluate
from egxlab.features.snapshots import build_panels, compute_snapshots
from egxlab.forecast import baselines
from egxlab.identity import master
from egxlab.ledger import writer as lw
from egxlab.ledger.book import BookState, SettlementPolicy, derive_corporate_action_events, rebuild
from egxlab.marketdata import bars_asof
from egxlab.news import news_spans
from egxlab.portfolio.decide import SizingInput, capped_equal_weight, decide, forecast_confidence
from egxlab.portfolio.risk import assess_security, load_profiles
from egxlab.report.render import to_html, to_markdown
from egxlab.research import registry
from egxlab.research.scoring import evaluate_mature

PRIMARY_MODEL = "baseline.empirical.v1"


def _git_rev() -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


class DailyReport(C.Record):
    report_id: str
    run_id: str
    as_of_session: date
    issued_at: datetime
    mode: str
    origin: C.Origin
    body: dict[str, Any]
    numeric_hash: str


@dataclass
class RunResult:
    report: DailyReport
    status: str
    reused: bool
    paths: dict[str, Path]


def _test_pause_after_start() -> None:
    """Verification hook: ``EGXLAB_TEST_PAUSE_AFTER_RUN_START=<seconds>`` (max 30) holds a run after it is registered
    as STARTED, so the self-check can kill the process at a provably mid-run point. Unset in normal operation."""
    import os
    import time

    v = os.environ.get("EGXLAB_TEST_PAUSE_AFTER_RUN_START")
    if v:
        time.sleep(min(float(v), 30.0))


def origins_for(mode: str) -> set[C.Origin]:
    return {C.Origin.DEMO, C.Origin.FIXTURE} if mode == "demo" else {C.Origin.REAL, C.Origin.MANUAL}


def rulebook_for(store: Store, mode: str) -> RuleBook:
    rules = store.query(C.MarketRuleVersion)
    allow = {C.Origin.FIXTURE, C.Origin.DEMO} if mode == "demo" else {C.Origin.REAL}
    # The RuleBook itself enforces usability: REAL rules need VERIFIED + primary evidence (sha256), and a
    # known-but-unverified version blocks rather than silently falling back. Unknown rules block dependent claims.
    return RuleBook([r for r in rules if r.origin in allow], allow_origins=frozenset(allow))


def trade_context(store: Store, security_id: str | None, on_date: date, settings: Settings | None = None) -> TradeContext:
    """Rule applicability context from what is known: the lab scope (EGX equities), the security master's currency and,
    when the owner configured them, broker and plan. Segment is not recorded anywhere yet, so segment-scoped rules block;
    an unset broker or plan blocks rules scoped on them."""
    v = master.version_on(store, security_id, on_date) if security_id else None
    return LAB_SCOPE.with_(currency=v.currency if v is not None else None,
                           broker=settings.broker if settings else None, plan=settings.broker_plan if settings else None)


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if v != v else v


# --------------------------------------------------------------------------- run
def _failed_day_checkpoint(settings: Settings, run_id: str | None, error: Exception, as_of: date | None,
                           backup_dir: Path) -> dict[str, Any]:
    """Best-effort isolated backup on an unhandled daily run failure; never masks the original exception."""
    from egxlab.ops import backup

    try:
        return backup.create_failed_day_checkpoint(
            settings.home,
            settings.db_path.name,
            backup_dir,
            run_id=run_id,
            error=error,
            as_of=as_of,
        )
    except Exception as exc:  # noqa: BLE001 - best-effort checkpoint must never hide run failure
        return {
            "ok": False,
            "manifest_ok": False,
            "backup_dir": None,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }


def run_daily(store: Store, settings: Settings, *, as_of: date | None = None, issued_at: datetime | None = None,
              mock: MockProvider | None = None, force_new_run: bool = False,
              knowledge: str = "recorded", failed_day_backup_dir: Path | None = None) -> RunResult:
    """``knowledge="available"`` (retrospective replay on the source-availability clock) is DEMO-only and labelled.

    Run state: a registered run ends COMPLETE or PARTIAL (finalized). An unexpected ``Exception`` after the run is registered
    records an UNFINISHED run (STARTED or FAILED) as FAILED, even when its report is already stored (then the detail carries
    the ``report_id`` and says the failure came after the report was stored; the report is never modified). A finalized run
    keeps its status and detail. The original exception object is re-raised, with the recording outcome attached as
    ``egx_run_state`` (``{"run_id", "outcome", "reason", "log_written"}``; outcome ``recorded_failed``, ``finalized_kept``,
    ``not_recorded`` or ``not_registered``). Logging the traceback is best effort and independent of the database update;
    neither can mask the original exception. A FAILED run is restartable like a STARTED one, and the retry sets the final
    status. An interrupt that is not an ``Exception`` (KeyboardInterrupt, SystemExit) records nothing: the run stays STARTED
    and the same-run retry recovers it."""
    started: list[str] = []
    try:
        return _run_daily(store, settings, started, as_of=as_of, issued_at=issued_at, mock=mock, force_new_run=force_new_run,
                          knowledge=knowledge)
    except Exception as e:  # noqa: BLE001 - recorded, then the same exception object is re-raised
        state = _record_failed_run(store, settings, started[0] if started else None, e, traceback.format_exc())
        if failed_day_backup_dir is not None:
            state["failed_day_backup"] = _failed_day_checkpoint(
                settings, started[0] if started else None, e, as_of, Path(failed_day_backup_dir)
            )
        try:
            e.egx_run_state = state     # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - an exception type that refuses attributes still propagates unchanged
            pass
        raise


def _record_failed_run(store: Store, settings: Settings, run_id: str | None, error: Exception, trace: str) -> dict[str, Any]:
    """Record a failure and report what happened; never raises. The traceback log (best effort) and the database update are
    independent: a logging error does not skip the update, and a database error does not mask the original exception."""
    if run_id is None:
        return {"run_id": None, "outcome": "not_registered", "reason": "the failure happened before the run was registered",
                "log_written": False}
    log_error: str | None = None
    try:
        (Path(settings.home) / "logs").mkdir(parents=True, exist_ok=True)
        with (Path(settings.home) / "logs" / f"{run_id}.log").open("a", encoding="utf-8") as fh:
            fh.write(trace)
    except Exception as le:  # noqa: BLE001
        log_error = f"{type(le).__name__}: {le}"
    state = {"run_id": run_id, "log_written": log_error is None}
    try:
        row = store.run(run_id)
        if row is not None and row["status"] in ("COMPLETE", "PARTIAL"):
            return {**state, "outcome": "finalized_kept",
                    "reason": f"the run was already finalized as {row['status']}; its status and detail are unchanged"}
        detail: dict[str, Any] = {"error": f"{type(error).__name__}: {error}"}
        if log_error is None:
            detail["log"] = f"logs/{run_id}.log"
        else:
            detail["log"] = None
            detail["log_error"] = log_error
        reports = store.query(DailyReport, where="json_extract(payload,'$.run_id')=?", params=(run_id,))
        if reports:
            detail["report_id"] = reports[-1].report_id
            detail["note"] = ("the failure happened after the report was stored (publication or finishing); "
                              "the stored report is unchanged")
        with store.tx():
            store.finish_run(run_id, "FAILED", detail)
        return {**state, "outcome": "recorded_failed", "reason": "the run is recorded FAILED"}
    except Exception as de:  # noqa: BLE001 - the run may still show STARTED, which the same-run retry also recovers
        return {**state, "outcome": "not_recorded",
                "reason": f"the failure could not be recorded in the database ({type(de).__name__}: {de})"}


def _run_daily(store: Store, settings: Settings, started: list[str], *, as_of: date | None, issued_at: datetime | None,
               mock: MockProvider | None, force_new_run: bool, knowledge: str) -> RunResult:
    mode = settings.mode
    if knowledge not in ("recorded", "available"):
        raise ValueError(knowledge)
    if knowledge == "available" and mode != "demo":
        raise ValueError("retrospective (available-clock) replay is not allowed in the real daily lane")
    allowed = origins_for(mode)
    profiles = load_profiles()
    profile = profiles[settings.risk_profile]
    bars_all = bars_asof(store, issued_at, knowledge=knowledge, origins=sorted(allowed, key=lambda o: o.value))
    calendar = sorted(set(bars_all["session"])) if not bars_all.empty else []
    no_data = not calendar
    if as_of is None:
        # With no price data the owner still gets a report that states the coverage failure.
        as_of = calendar[-1] if calendar else (issued_at or utcnow()).astimezone(ZoneInfo(settings.timezone)).date()
    approval = registry.active_approval(store, issued_at, origins=allowed)
    strategy_label = None if approval is None else f"{approval.strategy_version}"
    run_id = "run_" + content_hash(["daily", mode, as_of, profile.profile_id, profile.version, strategy_label]
                                   + ([knowledge] if knowledge != "recorded" else []))[:20]
    base_run_id = run_id
    partial_reissue = False
    latest_partial_rep: DailyReport | None = None
    latest_partial_run_id: str | None = None
    if force_new_run:   # explicit re-issue: a distinct run, never a mutation of the earlier one
        issued_at = issued_at or utcnow()
        run_id = "run_" + content_hash([base_run_id, issued_at.isoformat()])[:20]
        while store.run(run_id) is not None:
            issued_at = issued_at + timedelta(microseconds=1)
            run_id = "run_" + content_hash([base_run_id, issued_at.isoformat()])[:20]
    existing = store.run(run_id)
    if existing and existing["status"] == "COMPLETE" and not force_new_run:
        rep = store.query(DailyReport, where="json_extract(payload,'$.run_id')=?", params=(run_id,))[-1]
        return RunResult(rep, "COMPLETE", True, _paths(settings, rep))
    if existing and existing["status"] == "PARTIAL" and not force_new_run:
        reissues = store.query(DailyReport, where="json_extract(payload,'$.body.reissue_of')=?", params=(base_run_id,))
        finalized_reissues = [
            (r, rr) for r in reissues
            if (rr := store.run(r.run_id)) is not None and rr["status"] in ("COMPLETE", "PARTIAL")
        ]
        if finalized_reissues:
            latest_rep, latest_run = finalized_reissues[-1]
            if latest_run["status"] == "COMPLETE":
                return RunResult(latest_rep, "COMPLETE", True, _paths(settings, latest_rep))
            latest_partial_rep, latest_partial_run_id = latest_rep, latest_rep.run_id
        if latest_partial_rep is None:
            latest_partial_rep = store.query(DailyReport, where="json_extract(payload,'$.run_id')=?", params=(base_run_id,))[-1]
            latest_partial_run_id = base_run_id
        partial_reissue = True
        issued_at = issued_at or utcnow()
        run_id = "run_" + content_hash([base_run_id, issued_at.isoformat()])[:20]
        seq = 0
        while run_id == latest_partial_run_id or store.run(run_id) is not None:
            seq += 1
            run_id = "run_" + content_hash([base_run_id, issued_at.isoformat(), seq])[:20]
        started.append(latest_partial_run_id)
    else:
        issued_at = issued_at or (datetime.fromisoformat(existing["started_at"]) if existing else utcnow())
        with store.tx():
            store.start_run(run_id, "daily_report", as_of)
        started.append(run_id)
    _test_pause_after_start()

    flags: list[str] = []
    stage_errors: list[str] = []
    origin = C.Origin.DEMO if mode == "demo" else C.Origin.REAL
    # an approved strategy is used only when its stored evidence supports this exact strategy and the daily lane runs it
    # exactly as evaluated (research.strategy_binding); otherwise it is refused with its reasons, never run on defaults
    strategy_problems: list[str] = []
    lane2: dict[str, Any] | None = None          # daily-lane/2: the approval's evaluated execution definition (DR-009)
    if approval is not None:
        from egxlab.research import strategy_binding as SB
        try:
            # the scoped deployment context a daily-lane/2 definition is compared with: this lane's data origin, cost
            # profile, broker and plan, and the market rules in force on the decision date (never today's whole database)
            deployment = dict(origin=origin, cost_profile=settings.cost_profile, broker=settings.broker, store=store,
                              plan=settings.broker_plan, rulebook=rulebook_for(store, mode), on_date=as_of)
            strategy_problems = SB.daily_use_problems(store, approval, mode=mode, cost_profile=settings.cost_profile,
                                                      deployment=deployment)
        except Exception as e:  # noqa: BLE001 - an unverifiable approval is refused, not used
            strategy_problems = [f"STRATEGY_CHECK_FAILED: {type(e).__name__}: {e}"]
        if strategy_problems:
            more = [p.split(":", 1)[0] for p in strategy_problems[1:]]
            flags.append(f"STRATEGY_REFUSED: {strategy_problems[0]}" + (f" | also: {', '.join(more)}" if more else ""))
        else:
            lane2 = SB.definition_of(approval.strategy_spec)
            if lane2 is not None:
                flags.append("RISK_OVERLAY_NOT_APPLIED: daily-lane/2 runs the evaluated execution definition, which has no "
                             "risk overlay; the owner's risk profile is not part of the evaluated strategy")

    stage_logs: list[str] = []

    def guarded(name: str, fn, default=None):
        try:
            return fn()
        except Exception as e:  # stage failure -> recoverable partial result
            stage_errors.append(f"{name}: {type(e).__name__}: {e}")
            flags.append(f"STAGE_FAILED:{name}")
            if partial_reissue:
                stage_logs.append(traceback.format_exc())
            else:
                (Path(settings.home) / "logs").mkdir(parents=True, exist_ok=True)
                with (Path(settings.home) / "logs" / f"{run_id}.log").open("a", encoding="utf-8") as fh:
                    fh.write(traceback.format_exc())
            return default

    bars = bars_all[bars_all["session"] <= as_of] if not bars_all.empty else bars_all
    # Wall-clock staleness: in the real lane the data's own last session is not "today". Measure the age of the
    # latest observed session against the decision date (Cairo) so an old quote can never look fresh.
    decision_date = (issued_at.astimezone(ZoneInfo(settings.timezone)).date() if knowledge == "recorded" else as_of)
    wall_clock = mode == "real" and knowledge == "recorded"
    if wall_clock and calendar and (decision_date - calendar[-1]).days > settings.stale_after_calendar_days:
        flags.append(f"MARKET_DATA_STALE: latest session {calendar[-1]} is {(decision_date - calendar[-1]).days} calendar days "
                     f"before decision date {decision_date}")
    if mode == "demo":
        flags.append("DEMO_STALENESS_WITHIN_DATA_CALENDAR")
    if no_data:
        flags.append(f"NO_{mode.upper()}_PRICE_DATA: import certified data (docs/schemas/csv_import.md); no synthetic fallback")
    elif as_of not in calendar:
        flags.append(f"AS_OF_NOT_A_SESSION:{as_of}")
    pos = calendar.index(as_of) if as_of in calendar else len([d for d in calendar if d <= as_of]) - 1
    universe = guarded("universe", lambda: [sid for sid in master.universe(store, as_of)
                                            if (v := master.version_on(store, sid, as_of)) is not None and v.origin in allowed], []) or []
    rb = rulebook_for(store, mode)
    fee_model = cost_model_for(settings, rb, store=store)   # modeled order fees (default: EGP 2 per executed order)
    settlement = SettlementPolicy.from_rulebook(rb, calendar)

    # ---- ledger (actual lane) -----------------------------------------------------------------
    def load_book() -> tuple[BookState, list[C.LedgerEvent]]:
        evs = lw.events(store, C.Lane.ACTUAL, settings.account_id)
        evs = [e for e in evs if e.origin in allowed | {C.Origin.MANUAL} and (knowledge == "available" or e.recorded_at <= issued_at)]
        if mode == "real":
            evs = [e for e in evs if e.origin in (C.Origin.REAL, C.Origin.MANUAL)]
        actions = [a for a in store.query(C.CorporateAction) if a.origin in allowed]
        auto = [a for a in actions if mode == "demo" or a.verification == C.Verification.VERIFIED]
        derived = derive_corporate_action_events(auto, evs, C.Lane.ACTUAL, settings.account_id,
                                                 allow_origins=allowed, recorded_at=issued_at)
        derived = [d for d in derived if d.event_date <= as_of]
        if derived:
            lw.LedgerWriter(store).append_many(derived)
            evs = evs + derived
        pending_unverified = [a for a in actions if a not in auto]
        for a in pending_unverified:
            flags.append(f"CORPORATE_ACTION_UNVERIFIED:{a.security_id}:{a.action_type.value} (not applied; confirm manually)")
        return rebuild(evs, as_of, settlement), evs

    book, ledger_events = guarded("ledger", load_book, (BookState(settlement=settlement), []))
    chain_ok, bad_seq = lw.verify_chain(store)
    if not chain_ok:
        flags.append(f"LEDGER_CHAIN_BROKEN_AT_SEQ:{bad_seq}")

    held = {k: v for k, v in book.shares.items() if v != 0}
    secs = sorted(set(universe) | set(held))
    close_px = bars.pivot(index="session", columns="security_id", values="close").sort_index() if not bars.empty else pd.DataFrame()
    vol_px = bars.pivot(index="session", columns="security_id", values="volume").sort_index() if not bars.empty else pd.DataFrame()
    val_px = bars.pivot(index="session", columns="security_id", values="value_traded").sort_index() if not bars.empty else pd.DataFrame()

    # ---- features -----------------------------------------------------------------------------
    fs = baseline_feature_set()
    snaps = guarded("features", lambda: compute_snapshots(store, as_of, issued_at, fs, origin, knowledge=knowledge), []) or []
    if snaps and not partial_reissue:
        with store.tx():
            for s in snaps:
                store.put(s, id_field="snapshot_id")
    snap_by = {s.security_id: s for s in snaps}

    # ---- staged (research-only) sources: admission status per ISIN, real lane only ------------------
    staging_info: dict[str, dict[str, Any]] = {}
    if mode == "real":
        staging_info = guarded("staging", lambda: _staging_status(store, secs, as_of, issued_at), {}) or {}
        if staging_info:
            flags.append(f"STAGED_SOURCES: {sum(not v['admitted'] for v in staging_info.values())} of {len(staging_info)} "
                         "securities have research-only staged data that is not admitted")

    # ---- per-security price state ---------------------------------------------------------------
    state: dict[str, dict[str, Any]] = {}
    for sid in secs:
        v = master.version_on(store, sid, as_of)
        col = close_px[sid].dropna() if sid in close_px else pd.Series(dtype=float)
        last_session = col.index[-1] if len(col) else None
        price = Decimal(str(col.iloc[-1])) if len(col) else None
        lag = None if last_session is None else pos - calendar.index(last_session)
        f = []
        if price is None:
            f.append("NO_PRICE")
        elif lag is not None and lag > settings.stale_after_sessions:
            f.append(f"STALE_PRICE:{lag}_sessions")
        elif wall_clock and last_session is not None and (decision_date - last_session).days > settings.stale_after_calendar_days:
            f.append(f"STALE_PRICE:{(decision_date - last_session).days}_calendar_days")
        if v is None:
            f.append("IDENTITY_UNRESOLVED_ON_DATE")
        elif v.status == C.ListingStatus.DELISTED:
            f.append("DELISTED")
        elif v.status == C.ListingStatus.SUSPENDED:
            f.append("SUSPENDED")
        if sid in snap_by:
            f.extend(f"FEATURE:{x}" for x in snap_by[sid].coverage_flags)
        staged = staging_info.get(v.isin) if (v is not None and v.isin) else None
        if staged is not None and not staged["admitted"] and price is None:
            f.append("NOT_ADMITTED: staged research-only data (" + "; ".join(staged["reasons"]) + ")")
        state[sid] = dict(version=v, price=price, last_session=last_session, flags=f, series=col, staged=staged)

    # ---- forecasts ----------------------------------------------------------------------------
    forecasts: dict[str, dict[int, C.ForecastDistribution]] = {}

    def make_forecasts() -> None:
        sess_upto = [d for d in calendar if d <= as_of]
        for sid in secs:
            st = state[sid]
            forecasts[sid] = {}
            for h in settings.horizons:
                if st["price"] is None or any(x.startswith(("STALE", "NO_PRICE", "DELISTED")) for x in st["flags"]):
                    continue
                fc = baselines.empirical(st["series"], security_id=sid, anchor_session=as_of, horizon_sessions=h,
                                         issued_at=issued_at, info_cutoff=issued_at, origin=origin,
                                         min_history=settings.min_history_sessions, sessions=sess_upto)
                forecasts[sid][h] = fc
        if not partial_reissue:
            with store.tx():
                for per in forecasts.values():
                    for fc in per.values():
                        store.put(fc, id_field="forecast_id")

    guarded("forecasts", make_forecasts)

    # ---- confidence from matured forward record -------------------------------------------------
    def confidence_of() -> tuple[str, dict[str, Any]]:
        from egxlab.research.prospective import issued_before_target
        # a forward record counts only forecasts issued before their target session began (forward-evidence/1): a
        # forecast backfilled with `daily --as-of <past>` was issued after its outcome and is not a forward observation
        past = [f for f in store.query(C.ForecastDistribution)
                if f.model_id == PRIMARY_MODEL and f.horizon_sessions == settings.primary_horizon and f.origin in allowed
                and f.issued_at < issued_at and f.anchor_session < as_of
                and issued_before_target(f.issued_at, f.anchor_session, f.horizon_sessions, calendar)]
        if not past:
            return "NONE", {"n_scored": 0}
        res = evaluate_mature(past, close_px, as_of, sessions=calendar)
        h = settings.primary_horizon
        for key, nominal in (("coverage_90", 0.90), ("coverage_50", 0.50)):
            cov = getattr(res, key) or {}
            n = int(cov.get("n", 0))
            if n:
                # daily forecasts with overlapping h-session windows are dependent: count ~n/h effective outcomes
                n_eff = n // h
                err = float(cov["coverage"]) - nominal
                return forecast_confidence(n_eff, err), {"interval": key, "nominal": nominal, "n_scored": n, "n_effective": n_eff,
                                                         "empirical_coverage": cov["coverage"], "counts": res.counts}
        return "NONE", {"n_scored": 0, "counts": res.counts}

    confidence, conf_detail = guarded("confidence", confidence_of, ("NONE", {"n_scored": 0}))

    # ---- strategy selection (approved only) -------------------------------------------------
    def select() -> list[str]:
        spec = approval.strategy_spec
        if lane2 is not None:     # the evaluated eligibility and ranking, at the decision cutoff (recorded clock)
            return DEF.rank(DEF.definition_inputs(store, lane2, as_of, calendar, origin=origin, cutoff=issued_at),
                            lane2["params"])
        panels = build_panels(bars, as_of)
        score = evaluate(spec["expr"], panels).loc[as_of] if as_of in panels["close"].index else pd.Series(dtype=float)
        adv = evaluate(fs.features["adv_20"], panels).loc[as_of] if as_of in panels["close"].index else pd.Series(dtype=float)
        elig = [s for s in universe if s in score.index and pd.notna(score[s])
                and _f(adv.get(s)) is not None and adv[s] >= float(spec.get("min_adv_value", 0))
                and not any(x.startswith(("STALE", "NO_PRICE", "DELISTED", "SUSPENDED")) for x in state[s]["flags"])]
        return sorted(elig, key=lambda s: -float(score[s]))[: int(spec.get("top_k", 5))]

    targets = guarded("strategy", select, None) if approval and not strategy_problems else None

    # ---- sizing ---------------------------------------------------------------------------
    prices = {s: st["price"] for s, st in state.items() if st["price"] is not None}
    adv_sh = {s: float(vol_px[s].tail(20).fillna(0).mean()) if s in vol_px else 0.0 for s in secs}
    avail = None if book.unknown_settlement_out > 0 else book.available_cash
    # A held security without a price makes the portfolio valuation unavailable (never 0, and no stale or invented price is
    # substituted): holdings value and equity are None, the report is PARTIAL, and every proposal that needs the valuation is
    # withheld. A held price that exists but is STALE is still used and flagged per security, as before.
    unpriced = {sid: [x for x in state[sid]["flags"] if not x.startswith(("FEATURE:", "FEES_NOT_MODELED"))] or ["NO_PRICE"]
                for sid in sorted(held) if sid not in prices}
    unpriced_text = ", ".join(f"{sid} ({', '.join(why)})" for sid, why in unpriced.items())
    if unpriced:
        flags.append(f"VALUATION_UNAVAILABLE: no usable price for {unpriced_text}; holdings value and equity are not reported "
                     "and no price is substituted")
    withheld_flag = f"PROPOSAL_WITHHELD: portfolio valuation unavailable (no usable price for {', '.join(unpriced)})"
    equity = None if unpriced else book.equity(prices)

    ctx_cache: dict[str, TradeContext] = {}

    def ctx_for(sec: str) -> TradeContext:
        if sec not in ctx_cache:
            ctx_cache[sec] = trade_context(store, sec, as_of, settings)
        return ctx_cache[sec]

    def lot(sec: str, q: Decimal) -> Decimal:
        try:
            return rb.round_lot(q, as_of, ctx_for(sec))
        except UnknownRule:
            return Decimal(0)

    def cost(side: str, sec: str, q: Decimal, px: Decimal) -> Decimal | None:
        try:
            return fee_model.costs(side, q, px, as_of, ctx_for(sec)).total
        except UnknownRule:
            return None

    proposal = None
    paper = None
    if lane2 is not None and targets is not None:
        # daily-lane/2: the paper account runs the evaluated definition with the research replay's code, and the owner's
        # proposal is that definition's decision applied to the actual book, only on a decision session
        paper = guarded("paper", lambda: definition_paper_step(store, settings, approval, rb, settlement, calendar,
                                                               as_of, issued_at, origin, prices, cost_model=fee_model), None)
        stop = None if paper is None else (paper["history_changed"] or paper["refused"] or paper["withheld"] or [None])[0]
        if stop:
            flags.append(f"PAPER_LANE_STOPPED: {stop}")
        if paper is not None and unpriced:       # the definition marks the actual book: never on an unavailable valuation
            flags.append(withheld_flag)
        elif paper is not None:
            proposal = guarded("proposal", lambda: definition_proposal(
                store, approval, paper, book, calendar, as_of, issued_at, origin, fee_model, rb, ctx_for,
                "prop_" + content_hash([run_id, issued_at.isoformat()])[:20], ledger_events))
        if proposal and not partial_reissue:
            with store.tx():
                store.put(proposal, id_field="proposal_id")
    elif targets is not None and unpriced:
        flags.append(withheld_flag)
    elif targets is not None:
        proposal = guarded("proposal", lambda: capped_equal_weight(
            SizingInput(equity=equity, available_cash=avail, prices=prices, held=held, adv_shares=adv_sh, targets=targets,
                        lot=lot, cost=cost), profile, as_of=as_of,
            proposal_id="prop_" + content_hash([run_id, issued_at.isoformat()])[:20],
            method_label="capped_equal_weight_v1", origin=origin))
        if proposal and not partial_reissue:
            with store.tx():
                store.put(proposal, id_field="proposal_id")
    tgt_qty = {p.security_id: p.target_qty for p in (proposal.positions if proposal else [])}
    if approval is not None and targets is not None and lane2 is None:
        paper = guarded("paper", lambda: paper_step(store, settings, approval, rb, settlement, bars, calendar, as_of, issued_at,
                                                    targets, prices, adv_sh, profile, origin, lot, cost, context_for=ctx_for,
                                                    cost_model=fee_model), None)

    # Modeled fees are per security at its own trade size (never a generic round trip). Can the profile price an order in
    # each security's own context (lab scope + its currency + the owner's broker/plan settings)? A security it cannot price
    # gets its own FEES_NOT_MODELED flag (e.g. a USD-quoted line under the EGP-denominated owner profile); the report-wide
    # COST_RULES_UNKNOWN flag means the profile prices none of them (or, with no securities, not even the settings context).
    # The flat owner profile needs no rules; rule profiles may block.
    fee_errors: dict[str, UnknownRule] = {}
    for cx_key, cx in ([(s, ctx_for(s)) for s in secs] or [(None, trade_context(store, None, as_of, settings))]):
        try:
            fee_model.costs("BUY", Decimal(1), Decimal(1), as_of, cx)
        except UnknownRule as e:
            fee_errors[cx_key or ""] = e
    if fee_errors and len(fee_errors) == max(len(secs), 1):
        flags.append(f"COST_RULES_UNKNOWN: {next(iter(fee_errors.values()))}")
    else:
        for sec, e in fee_errors.items():
            state[sec]["flags"].append(f"FEES_NOT_MODELED: {e}")

    def modeled_round_trip(sec: str, q: Decimal | None) -> dict[str, Any] | None:
        """Buy then sell ``q`` shares at the last available price as two single-execution orders under the fee profile."""
        px = prices.get(sec)
        if q is None or q <= 0 or px is None or px <= 0:
            return None
        try:
            fees, notional = round_trip(fee_model, q, px, as_of, ctx_for(sec))
        except UnknownRule:
            return None
        return {"quantity": str(q), "price": _f(px), "notional": str(notional), "orders": 2, "fees": str(fees),
                "rate": float(fees / notional)}

    # ---- news / AI ---------------------------------------------------------------------------
    budget = RunBudget.from_config(settings.ai)
    try:
        provider = make_provider(settings.ai, mock)
    except ProviderUnavailable as e:
        provider = make_provider(type(settings.ai)(provider="none"))
        flags.append(f"AI_UNAVAILABLE: {e}")
    if getattr(provider, "name", "none") != "none":
        # Every request is reserved in the store before it is sent; the per-run call ceiling then also holds across a
        # restart of the same run, and a request with an unknown outcome is not resent within the run.
        budget.journal = StoreJournal(store, scope=f"run:{run_id}", origin=origin, run_id=run_id,
                                      max_attempts=settings.ai.max_calls_per_run,
                                      used=lambda: len(attempts_where(store, "json_extract(payload,'$.run_id')=?", (run_id,))))
    spans = guarded("news", lambda: news_spans(store, cutoff=issued_at, security_ids=set(secs), origins=allowed,
                                              ignore_recorded=knowledge == "available",
                                              since=datetime.combine(as_of - timedelta(days=400), datetime.min.time(), timezone.utc)), []) or []
    news_out = analyse_news(provider, budget, spans, issued_at) if spans else None
    ai_status = "disabled (numbers-only report)" if settings.ai.provider == "none" else (
        news_out.status if news_out else "no news in window")
    if news_out and news_out.flags:
        flags.extend(news_out.flags)

    # ---- risk + decisions -------------------------------------------------------------------
    port_value = equity
    cards = []
    recs = []
    risks = []
    actions = {a.security_id: a for a in store.query(C.CorporateAction) if a.origin in allowed}
    for sid in secs:
        st = state[sid]
        events = []
        a = actions.get(sid)
        if a and a.ex_date and as_of < a.ex_date <= as_of + timedelta(days=90):
            events.append(f"{a.action_type.value} ex-date {a.ex_date}")
        dq = [x for x in st["flags"] if x.startswith(("STALE", "IDENTITY", "QUARANTINE", "NO_PRICE"))]
        risk = assess_security(security_id=sid, as_of=as_of, closes=st["series"],
                               volumes=vol_px[sid] if sid in vol_px else pd.Series(dtype=float),
                               values=val_px[sid] if sid in val_px else pd.Series(dtype=float),
                               position_shares=held.get(sid, Decimal(0)), portfolio_value=port_value, profile=profile,
                               events=events, data_flags=dq, origin=origin)
        risks.append(risk)
        fc_p = forecasts.get(sid, {}).get(settings.primary_horizon)
        cur, tq = held.get(sid, Decimal(0)), tgt_qty.get(sid)
        # size: the proposed change, else the held position; no size -> no net estimate
        rt = modeled_round_trip(sid, abs(tq - cur) if tq is not None and tq != cur else (cur if cur > 0 else None))
        d = decide(held_shares=cur, in_target=None if targets is None else sid in targets,
                   target_qty=tq, forecast=fc_p, risk=risk, confidence=confidence, profile=profile,
                   round_trip_cost_rate=None if rt is None else rt["rate"], coverage_flags=st["flags"], strategy_label=strategy_label,
                   stale_after=settings.stale_after_sessions, events=events)
        qchg = None
        if d.action == C.Action.REDUCE and d.reason.startswith("risk veto") and st["price"] and equity:
            cap_qty = lot(sid, (profile.max_weight_per_name * equity / st["price"]).quantize(Decimal(1), rounding=ROUND_DOWN))
            qchg = min(cap_qty - cur, Decimal(0)) if cap_qty or cur else None
        elif d.action in (C.Action.BUY, C.Action.REDUCE, C.Action.SELL) and sid in tgt_qty:
            qchg = tgt_qty[sid] - cur
        elif d.action == C.Action.SELL:
            qchg = -cur
        rec = C.Recommendation(recommendation_id="rec_" + content_hash([run_id, sid])[:20], report_id="rep_" + run_id[4:],
                               as_of_session=as_of, security_id=sid, action=d.action, reason=d.reason,
                               forecast_ids=[f.forecast_id for f in forecasts.get(sid, {}).values()],
                               gross_opportunity=d.gross, net_opportunity=d.net, risk_assessment_id=risk.assessment_id,
                               forecast_confidence=confidence if fc_p and fc_p.evidence_status != C.EvidenceStatus.UNSUPPORTED else "NONE",
                               proposed_qty_change=qchg, exit_conditions=d.exit_conditions, coverage_flags=st["flags"], origin=origin)
        recs.append(rec)
        v = st["version"] or (master.versions_for(store, sid) or [None])[-1]
        nitems = [i for i in (news_out.data or {}).get("items", []) if i["security_id"] == sid] if news_out and news_out.data else []
        raw_news = [{"fact": s.text[:200], "sources": [{"url": s.url, "source": s.source}], "direction": "not interpreted",
                     "uncertainty": "n/a", "mechanism": "AI interpretation unavailable", "assumptions": "headline only"}
                    for s in spans if sid in s.security_ids][-3:] if not nitems else []
        cards.append({
            "security_id": sid, "ticker": v.ticker if v else sid, "name_en": v.name_en if v else None, "name_ar": v.name_ar if v else None,
            "price": _f(st["price"]), "price_session": None if st["last_session"] is None else st["last_session"].isoformat(),
            "stale": any(x.startswith("STALE") for x in st["flags"]), "held_shares": _f(held.get(sid, Decimal(0))),
            "avg_cost": _f(book.avg_cost(sid)) if sid in held else None,
            "action": d.action.value, "reason": d.reason, "recommendation_id": rec.recommendation_id,
            "forecasts": {str(h): {"forecast_id": fc.forecast_id, "model_id": fc.model_id, "evidence_status": fc.evidence_status.value,
                                   "quantiles": fc.quantiles, "q05": fc.quantiles.get("q05"), "q50": fc.quantiles.get("q50"),
                                   "q95": fc.quantiles.get("q95"), "interval_label": fc.interval_label,
                                   "abstain_reason": fc.abstain_reason, "target": fc.target.value,
                                   "anchor_price": _f(fc.anchor_price)} for h, fc in forecasts.get(sid, {}).items()},
            "gross_opportunity": d.gross, "net_opportunity": d.net, "net_basis": fee_model.profile.result_basis,
            "modeled_round_trip": rt, "confidence": rec.forecast_confidence,
            "risk": {"assessment_id": risk.assessment_id, "level": risk.risk_level, "volatility_ann": risk.volatility_ann,
                     "downside_q05_20d": risk.downside_q05_20d, "days_to_exit": risk.liquidity_days_to_exit,
                     "concentration": risk.concentration_weight, "vetoes": risk.vetoes, "events": risk.event_exposure},
            "proposed_qty_change": None if qchg is None else str(qchg),
            "exit_conditions": d.exit_conditions, "news": nitems or raw_news, "coverage_flags": st["flags"],
            "research_only": None if not st.get("staged") else {
                "label": "RESEARCH_ONLY: not admitted, not a current or executable price",
                "series": st["staged"]["series"], "last_session": st["staged"]["last_session"],
                "last_close": st["staged"]["last_close"], "sessions_behind_expected": st["staged"]["sessions_behind"],
                "expected_session": st["staged"]["expected_session"], "reasons": st["staged"]["reasons"],
                "sessions_behind_status": st["staged"]["sessions_behind_status"],
                "provisional_reasons": st["staged"]["provisional_reasons"]},
        })
    n_abst = sum(1 for c in cards if c["action"] == "ABSTAIN")
    body: dict[str, Any] = {
        "mode": mode, "as_of_session": as_of.isoformat(), "decision_date": decision_date.isoformat(),
        "issued_at": issued_at.isoformat(), "run_id": run_id,
        "profile": {"id": profile.profile_id, "version": profile.version, "label": profile.label},
        "strategy": None if strategy_problems else strategy_label,
        "strategy_origin": None if approval is None or strategy_problems else approval.origin.value,
        # an approved strategy the daily lane refuses is named here only, with its reasons; it is not "the strategy in use"
        **({"strategy_refused": {"strategy_version": approval.strategy_version, "approval_id": approval.approval_id,
                                 "reasons": strategy_problems}} if strategy_problems else {}),
        "primary_horizon": settings.primary_horizon, "horizons": list(settings.horizons),
        "coverage": {"universe": len(universe), "held": len(held), "fresh": sum(1 for s in state.values() if not s["flags"] or all(not f.startswith(("STALE", "NO_PRICE")) for f in s["flags"])),
                     "stale": sum(1 for s in state.values() if any(f.startswith("STALE") for f in s["flags"])),
                     "no_price": sum(1 for s in state.values() if "NO_PRICE" in s["flags"]),
                     "forecast_supported": sum(1 for per in forecasts.values() if per.get(settings.primary_horizon) and per[settings.primary_horizon].evidence_status != C.EvidenceStatus.UNSUPPORTED),
                     "abstentions": n_abst, "quarantine_open": len(store.quarantined()), "ai_status": ai_status,
                     "confidence_basis": conf_detail, "flags": sorted(set(flags)), "stage_errors": stage_errors},
        "book": {"cash_settled": _f(book.cash_settled), "available_cash": _f(avail), "pending_net": _f(sum(book.pending_in.values(), Decimal(0)) - sum(book.pending_out.values(), Decimal(0))),
                 "receivables": _f(book.receivables_total), "holdings_value": None if unpriced else (_f(book.market_value(prices)) if prices else None),
                 **({"valuation_unavailable": list(unpriced)} if unpriced else {}),
                 "equity": _f(equity), "realized_pnl": _f(book.realized_pnl), "fees_total": _f(book.fees_total),
                 "positions": {k: _f(v) for k, v in held.items()}, "warnings": book.warnings + book.errors + book.unknowns,
                 "ledger_events": len(ledger_events), "chain_ok": chain_ok},
        "proposal": None if proposal is None else proposal.model_dump(mode="json"),
        "cost_model": fee_model.profile.describe(),
        "paper": paper, "clock": knowledge,
        "cards": cards,
        "ai_usage": budget.summary(),
        "inputs": {"bars_rows": int(len(bars)), "feature_set": f"{fs.name}@{fs.version}", "rule_ids": sorted({r.rule_id for r in rb.rules}),
                   "approval_id": None if approval is None else approval.approval_id},
        "rules_in_force": DEF.rules_in_force(rb, as_of, trade_context(store, None, as_of, settings),
                                             cost_profile=settings.cost_profile, store=store),
        "code_revision": _git_rev(),
    }
    status = "PARTIAL" if stage_errors or unpriced else "COMPLETE"
    if partial_reissue and latest_partial_rep is not None:
        cand_body = json.loads(canonical_json(body))
        old_b = latest_partial_rep.body
        unchanged = (
            status == "PARTIAL"
            and content_hash(numeric_view(cand_body)) == latest_partial_rep.numeric_hash
            and cand_body["coverage"] == old_b.get("coverage")
            and cand_body["book"] == old_b.get("book")
            and cand_body["proposal"] == old_b.get("proposal")
            and cand_body.get("strategy") == old_b.get("strategy")
            and cand_body.get("strategy_refused") == old_b.get("strategy_refused")
            and [c.get("news") for c in cand_body["cards"]] == [c.get("news") for c in old_b.get("cards", [])]
        )
        if unchanged:
            return RunResult(latest_partial_rep, "PARTIAL", True, _paths(settings, latest_partial_rep))
        body["reissue_of"] = base_run_id
    with store.tx():
        if partial_reissue:
            store.start_run(run_id, "daily_report", as_of)
            started[0] = run_id
            for s in snaps:
                store.put(s, id_field="snapshot_id")
            for per in forecasts.values():
                for fc in per.values():
                    store.put(fc, id_field="forecast_id")
            if proposal is not None:
                store.put(proposal, id_field="proposal_id")
        for r in risks:
            store.put(r, id_field="assessment_id")
        for r in recs:
            store.put(r, id_field="recommendation_id")
    if partial_reissue and stage_logs:
        (Path(settings.home) / "logs").mkdir(parents=True, exist_ok=True)
        with (Path(settings.home) / "logs" / f"{run_id}.log").open("a", encoding="utf-8") as fh:
            fh.writelines(stage_logs)
    template = _template_summary(body)
    nums = [x for c in cards for x in (c["price"], c["net_opportunity"], c["gross_opportunity"]) if x is not None]
    narr = write_narrative(provider, budget, template, nums, "") if settings.ai.provider != "none" else None
    body["narrative"] = {"text": (narr.data or {}).get("summary", template) if narr else template,
                         "source": (narr.data or {}).get("source", "template") if narr else "template",
                         "flags": narr.flags if narr else []}
    body["ai_usage"] = _ai_usage(store, budget, run_id)
    numeric = numeric_view(body)
    body["numeric_hash"] = content_hash(numeric)
    report = DailyReport(report_id="rep_" + run_id[4:], run_id=run_id, as_of_session=as_of, issued_at=issued_at, mode=mode,
                         origin=origin, body=json.loads(canonical_json(body)), numeric_hash=body["numeric_hash"])
    with store.tx():
        store.put(report, id_field="report_id")
    paths = write_report_files(settings, report)
    with store.tx():
        store.finish_run(run_id, status, {"report_id": report.report_id, "flags": sorted(set(flags)), "stage_errors": stage_errors,
                                          **({"valuation_unavailable": list(unpriced)} if unpriced else {})})
        u = body["ai_usage"]
        store.record_usage(run_id=run_id, role="all", provider=settings.ai.provider, model=settings.ai.model,
                           input_tokens=u["input_tokens"], output_tokens=u["output_tokens"], cost_usd=u["cost_usd"],
                           status=status)
    return RunResult(report, status, False, paths)


def _template_summary(b: dict[str, Any]) -> str:
    by: dict[str, list[str]] = {}
    for c in b["cards"]:
        by.setdefault(c["action"], []).append(c["ticker"])
    parts = [f"{k}: {', '.join(v)}" for k, v in sorted(by.items())]
    ref = b.get("strategy_refused")
    strat = (b["strategy"] or (f"none in use (the approved {ref['strategy_version']} is refused by the daily lane: "
                               f"{ref['reasons'][0].split(':', 1)[0]})" if ref else
                               "no approved strategy (baseline forecasts only)"))
    out = (f"Session {b['as_of_session']} ({b['mode']} mode), strategy: {strat}. " + "; ".join(parts) +
           f". {b['coverage']['abstentions']} abstentions; {b['coverage']['stale']} stale prices.")
    if b["book"].get("valuation_unavailable"):
        out += f" Portfolio valuation unavailable: no usable price for {', '.join(b['book']['valuation_unavailable'])}."
    return out


def _ai_usage(store: Store, budget: RunBudget, run_id: str) -> dict[str, Any]:
    """AI usage of this run. With a provider configured it comes from the attempt journal (authoritative, survives a
    restart of the same run); unknown usage is null, never zero. Without a provider no request was made, so it is
    zero."""
    if budget.journal is None:
        s = budget.summary()
        return {**s, "authority": "no provider configured: no request was made", "requests": s["calls"]}
    j = usage_summary(store, attempts_where(store, "json_extract(payload,'$.run_id')=?", (run_id,)))
    return {**j, "ceilings": budget.summary()["ceilings"], "this_process": budget.summary()}


def numeric_view(body: dict[str, Any]) -> dict[str, Any]:
    """The numbers a report asserts. Used for the integrity hash and the reproduction check."""
    return {
        "as_of": body["as_of_session"],
        "book": {k: body["book"][k] for k in ("cash_settled", "available_cash", "receivables", "equity", "positions")},
        "cards": [{"sid": c["security_id"], "price": c["price"], "held": c["held_shares"], "action": c["action"],
                   "net": c["net_opportunity"], "fc": {h: f["quantiles"] for h, f in sorted(c["forecasts"].items())},
                   "qchg": c["proposed_qty_change"]} for c in body["cards"]],
    }


def _paths(settings: Settings, rep: DailyReport) -> dict[str, Path]:
    d = settings.reports_dir / rep.as_of_session.isoformat()
    return {"json": d / f"{rep.report_id}.json", "md": d / f"{rep.report_id}.md", "html": d / f"{rep.report_id}.html"}


def write_report_files(settings: Settings, rep: DailyReport) -> dict[str, Path]:
    p = _paths(settings, rep)
    p["json"].parent.mkdir(parents=True, exist_ok=True)
    p["json"].write_text(canonical_json(rep.model_dump(mode="json")), encoding="utf-8")
    p["md"].write_text(to_markdown(rep.body), encoding="utf-8")
    p["html"].write_text(to_html(rep.body), encoding="utf-8")
    return p


def verify_report(store: Store, report_id: str, json_path: Path | None = None) -> list[str]:
    """Reproduce a saved report's numbers from stored records. Returns mismatches (empty = reproduced)."""
    rep = store.get(DailyReport, report_id)
    if rep is None:
        return [f"report {report_id} not in store"]
    problems = []
    if content_hash(numeric_view(rep.body)) != rep.numeric_hash:
        problems.append("stored body does not match its numeric hash")
    for c in rep.body["cards"]:
        rec = store.get(C.Recommendation, c["recommendation_id"])
        if rec is None:
            problems.append(f"{c['security_id']}: recommendation missing")
            continue
        if rec.action.value != c["action"] or rec.net_opportunity != c["net_opportunity"]:
            problems.append(f"{c['security_id']}: action/net differ from recommendation record")
        for h, f in c["forecasts"].items():
            fc = store.get(C.ForecastDistribution, f["forecast_id"])
            if fc is None or fc.quantiles != f["quantiles"]:
                problems.append(f"{c['security_id']} h={h}: forecast record differs")
    if json_path is not None:
        saved = json.loads(Path(json_path).read_text(encoding="utf-8"))
        if saved["numeric_hash"] != rep.numeric_hash or content_hash(numeric_view(saved["body"])) != rep.numeric_hash:
            problems.append("saved report file does not reproduce stored numbers")
    return problems


def _staging_status(store: Store, secs: list[str], as_of: date, issued_at: datetime) -> dict[str, dict[str, Any]]:
    """Admission decision per ISIN for securities with staged research data (empty if nothing is staged)."""
    from egxlab.staging.core import EgxCalendar, admission_report, bars_of

    if not store.conn.execute("SELECT 1 FROM staged_series LIMIT 1").fetchone():
        return {}
    isins = sorted({v.isin for sid in secs if (v := master.version_on(store, sid, as_of)) is not None and v.isin})
    cal = EgxCalendar.load()
    out = {}
    for d in admission_report(store, isins, now=issued_at, calendar=cal):
        if d.reasons == ["NO_STAGED_DATA"]:
            continue
        bars = bars_of(store, d.best_series) if d.best_series else []
        out[d.isin] = {"admitted": d.admitted, "reasons": d.reasons, "series": d.best_series, "last_session": d.last_session,
                       "last_close": bars[-1]["close"] if bars else None, "sessions_behind": d.sessions_behind,
                       "sessions_behind_status": "PROVISIONAL" if d.provisional else "CALENDAR_VERIFIED",
                       "provisional_reasons": d.provisional,
                       "expected_session": cal.last_expected_completed_session(issued_at).isoformat()}
    return out


# --------------------------------------------------------------------------- paper lane
PAPER_CAPITAL = Decimal("1000000")


def paper_step(store: Store, settings: Settings, approval: Any, rb: RuleBook, settlement: SettlementPolicy, bars: pd.DataFrame,
               calendar: list[date], as_of: date, issued_at: datetime, targets: list[str], prices: dict[str, Decimal],
               adv_sh: dict[str, float], profile: C.RiskProfile, origin: C.Origin, lot, cost, context_for=None,
               cost_model=None) -> dict[str, Any]:
    """Forward paper portfolio for the approved strategy: proposals issued at t fill only at later eligible sessions."""
    from egxlab.execution.replay import Order, ReplayParams, simulate

    account = "paper:" + content_hash(approval.approval_id)[:10]
    writer = lw.LedgerWriter(store)
    evs = lw.events(store, C.Lane.PAPER, account)
    if not evs:
        writer.append(C.LedgerEvent(event_id=f"{account}:seed", lane=C.Lane.PAPER, account_id=account,
                                    event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=as_of, recorded_at=issued_at,
                                    amount=PAPER_CAPITAL, origin=origin, note="paper capital"))
        evs = lw.events(store, C.Lane.PAPER, account)
    filled = 0
    rejected: list[str] = []
    props = sorted([p for p in store.query(C.PortfolioProposal) if p.proposal_id.startswith(f"pp_{account}_")
                    and p.as_of_session < as_of], key=lambda p: p.as_of_session)
    if props:
        last = props[-1]
        done = {e.reference_id for e in evs if e.reference_id}
        start_book = rebuild(evs, last.as_of_session, settlement)
        orders = []
        for p in sorted(last.positions, key=lambda p: p.target_qty - p.current_qty):   # sells first
            d = p.target_qty - start_book.shares.get(p.security_id, Decimal(0))
            oid = f"{last.proposal_id}:{p.security_id}"
            if d != 0 and oid not in done:
                orders.append(Order(order_id=oid, security_id=p.security_id, side="BUY" if d > 0 else "SELL",
                                    signal_session=last.as_of_session, quantity=abs(d)))
        if orders:
            window = bars[(bars["session"] > last.as_of_session) & (bars["session"] <= as_of)]
            res = simulate(orders, pd.concat([bars[bars["session"] == last.as_of_session], window]), rb, start_book,
                           ReplayParams(account_id=account, origin=origin, recorded_at=issued_at, max_wait_sessions=5,
                                        context_for=context_for, cost_model=cost_model))
            new = [f.model_copy(update={"reference_id": f.reference_id or None}) for f in res.fills]
            filled = writer.append_many(new)
            rejected = [f"{o.security_id}: {why}" for o, why in res.rejections]
            evs = lw.events(store, C.Lane.PAPER, account)
    book = rebuild(evs, as_of, settlement)
    rebalance_every = int(approval.strategy_spec.get("rebalance_sessions", 20))
    due = not props or (calendar.index(as_of) - calendar.index(props[-1].as_of_session) >= rebalance_every
                        if props[-1].as_of_session in calendar and as_of in calendar else True)
    if due:
        held = {k: v for k, v in book.shares.items() if v}
        pp = capped_equal_weight(SizingInput(equity=book.equity(prices), available_cash=book.available_cash, prices=prices, held=held,
                                             adv_shares=adv_sh, targets=targets, lot=lot, cost=cost), profile, as_of=as_of,
                                 proposal_id=f"pp_{account}_{as_of.isoformat()}", method_label="capped_equal_weight_v1 (paper)",
                                 origin=origin)
        existing_pp = store.get(C.PortfolioProposal, pp.proposal_id)
        if existing_pp is not None and content_hash(existing_pp.model_dump(mode="json")) != content_hash(pp.model_dump(mode="json")):
            pp = pp.model_copy(update={
                "proposal_id": f"{pp.proposal_id}_{content_hash(pp.model_dump(mode='json', exclude={'proposal_id'}))[:8]}"
            })
        with store.tx():
            store.put(pp, id_field="proposal_id")
    return {"account": account, "equity": _f(book.equity(prices)), "cash_settled": _f(book.cash_settled),
            "positions": {k: _f(v) for k, v in book.shares.items() if v}, "fills_appended": filled,
            "rejections": rejected, "rebalanced": due, "events": len(evs)}


def definition_account(approval: Any) -> str:
    return "paperdef:" + content_hash(approval.approval_id)[:10]


ACTION_EVENT_TYPES = (C.LedgerEventType.SHARE_ADJUSTMENT, C.LedgerEventType.DIVIDEND_ENTITLEMENT,
                      C.LedgerEventType.DIVIDEND_PAYMENT)


def definition_paper_step(store: Store, settings: Settings, approval: Any, rb: RuleBook, settlement: SettlementPolicy,
                          calendar: list[date], as_of: date, issued_at: datetime, origin: C.Origin,
                          prices: dict[str, Decimal], *, cost_model: Any) -> dict[str, Any]:
    """``daily-lane/2`` (DR-009): the approval's evaluated execution definition run forward in its own paper account with
    the research replay's code (``definition.decide`` and ``definition.replay_interval``). The account starts with the
    evaluated initial cash at its first session and decides every ``rebalance`` sessions; each decision's orders live for
    their interval (fee-inclusive sizing, carried remainders, corporate-action boundaries), so it follows the path
    ``research.continuous.run_continuous`` takes for that candidate from the same first decision.

    Every run re-derives the whole account from its first decision: a completed interval on the bar versions known at its
    end's cutoff, the open one on those known now. The re-derivation must reproduce every stored event and add none on or
    before the last stored decision; otherwise (a corporate action or a bar revision recorded late, a changed calendar)
    the account stops with ``PAPER_HISTORY_CHANGED``, never diverging silently or raising. Fills are stored without a
    settlement date, so the book derives it from the calendar known when it is rebuilt. A decision that fell due
    between runs is made at its own session's cutoff, after the deployment check for that session. A withheld interval
    stops the account with its reason. Paper only: nothing is sent to a broker."""
    spec = approval.strategy_spec
    body = spec["execution_definition"]
    r = int(body["params"]["rebalance"])
    account = definition_account(approval)
    writer = lw.LedgerWriter(store)
    cal = [s for s in calendar if s <= as_of]
    actions = [a for a in store.query(C.CorporateAction) if a.origin == origin]
    out: dict[str, Any] = {"account": account, "lane": "daily-lane/2", "definition_id": DEF.definition_id(body),
                           "decided": [], "fills_appended": 0, "rejections": [], "cancellations": [], "withheld": [],
                           "history_changed": [], "refused": []}

    def tctx(sec: str, d: date) -> TradeContext:
        return trade_context(store, sec, d, settings)

    def stored_form(e: C.LedgerEvent) -> C.LedgerEvent:      # settlement follows the calendar known at rebuild time
        return e.model_copy(update={"settlement_date": None}) if e.event_type in DEF.FILLS else e

    stored = lw.events(store, C.Lane.PAPER, account)
    seed = next((e for e in stored if e.event_id == f"{account}:seed"), None)
    if seed is None:
        if as_of not in cal:
            raise ValueError(f"{as_of} is not a session: the definition's paper account starts on a session")
        seed = C.LedgerEvent(event_id=f"{account}:seed", lane=C.Lane.PAPER, account_id=account,
                             event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=as_of, recorded_at=issued_at,
                             amount=Decimal(str(spec["execution"]["initial_cash"])), origin=origin,
                             note="paper capital: the evaluated initial cash")
        writer.append(seed)
        stored = [seed]
    decs = sorted((x for x in store.query(DEF.DefinitionDecision) if x.account_id == account), key=lambda x: x.session)
    book = BookState(settlement=settlement)
    book.apply(seed)
    book.advance(seed.event_date)
    events: list[C.LedgerEvent] = [seed]
    derived: list[C.LedgerEvent] = []
    untradable: set[str] = set()

    def decide_at(s: date) -> DEF.DefinitionDecision | None:
        if s != as_of:      # a catch-up decision: the deployment must hold on its own session too
            refused = DEF.deployment_problems(body, spec.get("evaluated_rules") or {}, origin=origin,
                                              cost_profile=settings.cost_profile, broker=settings.broker,
                                              plan=settings.broker_plan, rulebook=rb, on_date=s, store=store)
            if refused:
                out["refused"] = refused
                return None
        cut = min(issued_at, DEF.decision_cutoff(s))
        ranked, eq, orders = DEF.decide(DEF.definition_inputs(store, body, s, calendar, origin=origin, cutoff=cut), body,
                                        book, untradable, events)
        dec = DEF.DefinitionDecision(decision_id="xdd_" + content_hash([account, s.isoformat()])[:20], account_id=account,
                                     approval_id=approval.approval_id, definition_id=out["definition_id"], session=s,
                                     cutoff=cut, interval_sessions=r, equity=eq, ranked=ranked,
                                     orders=[DEF.order_dict(o) for o in orders], origin=origin)
        with store.tx():
            store.put(dec, id_field="decision_id")
        out["decided"].append(s.isoformat())
        return dec

    def replay(dec: DEF.DefinitionDecision) -> tuple[list[date], DEF.IntervalOutcome]:
        planned = [s for s in cal if s > dec.session][:r]          # the interval's sessions that have happened
        cut = min(issued_at, DEF.decision_cutoff(planned[-1] if planned else dec.session))
        ibars = bars_asof(store, cut, knowledge=body["execution"]["knowledge"], origins=[origin],
                          start=calendar[max(0, calendar.index(dec.session) - 1)],
                          end=planned[-1] if planned else dec.session)
        params = DEF.replay_params(body, interval_sessions=r, account_id=account, origin=origin, recorded_at=dec.cutoff,
                                   cost_model=cost_model, context_for=lambda sec, d=dec.session: tctx(sec, d))
        res = DEF.replay_interval(book, events, [DEF.order_from(o) for o in dec.orders], dec.session, planned, r, ibars,
                                  calendar, actions, rb, params, lane=C.Lane.PAPER, account_id=account, origin=origin,
                                  trade_context=tctx, untradable=untradable, complete=len(planned) == r)
        derived.extend(sorted(res.action_events + res.fills,
                              key=lambda e: (e.event_date, e.event_type not in ACTION_EVENT_TYPES)))
        return planned, res

    def report(res: DEF.IntervalOutcome) -> None:            # an interval whose next decision is made in this run
        out["rejections"] += [f"{oid}: {why}" for oid, why in res.rejections]
        out["cancellations"] += [{k: str(v) for k, v in c.items()} for c in res.cancellations]

    if not decs:
        first = decide_at(seed.event_date)                       # the first decision is on the account's first session
        decs = [first] if first is not None else []
    planned, res = ([], DEF.IntervalOutcome())
    withheld: list[str] = []                     # any interval's uncertainty stops the whole account (audit F1)
    for j, dec in enumerate(decs):                               # re-derive every stored interval
        planned, res = replay(dec)
        withheld += [w for w in res.withheld if w not in withheld]
        if j + 1 < len(decs) and (len(planned) < r or planned[-1] != decs[j + 1].session):
            out["history_changed"].append(f"PAPER_HISTORY_CHANGED: the calendar no longer places the decision of "
                                          f"{decs[j + 1].session} {r} sessions after {dec.session}")
            break
    if decs and not out["history_changed"]:
        mine = {e.event_id: e for e in stored if e.event_id != seed.event_id}
        got = {e.event_id: stored_form(e) for e in derived}
        out["history_changed"] = [f"PAPER_HISTORY_CHANGED: stored {e.event_type.value} {eid} of {e.event_date} is "
                                  f"{'not reproduced' if eid not in got else 'reproduced differently'}"
                                  for eid, e in mine.items() if got.get(eid) != e]
        out["history_changed"] += [f"PAPER_HISTORY_CHANGED: {e.event_type.value} {eid} of {e.event_date} appears on or "
                                   f"before the stored decision of {decs[-1].session}"
                                   for eid, e in got.items() if eid not in mine and e.event_date <= decs[-1].session]
        if withheld:              # checked before any new fill or decision is written; stored events stay as they are
            out["withheld"] = withheld
        elif not out["history_changed"]:
            out["fills_appended"] += writer.append_many([stored_form(e) for e in derived if e.event_id not in mine])
            while len(planned) == r:                         # interval complete: the next decision is due
                report(res)
                nxt = decide_at(planned[-1])
                if nxt is None:
                    break
                decs.append(nxt)
                n = len(derived)
                planned, res = replay(nxt)
                if res.withheld:                             # never approximated: stop before writing this interval
                    out["withheld"] = res.withheld
                    break
                out["fills_appended"] += writer.append_many([stored_form(e) for e in derived[n:]])
    book_now = rebuild(lw.events(store, C.Lane.PAPER, account), as_of, settlement)
    last = decs[-1] if decs else None
    stopped = bool(out["withheld"] or out["history_changed"] or out["refused"])
    out.update(last_decision=last.session.isoformat() if last else None,
               decision_today=bool(last) and last.session == as_of and not stopped,
               next_decision_after_sessions=(r - len([s for s in cal if s > last.session])) if last else None,
               positions={k: _f(v) for k, v in book_now.shares.items() if v}, cash_settled=_f(book_now.cash_settled),
               equity=_f(book_now.equity(prices)) if all(k in prices for k, v in book_now.shares.items() if v) else None)
    return out


def definition_proposal(store: Store, approval: Any, paper: dict[str, Any], book: BookState, calendar: list[date],
                        as_of: date, issued_at: datetime, origin: C.Origin, fee_model: Any, rb: RuleBook, ctx_for,
                        proposal_id: str, events: list[C.LedgerEvent] = ()) -> C.PortfolioProposal:
    """``daily-lane/2`` proposal to the owner: on a decision session, the evaluated definition's decision applied to the
    actual book (sells before buys; a buy is an EGP value target whose quantity is estimated here at the decision close,
    fees included, and set by the owner at execution). No risk overlay: it is not part of the evaluated strategy. On
    other sessions nothing is proposed (the definition rebalances every ``rebalance`` sessions). A recommendation only."""
    body = approval.strategy_spec["execution_definition"]
    note = (f"{DEF.DEFINITION_VERSION}: equal weight (1 - cash_buffer) / top_k of equity at the decision close; sells before "
            "buys; trades above min_trade_frac of equity; no risk overlay (the owner's risk profile is not part of the "
            "evaluated strategy)")
    common = dict(proposal_id=proposal_id, as_of_session=as_of, profile_id="none", profile_version=DEF.DEFINITION_VERSION,
                  method=DEF.DEFINITION_VERSION, cash_available=book.available_cash, cash_reserve=Decimal(0), origin=origin,
                  constraints_applied=[note])
    stop = paper.get("history_changed") or paper.get("refused") or paper.get("withheld")
    if stop:      # the paper account no longer follows the evaluated path: nothing is proposed
        return C.PortfolioProposal(**common, positions=[], blocked=[f"PAPER_LANE_STOPPED: {stop[0]}"])
    if not paper.get("decision_today"):
        return C.PortfolioProposal(**common, positions=[], blocked=[
            f"REBALANCE_NOT_DUE: the evaluated definition decides every {body['params']['rebalance']} sessions; last decision "
            f"{paper.get('last_decision')}, next after {paper.get('next_decision_after_sessions')} more session(s)"])
    x = DEF.definition_inputs(store, body, as_of, calendar, origin=origin, cutoff=issued_at)
    _, eq, orders = DEF.decide(x, body, book, events=events)
    # funding (audit of 2423501, F3): the evaluated value targets are kept as they are, but only what settled cash pays
    # for now is executable. One budget is shared by every buy, in order, fees included: available (settled) cash, the
    # same limit the evaluated replay applies. The declared reserve (cash_buffer x equity) is already left by the targets,
    # sized at equity x (1 - cash_buffer) / top_k, so it is shown but never subtracted a second time. Unsettled sale
    # proceeds and the sales proposed here are never spent; the rest of a target is conditional until cash settles.
    reserve = (eq * Decimal(str(body["params"]["cash_buffer"]))).quantize(Decimal("0.01"))
    budget = max(Decimal(0), book.available_cash)

    def fit(limit: Decimal, px: Decimal, lot: Decimal, cx: TradeContext) -> Decimal:
        """Largest lot multiple whose notional plus modeled fee fits ``limit``."""
        lo, hi = 0, int(max(limit, Decimal(0)) / px / lot)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if mid * lot * px + fee_model.costs("BUY", mid * lot, px, as_of, cx).total <= limit:
                lo = mid
            else:
                hi = mid - 1
        return lo * lot

    positions, short = [], Decimal(0)
    for o in orders:
        sec = o.security_id
        cur, px, cx = book.shares.get(sec, Decimal(0)), Decimal(str(x.close[sec])), ctx_for(sec)
        if o.side == "SELL":
            q = o.quantity
            cost = fee_model.costs("SELL", q, px, as_of, cx).total if q > 0 else Decimal(0)
            positions.append(C.ProposedPosition(security_id=sec, current_qty=cur, target_qty=cur - q, est_price=px,
                                                est_value=q * px, est_cost=cost,
                                                reason=f"SELL {q}; order {o.order_id}"))
            continue
        lot = rb.lot(as_of, cx)
        desired = fit(o.target_value, px, lot, cx)          # the evaluated target, estimated at the decision close
        funded = fit(min(o.target_value, budget), px, lot, cx)
        cost = fee_model.costs("BUY", funded, px, as_of, cx).total if funded > 0 else Decimal(0)
        budget -= funded * px + cost
        if desired <= 0:
            funding, unfunded = None, None
            why = f"BUY value target EGP {o.target_value} is below one lot incl. modeled fees at the decision close"
        elif funded == desired:
            funding, unfunded = "FUNDED", Decimal(0)
            why = (f"BUY value target EGP {o.target_value}: about {desired} shares at the decision close incl. modeled "
                   "fees, funded by settled cash (sized at execution)")
        else:
            unfunded = (o.target_value - funded * px - cost).quantize(Decimal("0.01"))
            short += unfunded
            funding = "PARTLY_FUNDED" if funded > 0 else "UNFUNDED"
            why = (f"BUY value target EGP {o.target_value} (about {desired} shares): "
                   + (f"{funded} shares are funded by settled cash now; the remaining EGP {unfunded} is a CONDITIONAL "
                      "target, not executable until more cash settles" if funded > 0 else
                      "CONDITIONAL target, not executable now: no settled cash is available for it until cash settles"))
        positions.append(C.ProposedPosition(security_id=sec, current_qty=cur, target_qty=cur + funded, est_price=px,
                                            est_value=funded * px, est_cost=cost, reason=f"{why}; order {o.order_id}",
                                            target_value=o.target_value, funding=funding, unfunded_value=unfunded))
    blocked = []
    if short > 0:
        pend = "; ".join(f"EGP {amt} settles on {d.isoformat()}" for d, amt in book.pending_in.items())
        if book.unknown_settlement_in > 0:
            pend = (pend + "; " if pend else "") + f"EGP {book.unknown_settlement_in} has no known settlement date"
        blocked.append(f"FUNDING: the target buys need EGP {short} more settled cash than is available now (available "
                       f"EGP {book.available_cash}; the targets already leave the EGP {reserve} reserve); pending proceeds: "
                       f"{pend or 'none recorded'}; sales proposed here fund buys only after they execute and settle")
    return C.PortfolioProposal(**{**common, "cash_reserve": reserve,
                                  "constraints_applied": common["constraints_applied"] + [
                                      "funding: buys share one settled-cash budget (available cash, as in the evaluated "
                                      "replay; the targets leave the cash_buffer reserve), fees included; unsettled or "
                                      "proposed sale proceeds are never spent"]},
                               positions=positions, blocked=blocked)


# --------------------------------------------------------------------------- demo seeding
def seed_demo_ledger(store: Store, account_id: str = "main") -> int:
    """A small, clearly DEMO actual-lane history so the report shows holdings, a split, a dividend and a delisting."""
    bars = bars_asof(store, None, origins=[C.Origin.DEMO])
    cal = sorted(set(bars["session"]))
    rb = rulebook_for(store, "demo")
    pol = SettlementPolicy.from_rulebook(rb, cal)
    px = bars.pivot(index="session", columns="security_id", values="close")
    now = utcnow()
    evs = [C.LedgerEvent(event_id="demo:dep:1", lane=C.Lane.ACTUAL, account_id=account_id, event_type=C.LedgerEventType.CASH_DEPOSIT,
                         event_date=cal[int(len(cal) * 0.238)], recorded_at=now, amount=Decimal("1000000"), origin=C.Origin.DEMO, note="DEMO deposit")]
    n = len(cal)
    for i, (sid, frac, q) in enumerate([("DEMO-FXA", 0.357, 4000), ("DEMO-FXE", 0.381, 3000), ("DEMO-FXF", 0.476, 10000),
                                        ("DEMO-FXD", 0.524, 5000)]):
        k = int(n * frac)
        while k > 0 and pd.isna(px.loc[cal[k], sid]):
            k -= 1                                   # last session with a traded close
        d = cal[k]
        p = Decimal(str(px.loc[d, sid])).quantize(Decimal("0.01"))
        c = rb.costs("BUY", Decimal(q), p, d, trade_context(store, sid, d))
        sd, _ = pol.settlement_date(d)
        evs.append(C.LedgerEvent(event_id=f"demo:buy:{i}", lane=C.Lane.ACTUAL, account_id=account_id, event_type=C.LedgerEventType.BUY_FILL,
                                 event_date=d, recorded_at=now, security_id=sid, quantity=Decimal(q), price=p, fees=c.total,
                                 settlement_date=sd, origin=C.Origin.DEMO, note="DEMO fill (owner would enter real fills manually)"))
    return lw.LedgerWriter(store).append_many(evs)


def demo_strategy_spec() -> dict[str, Any]:
    from egxlab.features.spec import field, op

    return {"name": "demo_momentum_top4", "expr": op("ts_log_return", op("ts_lag", field("close"), window=5), window=115),
            "top_k": 4, "min_adv_value": 1_000_000, "rebalance_sessions": 20,
            "note": "DEMO interface strategy; NOT validated; numerical gates were not passed"}


def register_demo_strategy(store: Store, approved_at: datetime | None = None) -> registry.ApprovalRecord:
    """Labelled DEMO approval so the demo can show Buy/Sell flow. Never visible in real mode (origin filter)."""
    at = approved_at or datetime(2024, 1, 1, tzinfo=timezone.utc)   # demo replay starts after this
    rec = registry.ApprovalRecord(approval_id="apr_demo_unvalidated", packet_id="demo-unvalidated", packet_hash="n/a",
                                  strategy_version="DEMO-unvalidated momentum v1", strategy_spec=demo_strategy_spec(),
                                  approved_by="DEMO (no owner approval)", statement="DEMO ONLY: interface demonstration; gates not passed",
                                  approved_at=at, origin=C.Origin.DEMO)
    if store.get(registry.ApprovalRecord, rec.approval_id) is None:
        with store.tx():
            store.put(rec, id_field="approval_id")
    return store.get(registry.ApprovalRecord, rec.approval_id)  # type: ignore[return-value]


