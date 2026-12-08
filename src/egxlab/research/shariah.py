"""AAOIFI Standard 21 style Shariah screen, deterministic and point in time (T-144 B5). Research only: it is not a fatwa, not
a certified screen, and nothing here claims agreement with the EGX33 index (no constituent list exists on disk).
As of `knowledge_ts` only rows with available_at <= knowledge_ts are used. A missing input never counts as compliant: a
ratio whose inputs are missing makes the result UNSCREENED (a breached ratio is NON_COMPLIANT whatever else is missing).
Market cap = PIT consensus close x shares outstanding known at that time (latest of the filed line item and the vendor
snapshot). total income = revenue + interest income (an assumption: filed revenue is taken to exclude the interest-income
line). Sector comes from the caller (`sectors`: isin -> sector text); the lake has no sector field, so without it the
business-activity test is SECTOR_UNKNOWN and the status cannot be COMPLIANT.
COMPLIANT also needs every ratio input from ONE fiscal period end and consolidation scope, balance-sheet inputs IDENTITY_CHECKED
and income inputs PERIOD_IDENTITY_CHECKED (or HUMAN_VERIFIED), no unit/period assumption flag, a period at most 18 months older
than knowledge_ts, and shares outstanding with a known unit dated on or before knowledge_ts. Inputs below that bar are never
used, so they can neither make a company compliant nor breach it."""
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pandas as pd

from egxlab.lakehouse.asof import actions_asof, bars_asof, fundamentals_asof, snapshot_asof
from egxlab.lakehouse.consensus import ConsensusRule, consensus
from egxlab.lakehouse.fundamentals_labels import normalise_label

EXCLUDED_SECTORS = ("bank", "banks", "banking", "insurance", "reinsurance", "alcohol", "tobacco", "gambling", "casino", "pork",
                    "adult entertainment", "interest-based finance", "بنك", "بنوك", "مصرف", "تأمين", "إعادة تأمين", "خمور", "تبغ", "قمار")
BS_VERIFIED = {"IDENTITY_CHECKED", "HUMAN_VERIFIED"}
INCOME_VERIFIED = {"PERIOD_IDENTITY_CHECKED", "HUMAN_VERIFIED"}
ASSUMPTION_FLAGS = {"UNIT_FULL_ASSUMED_FROM_CURRENCY_LABEL", "UNIT_FROM_DOCUMENT", "PERIOD_TYPE_FROM_DOCUMENT", "CALENDAR_FY_ASSUMED"}
MAX_PERIOD_AGE_MONTHS = 18
ALL_ITEMS = ("interest_bearing_debt_short", "interest_bearing_debt_long", "cash_and_equivalents", "short_term_investments",
             "interest_income", "revenue")


@dataclass(frozen=True)
class ShariahRule:
    version: str = "aaoifi-21/1"
    max_debt_to_market_cap: Decimal = Decimal("0.30")
    max_cash_securities_to_market_cap: Decimal = Decimal("0.30")
    max_noncompliant_income_ratio: Decimal = Decimal("0.05")
    excluded_sectors: tuple[str, ...] = EXCLUDED_SECTORS
    price_lookback_days: int = 10


def _group_order(g):
    return (g["fiscal_period_end"], g["consolidated"] is True)


def _anchor(groups: list[dict]):
    """The one (period end, scope) all ratios use: the latest group holding every input item (consolidated first), else the
    latest group; None without facts. Inputs are never mixed across periods or scopes."""
    order = sorted(groups, key=_group_order, reverse=True)
    return next((g for g in order if set(ALL_ITEMS) <= g["rows"].keys()), order[0] if order else None)


def _pick(anchor, items: tuple[str, ...]):
    return {i: anchor["rows"][i] for i in items} if anchor and all(i in anchor["rows"] for i in items) else None


def _flags(r) -> set:
    return set(str(r["source_flags"] or "").split(","))


def _unverified(r) -> str | None:
    """Why a fact may not feed a ratio (None if it may)."""
    if r["check_status"] not in (BS_VERIFIED if r["statement"] == "BS" else INCOME_VERIFIED):
        return f"{r['line_item']}:{r['check_status']}"
    if bad := _flags(r) & ASSUMPTION_FLAGS:
        return f"{r['line_item']}:{'+'.join(sorted(bad))}"
    return None


def _excluded_sector(sector: str, keywords) -> bool:
    t = normalise_label(sector)
    return any(re.search(rf"(?<!\w)(?:ال)?{re.escape(normalise_label(k))}(?!\w)", t) for k in keywords)


def _utc(ts) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").isoformat()


