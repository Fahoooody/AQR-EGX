"""Plain-language wording for the dashboard: exact outputs on real strings; nothing is invented or dropped."""
from __future__ import annotations

import numpy as np
import pytest

from egxlab.research import registry
from egxlab.research.runner import _run_metrics
from egxlab.ui import plain as P

IDENT = ("IDENTITY:no dated identity evidence covering 2021-01-03 "
         "(series 2021-01-03..2026-10-05; versions start 2026-10-04)")
STALE = "STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL)"
NOT_ADMITTED = f"NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; {IDENT}; {STALE})"
REAL_BLOCKERS = ("BASIS:UNKNOWN; CALENDAR_UNVERIFIED:CONFLICT; "
                 "STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE")
REAL_FLAG = f"NOT_ADMITTED: staged research-only data ({REAL_BLOCKERS})"
REAL_REASON = f"required coverage missing: NO_PRICE, {REAL_FLAG}"
HELD = "held position — verify manually before acting"


# ------------------------------------------------------------------------------ actions / risk / confidence
@pytest.mark.parametrize("action,label,color", [
    ("BUY", "Buy", "blue"), ("HOLD", "Hold", "gray"), ("REDUCE", "Reduce", "orange"), ("SELL", "Sell", "red"),
    ("WATCH", "Watch", "violet"), ("AVOID", "Avoid", "red"), ("ABSTAIN", "No recommendation", "gray"),
])
def test_action_info_known(action, label, color):
    info = P.action_info(action)
    assert (info["label"], info["color"]) == (label, color)
    assert info["icon"].startswith(":material/") and info["icon"].endswith(":")
    assert info["explain"].endswith(".")
    assert P.action_info(action.lower()) == info


def test_action_explanations():
    for a in ("BUY", "HOLD", "REDUCE", "SELL", "AVOID"):
        e = P.action_info(a)["explain"]
        assert "suggestion only" in e and "your broker" in e and "never places orders" in e
    assert "no action is suggested" in P.action_info("WATCH")["explain"]
    assert "missing" in P.action_info("ABSTAIN")["explain"]


def test_action_info_unknown_and_enum():
    assert P.action_info("FROBNICATE") == {"label": "FROBNICATE", "color": "gray", "icon": ":material/help:",
                                           "explain": P.action_info(None)["explain"]}
    assert P.action_info(None)["label"] == "Unknown" and P.action_info("")["label"] == "Unknown"
    from egxlab import contracts as C
    assert P.action_info(C.Action.ABSTAIN)["label"] == "No recommendation"


@pytest.mark.parametrize("level,label,color", [("LOW", "Low risk", "green"), ("MEDIUM", "Medium risk", "orange"),
                                               ("HIGH", "High risk", "red"), ("UNKNOWN", "Risk unknown", "gray"),
                                               (None, "Risk unknown", "gray")])
def test_risk_info(level, label, color):
    info = P.risk_info(level)
    assert (info["label"], info["color"]) == (label, color) and info["explain"]


def test_confidence_info():
    assert P.confidence_info("NONE")["label"] == "No track record yet" == P.confidence_info(None)["label"]
    for lvl in ("LOW", "MEDIUM", "HIGH"):
        info = P.confidence_info(lvl)
        assert info["label"] == f"{lvl.capitalize()} track record"
        assert "past forecast ranges matched what actually happened" in info["explain"]
        assert "not a certainty" in info["explain"]
    assert "forecast ranges matched what happened" in P.confidence_info("NONE")["explain"]
    assert P.confidence_info("weird")["label"] == "weird"


# ------------------------------------------------------------------------------ splitting
def test_split_blockers_respects_nested_parentheses():
    assert P.split_blockers(NOT_ADMITTED) == [
        "BASIS:UNKNOWN",
        "IDENTITY:no dated identity evidence covering 2021-01-03 (series 2021-01-03..2026-10-05; versions start 2026-10-04)",
        "STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL)"]


def test_split_blockers_passthrough():
    assert P.split_blockers("NO_PRICE") == ["NO_PRICE"]
    assert P.split_blockers("NOT_ADMITTED: staged research-only data (unclosed") == ["NOT_ADMITTED: staged research-only data (unclosed"]
    assert P.split_blockers("NOT_ADMITTED: staged research-only data ()") == ["NOT_ADMITTED: staged research-only data ()"]


