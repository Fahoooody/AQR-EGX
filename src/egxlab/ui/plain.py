"""Plain-language wording for the owner dashboard.

Pure functions only: no streamlit, no I/O, no global state. This module never invents numbers. Every
number, date, percentage and name in the output is copied verbatim from the input text; the only
arithmetic is turning a fraction limit such as 0.15 into 15% (exact decimal arithmetic). The raw text is
always kept in the ``raw`` field of every explained item, and any text this module does not recognise is
passed through cleaned up (never dropped, never raising).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

_ADMIT_PREFIX = "NOT_ADMITTED: staged research-only data ("
_COVERAGE_PREFIX = "required coverage missing:"
_VETO_PREFIX = "risk veto: "
_HELD_RE = re.compile(r";\s*(?:held position|holding context).*$", re.DOTALL)
_ORDERS = "any order is placed by you at your broker, and the lab never places orders"


def _norm(value: Any) -> str:
    value = getattr(value, "value", value)  # accept enum members as well as strings
    return "" if value is None else str(value).strip()


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _humanize(name: str) -> str:
    return _cap(name.replace("_", " ").strip())


# ------------------------------------------------------------------------------ actions / risk / confidence
_ACTIONS: dict[str, tuple[str, str, str, str]] = {
    "BUY": ("Buy", "blue", ":material/trending_up:", f"A suggestion only: {_ORDERS}."),
    "HOLD": ("Hold", "gray", ":material/pause_circle:", f"A suggestion only: keep what you hold; {_ORDERS}."),
    "REDUCE": ("Reduce", "orange", ":material/trending_down:", f"A suggestion only: consider holding less of this security; {_ORDERS}."),
    "SELL": ("Sell", "red", ":material/sell:", f"A suggestion only: consider selling what you hold; {_ORDERS}."),
    "WATCH": ("Watch", "violet", ":material/visibility:", "Keep an eye on this security; no action is suggested."),
    "AVOID": ("Avoid", "red", ":material/block:", f"A suggestion only: do not buy this security for now; {_ORDERS}."),
    "ABSTAIN": ("No recommendation", "gray", ":material/do_not_disturb_on:",
                "Required information is missing, so the system deliberately makes no call."),
}


def action_info(action: str | None) -> dict[str, str]:
    """Badge label, Streamlit badge color, material icon and one-sentence explanation for an action."""
    raw = _norm(action)
    hit = _ACTIONS.get(raw.upper())
    if hit is None:
        return {"label": raw or "Unknown", "color": "gray", "icon": ":material/help:",
                "explain": "This action label is not recognised; the original text is shown as is."}
    return dict(zip(("label", "color", "icon", "explain"), hit))


_RISKS: dict[str, tuple[str, str, str]] = {
    "LOW": ("Low risk", "green", "Recent price swings are comparatively small and no risk limit was breached."),
    "MEDIUM": ("Medium risk", "orange", "Recent price swings are moderate."),
    "HIGH": ("High risk", "red", "Recent price swings are large, or a risk limit was breached, so losses could be bigger."),
}


def risk_info(level: str | None) -> dict[str, str]:
    hit = _RISKS.get(_norm(level).upper())
    if hit is None:
        return {"label": "Risk unknown", "color": "gray", "explain": "The lab could not assess this security's risk."}
    return dict(zip(("label", "color", "explain"), hit))


_CONF_NOT_PRICE = "not a certainty that the price will go up or down"
_CONF_HINTS = {"LOW": "so far too few forecasts were checked or they matched poorly",
               "MEDIUM": "enough forecasts were checked and they matched reasonably well",
               "HIGH": "many forecasts were checked and they matched closely"}


def confidence_info(conf: str | None) -> dict[str, str]:
    """Forecast confidence = calibration of matured past forecasts (see ``confidence_of`` in pipeline.py)."""
    raw = _norm(conf)
    key = raw.upper()
    meaning = f"This shows how well this model's past forecast ranges matched what actually happened ({_CONF_NOT_PRICE})"
    if key in ("", "NONE"):
        return {"label": "No track record yet",
                "explain": f"No past forecasts of this model have been checked against actual prices yet, so there is no record of "
                           f"how well its forecast ranges matched what happened ({_CONF_NOT_PRICE})."}
    if key in _CONF_HINTS:
        return {"label": f"{key.capitalize()} track record", "explain": f"{meaning}: {_CONF_HINTS[key]}."}
    return {"label": raw, "explain": meaning + "."}


# ------------------------------------------------------------------------------ splitting helpers
def _split_depth0(text: str, sep: str) -> list[str]:
    """Split ``text`` on ``sep`` only outside parentheses; parts are stripped, empty parts dropped."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def split_blockers(flag: str) -> list[str]:
    """Split a ``NOT_ADMITTED: staged research-only data (a; b; c)`` flag into its blockers, else ``[flag]``."""
    s = flag.strip() if isinstance(flag, str) else ""
    if s.startswith(_ADMIT_PREFIX) and s.endswith(")"):
        return _split_depth0(s[len(_ADMIT_PREFIX):-1], ";") or [flag]
    return [flag]