def _scaled(r) -> Decimal:
    return Decimal(str(r["value"])) * int(r["unit_multiplier"])


def _used(r) -> dict:
    return {"line_item": r["line_item"], "value_egp": str(_scaled(r)), "fiscal_period_end": str(pd.Timestamp(r["fiscal_period_end"]).date()),
            "period_type": r["period_type"], "available_at": _utc(r["available_at"]), "document_sha256": r["document_sha256"],
            "page": int(r["page"])}


def _ratio(num: Decimal, den: Decimal) -> Decimal | None:
    return num / den if den > 0 else None


def screen_isin(isin: str, ticker, knowledge_ts: datetime, facts: pd.DataFrame, *, close, shares, sector, dividend,
                rule: ShariahRule, other_noncompliant_income: Decimal = Decimal(0)) -> dict:
    """facts: this ISIN's fundamentals rows already as-of knowledge_ts. close/shares/dividend: dict(value, available_at,
    source) or None. sector: text or None."""
    reasons, inputs, breach = [], {}, False
    f = facts[(facts["currency"] == "EGP") & ~facts["check_status"].astype(str).str.endswith("IDENTITY_FAILED") & facts["fiscal_period_end"].notna()]
    if len(f) < len(facts):
        reasons.append("FACTS_EXCLUDED:IDENTITY_FAILED_OR_NON_EGP")
    groups = []
    for (pend, cons), g in f.groupby(["fiscal_period_end", "consolidated"], dropna=False, sort=False):
        rows = {}
        for _, r in g.iterrows():
            if r["line_item"] in rows and _scaled(rows[r["line_item"]]) != _scaled(r):  # two different values: use neither
                rows[r["line_item"]] = None
                reasons.append(f"CONFLICTING_DUPLICATE:{r['line_item']}")
            else:
                rows.setdefault(r["line_item"], r)
        groups.append({"fiscal_period_end": pend, "consolidated": None if pd.isna(cons) else bool(cons),
                       "rows": {k: v for k, v in rows.items() if v is not None}})
    anchor = _anchor(groups)
    gate = None  # why the anchor period/scope may not feed any ratio
    if anchor:
        pend = pd.Timestamp(anchor["fiscal_period_end"])
        if anchor["consolidated"] is None:
            gate = "SCOPE_UNKNOWN"
        elif (pend + pd.DateOffset(months=MAX_PERIOD_AGE_MONTHS)).date() < pd.Timestamp(knowledge_ts).date():
            gate = f"STALE_PERIOD:{pend.date()}"
    result = {"isin": isin, "ticker": ticker, "knowledge_ts": knowledge_ts, "rule_version": rule.version, "market_cap": None,
              "debt_ratio": None, "cash_securities_ratio": None, "noncompliant_income_ratio": None, "purification_pct": None,
              "dividend_per_share": None, "purification_per_share": None, "sector": sector}
    # business activity
    if sector is None or not sector.strip():
        reasons.append("SECTOR_UNKNOWN")
    elif _excluded_sector(sector, rule.excluded_sectors):
        reasons.append(f"SECTOR_EXCLUDED:{sector}")
        breach = True
    # market cap
    mcap = None
    if close and shares:
        mcap = Decimal(str(close["value"])) * shares["value"]
        result["market_cap"] = mcap
        inputs["close"], inputs["shares_outstanding"] = close, shares
    else:
        reasons.append("MARKET_CAP_UNAVAILABLE")

    def ratio(name, items, build, limit, den):
        nonlocal breach
        if den is None:
            reasons.append(f"{name.upper()}_UNSCREENED:NO_DENOMINATOR")
            return
        rows = _pick(anchor, items)
        if rows is None:
            reasons.append(f"{name.upper()}_UNSCREENED:MISSING_{'+'.join(items)}")
            return
        if why := gate or "; ".join(w for r in rows.values() if (w := _unverified(r))):
            reasons.append(f"{name.upper()}_UNSCREENED:INPUT_NOT_VERIFIED:{why}")
            return
        inputs[name] = [_used(r) for r in rows.values()]
        v = _ratio(build(rows), den)
        if v is None:
            reasons.append(f"{name.upper()}_UNSCREENED:ZERO_DENOMINATOR")
            return
        result[f"{name}_ratio"] = v
        if v >= limit:
            reasons.append(f"{name.upper()}_BREACH:{v:.4f}>={limit}")
            breach = True

    ratio("debt", ("interest_bearing_debt_short", "interest_bearing_debt_long"),
          lambda r: sum(_scaled(x) for x in r.values()), rule.max_debt_to_market_cap, mcap)
    ratio("cash_securities", ("cash_and_equivalents", "short_term_investments"),
          lambda r: sum(_scaled(x) for x in r.values()), rule.max_cash_securities_to_market_cap, mcap)
    inc = _pick(anchor, ("interest_income", "revenue"))
    if inc is None:
        reasons.append("NONCOMPLIANT_INCOME_UNSCREENED:MISSING_interest_income+revenue")
    elif why := gate or "; ".join(w for r in inc.values() if (w := _unverified(r))):
        reasons.append(f"NONCOMPLIANT_INCOME_UNSCREENED:INPUT_NOT_VERIFIED:{why}")
    else:
        inputs["income"] = [_used(r) for r in inc.values()]
        bad, rev = _scaled(inc["interest_income"]) + other_noncompliant_income, _scaled(inc["revenue"])
        inputs["other_declared_noncompliant_income"] = str(other_noncompliant_income)
        v = _ratio(bad, rev)
        if v is None:
            reasons.append("NONCOMPLIANT_INCOME_UNSCREENED:ZERO_REVENUE")
        else:
            result["noncompliant_income_ratio"] = v
            if v >= rule.max_noncompliant_income_ratio:
                reasons.append(f"NONCOMPLIANT_INCOME_BREACH:{v:.4f}>={rule.max_noncompliant_income_ratio}")
                breach = True
            total = rev + _scaled(inc["interest_income"])  # total income = revenue + interest income (see module note)
            result["purification_pct"] = _ratio(bad, total)
            if dividend and result["purification_pct"] is not None:
                result["dividend_per_share"] = dividend["value"]
                result["purification_per_share"] = dividend["value"] * result["purification_pct"]
                inputs["dividend"] = dividend
    unscreened = any("UNSCREENED" in r or r in ("SECTOR_UNKNOWN", "MARKET_CAP_UNAVAILABLE") for r in reasons)
    result.update(status="NON_COMPLIANT" if breach else "UNSCREENED" if unscreened else "COMPLIANT", reasons=reasons, inputs=inputs)
    return result


