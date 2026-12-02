"""Rehearse frozen fixture candidates using the continuous execution ledger."""
from decimal import Decimal as D

import pytest

from egxlab.db.store import Store
from egxlab.research.competition import Candidate, rehearse
from tests.invariants.test_continuous_replay import CAND_A, CAND_B, CFG, S, make_store

pytestmark = pytest.mark.invariant
FIRST = Candidate("Candidate X", CAND_A["expr"], CAND_A["params"])
SECOND = Candidate("Candidate Y", CAND_B["expr"], CAND_B["params"])


@pytest.mark.parametrize(
    ("multiplier", "expected"),
    [
        (1.0, [("Candidate X", "9.97"), ("Idle cash", "0"), ("Candidate Y", "-5.01")]),
        (2.0, [("Candidate X", "9.95"), ("Idle cash", "0"), ("Candidate Y", "-5.03")]),
    ],
)
def test_highest_net_total_return_wins(tmp_path, monkeypatch, multiplier, expected):
    path = make_store(tmp_path / "fixture.sqlite", monkeypatch, x={5: (11, 1_000_000)}, y={5: (19, 1_000_000)})
    with Store.open_readonly(path) as store:
        result = rehearse(store, CFG, [SECOND, FIRST], S[2:6], cost_multiplier=multiplier)
    assert result.origin == "FIXTURE"
    assert result.initial_nav == D("10000")
    assert result.sessions == tuple(S[2:6])
    assert [row.rank for row in result.standings] == [1, 2, 3]
    assert [(row.candidate, row.net_return_pct) for row in result.standings] == [
        (label, D(pct)) for label, pct in expected
    ]
    assert [row.fees_egp for row in result.standings] == [D(str(2 * multiplier)), D(0), D(str(2 * multiplier))]
    print(result)


def test_equal_net_returns_share_rank(tmp_path, monkeypatch):
    path = make_store(tmp_path / "fixture.sqlite", monkeypatch)
    with Store.open_readonly(path) as store:
        result = rehearse(store, CFG, [FIRST, SECOND], S[2:6])
    assert [(row.candidate, row.rank) for row in result.standings] == [
        ("Idle cash", 1), ("Candidate X", 2), ("Candidate Y", 2)
    ]


def test_missing_scoring_close_withholds_candidate(tmp_path, monkeypatch):
    path = make_store(tmp_path / "fixture.sqlite", monkeypatch, x_missing=(5,))
    with Store.open_readonly(path) as store:
        result = rehearse(store, CFG, [FIRST, SECOND], S[2:6])
    row = result.standings[-1]
    assert row.candidate == "Candidate X"
    assert row.rank is None and row.net_return_pct is None
    assert "A position has no observed close on the scoring date" in row.withheld


def test_omitting_an_observed_session_withholds_candidate(tmp_path, monkeypatch):
    path = make_store(tmp_path / "fixture.sqlite", monkeypatch)
    with Store.open_readonly(path) as store:
        result = rehearse(store, CFG, [FIRST], [S[2], S[3], S[5]])
    assert result.standings[-1].rank is None
    assert all(row.rank is None for row in result.standings)
    assert f"omitted dates: {S[4]}" in result.standings[-1].withheld[0]


def test_no_market_bars_on_scoring_date_withholds_entire_window(tmp_path, monkeypatch):
    path = make_store(tmp_path / "fixture.sqlite", monkeypatch, sessions=[0, 1, 2, 3, 4, 6])
    with Store.open_readonly(path) as store:
        result = rehearse(store, CFG, [FIRST, SECOND], S[2:6])
    assert len(result.standings) == 3
    assert all(row.rank is None and row.net_return_pct is None for row in result.standings)
    assert all(f"missing bars: {S[5]}" in row.withheld[0] for row in result.standings)


@pytest.mark.parametrize(("candidates", "sessions", "multiplier", "message"), [
    ([FIRST, FIRST], S[2:6], 1.0, "unique"),
    ([FIRST], [S[3], S[2]], 1.0, "increasing"),
    ([FIRST], S[2:6], float("nan"), "multiplier"),
])
def test_invalid_rehearsal_is_refused(candidates, sessions, multiplier, message):
    with pytest.raises(ValueError, match=message):
        rehearse(None, CFG, candidates, sessions, cost_multiplier=multiplier)