# ------------------------------------------------------------------------------ item explanations
def _pct(limit: str) -> str:
    """'0.15' -> '15', '0.125' -> '12.5' (exact decimal arithmetic)."""
    try:
        return format((Decimal(limit) * 100).normalize(), "f")
    except InvalidOperation:  # pragma: no cover - the pattern only admits plain decimals
        return limit


def _stale(m: re.Match[str]) -> str:
    n, d = m["n"], m["d"]
    prov = "; provisional until the calendar is confirmed" if m["prov"] else ""
    if not n.isdigit():  # the lab could not count the sessions
        return f"The latest price is older than expected, by an unknown number of sessions (expected {d}{prov})."
    return f"The latest price is {n} trading {'session' if n == '1' else 'sessions'} older than expected (expected {d}{prov})."


def _calendar(m: re.Match[str]) -> str:
    if m["x"] == "CONFLICT":
        return "The exchange's holiday calendar is not confirmed (sources disagree about some dates)."
    return f"The exchange's holiday calendar is not confirmed (status: {m['x']})."


def _session_label(m: re.Match[str]) -> str:
    when = "" if m["d"] == "-" else f" ({m['d']})"
    return f"The trading date attached to the latest quote{when} is not confirmed."


def _issue(m: re.Match[str]) -> str:
    when = "" if m["d"] == "-" else f" ({m['d']})"
    return f"Open data issue: {m['k'].lower().replace('_', ' ')}{when}."