def screen_lake(con, knowledge_ts: datetime, rule: ShariahRule = ShariahRule(), *, sectors: dict | None = None,
                other_noncompliant_income: dict | None = None) -> pd.DataFrame:
    """One result row per security in the master (as known at knowledge_ts)."""
    sectors, other = sectors or {}, other_noncompliant_income or {}
    secs = con.execute("SELECT isin, ticker FROM securities WHERE available_at <= ?", [knowledge_ts]).df().drop_duplicates("isin")
    fund = fundamentals_asof(con, knowledge_ts)
    snap = snapshot_asof(con, knowledge_ts)
    snap = snap[snap["field"] == "shares_outstanding"]
    lookback_start = (knowledge_ts - timedelta(days=rule.price_lookback_days)).date()
    try:
        cols = {r[0] for r in con.execute("DESCRIBE bars_raw").fetchall()}
    except Exception:
        cols = set()
    if {"isin", "source_id", "trade_date", "close", "volume", "available_at"}.issubset(cols):
        bars = con.execute(
            "SELECT * FROM bars_raw WHERE available_at <= ? AND CAST(trade_date AS DATE) >= ? "
            "QUALIFY row_number() OVER (PARTITION BY isin, source_id, trade_date ORDER BY available_at DESC, observed_at DESC NULLS LAST) = 1",
            [knowledge_ts, lookback_start],
        ).df()
    else:
        bars = bars_asof(con, knowledge_ts)
        bars = bars[pd.to_datetime(bars["trade_date"]) >= pd.Timestamp(lookback_start)]
    cons = consensus(bars, ConsensusRule())
    cons = cons[cons["close"].notna() & cons["tier"].isin(["A", "B", "C"])].sort_values("trade_date").groupby("isin").tail(1)
    closes = {r.isin: {"value": Decimal(str(r.close)), "trade_date": str(pd.Timestamp(r.trade_date).date()), "tier": r.tier} for r in cons.itertuples()}
    divs = actions_asof(con, knowledge_ts)
    divs = divs[divs["kind"] == "DIVIDEND"].sort_values("ex_date").groupby("isin").tail(1)
    dividends = {r.isin: {"value": Decimal(str(r.cash_amount)), "ex_date": str(pd.Timestamp(r.ex_date).date()), "available_at": _utc(r.available_at)}
                 for r in divs.itertuples()}
    out = []
    for isin, ticker in secs[["isin", "ticker"]].itertuples(index=False):
        facts = fund[fund["isin"] == isin]
        cands = [{"value": _scaled(r), "available_at": r["available_at"], "source": "filing"}
                 for _, r in facts[facts["line_item"] == "shares_outstanding"].iterrows()
                 if not str(r["check_status"]).endswith("IDENTITY_FAILED") and not _flags(r) & ASSUMPTION_FLAGS]
        cands += [{"value": Decimal(str(r.value)), "available_at": r.available_at, "source": "snapshot"}
                  for r in snap[snap["isin"] == isin].itertuples() if r.unit == "shares" and pd.Timestamp(r.as_of_date).date() <= knowledge_ts.date()]
        shares = max(cands, key=lambda c: c["available_at"]) if cands else None
        if shares:
            shares = {**shares, "available_at": _utc(shares["available_at"])}
        out.append(screen_isin(isin, ticker, knowledge_ts, facts, close=closes.get(isin), shares=shares, sector=sectors.get(isin),
                               dividend=dividends.get(isin), rule=rule,
                               other_noncompliant_income=Decimal(str(other.get(isin, 0)))))
    return pd.DataFrame(out)


