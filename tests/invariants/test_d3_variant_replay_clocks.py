"""D3 (independent audit): the legacy research variant replay (``research.runner.simulate_variant``) must be point in time.

Ranking already read the decision-time inputs, but SIZING used the latest-version closes (``ctx.closes``), FILLS used the
latest-version bars and daily MARKS the latest-version, forward-filled closes (``_Context`` is built without a cutoff). So a
revision recorded after a decision (or after the whole research period) changed the variant's orders, fills, equity,
returns and Sharpe, and through the Sharpe the DSR spread.

Policy (``variant-replay/2``, mirroring the continuous replay's interval rule, DR-009 section 10.2):
* decision clock: ranking AND sizing read what was known at ``_cutoff(s)`` (the decision inputs' close); equity at ``s`` is
  the mark of the previous interval's view;
* execution and valuation clock: the fills, participation volume and daily marks of the interval ``(s, next decision]`` use
  the bars known at ``_cutoff(next decision)``; a held security without an observation known there is marked at its latest
  close known there, and with none fails with an explicit reason (never the newest unknown bar);
* ``cfg["knowledge"]`` (recorded or available) is used as given; the two clocks stay distinct;
* every variant trial and the selection record ``variant_replay = "variant-replay/2"`` and the availability evidence; the
  DSR spread of trial Sharpes takes variant trials of that version only (raw counts still count every trial).

SYNTHETIC DEMO stores built and revised here (a copy per scenario); no real data."""
from __future__ import annotations

import copy
import shutil
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.features.spec import expr_from_formula
from egxlab.ingest.demo import build_demo
from egxlab.ledger.book import BookState
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from egxlab.research import strategy_binding as SB
from tests.evidence_helpers import hypothesis as ev_hypothesis
from tests.evidence_helpers import selection_trial

pytestmark = pytest.mark.invariant

EXPR = {"op": "ts_log_return", "args": [{"field": "close"}], "window": 20}
PARAMS = {**RN.DEFAULT_PARAMS, "top_k": 3, "rebalance": 5}
SECURITY = "DEMO-FXA"
LATE = datetime(2030, 1, 1, tzinfo=timezone.utc)            # recorded after every decision and valuation cutoff
SESSIONS = 150


def cfg_for(knowledge: str = "available") -> dict:
    return {**RN.DEFAULT_CONFIG, "origin": "DEMO", "knowledge": knowledge, "allow_rule_origins": ["DEMO", "FIXTURE"]}


# ------------------------------------------------------------------------------------------------ synthetic stores
@pytest.fixture(scope="module")
def base_db(tmp_path_factory):
    p = tmp_path_factory.mktemp("d3") / "base.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=SESSIONS)
        # the demo records every bar when it is built; give the recorded clock the session's own time so both clocks are
        # usable at historical cutoffs (a synthetic store, rewritten here only: its append-only guard is dropped on this copy)
        s.conn.execute("DROP TRIGGER IF EXISTS bars_no_update")
        s.conn.execute("UPDATE price_bars SET recorded_at = available_at")
        s.conn.commit()
    return p


@pytest.fixture
def fresh(base_db, tmp_path):
    n = [0]

    def make() -> str:
        n[0] += 1
        p = tmp_path / f"copy{n[0]}.sqlite"
        shutil.copy(base_db, p)
        return str(p)
    return make


