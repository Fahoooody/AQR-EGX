"""Integration boundaries of the price-candidate adapter, reproduced from the independent loader-trial review
(``review_loader_trial_v4_20261016``): (1) a batch is one transaction (series, bars, occurrences, current selections and
observations are all visible together or not at all, after an ordinary write error, an interruption or a retry), and
(2) ``research_returns`` applies the ONE mask policy of ``staging.matrix`` (provider events carried by any series of the
same ISIN, unexplained jumps) on top of the package's required masks. Synthetic data only; no network."""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from egxlab.db.store import Store
from egxlab.staging import price_candidate as PC
from egxlab.staging.core import EgxCalendar, StagedIssue, bars_of, put_issue, put_series
from egxlab.staging.matrix import usage_matrix

from tests.unit.test_price_candidate_adapter import IDS, MASKS, counts, load, make_candidate

NOW = datetime(2026, 1, 14, 18, 0, tzinfo=timezone.utc)


def _all_counts(s: Store) -> dict[str, int]:
    q = lambda t: s.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
    return {t: q(t) for t in ("staged_series", "staged_bars", "observations", "staged_series_selection",
                              "staged_series_occurrence")}


@pytest.fixture
def home(tmp_path):
    s = Store.open(tmp_path / "home" / "review.sqlite")
    yield s
    s.close()


@pytest.fixture
def cand(tmp_path):
    root = tmp_path / "cand"
    return root, make_candidate(root)


def _fail_on(n: int, original):
    calls = {"n": 0}

    def f(*a, **k):
        calls["n"] += 1
        if calls["n"] == n:
            raise RuntimeError("synthetic storage failure")
        return original(*a, **k)
    return f


# ----------------------------------------------------------------------------------------------- Store.tx nesting
def test_nested_tx_is_a_savepoint_inner_failure_rolls_back_only_the_inner_block(home):
    with home.tx():
        home.conn.execute("INSERT INTO schema_migrations VALUES ('outer', 'x')")
        with pytest.raises(RuntimeError):
            with home.tx():
                home.conn.execute("INSERT INTO schema_migrations VALUES ('inner', 'x')")
                raise RuntimeError("inner")
        assert home.conn.in_transaction
    names = {r[0] for r in home.conn.execute("SELECT name FROM schema_migrations")}
    assert "outer" in names and "inner" not in names


def test_outer_failure_rolls_back_committed_inner_blocks(home):
    with pytest.raises(RuntimeError):
        with home.tx():
            with home.tx():
                home.conn.execute("INSERT INTO schema_migrations VALUES ('inner', 'x')")
            raise RuntimeError("outer")
    assert not home.conn.in_transaction
    assert home.conn.execute("SELECT COUNT(*) FROM schema_migrations WHERE name='inner'").fetchone()[0] == 0


def test_a_foreign_transaction_is_never_silently_joined(home):
    home.conn.execute("BEGIN")
    try:
        with pytest.raises(RuntimeError, match="not opened by Store.tx"):
            with home.tx():
                pass
    finally:
        home.conn.execute("ROLLBACK")


# ----------------------------------------------------------------------------------------------- batch atomicity
def test_ordinary_second_history_write_error_leaves_nothing_of_the_batch(home, cand):
    root, digest = cand
    with patch.object(PC, "put_series", _fail_on(2, PC.put_series)):
        with pytest.raises(RuntimeError, match="synthetic storage failure"):
            load(home, root, digest)
    assert _all_counts(home) == dict.fromkeys(_all_counts(home), 0)
    assert not home.conn.in_transaction


def test_observation_write_error_after_both_series_leaves_nothing(home, cand):
    root, digest = cand
    with patch.object(Store, "put_observation", _fail_on(2, Store.put_observation)):
        with pytest.raises(RuntimeError):
            load(home, root, digest)
    assert _all_counts(home) == dict.fromkeys(_all_counts(home), 0)


def test_batch_is_invisible_to_a_reader_until_commit(tmp_path, home, cand):
    root, digest = cand
    seen = []
    original = PC.put_series

    def look(store, s):
        r = Store.open_readonly(store.path)
        try:
            seen.append(r.conn.execute("SELECT COUNT(*) FROM staged_series").fetchone()[0])
        finally:
            r.close()
        return original(store, s)
    with patch.object(PC, "put_series", look):
        load(home, root, digest)
    assert seen == [0, 0]                       # the first history was not visible while the second was being written
    assert counts(home) == (2, 16, 2)


