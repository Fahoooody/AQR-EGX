"""T-015 disclosure test for ``egxlab.quant.pairs``: the module docstring and ``SPEC.limitations`` must state what T-012
measured. No computation is exercised here; this reads text only.

Evidence (T-012, verifier revision at ``46c01ec``; conformance records and verifier log):
  * ticker order   - Q3: 26 of 106 simulated cointegrated pairs (phi 0.95, n 250, beta 0.8) that pass in either
                     direction pass in one direction only = 24.5 %; the screen is one direction (A on B, A earlier).
  * beta <= 0      - the screen rejects a non-positive hedge ratio ("degenerate spread or non-positive hedge ratio").
  * stale entry    - Q9: a pending entry retried later fills at the retry session whatever z is by then.
  * half-life band - the band is in half-lives ln2/theta, not P044's tau = 1/kappa; tau = 30 sessions is half-life 20.8
                     (20.79); the default max 60 admits tau up to 86.6.
  * calendar       - calendar conversion via the mean gap is an approximation; +2.8 % measured (0.1028 vs 0.1).
  * paper claims   - Engle-Granger P004 conformance is not established; statsmodels ``coint`` is used.
The owner decision D-c (ticker-order symmetry) is OPEN; the ticker-order text must say so and must not promise a change.
"""
from __future__ import annotations

import re

from egxlab.quant import pairs as PR


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("*", "")).lower()


DOC = _norm(PR.__doc__ or "")
LIM = _norm(" ".join(PR.SPEC.limitations))


def _both(*needles: str) -> None:
    for name, text in (("SPEC.limitations", LIM), ("module docstring", DOC)):
        for n in needles:
            assert n in text, f"{name} does not state {n!r}"


def test_ticker_order_one_direction_and_open_decision():
    _both("one direction", "earlier ticker", "24.5", "column order")
    for name, text in (("SPEC.limitations", LIM), ("module docstring", DOC)):
        assert "open owner decision" in text, name


def test_non_positive_hedge_ratio_is_rejected_even_if_cointegrated():
    _both("non-positive hedge ratio", "even if")


def test_stale_pending_entry_fills_at_current_z():
    _both("pending entry", "then-current z")


def test_half_life_band_units_versus_p044():
    _both("ln(2)/theta", "p044", "1/kappa", "20.8")


def test_calendar_conversion_is_a_mean_gap_approximation():
    _both("mean gap", "approximation", "2.8")


def test_engle_granger_paper_conformance_not_established():
    _both("p004", "not established", "statsmodels")


def test_disclosure_does_not_claim_a_symmetric_screen():
    for text in (LIM, DOC):
        assert "symmetric screen is" in text and "is symmetric" not in text