_RULES: list[tuple[re.Pattern[str], str, Any]] = [(re.compile(p, re.DOTALL), c, b) for p, c, b in [
    (r"NO_PRICE", "Price data", "No usable price is available yet."),
    (r"NOT_ADMITTED: staged research-only data \(.*\)", "Data approval",
     "The data is held for research only and has not passed the checks needed for recommendations."),
    (r"BASIS:UNKNOWN", "Data quality",
     "It is not confirmed whether historical prices are adjusted for splits, bonus shares or dividends."),
    (r"CALENDAR_UNVERIFIED:(?P<x>.+)", "Calendar", _calendar),
    (r"STALE:(?P<n>\d+|None) sessions behind expected (?P<d>[\w-]+)(?P<prov> \(PROVISIONAL\))?", "Price data", _stale),
    (r"STALE_PRICE:(?P<n>\d+)_sessions", "Price data", lambda m: f"The latest price is {m['n']} trading sessions old."),
    (r"STALE_PRICE:(?P<n>\d+)_calendar_days", "Price data", lambda m: f"The latest price is {m['n']} calendar days old."),
    (r"DELISTED", "Company identity", "The security is marked as delisted."),
    (r"IDENTITY:no dated identity evidence covering (?P<d>[\w-]+) \(series [\w-]+\.\.[\w-]+; versions start [\w-]+\)",
     "Company identity", lambda m: f"The company's identity history (name, ticker, listing) is not documented back to {m['d']}, "
                                   "where this price series starts."),
    (r"PERMISSION:not recorded for (?P<x>.+)", "Source permission",
     lambda m: f"You have not yet recorded whether the data source {m['x']} may be used for recommendations."),
    (r"ISSUE:SESSION_LABEL_UNVERIFIED@(?P<d>\S+)", "Data quality", _session_label),
    (r"ISSUE:BASIS_INCONSISTENT@-", "Data quality", "This source's price adjustments are inconsistent."),
    (r"ISSUE:COLLECTOR_QUARANTINE@-", "Data quality", "The collector held this data back because it failed a quality check."),
    (r"ISSUE:PROVIDER_INSTRUMENT_TYPE@-", "Data quality",
     "The provider describes this security as a different kind of instrument (for example a fund), so its data is held back."),
    (r"ISSUE:(?P<k>\w+)@(?P<d>\S+)", "Data quality", _issue),
    (r"CURRENCY:(?P<x>.+)", "Fees",
     lambda m: f"Quoted in {m['x']} rather than Egyptian pounds; the EGP fee model does not apply."),
    (r"FEES_NOT_MODELED.*", "Fees", "Fees are not modeled for this security (for example a non-EGP quote or a missing fee rule)."),
    (r"FIELDS:close-only \(no OHLC\)", "Price data", "Only closing prices are available (no open, high or low prices)."),
    (r"FIELDS:close/volume incomplete", "Price data", "Closing prices or traded volumes are incomplete."),
    (r"FIELDS:(?P<x>.+)", "Price data", lambda m: f"Price fields: {m['x']}."),
    (r"FEATURE:stale_last_bar", "Forecast", "The most recent price used for the forecast inputs is stale."),
    (r"FEATURE:nan:(?P<x>.+)", "Forecast", lambda m: f"A forecast input could not be calculated ({m['x']})."),
    (r"(?:risk veto: )?concentration (?P<a>\S+) above profile limit (?P<l>\d+(?:\.\d+)?)", "Risk limit",
     lambda m: f"This holding would be {m['a']} of the portfolio, above the risk-profile limit of {_pct(m['l'])}%."),
    (r"no traded volume in last (?P<n>\d+) sessions", "Risk limit",
     lambda m: f"No shares traded in the last {m['n']} sessions, so the position could be hard to sell."),
    (r"data quality: STALE_PRICE:(?P<n>\d+)_sessions", "Risk limit",
     lambda m: f"Data-quality limit: the latest price is {m['n']} trading sessions old."),
    (r"not selected by (?P<s>.+)", "Strategy", lambda m: f"The strategy {m['s']} did not select this security."),
    (r"selected by (?P<s>.+?); median net opportunity (?P<p>\S+) after modeled fees at the primary horizon", "Strategy",
     lambda m: f"Selected by the strategy {m['s']}. Its middle forecast is {m['p']} after modeled fees, at the main forecast horizon."),
    (r"in (?P<s>.+?) target, but forecast confidence (?P<c1>\w+) is below the profile minimum (?P<c2>\w+)", "Strategy",
     lambda m: f"In the strategy's target list, but the forecasts' track record ({m['c1'].lower()}) is below the minimum "
               f"your risk profile requires ({m['c2'].lower()})."),
    (r"no longer selected by (?P<s>.+?) at this rebalance", "Strategy",
     lambda m: f"The strategy {m['s']} no longer selects this security."),
    (r"remains in (?P<s>.+?) target", "Strategy", lambda m: f"Still selected by the strategy {m['s']}."),
    (r"no approved strategy version is active; baseline forecast only", "Strategy",
     "No strategy is approved yet, so only simple baseline forecasts are shown."),
]]


def _cleaned(raw: str) -> str:
    """Fallback wording: underscores to spaces, first letter capitalised, ending with a period."""
    s = _cap(raw.replace("_", " ").strip())
    return s if not s or s.endswith((".", "!", "?")) else s + "."


