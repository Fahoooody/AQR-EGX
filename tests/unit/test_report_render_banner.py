"""D6 (independent audit of 615c09a): the export banner said "REAL MODE — certified/imported data only" for every real-mode
report, although real mode admits REAL and MANUAL origins and REAL does not mean VERIFIED. The banner is now derived from the
stored report (mode, origins admitted, the REAL-is-not-VERIFIED caveat and the coverage); an unavailable value reads as
unavailable; "last verified" wording became "last available" where nothing in the report establishes verification. Stored
report bodies are not changed: an old report re-rendered simply gets the new wording. Hand-built synthetic bodies only."""
from __future__ import annotations

import copy

import pytest

from egxlab.report.render import banner_lines, to_html, to_markdown

OLD_PHRASES = ("certified/imported data only", "certified", "last verified")


def _card(sid="T1", price=10.5, stale=False, flags=()):
    return {"security_id": sid, "ticker": sid, "name_en": "Test", "name_ar": None, "price": price,
            "price_session": None if price is None else "2026-01-05", "stale": stale, "held_shares": 100.0 if sid == "T2" else None,
            "action": "ABSTAIN", "reason": "no forecast", "recommendation_id": "rec", "forecasts": {}, "net_opportunity": None,
            "net_basis": None, "modeled_round_trip": None, "confidence": "NONE",
            "risk": {"level": "UNKNOWN", "volatility_ann": None, "downside_q05_20d": None, "days_to_exit": None, "vetoes": [],
                     "events": [], "concentration": None},
            "proposed_qty_change": None, "exit_conditions": ["Reevaluate if the latest available price is older than 1 session(s)"],
            "news": [], "coverage_flags": list(flags), "research_only": None}


def _body(mode="real", *, fresh=1, stale=0, no_price=0, universe=1, equity=1500.0, holdings=500.0, flags=(), cards=None):
    return {"mode": mode, "as_of_session": "2026-01-05", "decision_date": "2026-01-05", "issued_at": "2026-01-05T15:00:00+00:00",
            "run_id": "run_x", "profile": {"id": "p", "version": "1", "label": "L"}, "strategy": None, "primary_horizon": 20,
            "coverage": {"universe": universe, "held": 1, "fresh": fresh, "stale": stale, "no_price": no_price, "forecast_supported": 0,
                         "abstentions": 1, "quarantine_open": 0, "ai_status": "disabled", "flags": list(flags), "stage_errors": []},
            "book": {"cash_settled": 1000.0, "available_cash": 1000.0, "pending_net": 0.0, "receivables": 0.0,
                     "holdings_value": holdings, "equity": equity, "warnings": []},
            "cards": cards if cards is not None else [_card()], "narrative": {"text": "t", "source": "template"},
            "numeric_hash": "h", "inputs": {}}


def _both(body):
    return to_markdown(body), to_html(body)


def test_real_banner_states_origins_the_verified_caveat_and_the_coverage_in_markdown_and_html():
    for text in _both(_body("real", fresh=3, stale=2, no_price=5, universe=10)):
        assert "REAL MODE" in text and "REAL and MANUAL" in text
        assert "REAL does not mean VERIFIED" in text
        assert "priced fresh 3" in text and "stale 2" in text and "no price 5" in text and "of 10" in text
        for old in OLD_PHRASES:
            assert old not in text


def test_manual_only_real_report_gets_the_same_truthful_banner():
    body = _body("real", flags=["NO_REAL_PRICE_DATA: import certified data (docs/schemas/csv_import.md); no synthetic fallback"],
                 fresh=0, no_price=1, cards=[_card(price=None)])
    md, html = _both(body)
    for text in (md, html):
        assert "REAL does not mean VERIFIED" in text and "no price 1" in text
        assert "REAL MODE — certified" not in text
    assert "no price" in md.split("| Security")[1].splitlines()[2]          # the card's missing price reads as unavailable


def test_unverified_and_stale_data_is_not_called_verified():
    body = _body("real", stale=1, fresh=0, flags=["MARKET_DATA_STALE: latest session 2025-12-20 is 16 calendar days before 2026-01-05"],
                 cards=[_card(price=9.0, stale=True, flags=["STALE_PRICE:16_calendar_days"])])
    md, html = _both(body)
    for text in (md, html):
        assert "Holdings value (last available closes)" in text
        assert "verified close" not in text and "verified price" not in text
        assert "priced fresh 0" in text and "stale 1" in text
        assert "STALE" in text and "MARKET_DATA_STALE" in text


def test_missing_price_valuation_reads_as_unavailable_not_zero_or_dash():
    body = _body("real", holdings=None, equity=None, no_price=1, flags=["VALUATION_UNAVAILABLE: no usable price for T2 (NO_PRICE)"],
                 cards=[_card("T1"), _card("T2", price=None, flags=["NO_PRICE"])])
    body["book"]["valuation_unavailable"] = ["T2"]
    md, html = _both(body)
    for text in (md, html):
        assert "equity: unavailable" in text and "Holdings value (last available closes): unavailable" in text
        assert "VALUATION_UNAVAILABLE" in text
    assert "equity: 0" not in md and "equity: —" not in md


def test_demo_banner_is_unchanged():
    md, html = _both(_body("demo"))
    for text in (md, html):
        assert "DEMO — fictional fixture securities and assumed rules; not real evidence" in text
        assert "REAL does not mean VERIFIED" not in text and "REAL MODE" not in text


def test_old_stored_reports_re_render_with_the_new_wording_and_the_body_is_untouched():
    body = _body("real")
    before = copy.deepcopy(body)
    md = to_markdown(body)
    assert body == before                                     # the renderer computes nothing and mutates nothing
    del body["coverage"]["universe"]                          # an older body without a key: the banner still renders
    assert "REAL does not mean VERIFIED" in " ".join(banner_lines(body))
    assert "certified/imported" not in md
    old = _body("real")
    old["cards"][0]["exit_conditions"] = ["Reevaluate if the latest verified price is older than 1 session(s)"]   # an older stored body
    text = to_markdown(old)
    # stored report text is rendered as stored, never rewritten retrospectively (lead review); new reports carry the
    # corrected wording from portfolio.decide, and the banner (derived, not stored) states that REAL is not VERIFIED
    assert "Reevaluate if the latest verified price is older than 1 session(s)" in text
    assert "REAL does not mean VERIFIED" in text


@pytest.mark.parametrize("mode", ["real", "demo"])
def test_html_escapes_the_banner(mode):
    html = to_html(_body(mode, flags=["<script>x</script>"]))
    assert "<script>" not in html