def test_retry_after_a_failed_batch_equals_a_clean_import(tmp_path, home, cand):
    root, digest = cand
    with patch.object(PC, "put_series", _fail_on(2, PC.put_series)):
        with pytest.raises(RuntimeError):
            load(home, root, digest)
    r = load(home, root, digest)
    assert (r["staged_new"], r["observations_new"]) == (2, 2)
    clean = Store.open(tmp_path / "clean" / "review.sqlite")
    try:
        load(clean, root, digest)
        q = "SELECT series_id, payload FROM staged_series ORDER BY 1"
        assert [tuple(x) for x in home.conn.execute(q)] == [tuple(x) for x in clean.conn.execute(q)]
        assert _all_counts(home) == _all_counts(clean)
    finally:
        clean.close()


def test_an_earlier_committed_history_survives_a_later_failed_batch_unchanged(home, cand):
    root, digest = cand
    load(home, root, digest, keys=("AAAA",))
    before = _all_counts(home), [tuple(r) for r in home.conn.execute("SELECT * FROM staged_bars ORDER BY 1, 2")]
    with patch.object(PC, "put_series", _fail_on(2, PC.put_series)):
        with pytest.raises(RuntimeError):
            load(home, root, digest)                       # AAAA (no-op) then BBBB fails
    assert (_all_counts(home), [tuple(r) for r in home.conn.execute("SELECT * FROM staged_bars ORDER BY 1, 2")]) == before


def test_repeat_import_writes_no_row_of_any_kind(home, cand):
    root, digest = cand
    load(home, root, digest)
    before = _all_counts(home)
    r = load(home, root, digest)
    assert (r["staged_new"], r["unchanged"], r["observations_new"]) == (0, 2, 0)
    assert _all_counts(home) == before


def test_process_killed_mid_batch_leaves_nothing_and_releases_the_writer_lock(tmp_path, cand):
    root, digest = cand
    db = tmp_path / "killed" / "review.sqlite"
    src = Path(PC.__file__).resolve().parents[2]
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(src)!r})
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from egxlab.db.store import Store
        from egxlab.staging import price_candidate as PC
        from tests.unit.test_price_candidate_adapter import load
        n = {{"n": 0}}
        orig = PC.put_series
        def die(store, s):
            n["n"] += 1
            if n["n"] == 2:
                os._exit(17)                      # no cleanup, no rollback statement: an abrupt interruption
            return orig(store, s)
        PC.put_series = die
        s = Store.open({str(db)!r})
        load(s, {str(root)!r}, {digest!r})
    """)
    p = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120)
    assert p.returncode == 17, p.stderr
    s = Store.open(db)                               # the OS released the lock with the process
    try:
        assert _all_counts(s) == dict.fromkeys(_all_counts(s), 0)
        r = load(s, root, digest)
        assert r["staged_new"] == 2
    finally:
        s.close()


# ----------------------------------------------------------------------------------------------- one mask policy
def _peer(home, root, digest, *, actions=None, provenance_extra=None, key="AAAA"):
    """A second-source staged record of the same ISIN (as the collection adapter would stage it)."""
    cand = PC.Candidate(root, expected_manifest_sha256=digest)
    v = PC.verify_history(cand, cand.json(PC.INDEX), key, IDS[key])
    s = PC.build_series(cand, v)
    extra = replace(s, source="EGX_PUBLIC_BETA", raw_sha256="c" * 64, provider_actions=actions or [],
                    provenance={**s.provenance, **(provenance_extra or {})})
    put_series(home, extra)
    return extra.series_id


def _returns(home, key="AAAA"):
    sid = next(h["series_id"] for h in PC.history_view(home) if h["symbol"] == IDS[key][0])
    r = PC.research_returns(home, sid, PC.RESEARCH_USE)
    return sid, r, {x["end"]: x for x in r["returns"]}


def test_split_event_carried_by_another_source_withholds_the_return(home, cand):
    """The reviewer's counterexample: a SPLIT on 2026-01-06 carried by a peer EGX_PUBLIC_BETA record leaked a return."""
    root, digest = cand
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-06", "event_kind": "SPLIT"}])
    _, r, by_end = _returns(home)
    assert by_end["2026-01-06"]["return"] is None and by_end["2026-01-06"]["mask_reasons"] == ["provider_event_mask"]
    assert by_end["2026-01-13"]["mask_reasons"] == ["package_mask"]
    assert r["masked"] == 2