def explain_item(text: str) -> dict[str, str]:
    """``{category, text, raw}`` for one coverage flag / reason fragment; unknown text is cleaned, never dropped."""
    raw = text if isinstance(text, str) else ("" if text is None else str(text))
    s = raw.strip()
    for pat, category, build in _RULES:
        m = pat.fullmatch(s)
        if m:
            return {"category": category, "text": build if isinstance(build, str) else build(m), "raw": raw}
    return {"category": "Other", "text": _cleaned(raw), "raw": raw}


def reason_points(reason: str, coverage_flags: list[str] | None = None) -> list[dict[str, str]]:
    """Break a decision reason (plus the security's coverage flags) into de-duplicated plain-language items."""
    items: list[dict[str, str]] = []

    def add(item: dict[str, str]) -> None:
        if all(item["raw"] != x["raw"] and item["text"] != x["text"] for x in items):
            items.append(item)

    body = _norm(reason)
    if body.startswith(_COVERAGE_PREFIX):
        rest = body[len(_COVERAGE_PREFIX):]
        held = _HELD_RE.search(rest)
        if held:
            rest = rest[:held.start()]
        for token in _split_depth0(rest, ","):
            for blocker in split_blockers(token):
                add(explain_item(blocker))
        if held:
            add({"category": "Other", "text": "You hold this security: check it yourself before acting.",
                 "raw": held.group(0).lstrip("; ").strip()})
    elif body.startswith(_VETO_PREFIX):
        for part in _split_depth0(body[len(_VETO_PREFIX):], ";"):
            item = explain_item(part)
            add({**item, "category": "Risk limit"} if item["category"] == "Other" else item)
    elif body:
        add(explain_item(body))
    for flag in coverage_flags or []:
        flag = _norm(flag)
        if flag.startswith("FEATURE:"):  # too technical; shown elsewhere
            continue
        for blocker in split_blockers(flag):
            add(explain_item(blocker))
    return items


def report_flag_info(flag: str) -> dict[str, str]:
    """``{category, text, raw}`` for a report-level flag."""
    raw = flag if isinstance(flag, str) else ("" if flag is None else str(flag))
    s = raw.strip()
    staged = re.fullmatch(r"STAGED_SOURCES: (\d+) of (\d+) securities have research-only staged data that is not admitted", s)
    if s.startswith("AI_UNAVAILABLE"):
        return {"category": "System", "text": "AI summaries are switched off; the report is numbers only.", "raw": raw}
    ai_text = {
        "AI_NOT_SENT_BUDGET": "An AI request was not sent because it would have gone over the AI budget for this run.",
        "AI_OUTCOME_PENDING": "An earlier AI request's result is unknown, so it was not sent again; the report is "
                              "numbers only for that part.",
        "AI_OUTCOME_UNKNOWN": "An AI request was sent but no answer arrived; it may still have been billed.",
        "AI_CALL_ABANDONED": "An AI request with an unknown result was given up by decision.",
        "AI_HTTP_ERROR": "An AI request was sent but the provider answered with an error; it counts as used.",
        "AI_REPLAY_MISMATCH": "A stored AI answer belonged to a different request, so it was not reused and nothing "
                              "new was sent.",
        "AI_REFUSED": "The AI model declined to answer; the request still counts as used.",
        "AI_RESPONSE_INVALID": "The AI model's answer was cut off or unreadable and was not used; the request still "
                               "counts as used.",
        "AI_BUDGET_EXCEEDED_AFTER_RESPONSE": "An AI answer cost more than estimated and went over the run's AI "
                                             "budget; no further AI requests were sent.",
        "AI_COST_UNKNOWN": "An AI request's cost is unknown (no recorded price for that model).",
    }.get(s.split(":", 1)[0])
    if ai_text:
        return {"category": "System", "text": ai_text, "raw": raw}
    if s.startswith("NO_REAL_PRICE_DATA"):
        return {"category": "Price data", "raw": raw,
                "text": "No approved real price data has been imported yet, so no real recommendations can be made."}
    if staged:
        return {"category": "Data approval", "raw": raw,
                "text": f"{staged[1]} of {staged[2]} securities have research-only data that is not yet approved for recommendations."}
    if s == "DEMO_STALENESS_WITHIN_DATA_CALENDAR":
        return {"category": "System", "text": "Demo data: staleness is judged against the demo data's own calendar.", "raw": raw}
    return explain_item(raw)


