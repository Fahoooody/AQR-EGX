"""The portable step plan must be the Windows launcher's plan (T-094).

The comparison is deliberately literal: same order, same arguments, same limits, same single optional step. If this
plan and ``Run-Collection.ps1`` ever disagree, the cloud run is collecting something else than the owner approved.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import plan as P


def config(tmp_path: Path, **kw) -> P.RunConfig:
    base = dict(collector_dir=tmp_path / "collector", app_root=tmp_path / "app",
                collector_root=tmp_path / "state" / "data", market_home=tmp_path / "state" / "market",
                python="python3")
    base.update(kw)
    return P.RunConfig(**base)


def test_defaults_are_the_scheduled_values(tmp_path):
    cfg = P.config_from_env(collector_dir=tmp_path / "c", app_root=tmp_path / "a",
                            collector_root=tmp_path / "d", market_home=tmp_path / "m")
    assert cfg.batch_size == 10                                  # -BatchSize 10
    assert cfg.refresh_symbols == ("COMI.CA", "INFI.CA", "ARAB.CA")
    assert cfg.snapshot_phase == "evening"                        # -SnapshotPhase Evening
    assert cfg.interval == 2.0                                    # collect.py default, passed explicitly
    assert cfg.daily_call_cap == 25                               # collect.py default, passed explicitly
    assert cfg.step_timeout_seconds == 900                        # -StepTimeoutSeconds 900
    assert cfg.pipeline_timeout_seconds == 1800                   # -ThenScriptTimeoutSeconds 1800


def test_step_order_and_names(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": True})
    assert [s.name for s in steps] == ["egx-market-observation", "egx-history-refresh", "yahoo-history",
                                       "egx-history", "public-document-sample", "status", "collection-report",
                                       "market-pipeline"]


def test_only_the_document_sample_is_optional(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": True})
    assert [s.name for s in steps if s.optional] == ["public-document-sample"]
    assert [s.name for s in steps if s.name in P.OPTIONAL_STEPS] == ["public-document-sample"]


def test_evening_snapshot_is_first_and_single_capture(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": True})
    observation = steps[0]
    assert observation.argv[:3] == ("collect.py", "--root", str(tmp_path / "state" / "data"))
    assert "--snapshot" in observation.argv
    assert observation.argv[observation.argv.index("--snapshot-phase") + 1] == "evening"
    assert observation.argv[observation.argv.index("--limit") + 1] == "1"


def test_history_batches_use_daily_only_when_nothing_is_pending(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": False})
    by_name = {s.name: s for s in steps}
    assert "--daily" not in by_name["yahoo-history"].argv      # a pending backfill still gets a backfill batch
    assert "--daily" in by_name["egx-history"].argv            # nothing pending: the Cairo-day task
    assert by_name["yahoo-history"].argv[by_name["yahoo-history"].argv.index("--limit") + 1] == "10"


def test_caps_interval_and_cap_are_passed_explicitly(tmp_path):
    steps = P.plan_steps(config(tmp_path, daily_call_cap=12, interval=3.5), {"yahoo": False, "egx": False})
    for step in steps:
        if step.name in ("status", "collection-report", "market-pipeline", "public-document-sample"):
            continue
        assert step.argv[step.argv.index("--interval") + 1] == "3.5"
        assert step.argv[step.argv.index("--daily-call-cap") + 1] == "12"


def test_refresh_is_one_bounded_capture_per_named_symbol(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": True})
    refresh = next(s for s in steps if s.name == "egx-history-refresh")
    assert "--refresh" in refresh.argv
    assert refresh.argv[refresh.argv.index("--limit") + 1] == "3"
    start = refresh.argv.index("--symbols") + 1
    assert list(refresh.argv[start:start + 3]) == ["COMI.CA", "INFI.CA", "ARAB.CA"]
    assert "--snapshot" not in refresh.argv


def test_market_build_is_the_repository_cli_with_partial_allowed(tmp_path):
    steps = P.plan_steps(config(tmp_path), {"yahoo": True, "egx": True})
    market = steps[-1]
    assert market.kind == "market"
    assert market.argv[1:5] == ("-m", "egxlab.cli", "market", "build")
    assert "--allow-partial" in market.argv
    assert market.argv[market.argv.index("--collector-root") + 1] == str(tmp_path / "state" / "data")
    assert market.argv[market.argv.index("--market-home") + 1] == str(tmp_path / "state" / "market")
    assert market.timeout_seconds == 1800


def test_documents_can_be_skipped_explicitly(tmp_path):
    steps = P.plan_steps(config(tmp_path, skip_documents=True), {"yahoo": True, "egx": True})
    assert "public-document-sample" not in [s.name for s in steps]


@pytest.mark.parametrize("field,value", [("batch_size", 0), ("batch_size", 26), ("interval", 1.0),
                                         ("interval", 61.0), ("daily_call_cap", 0), ("daily_call_cap", 26)])
def test_out_of_bounds_limits_are_refused_before_any_request(tmp_path, field, value):
    with pytest.raises(ValueError):
        P.plan_steps(config(tmp_path, **{field: value}), {"yahoo": True, "egx": True})


def test_unknown_phase_and_bad_symbols_are_refused(tmp_path):
    with pytest.raises(ValueError):
        P.plan_steps(config(tmp_path, snapshot_phase="midnight"), {"yahoo": True, "egx": True})
    with pytest.raises(ValueError):
        P.plan_steps(config(tmp_path, refresh_symbols=("NOT A TICKER",)), {"yahoo": True, "egx": True})
    with pytest.raises(ValueError):
        P.plan_steps(config(tmp_path, refresh_symbols=("A.CA", "B.CA", "C.CA", "D.CA", "E.CA", "F.CA")),
                     {"yahoo": True, "egx": True})


def test_missing_manifest_fails_closed_instead_of_guessing_daily(tmp_path):
    with pytest.raises(ValueError, match="manifest.json"):
        P.pending_backfills(tmp_path / "empty")


def test_pending_backfills_reads_the_manifest(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"tasks": [
        {"source": "egx", "kind": "backfill", "state": "pending", "tasks": 8},
        {"source": "yahoo", "kind": "backfill", "state": "succeeded", "tasks": 200},
        {"source": "egx", "kind": "daily", "state": "pending", "tasks": 2000},
    ]}), encoding="utf-8")
    assert P.pending_backfills(root) == {"yahoo": False, "egx": True}