def test_event_on_a_non_trading_date_masks_the_next_session(home, cand):
    root, digest = cand
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-09", "event_kind": "BONUS"}])    # a Friday
    _, _, by_end = _returns(home)
    assert by_end["2026-01-11"]["return"] is None and "provider_event_mask" in by_end["2026-01-11"]["mask_reasons"]
    assert by_end["2026-01-08"]["return"] is not None


def test_duplicate_events_from_several_sources_mask_once(home, cand):
    root, digest = cand
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-07", "event_kind": "SPLIT"}] * 2,
          provenance_extra={"event_drop_tests": [{"ex_date": "2026-01-07"}]})
    _, r, by_end = _returns(home)
    assert by_end["2026-01-07"]["mask_reasons"] == ["provider_event_mask"] and r["masked"] == 2


def test_event_inside_a_data_gap_masks_the_return_spanning_the_gap(tmp_path, home):
    def drop(key, e, v, rows):
        rows[:] = [r for r in rows if r["date"] != "2026-01-08"]
        for x in (e, v):
            x["accepted_bar_count"] = len(rows)
    root = tmp_path / "gap"
    digest = make_candidate(root, drop)
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-08", "event_kind": "SPLIT"}])
    _, r, by_end = _returns(home)
    x = by_end["2026-01-11"]
    assert (x["anchor"], x["return"], x["gap_sessions"]) == ("2026-01-07", None, 1)   # Thu 8 Jan missing, Fri/Sat weekend
    assert x["mask_reasons"] == ["provider_event_mask"]
    assert by_end["2026-01-06"]["gap_sessions"] == 0
    # 7 Jan (Coptic Christmas) is a holiday in the configured calendar: a 6 -> 7 Jan bar pair spans no missing session
    assert by_end["2026-01-07"]["gap_sessions"] == 0 and r["calendar_verification"]


def test_cash_dividend_is_information_not_a_mask_as_in_the_matrix(home, cand):
    root, digest = cand
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-07", "event_kind": "DIVIDEND"}])
    _, r, by_end = _returns(home)
    assert by_end["2026-01-07"]["return"] is not None and r["dividend_ex_dates_info"] == ["2026-01-07"]


def test_masks_equal_the_matrix_masks_plus_the_package_masks(home, cand):
    root, digest = cand
    load(home, root, digest)
    _peer(home, root, digest, actions=[{"date": "2026-01-06", "event_kind": "SPLIT"}])
    sid, r, _ = _returns(home)
    row = next(x for x in usage_matrix(home, now=NOW, calendar=EgxCalendar.load()) if x["series_id"] == sid)
    matrix = set(row["masks"]["event_ex_dates"]) | set(row["masks"]["unexplained_jumps"])
    assert {x["end"] for x in r["returns"] if x["masked"]} == matrix | set(MASKS)
    assert row["research_close_only"] == "NOT_SUITABLE"          # the diagnostic is not an application research admission


def test_isin_wide_blocking_issue_refuses_and_a_peer_scoped_one_does_not(home, cand):
    root, digest = cand
    load(home, root, digest)
    peer = _peer(home, root, digest)
    isin = IDS["AAAA"][1]
    put_issue(home, StagedIssue(kind="DATE_CONFLICT", severity="BLOCKING", detail="peer only", isin=isin,
                                evidence={"series_ids": [peer]}))
    _returns(home)                                                  # scoped to the peer: not this series
    put_issue(home, StagedIssue(kind="IDENTITY", severity="BLOCKING", detail="whole ISIN", isin=isin, evidence={}))
    with pytest.raises(PC.UseDenied, match="IDENTITY"):
        _returns(home)


def test_bars_never_change_when_masks_are_applied(home, cand):
    root, digest = cand
    load(home, root, digest)
    sid, _, _ = _returns(home)
    before = bars_of(home, sid)
    _peer(home, root, digest, actions=[{"date": "2026-01-06", "event_kind": "SPLIT"}])
    _returns(home)
    assert bars_of(home, sid) == before and json.dumps(before)       # masks withhold, never adjust or drop bars


def test_an_engine_level_rollback_inside_a_nested_block_surfaces_the_original_error(home):
    """Review of 336719b, LOW-2: when SQLite has already rolled the whole transaction back, the savepoint and outer
    rollbacks must not replace the original exception."""
    with pytest.raises(ValueError, match="original cause"):
        with home.tx():
            with home.tx():
                home.conn.execute("INSERT INTO schema_migrations VALUES ('x', 'x')")
                home.conn.execute("ROLLBACK")
                raise ValueError("original cause")
    assert not home.conn.in_transaction and home._tx_depth == 0
    with home.tx():
        pass
