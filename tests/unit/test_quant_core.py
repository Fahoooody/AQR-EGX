"""The quant platform's shared contracts (DR-011): research panel (gaps and masks never become adjacency; staged data
only where the application's matrix allows close-only research), cost assumptions, the experiment register
(reproducible ids, write-once verified artifacts) and the workbench's validation and refusal recording."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab.db.store import Store
from egxlab.quant import panel as P
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.experiments import QuantHome, new_record
from egxlab.quant.workbench import (EngineResult, EngineSpec, ParamSpec, compare, register, run_experiment,
                                    validate_params)
from egxlab.staging.core import StagedBar, StagedSeries, put_series

NOW = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)


def _panel(closes: dict[str, list[float]], withheld: dict[str, list[bool]] | None = None) -> P.ResearchPanel:
    sessions = P.sun_thu_sessions(date(2026, 1, 4), len(next(iter(closes.values()))))
    c = pd.DataFrame(closes, index=pd.Index(sessions, name="session"), dtype=float)
    w = pd.DataFrame(withheld or {k: [False] * len(v) for k, v in closes.items()}, index=c.index)
    return P.ResearchPanel("SYNTHETIC", c, w)


# ------------------------------------------------------------------------------------------------------- panel
def test_returns_never_bridge_a_gap_or_a_mask():
    p = _panel({"A": [10, 11, np.nan, 12, 13, 14], "B": [5, 5.5, 6, 6.6, 6.6, 7]},
               {"A": [False] * 6, "B": [False, False, False, False, True, False]})
    r = p.returns()
    assert np.isnan(r["A"].iloc[2]) and np.isnan(r["A"].iloc[3])        # no 11 -> 12 "one-session" return
    assert r["A"].iloc[4] == pytest.approx(13 / 12 - 1)
    assert np.isnan(r["B"].iloc[4]) and r["B"].iloc[5] == pytest.approx(7 / 6.6 - 1)
    assert p.valid_blocks() == [(1, 1), (5, 5)]
    assert p.valid_blocks(columns=["B"]) == [(1, 3), (5, 5)]


def test_digest_is_stable_and_changes_with_a_mask_or_a_value():
    a = _panel({"A": [10, 11, 12], "B": [1, 2, 3]})
    assert a.digest() == _panel({"A": [10, 11, 12], "B": [1, 2, 3]}).digest()
    assert a.digest() != _panel({"A": [10, 11, 12.0001], "B": [1, 2, 3]}).digest()
    assert a.digest() != _panel({"A": [10, 11, 12], "B": [1, 2, 3]},
                                {"A": [False, True, False], "B": [False] * 3}).digest()


@pytest.mark.parametrize("bad", [{"A": [10, -1, 12]}, {"A": [10, np.inf, 12]}])
def test_non_positive_or_infinite_closes_are_refused(bad):
    with pytest.raises(ValueError):
        _panel(bad)


def test_synthetic_panel_is_deterministic_and_labelled():
    a = P.synthetic_panel(seed=4, n_assets=4, n_sessions=60, pairs=1, missing_prob=0.05, mask_prob=0.05)
    b = P.synthetic_panel(seed=4, n_assets=4, n_sessions=60, pairs=1, missing_prob=0.05, mask_prob=0.05)
    assert a.digest() == b.digest() and a.origin == "SYNTHETIC" and "SYNTHETIC" in a.label
    assert a.close.isna().any().any() and a.withheld.any().any()
    assert all(d.weekday() not in (4, 5) for d in a.sessions)
    assert a.digest() != P.synthetic_panel(seed=5, n_assets=4, n_sessions=60, pairs=1).digest()


def _suitable_series(isin: str, n: int = 130, actions=()) -> StagedSeries:
    sessions = P.sun_thu_sessions(date(2025, 1, 5), n + 3)
    sessions = [d for i, d in enumerate(sessions) if i not in (40, 41, 42)]    # a 3-session gap in the data
    bars = [StagedBar(session=d, close=str(round(10 + 0.01 * i, 2)), volume="100" if i % 7 else None)
            for i, d in enumerate(sessions)]
    return StagedSeries(source="EGX_PUBLIC_BETA", source_symbol="AAAA.CA", isin=isin, currency="EGP", price_basis="UNKNOWN",
                        raw_sha256="a" * 64, fetched_at="2025-08-01T17:30:00+00:00", bars=bars, raw_verified=True,
                        provider_actions=list(actions),
                        provenance={"basis_status": "EVENT_CONSISTENT", "parse_check": {"status": "MATCH"}})


def test_staged_panel_reads_only_matrix_suitable_series_with_its_masks_and_calendar_gaps(tmp_path):
    s = Store.open(tmp_path / "h" / "review.sqlite")
    try:
        put_series(s, _suitable_series("EGS00000A011", actions=[{"date": "2025-02-04", "event_kind": "SPLIT"}]))
        bad = replace(_suitable_series("EGS00000B019"), raw_verified=None, source_symbol="BBBB.CA", raw_sha256="b" * 64)
        put_series(s, bad)
        with pytest.raises(P.PanelRefused) as e:
            P.staged_panel(s, ["EGS00000A011", "EGS00000B019"], now=NOW)
        assert "EGS00000B019" in e.value.reasons and any("raw payload not re-hashed" in x
                                                         for x in e.value.reasons["EGS00000B019"])
        p = P.staged_panel(s, ["EGS00000A011"], now=NOW)
        assert p.origin == "STAGED_RESEARCH" and "survivorship" in p.label
        col = p.close["EGS00000A011"]
        assert col.isna().sum() >= 3                                       # the gap is kept as missing sessions
        assert p.withheld["EGS00000A011"].sum() == 1                        # the provider SPLIT mask, from the matrix
        assert p.volume["EGS00000A011"].isna().sum() > col.isna().sum()     # NULL volume stays missing, not zero
    finally:
        s.close()


# ------------------------------------------------------------------------------------------------------- costs
def test_costs_separate_modeled_fees_from_assumptions():
    c = CostAssumptions(spread_bps=10, slippage_bps=5, impact_bps_at_full_volume=100)
    x = c.order_cost(10_000, participation=0.04)
    assert x["fee"] == 2.0 and x["spread"] == pytest.approx(10.0) and x["slippage"] == pytest.approx(5.0)
    assert x["impact"] == pytest.approx(10_000 * 0.01 * 0.2) and x["total"] == pytest.approx(2 + 10 + 5 + 20)
    assert c.order_cost(0)["total"] == 0.0
    d = c.describe()
    assert d["fee"]["status"] == "OWNER_MODEL" and "ASSUMPTION" in d["assumptions"]["spread_bps"]


def test_a_short_is_never_free_and_rule_schedules_are_not_approximated():
    with pytest.raises(CostRefused):
        CostAssumptions().borrow_cost(1000, 30)
    assert CostAssumptions(borrow_bps_annual=365).borrow_cost(1000, 30) == pytest.approx(1000 * 0.0365 * 30 / 365)
    with pytest.raises(CostRefused):
        _ = CostAssumptions(fee_profile="rulebook").fee_per_order
    with pytest.raises(ValueError):
        CostAssumptions(spread_bps=-1)


# ------------------------------------------------------------------------------------------------ experiments
def test_experiment_save_is_write_once_and_artifacts_are_verified(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec = new_record(experiment_id="qx_test", engine="e", engine_version="1", origin="SYNTHETIC", label="l", params={},
                     status="SUCCEEDED", code_revision="r")
    saved, new = q.save(rec, {"t": pd.DataFrame({"a": [1, 2]}), "j": {"x": 1}})
    again, new2 = q.save(rec, {"t": pd.DataFrame({"a": [9]})})
    assert new and not new2 and again.artifacts == saved.artifacts
    assert list(q.table("qx_test", "t")["a"]) == [1, 2]
    (q.folder / saved.artifacts["t"]["path"]).write_text("a\n0,9\n")
    with pytest.raises(ValueError, match="sha256"):
        q.table("qx_test", "t")


# --------------------------------------------------------------------------------------------------- workbench
TOY = EngineSpec(name="toy_test", version="toy/1", title="toy", summary="", panel_kinds=("synthetic", "staged"),
                 params=(ParamSpec("k", "int", 2, "", 1, 5), ParamSpec("mode", "choice", "a", "", choices=("a", "b"))),
                 uses_costs=False, limitations=("toy",), capability={"backend_complete": "YES"})


@register(TOY)
def _toy(panel, p, seed, cost):
    if p["mode"] == "b":
        raise RuntimeError("boom")
    return EngineResult({"mean_return": float(panel.returns().stack().mean()), "k": p["k"]},
                        {"returns": panel.returns()})


def test_parameters_are_validated_against_the_spec():
    assert validate_params(TOY, {}) == {"k": 2, "mode": "a"}
    for bad in ({"k": 9}, {"k": 1.5}, {"k": True}, {"mode": "c"}, {"other": 1}):
        with pytest.raises(ValueError):
            validate_params(TOY, bad)


def test_every_attempt_is_recorded_and_a_repeat_is_the_stored_record(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 1, "n_assets": 3, "n_sessions": 30}
    a, new = run_experiment(q, "toy_test", panel_spec=ps, params={"k": 3})
    b, again = run_experiment(q, "toy_test", panel_spec=ps, params={"k": 3})
    assert a.status == "SUCCEEDED" and new and not again and a.experiment_id == b.experiment_id
    assert a.panel["digest"] == P.synthetic_panel(seed=1, n_assets=3, n_sessions=30).digest()
    f, _ = run_experiment(q, "toy_test", panel_spec=ps, params={"mode": "b"})
    assert f.status == "FAILED" and "boom" in f.error
    r, _ = run_experiment(q, "toy_test", panel_spec={"kind": "staged", "isins": ["X"]}, params={})
    assert r.status == "REFUSED" and "no staging home" in r.error
    c = compare(q, [a.experiment_id, f.experiment_id])
    assert c["same_engine"] and c["metrics"]["k"][a.experiment_id] == 3
    with pytest.raises(ValueError):
        run_experiment(q, "toy_test", panel_spec={"kind": "demo"}, params={})     # kind not accepted by the engine
    assert {x.experiment_id for x in q.list()} == {a.experiment_id, f.experiment_id, r.experiment_id}


def test_demo_panel_masks_the_demo_split_and_unexplained_jumps(tmp_path):
    """The demo's FXE 2-for-1 split halves the raw close: that return must be withheld, as the matrix's one mask policy
    withholds corporate-action and extreme-move returns, never used as a -50% return."""
    from egxlab.ingest.demo import build_demo, sec_id
    s = Store.open(tmp_path / "demo" / "egx.sqlite")
    try:
        summ = build_demo(s, seed=7, sessions=200)
        p = P.demo_panel(s)
    finally:
        s.close()
    split = date.fromisoformat(summ.events["split"])
    fxe = sec_id("FXE")
    assert bool(p.withheld.at[split, fxe]) and np.isnan(p.returns().at[split, fxe])
    r = p.returns().stack().dropna()
    assert (r.abs() <= 0.25).all()


def test_a_declared_engine_that_cannot_import_is_recorded_not_silently_skipped(monkeypatch, tmp_path):
    """The registry used to skip a module missing its own file and crash on every other import failure, either way
    leaving a shorter catalogue that said nothing about why. A failure is now named, and the other engines load."""
    real = W.importlib.import_module

    def fake(name: str):
        if name.endswith(".ghost"):
            raise ImportError("the numerical backend of the ghost engine is not installed")
        return real(name)

    monkeypatch.setattr(W.importlib, "import_module", fake)
    monkeypatch.setattr(W, "ENGINE_MODULES", (*W.ENGINE_MODULES, "ghost"))
    try:
        engines = W.load_engines()
        assert "momentum" in engines and "ghost" not in engines, "one broken module must not take the registry down"
        # the optional GS Quant provider may already be legitimately absent (T-055); ghost must be recorded alongside
        assert all(u["module"] == "gsquant" and "gs-quant" in u["error"] for u in W.unavailable_engines()
                   if u["module"] != "ghost")
        assert [u for u in W.unavailable_engines() if u["module"] != "gsquant"] == [
            {"module": "ghost", "engine": "ghost",
             "error": "ImportError: the numerical backend of the ghost engine is not installed"}]
        with pytest.raises(ValueError, match="unknown engine 'ghost'") as e:
            run_experiment(QuantHome(tmp_path / "q"), "ghost", panel_spec={"kind": "none"}, params={})
        assert "failed to import" in str(e.value)
        # a name that was never declared is still refused, without an invented reason
        with pytest.raises(ValueError, match="unknown engine 'nope'") as e:
            run_experiment(QuantHome(tmp_path / "q"), "nope", panel_spec={"kind": "none"}, params={})
        assert "failed to import" not in str(e.value)
    finally:
        monkeypatch.undo()
    assert W.load_engines() is engines
    # only the optional GS Quant provider (T-055) may legitimately be absent, and only naming its package
    assert all(u["module"] == "gsquant" and "gs-quant" in u["error"] for u in W.unavailable_engines()), \
        "the record reflects the last load"


def test_every_declared_engine_module_loads():
    """The catalogue the interface declares is the catalogue that runs: a silently absent method is a defect, so this
    checks the claim for the real install rather than only for the stub above."""
    engines = W.load_engines()
    # the one legitimate load failure is the optional GS Quant provider without its package (T-055)
    assert set(W.ENGINE_LOAD_ERRORS) <= {"gsquant"}, W.ENGINE_LOAD_ERRORS
    assert all("gs-quant" in v for v in W.ENGINE_LOAD_ERRORS.values())
    # the registry also holds engines other tests registered, so check coverage of the declared catalogue, not its size
    assert set(W.ENGINE_MODULES) - set(W.ENGINE_LOAD_ERRORS) <= set(engines), \
        sorted(set(W.ENGINE_MODULES) - set(W.ENGINE_LOAD_ERRORS) - set(engines))