# ------------------------------------------------------------------------------ explain_item
CASES = [
    ("NO_PRICE", "Price data", "No usable price is available yet."),
    (REAL_FLAG, "Data approval",
     "The data is held for research only and has not passed the checks needed for recommendations."),
    ("BASIS:UNKNOWN", "Data quality",
     "It is not confirmed whether historical prices are adjusted for splits, bonus shares or dividends."),
    ("CALENDAR_UNVERIFIED:CONFLICT", "Calendar",
     "The exchange's holiday calendar is not confirmed (sources disagree about some dates)."),
    ("CALENDAR_UNVERIFIED:PARTIAL", "Calendar", "The exchange's holiday calendar is not confirmed (status: PARTIAL)."),
    (STALE, "Price data", "The latest price is 2 trading sessions older than expected "
                          "(expected 2026-10-06; provisional until the calendar is confirmed)."),
    ("STALE:1 sessions behind expected 2026-10-06", "Price data",
     "The latest price is 1 trading session older than expected (expected 2026-10-06)."),
    ("STALE:None sessions behind expected 2026-10-06", "Price data",
     "The latest price is older than expected, by an unknown number of sessions (expected 2026-10-06)."),
    ("STALE_PRICE:105_sessions", "Price data", "The latest price is 105 trading sessions old."),
    ("STALE_PRICE:12_calendar_days", "Price data", "The latest price is 12 calendar days old."),
    ("DELISTED", "Company identity", "The security is marked as delisted."),
    (IDENT, "Company identity", "The company's identity history (name, ticker, listing) is not documented back to "
                                "2021-01-03, where this price series starts."),
    ("PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE", "Source permission",
     "You have not yet recorded whether the data source EGX_PUBLIC_BETA_QUOTE may be used for recommendations."),
    ("ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-05", "Data quality",
     "The trading date attached to the latest quote (2026-10-05) is not confirmed."),
    ("ISSUE:BASIS_INCONSISTENT@-", "Data quality", "This source's price adjustments are inconsistent."),
    ("ISSUE:COLLECTOR_QUARANTINE@-", "Data quality", "The collector held this data back because it failed a quality check."),
    ("ISSUE:PROVIDER_INSTRUMENT_TYPE@-", "Data quality",
     "The provider describes this security as a different kind of instrument (for example a fund), so its data is held back."),
    ("ISSUE:SOME_NEW_KIND@2026-09-30", "Data quality", "Open data issue: some new kind (2026-09-30)."),
    ("ISSUE:SOME_NEW_KIND@-", "Data quality", "Open data issue: some new kind."),
    ("CURRENCY:USD", "Fees", "Quoted in USD rather than Egyptian pounds; the EGP fee model does not apply."),
    ("FEES_NOT_MODELED: no rule for USD", "Fees",
     "Fees are not modeled for this security (for example a non-EGP quote or a missing fee rule)."),
    ("FIELDS:close-only (no OHLC)", "Price data", "Only closing prices are available (no open, high or low prices)."),
    ("FIELDS:close/volume incomplete", "Price data", "Closing prices or traded volumes are incomplete."),
    ("FIELDS:open/close", "Price data", "Price fields: open/close."),
    ("FEATURE:stale_last_bar", "Forecast", "The most recent price used for the forecast inputs is stale."),
    ("FEATURE:nan:vol_20", "Forecast", "A forecast input could not be calculated (vol_20)."),
    ("risk veto: concentration 23.1% above profile limit 0.15", "Risk limit",
     "This holding would be 23.1% of the portfolio, above the risk-profile limit of 15%."),
    ("concentration 40.0% above profile limit 0.125", "Risk limit",
     "This holding would be 40.0% of the portfolio, above the risk-profile limit of 12.5%."),
    ("concentration 9% above profile limit 0.10", "Risk limit",
     "This holding would be 9% of the portfolio, above the risk-profile limit of 10%."),
    ("no traded volume in last 20 sessions", "Risk limit",
     "No shares traded in the last 20 sessions, so the position could be hard to sell."),
    ("data quality: STALE_PRICE:105_sessions", "Risk limit", "Data-quality limit: the latest price is 105 trading sessions old."),
    ("not selected by momentum-v1", "Strategy", "The strategy momentum-v1 did not select this security."),
    ("selected by momentum-v1; median net opportunity +2.94% after modeled fees at the primary horizon", "Strategy",
     "Selected by the strategy momentum-v1. Its middle forecast is +2.94% after modeled fees, at the main forecast horizon."),
    ("selected by Mean Reversion v2; median net opportunity +0.0294 after modeled fees at the primary horizon", "Strategy",
     "Selected by the strategy Mean Reversion v2. Its middle forecast is +0.0294 after modeled fees, at the main forecast horizon."),
    ("in momentum-v1 target, but forecast confidence LOW is below the profile minimum MEDIUM", "Strategy",
     "In the strategy's target list, but the forecasts' track record (low) is below the minimum "
     "your risk profile requires (medium)."),
    ("no longer selected by momentum-v1 at this rebalance", "Strategy", "The strategy momentum-v1 no longer selects this security."),
    ("remains in momentum-v1 target", "Strategy", "Still selected by the strategy momentum-v1."),
    ("no approved strategy version is active; baseline forecast only", "Strategy",
     "No strategy is approved yet, so only simple baseline forecasts are shown."),
]