def revise(db: str, sessions: list[date], *, recorded_at: datetime, available_at: datetime, factor: str = "1.5",
           securities: list[str] | None = None) -> None:
    """Append a revised version (prices x factor, volume unchanged) of the sessions' bars with the given knowledge times."""
    with Store.open(db) as s:
        s.conn.row_factory = sqlite3.Row
        for d in sessions:
            for r in s.conn.execute("SELECT * FROM price_bars WHERE session=? AND version="
                                    "(SELECT MAX(version) FROM price_bars b WHERE b.security_id=price_bars.security_id "
                                    "AND b.session=price_bars.session)", (d.isoformat(),)).fetchall():
                if securities and r["security_id"] not in securities:
                    continue
                row = dict(r)
                for k in ("open", "high", "low", "close"):
                    row[k] = str((Decimal(str(row[k])) * Decimal(factor)).quantize(Decimal("0.01")))
                row.update(version=int(row["version"]) + 1, recorded_at=recorded_at.isoformat(),
                           available_at=available_at.isoformat())
                cols = ",".join(row)
                s.conn.execute(f"INSERT INTO price_bars({cols}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        s.conn.commit()


def calendar(db: str, knowledge: str = "available") -> list[date]:
    with Store.open_readonly(db) as s:
        return list(RN._Context(s, EXPR, cfg_for(knowledge)).calendar)


def decision_sessions(cal: list[date]) -> list[date]:
    return [cal[i] for i in range(max(20, PARAMS["liq_window"] - 1), len(cal), PARAMS["rebalance"])]


# ------------------------------------------------------------------------------------------------ what a run produced
@dataclass
class Cap:
    orders: dict = field(default_factory=dict)       # decision session -> [(order id, side, quantity, target value)]
    prices: dict = field(default_factory=dict)       # decision session -> {security: sizing price}
    fills: list = field(default_factory=list)
    equity: dict = field(default_factory=dict)       # session -> float
    ret: pd.Series = None
    turnover: pd.Series = None
    participation: pd.Series = None
    sharpe: float | None = None


class _SpyBook(BookState):
    """The run's own book records the equity it reports at each session; replay copies are plain books."""
    sink: dict = {}

    def equity(self, prices):
        v = super().equity(prices)
        if self.as_of is not None:
            self.sink[self.as_of] = float(v)
        return v

    def __deepcopy__(self, memo):
        new = BookState.__new__(BookState)
        memo[id(self)] = new
        for k, v in self.__dict__.items():
            setattr(new, k, copy.deepcopy(v, memo))
        return new


def run(db: str, _unused=None, knowledge: str = "available", params: dict | None = None) -> Cap:
    """One replay of the variant with its own spies (restored afterwards: runs never see each other's spies)."""
    cap = Cap()
    real_target, real_sim = DEF.target_orders, RN.simulate

    def target(shares, ranked, equity, prices, p, s, tag=""):
        out = real_target(shares, ranked, equity, prices, p, s, tag)
        cap.orders[s] = [(o.order_id, o.side, str(o.quantity), str(o.target_value)) for o in out]
        cap.prices[s] = {sec: str(prices[sec]) for sec in ranked}
        return out

    def sim(*a, **k):
        res = real_sim(*a, **k)
        cap.fills += [(e.event_date.isoformat(), e.security_id, e.event_type.value, str(e.quantity), str(e.price), str(e.fees))
                      for e in res.fills]
        return res

    _SpyBook.sink = cap.equity
    mp = pytest.MonkeyPatch()
    mp.setattr(DEF, "target_orders", target)
    mp.setattr(RN, "simulate", sim)
    mp.setattr(RN, "BookState", _SpyBook)
    try:
        with Store.open_readonly(db) as s:
            ctx = RN._Context(s, EXPR, cfg_for(knowledge))
            r = RN.simulate_variant(ctx, {**PARAMS, **(params or {})}, ctx.calendar[-1])
    finally:
        mp.undo()
    cap.ret, cap.turnover, cap.participation = r.ret, r.turnover, r.participation
    cap.sharpe = RN._sharpe(r.ret.to_numpy(float))
    return cap


def same_series(a: pd.Series, b: pd.Series) -> bool:
    return a.index.equals(b.index) and bool(np.array_equal(a.to_numpy(float), b.to_numpy(float), equal_nan=True))


# ------------------------------------------------------------------------------------------------ (a)-(e) revision after every cutoff
@pytest.fixture(scope="module")
def late_pair(base_db, tmp_path_factory):
    """The same variant on a plain store and on a copy whose decision session and the next three sessions were revised
    (every price x1.5) in a version recorded in 2030: after every decision and valuation cutoff of the research period."""
    mp = pytest.MonkeyPatch()
    d = tmp_path_factory.mktemp("d3late")
    plain, rev = str(d / "plain.sqlite"), str(d / "rev.sqlite")
    shutil.copy(base_db, plain)
    shutil.copy(base_db, rev)
    cal = calendar(plain)
    dec = decision_sessions(cal)[len(decision_sessions(cal)) // 2]
    i = cal.index(dec)
    revise(rev, cal[i: i + 4], recorded_at=LATE, available_at=LATE)
    try:
        yield run(plain, mp), run(rev, mp), dec
    finally:
        mp.undo()


def test_a_late_revision_leaves_targets_and_orders_unchanged(late_pair):
    plain, rev, dec = late_pair
    assert plain.orders[dec] and rev.orders == plain.orders
    assert rev.prices == plain.prices


def test_a_late_revision_leaves_fills_unchanged(late_pair):
    plain, rev, _ = late_pair
    assert plain.fills and rev.fills == plain.fills


def test_a_late_revision_leaves_the_equity_series_unchanged(late_pair):
    plain, rev, dec = late_pair
    assert dec in plain.equity and rev.equity == plain.equity


def test_a_late_revision_leaves_returns_turnover_and_participation_unchanged(late_pair):
    plain, rev, _ = late_pair
    assert same_series(rev.ret, plain.ret)
    assert same_series(rev.turnover, plain.turnover) and same_series(rev.participation, plain.participation)


def test_a_late_revision_leaves_the_variant_sharpe_unchanged(late_pair):
    plain, rev, _ = late_pair
    assert plain.sharpe is not None and rev.sharpe == plain.sharpe


# ------------------------------------------------------------------------------------------------ the audit's probes
def test_the_sizing_price_is_the_close_known_at_the_decision_cutoff(fresh, monkeypatch):
    """Audit probe 1: the revised close 71.22 was read where the decision cutoff saw 47.48 (here: x1.5 of the original)."""
    plain_db, rev_db = fresh(), fresh()
    cal = calendar(plain_db)
    dec = decision_sessions(cal)[8]
    revise(rev_db, [dec], recorded_at=DEF.decision_cutoff(dec) + timedelta(hours=30),
           available_at=DEF.decision_cutoff(dec) + timedelta(hours=30))
    plain, rev = run(plain_db, monkeypatch), run(rev_db, monkeypatch)
    sec = next(iter(rev.prices[dec]))                               # a ranked target of this decision
    with Store.open_readonly(rev_db) as s:
        latest = RN._Context(s, EXPR, cfg_for()).closes.loc[dec, sec]
        at_cut = DEF.decision_inputs(s, EXPR, dec, cal, lookback_n=20, liq_window=20, knowledge="available",
                                     origin=C.Origin.DEMO, cutoff=DEF.decision_cutoff(dec)).close[sec]
    print(f"\nPROBE1 sizing price of {sec} at {dec}: replay={rev.prices[dec][sec]} decision-cutoff close={at_cut} "
          f"latest stored close={latest}")
    assert latest > at_cut * 1.4                                   # the stored revision is real and later than the cutoff
    assert Decimal(rev.prices[dec][sec]) == Decimal(str(at_cut)) and plain.prices[dec] == rev.prices[dec]
    assert rev.orders[dec] == plain.orders[dec]                     # the decision is the one made with the cutoff's closes


def test_the_equity_before_a_decision_is_not_marked_with_a_later_revision(fresh, monkeypatch):
    """A revision of the decision session's bars recorded after its cutoff changes neither that decision nor anything
    before it; later sessions may use it only as the interval clock allows."""
    plain_db, rev_db = fresh(), fresh()
    cal = calendar(plain_db)
    decs = decision_sessions(cal)
    dec, nxt = decs[10], decs[11]
    late = DEF.decision_cutoff(dec) + timedelta(hours=30)
    assert late < DEF.decision_cutoff(nxt)                          # known before the next decision's cutoff
    revise(rev_db, [dec], recorded_at=late, available_at=late)
    plain, rev = run(plain_db, monkeypatch), run(rev_db, monkeypatch)
    up_to_dec = lambda m: {k: v for k, v in m.items() if k <= dec}  # noqa: E731
    assert up_to_dec(rev.orders) == up_to_dec(plain.orders) and up_to_dec(rev.prices) == up_to_dec(plain.prices)
    assert up_to_dec(rev.equity) == up_to_dec(plain.equity)
    assert [f for f in rev.fills if f[0] <= dec.isoformat()] == [f for f in plain.fills if f[0] <= dec.isoformat()]


def test_a_revision_known_before_a_later_valuation_is_used_by_that_valuation_only(fresh, monkeypatch):
    plain_db, rev_db = fresh(), fresh()
    cal = calendar(plain_db)
    decs = decision_sessions(cal)
    dec, nxt = decs[10], decs[11]
    day = cal[cal.index(dec) + 2]                                   # a session inside the interval (dec, nxt]
    late = DEF.decision_cutoff(day) + timedelta(hours=30)
    assert late < DEF.decision_cutoff(nxt)
    revise(rev_db, [day], recorded_at=late, available_at=late)
    plain, rev = run(plain_db, monkeypatch), run(rev_db, monkeypatch)
    before = lambda m: {k: v for k, v in m.items() if k < day}      # noqa: E731
    assert before(rev.equity) == before(plain.equity) and before(rev.orders) == before(plain.orders)
    assert rev.equity[day] != plain.equity[day]                     # the interval ending at `nxt` knows the revision


# ------------------------------------------------------------------------------------------------ the two knowledge clocks
def test_the_recorded_clock_ignores_a_revision_recorded_late_even_if_it_was_available_early(fresh, monkeypatch):
    plain_db, rev_db = fresh(), fresh()
    cal = calendar(plain_db)
    dec = decision_sessions(cal)[8]
    cut = DEF.decision_cutoff(dec)
    revise(rev_db, cal[cal.index(dec): cal.index(dec) + 3], recorded_at=LATE, available_at=cut - timedelta(hours=5))
    rec_plain, rec_rev = run(plain_db, monkeypatch, "recorded"), run(rev_db, monkeypatch, "recorded")
    assert rec_rev.orders == rec_plain.orders and rec_rev.fills == rec_plain.fills
    assert rec_rev.equity == rec_plain.equity and rec_rev.sharpe == rec_plain.sharpe
    av_plain, av_rev = run(plain_db, monkeypatch, "available"), run(rev_db, monkeypatch, "available")
    assert av_rev.equity != av_plain.equity                         # the available clock saw it in time: kept distinct


def test_the_available_clock_ignores_a_revision_available_late_even_if_it_was_recorded_early(fresh, monkeypatch):
    plain_db, rev_db = fresh(), fresh()
    cal = calendar(plain_db)
    dec = decision_sessions(cal)[8]
    cut = DEF.decision_cutoff(dec)
    revise(rev_db, cal[cal.index(dec): cal.index(dec) + 3], recorded_at=cut - timedelta(hours=5), available_at=LATE)
    av_plain, av_rev = run(plain_db, monkeypatch, "available"), run(rev_db, monkeypatch, "available")
    assert av_rev.orders == av_plain.orders and av_rev.fills == av_plain.fills
    assert av_rev.equity == av_plain.equity and av_rev.sharpe == av_plain.sharpe
    rc_plain, rc_rev = run(plain_db, monkeypatch, "recorded"), run(rev_db, monkeypatch, "recorded")
    assert rc_rev.equity != rc_plain.equity


# ------------------------------------------------------------------------------------------------ a missing observation
def test_a_held_security_without_a_known_observation_fails_with_an_explicit_reason(fresh):
    db = fresh()
    ghost = "DEMO-FXB"
    with Store.open(db) as s:                                       # every bar of the security is recorded only in 2030
        s.conn.execute("DROP TRIGGER IF EXISTS bars_no_update")     # synthetic copy only
        s.conn.execute("UPDATE price_bars SET recorded_at=?, available_at=? WHERE security_id=?",
                       (LATE.isoformat(), LATE.isoformat(), ghost))
        s.conn.commit()
    cal = calendar(db)
    dec, nxt = decision_sessions(cal)[8], decision_sessions(cal)[9]
    with Store.open_readonly(db) as s:
        ctx = RN._Context(s, EXPR, cfg_for())                       # the unrestricted context still holds the late bars
        assert ghost in ctx.closes.columns
        view = ctx.interval_view(dec, nxt)
        with pytest.raises(ValueError, match=f"no close ever observed for held {ghost} by {nxt}"):
            ctx.mark_close(view, ghost, nxt)


# ------------------------------------------------------------------------------------------------ versioned, comparable trials
FAMILY_CFG = dict(origin="DEMO", knowledge="available", allow_rule_origins=["FIXTURE"], grid=[{"top_k": 2}, {"top_k": 3}],
                  n_folds=3, min_train=40, n_boot=200)


def hyp() -> C.Hypothesis:
    from tests.invariants.test_research_trials_complete import hyp as _hyp
    return _hyp()


@pytest.fixture(scope="module")
def research_db(tmp_path_factory):
    p = tmp_path_factory.mktemp("d3research") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=260)
    return p


@pytest.fixture
def ro(research_db):
    s = Store.open_readonly(research_db)
    yield s
    s.close()


@pytest.fixture
def writer(tmp_path):
    s = Store.open(tmp_path / "trials.sqlite")
    yield s
    s.close()


def _old_variant_trial(writer: Store, h: C.Hypothesis, sharpe: float, version: object = "absent") -> C.TrialRecord:
    cfg = {"stage": "variant", "variant": 0, "params": {**RN.DEFAULT_PARAMS, "top_k": 7}, "formula": h.formula,
           "origin": "DEMO", "knowledge": "available"}
    if version != "absent":
        cfg["variant_replay"] = version
    n = REG.next_trial_number(writer, h.family)
    t = C.TrialRecord(trial_id=f"tr_old_{n}", hypothesis_id=h.hypothesis_id, family=h.family, trial_number=n, config=cfg,
                      config_hash=C.content_hash(cfg), code_revision="old", data_hash="old", universe_version="u",
                      rule_versions=[], seed=1, split_spec={"kind": "full_research_period"}, status=C.TrialStatus.SUCCEEDED,
                      metrics={"sharpe": sharpe}, started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                      finished_at=datetime(2026, 1, 1, tzinfo=timezone.utc), origin=C.Origin.DEMO)
    REG.record_trial(writer, t)
    return t


def test_variant_and_selection_trials_record_the_replay_version_and_availability_evidence(ro, writer):
    out = RN.run_hypothesis(ro, writer, hyp(), config=FAMILY_CFG, seed=1, code_revision="test")
    variants = [t for t in out.trials if t.config.get("stage") == "variant"]
    assert len(variants) == 2 and out.selection is not None and out.selection.config["stage"] == "walk_forward_selection"
    ctx = RN._Context(ro, expr_from_formula(hyp().formula), {**RN.DEFAULT_CONFIG, **FAMILY_CFG})
    end = date.fromisoformat(out.selection.split_spec["research"][1])
    for t in [*variants, out.selection]:
        assert t.config["variant_replay"] == RN.VARIANT_REPLAY_VERSION == "variant-replay/2"
        assert t.config["variant_replay_availability_sha256"] == ctx.availability_hash(end)


def test_old_variant_trials_are_excluded_from_the_sharpe_spread_but_counted(ro, writer):
    h = hyp()
    _old_variant_trial(writer, h, 0.9)                                  # recorded before the version existed
    _old_variant_trial(writer, h, -0.7, version="variant-replay/1")
    _old_variant_trial(writer, h, 0.4, version=None)
    out = RN.run_hypothesis(ro, writer, h, config=FAMILY_CFG, seed=1, code_revision="test")
    current = [t.metrics["sharpe"] for t in out.trials if t.config.get("stage") == "variant"
               and t.metrics.get("sharpe") is not None]
    m = out.selection.metrics
    assert len(current) == 2 and m["n_trial_sharpes"] == 2
    assert m["var_trial_sharpes"] == pytest.approx(float(np.var(current, ddof=1)))
    assert m["n_trials_family"] == 3 + 2 + 1 and m["n_trials_search"] == 6      # raw counts keep every trial


def test_the_shared_selector_takes_only_current_variant_trials(writer):
    h = hyp()
    old = [_old_variant_trial(writer, h, 0.9), _old_variant_trial(writer, h, 0.5, version="variant-replay/1")]
    new = _old_variant_trial(writer, h, 0.2, version=RN.VARIANT_REPLAY_VERSION)
    assert REG.variant_sharpes(old + [new]) == [0.2]
    assert REG.variant_sharpes([]) == []


def test_a_campaign_search_pool_takes_only_current_variant_sharpes(tmp_path):
    from egxlab.research import campaign as CP
    from egxlab.research import evidence as EV
    from egxlab.research import loop as LP

    with Store.open(tmp_path / "camp.sqlite") as s:
        build_demo(s, sessions=120)
        camp = CP.create_campaign(s, title="d3", objective="o", origin=C.Origin.DEMO, final_sessions=30)
        other = ev_hypothesis("h_other", origin=C.Origin.DEMO, family="fam_other")
        REG.register_hypothesis(s, other)
        sk = EV.structure_key(other.formula["expr"])
        for i, version in enumerate(["absent", "variant-replay/1", RN.VARIANT_REPLAY_VERSION]):
            cfg = {"stage": "variant", "variant": i, "params": {}, "formula": other.formula, "origin": "DEMO"}
            if version != "absent":
                cfg["variant_replay"] = version
            n = REG.next_trial_number(s, "fam_other")
            REG.record_trial(s, C.TrialRecord(
                trial_id=f"tr_pool_{i}", hypothesis_id="h_other", family="fam_other", trial_number=n, config=cfg,
                config_hash=C.content_hash(cfg), code_revision="t", data_hash="d", universe_version="u", rule_versions=[],
                seed=1, split_spec={"kind": "full_research_period", "research": ["2024-01-07", str(camp.policy.research_end), 80]},
                status=C.TrialStatus.SUCCEEDED, metrics={"sharpe": 0.1 * (i + 1)}, started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                finished_at=datetime(2026, 1, 1, tzinfo=timezone.utc), origin=C.Origin.DEMO))
        extra, _, sharpes = LP._extra_trials(s, camp, "fam_mine", sk)
    assert extra == 3 and sharpes == [pytest.approx(0.3)]            # counted: all three; spread: the current one only


@pytest.mark.parametrize("version", [None, "variant-replay/1"])
def test_supporting_variant_trials_without_the_current_version_are_refused(tmp_path, version):
    with Store.open(tmp_path / "ev.sqlite") as s:
        h = ev_hypothesis()
        sel = selection_trial(s, h, variants=[{"top_k": 3}], selected=[0, 0, 0], run={"variant_replay": version})
        problems = SB.supporting_trial_problems(s, sel)
    assert any(p.startswith("VARIANT_REPLAY_STALE") for p in problems), problems


def test_supporting_variant_trials_with_the_current_version_are_accepted(tmp_path):
    with Store.open(tmp_path / "ev.sqlite") as s:
        h = ev_hypothesis()
        sel = selection_trial(s, h, variants=[{"top_k": 3}], selected=[0, 0, 0])
        assert SB.supporting_trial_problems(s, sel) == []