# ------------------------------------------------------------------------------ research gates / trial metrics
# Directions confirmed against ``evaluate_gates`` in research/registry.py.
_GATES: dict[str, tuple[str, str]] = {
    "oos_sessions": ("Enough out-of-sample testing",
                     "The number of trading sessions of out-of-sample results (data the strategy was not tuned on) must be at least the minimum."),
    "deflated_sharpe_prob": ("Unlikely to be luck",
                             "The probability that the risk-adjusted return is real, after allowing for every variant tried "
                             "(deflated Sharpe), must be at least the minimum."),
    "max_drawdown": ("Limited worst loss",
                     "The worst peak-to-trough loss of the out-of-sample results must be at most the limit."),
    "holdout_accesses": ("Final test data used at most once",
                         "The number of times the final, untouched test data was looked at must be at most the limit."),
    "net_mean_ci_low": ("Average result after fees reliably above zero",
                        "The low end of the confidence range for the average return per session after fees must be above zero."),
    "net_mean_2x_cost": ("Still positive with double trading costs",
                         "The average return per session after fees must still be above zero when trading costs are doubled."),
}


def gate_info(name: str) -> dict[str, str]:
    title, explain = _GATES.get(_norm(name), (_humanize(_norm(name)), ""))
    return {"title": title, "explain": explain}


# Every key produced by research/runner.py: ``_run_metrics`` + per-variant counts + the walk-forward trial.
_METRICS: dict[str, str] = {
    "sessions": "Sessions tested", "net_mean": "Average return per session (after fees)",
    "net_vol": "Return swings per session (volatility)", "sharpe": "Return per unit of risk (Sharpe)",
    "sharpe_ann": "Return per unit of risk, yearly (Sharpe)", "max_drawdown": "Worst peak-to-trough loss",
    "turnover_ann": "Yearly trading turnover", "avg_participation": "Average share of market volume traded",
    "max_participation": "Largest share of market volume traded", "n_fills": "Orders filled",
    "n_rejections": "Orders rejected", "n_unknown_rules": "Unknown trading or fee rules",
    "oos_sessions": "Out-of-sample sessions", "net_mean_ci_low": "Average return, low end of range",
    "net_mean_ci_high": "Average return, high end of range", "dsr": "Chance the result is not luck (deflated Sharpe)",
    "dsr_sr0": "Luck benchmark (expected best Sharpe)", "oos_skew": "Lopsidedness of out-of-sample returns (skew)",
    "oos_kurtosis": "Extreme-move tendency of out-of-sample returns (kurtosis)",
    "n_trials_family": "Variants tried in this family", "var_trial_sharpes": "Spread between variants' Sharpe ratios",
    "n_trial_sharpes": "Variants with a Sharpe ratio", "net_mean_2x_cost": "Average return with doubled costs",
    "cost_stress_multiplier": "Trading-cost stress multiplier", "holdout_sessions": "Final test sessions",
    "holdout_net_mean": "Final test average return", "holdout_sharpe": "Final test return per unit of risk (Sharpe)",
    "holdout_accesses": "Times the final test data was used",
}


def metric_label(key: str) -> str:
    """Short plain column name for a trial metric key (``gate_<name>`` keys are 'Gate passed: <title>')."""
    k = _norm(key)
    if k in _METRICS:
        return _METRICS[k]
    if k.startswith("gate_") and k[5:] in _GATES:
        return f"Gate passed: {_GATES[k[5:]][0]}"
    return _humanize(k)