@pytest.mark.parametrize("raw,category,text", CASES)
def test_explain_item(raw, category, text):
    assert P.explain_item(raw) == {"category": category, "text": text, "raw": raw}


def test_explain_item_unknown_is_cleaned_not_dropped():
    out = P.explain_item("some_new_flag:42 sessions")
    assert out == {"category": "Other", "text": "Some new flag:42 sessions.", "raw": "some_new_flag:42 sessions"}
    assert P.explain_item("already a sentence.")["text"] == "Already a sentence."
    # unmatched variants of known prefixes fall back instead of raising
    odd = "concentration lots above profile limit high"
    assert P.explain_item(odd) == {"category": "Other", "text": "Concentration lots above profile limit high.", "raw": odd}


@pytest.mark.parametrize("bad", ["", "   ", None, 42])
def test_explain_item_never_raises(bad):
    out = P.explain_item(bad)  # type: ignore[arg-type]
    assert set(out) == {"category", "text", "raw"} and isinstance(out["raw"], str)


def test_explain_item_keeps_raw_unchanged_even_with_padding():
    assert P.explain_item("  NO_PRICE ")["raw"] == "  NO_PRICE "
    assert P.explain_item("  NO_PRICE ")["category"] == "Price data"


# ------------------------------------------------------------------------------ reason_points
def test_real_mode_card_has_exactly_five_items():
    flags = ["NO_PRICE", REAL_FLAG]
    pts = P.reason_points(REAL_REASON, flags)
    assert [p["raw"] for p in pts] == ["NO_PRICE", "BASIS:UNKNOWN", "CALENDAR_UNVERIFIED:CONFLICT",
                                       "STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL)",
                                       "PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE"]
    assert [p["category"] for p in pts] == ["Price data", "Data quality", "Calendar", "Price data", "Source permission"]


def test_nested_identity_blocker_survives_reason_splitting():
    reason = f"required coverage missing: NO_PRICE, {NOT_ADMITTED}"
    pts = P.reason_points(reason, ["NO_PRICE", NOT_ADMITTED])
    assert [p["raw"] for p in pts] == ["NO_PRICE", "BASIS:UNKNOWN", IDENT, STALE]
    ident = pts[2]
    assert "2021-01-03" in ident["text"] and ident["category"] == "Company identity"


def test_demo_example_with_held_suffix_skips_feature_flags():
    reason = f"required coverage missing: STALE_PRICE:105_sessions, DELISTED; {HELD}"
    pts = P.reason_points(reason, ["FEATURE:stale_last_bar", "STALE_PRICE:105_sessions", "DELISTED"])
    assert [p["text"] for p in pts] == ["The latest price is 105 trading sessions old.",
                                        "The security is marked as delisted.",
                                        "You hold this security: check it yourself before acting."]
    assert pts[2]["category"] == "Other" and pts[2]["raw"] == HELD


def test_holding_context_suffix_and_flags_only_added_once():
    reason = "required coverage missing: NO_PRICE; holding context shown, reevaluate manually"
    pts = P.reason_points(reason, ["NO_PRICE", "CURRENCY:USD", "CURRENCY:USD", "FEATURE:nan:vol_20"])
    assert [p["raw"] for p in pts] == ["NO_PRICE", "holding context shown, reevaluate manually", "CURRENCY:USD"]
    assert len({p["text"] for p in pts}) == len(pts)


def test_risk_veto_parts_become_risk_limit_items():
    reason = "risk veto: concentration 23.1% above profile limit 0.15; no traded volume in last 20 sessions; liquidity unknown: no volume data"
    pts = P.reason_points(reason, None)
    assert [p["category"] for p in pts] == ["Risk limit"] * 3
    assert pts[0]["text"] == "This holding would be 23.1% of the portfolio, above the risk-profile limit of 15%."
    assert pts[1]["text"] == "No shares traded in the last 20 sessions, so the position could be hard to sell."
    assert pts[2] == {"category": "Risk limit", "text": "Liquidity unknown: no volume data.", "raw": "liquidity unknown: no volume data"}