def assess_fundamental_quality_and_shariah(
    isin: str,
    ticker: str | None,
    knowledge_ts: datetime,
    *,
    official_facts: pd.DataFrame | None = None,
    tv_proxy: dict[str, Any] | None = None,
    close: dict[str, Any] | None = None,
    shares: dict[str, Any] | None = None,
    sector: str | None = None,
    dividend: dict[str, Any] | None = None,
    rule: ShariahRule = ShariahRule(),
) -> dict[str, Any]:
    """Evaluate fundamental quality score and Shariah status prioritizing OFFICIAL_FILING over vendor proxies."""
    facts = official_facts if official_facts is not None else pd.DataFrame()
    if not facts.empty and "available_at" in facts.columns:
        ts_col = pd.to_datetime(facts["available_at"], utc=True)
        facts = facts[ts_col <= pd.Timestamp(_utc(knowledge_ts))]
    if not facts.empty and "isin" in facts.columns:
        facts = facts[facts["isin"] == isin]

    k_date = pd.Timestamp(knowledge_ts).date()
    verified_facts = pd.DataFrame()
    if not facts.empty and {"currency", "check_status", "statement", "fiscal_period_end"} <= set(facts.columns):
        pends_ts = pd.to_datetime(facts["fiscal_period_end"], errors="coerce")
        pends = pends_ts.dt.date
        not_stale = pends_ts.notna() & pends_ts.apply(lambda p: pd.notna(p) and (p + pd.DateOffset(months=MAX_PERIOD_AGE_MONTHS)).date() >= k_date)
        is_bs = facts["statement"].astype(str) == "BS"
        is_inc = facts["statement"].astype(str) == "IS"
        chk = facts["check_status"].astype(str)
        chk_ok = (is_bs & chk.isin(BS_VERIFIED)) | (is_inc & chk.isin(INCOME_VERIFIED)) | (~(is_bs | is_inc) & chk.isin(BS_VERIFIED | INCOME_VERIFIED))
        if "source_flags" in facts.columns:
            no_assump = ~facts["source_flags"].apply(lambda v: bool({x.strip() for x in str(v or "").split(",") if x.strip()} & ASSUMPTION_FLAGS))
        else:
            no_assump = pd.Series(True, index=facts.index)
        verified_facts = facts[
            (facts["currency"] == "EGP")
            & chk_ok
            & no_assump
            & not_stale
            & (pends <= k_date)
        ]
    has_official = not verified_facts.empty

    if has_official:
        shariah_res = screen_isin(
            isin, ticker, knowledge_ts, verified_facts,
            close=close, shares=shares, sector=sector, dividend=dividend, rule=rule,
        )
        items = set(verified_facts["line_item"].astype(str)) if "line_item" in verified_facts.columns else set()
        has_debt_item = bool(items & {"total_debt", "interest_bearing_debt_short", "interest_bearing_debt_long"})
        present_core = len(items & {"revenue", "net_income", "total_assets", "total_liabilities", "total_equity", "cash_and_equivalents"}) + int(has_debt_item)
        completeness = present_core / 7.0
        identity_ok = any(str(s) in BS_VERIFIED for s in verified_facts.get("check_status", []))
        quality_score = round((60.0 * completeness) + (40.0 if identity_ok else 20.0), 2)
        return {
            "isin": isin,
            "ticker": ticker,
            "data_provenance_tier": "OFFICIAL_FILING",
            "admits_financial_figures": True,
            "proxy_only": False,
            "identity_verified": identity_ok,
            "quality_score": quality_score,
            "completeness": round(completeness, 4),
            "shariah_status": shariah_res["status"],
            "shariah_reasons": shariah_res["reasons"],
        }

    if tv_proxy and any(tv_proxy.get(k) is not None for k in ("market_cap_basic", "total_debt", "cash_n_short_term_invest_fq", "sector", "industry")):
        # Vendor proxy only: never admits financial figures and explicitly tagged VENDOR_TV_PROXY
        def _finite_float(val: Any) -> float | None:
            if val is None or isinstance(val, bool):
                return None
            try:
                fval = float(val)
            except (TypeError, ValueError):
                return None
            return fval if math.isfinite(fval) else None

        mcap = _finite_float(tv_proxy.get("market_cap_basic"))
        debt = _finite_float(tv_proxy.get("total_debt"))
        cash = _finite_float(tv_proxy.get("cash_n_short_term_invest_fq"))
        # Inspect both TV sector AND industry (e.g. sector='Finance', industry='Regional Banks') using _excluded_sector (Arabic prefix-aware)
        sec_str = " ".join(
            str(x).strip()
            for x in (tv_proxy.get("sector"), tv_proxy.get("industry"), sector)
            if x is not None and str(x).strip()
        )
        sec_norm = normalise_label(sec_str)
        excluded_tokens = set(rule.excluded_sectors) | {
            "finance",
            "financial",
            "financials",
            "diversified financials",
            "financial services",
            "investment bank",
            "investment banks",
            "regional bank",
            "regional banks",
            "investment managers",
            "brokerage",
            "consumer finance",
            "leasing",
        }
        is_re_dev = any(w in sec_norm for w in ("real estate", "developer", "reit")) and not any(
            w in sec_norm for w in ("bank", "insurance", "broker", "leasing", "consumer finance")
        )
        noncomp_sec = (not is_re_dev) and _excluded_sector(sec_str, excluded_tokens)

        mcap_ok = mcap is not None and mcap > 0
        debt_ok = mcap_ok and debt is not None and debt >= 0 and (debt / mcap) < float(rule.max_debt_to_market_cap)
        cash_ok = mcap_ok and cash is not None and cash >= 0 and (cash / mcap) < float(rule.max_cash_securities_to_market_cap)
        debt_breach = mcap_ok and debt is not None and (debt < 0 or (debt / mcap) >= float(rule.max_debt_to_market_cap))
        cash_breach = mcap_ok and cash is not None and (cash < 0 or (cash / mcap) >= float(rule.max_cash_securities_to_market_cap))

        reasons: list[str] = ["VENDOR_PROXY_ONLY_NOT_OFFICIAL_FILING"]
        if noncomp_sec:
            reasons.append("SECTOR_NON_COMPLIANT_PROXY")
        if not mcap_ok:
            reasons.append("MARKET_CAP_UNAVAILABLE_PROXY")
        else:
            if debt is None:
                reasons.append("DEBT_UNAVAILABLE_PROXY")
            elif debt_breach:
                reasons.append("DEBT_BREACH_PROXY")
            if cash is None:
                reasons.append("CASH_UNAVAILABLE_PROXY")
            elif cash_breach:
                reasons.append("CASH_BREACH_PROXY")
        status = (
            "NON_COMPLIANT_PROXY"
            if (noncomp_sec or debt_breach or cash_breach)
            else "COMPLIANT_PROXY"
            if (mcap_ok and debt_ok and cash_ok)
            else "UNSCREENED_PROXY"
        )
        present_proxy = sum(_finite_float(tv_proxy.get(k)) is not None for k in ("market_cap_basic", "total_debt", "cash_n_short_term_invest_fq", "price_earnings_ttm"))
        return {
            "isin": isin,
            "ticker": ticker,
            "data_provenance_tier": "VENDOR_TV_PROXY",
            "admits_financial_figures": False,
            "proxy_only": True,
            "identity_verified": False,
            "quality_score": round(min(45.0, present_proxy * 10.0), 2),
            "completeness": round(present_proxy / 4.0, 4),
            "shariah_status": status,
            "shariah_reasons": reasons,
        }

    inc_reasons = ["UNVERIFIED_OR_STALE_OFFICIAL_FACTS"] if not facts.empty else ["NO_OFFICIAL_OR_VENDOR_FUNDAMENTALS"]
    return {
        "isin": isin,
        "ticker": ticker,
        "data_provenance_tier": "INCOMPLETE_RESEARCH_PROXY",
        "admits_financial_figures": False,
        "proxy_only": True,
        "identity_verified": False,
        "quality_score": 0.0,
        "completeness": 0.0,
        "shariah_status": "UNSCREENED",
        "shariah_reasons": inc_reasons,
    }