def test_plain_reason_and_flags_deduplicate():
    pts = P.reason_points("not selected by momentum-v1", ["DELISTED", "DELISTED"])
    assert [p["category"] for p in pts] == ["Strategy", "Company identity"]
    assert P.reason_points("", None) == []
    assert P.reason_points("remains in momentum-v1 target")[0]["text"] == "Still selected by the strategy momentum-v1."


def test_reason_points_unknown_reason_kept():
    pts = P.reason_points("forecast unsupported (too_few_bars)", ["weird_flag"])
    assert [p["raw"] for p in pts] == ["forecast unsupported (too_few_bars)", "weird_flag"]
    assert pts[0]["text"] == "Forecast unsupported (too few bars)."


# ------------------------------------------------------------------------------ report flags
def test_report_flag_info():
    assert P.report_flag_info("AI_UNAVAILABLE: no key") == {
        "category": "System", "text": "AI summaries are switched off; the report is numbers only.", "raw": "AI_UNAVAILABLE: no key"}
    nr = "NO_REAL_PRICE_DATA: import certified data (docs/schemas/csv_import.md); no synthetic fallback"
    assert P.report_flag_info(nr) == {"category": "Price data", "raw": nr, "text":
                                      "No approved real price data has been imported yet, so no real recommendations can be made."}
    st = "STAGED_SOURCES: 3 of 5 securities have research-only staged data that is not admitted"
    assert P.report_flag_info(st) == {"category": "Data approval", "raw": st, "text":
                                      "3 of 5 securities have research-only data that is not yet approved for recommendations."}
    d = "DEMO_STALENESS_WITHIN_DATA_CALENDAR"
    assert P.report_flag_info(d)["text"] == "Demo data: staleness is judged against the demo data's own calendar."
    assert P.report_flag_info(d)["category"] == "System"
    assert P.report_flag_info("MARKET_DATA_STALE: latest session 2026-10-01")["category"] == "Other"
    assert P.report_flag_info("DELISTED") == P.explain_item("DELISTED")


# ------------------------------------------------------------------------------ gates / metrics
GATES = ["oos_sessions", "deflated_sharpe_prob", "max_drawdown", "holdout_accesses", "net_mean_ci_low", "net_mean_2x_cost"]


def test_gates_match_registry_and_have_wording():
    produced = [g.name for g in registry.evaluate_gates(registry.GateSpec(gate_spec_id="t"), {}, 0)]
    assert produced == GATES
    for name in GATES:
        info = P.gate_info(name)
        assert info["title"] and info["explain"] and not any(ch.isdigit() for ch in info["explain"])
    assert P.gate_info("max_drawdown")["title"] == "Limited worst loss"
    assert "at most" in P.gate_info("max_drawdown")["explain"] and "at least" in P.gate_info("oos_sessions")["explain"]
    assert "above zero" in P.gate_info("net_mean_ci_low")["explain"]
    assert P.gate_info("brand_new_gate") == {"title": "Brand new gate", "explain": ""}


# Keys the runner writes beyond ``_run_metrics`` (see run_hypothesis: variant counts + walk-forward trial).
RUNNER_EXTRA = ["n_fills", "n_rejections", "n_unknown_rules", "oos_sessions", "net_mean_ci_low", "net_mean_ci_high", "dsr",
                "dsr_sr0", "oos_skew", "oos_kurtosis", "n_trials_family", "var_trial_sharpes", "n_trial_sharpes",
                "net_mean_2x_cost", "cost_stress_multiplier", "holdout_sessions", "holdout_net_mean", "holdout_sharpe",
                "holdout_accesses"]


def test_metric_label_covers_every_runner_key():
    r = np.array([0.01, -0.02, 0.015, 0.003])
    base = set(_run_metrics(r, np.array([0.1, 0.2, 0.1, 0.1]), np.array([0.01, 0.02, 0.01, 0.01]), 252)) - {"sessions"}
    keys = ["sessions", *sorted(base), *RUNNER_EXTRA, *(f"gate_{g}" for g in GATES)]
    for k in keys:
        label = P.metric_label(k)
        assert label and label != k.replace("_", " ").capitalize(), k
    assert P.metric_label("sharpe") == "Return per unit of risk (Sharpe)"
    assert P.metric_label("max_drawdown") == "Worst peak-to-trough loss"
    assert P.metric_label("gate_max_drawdown") == "Gate passed: Limited worst loss"
    assert P.metric_label("some_new_metric") == "Some new metric"
