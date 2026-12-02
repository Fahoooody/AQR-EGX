"""AAOIFI Standard 21 style Shariah screen, deterministic and point in time (T-144 B5). Research only: it is not a fatwa, not
a certified screen, and nothing here claims agreement with the EGX33 index (no constituent list exists on disk).
As of `knowledge_ts` only rows with available_at <= knowledge_ts are used. A missing input never counts as compliant: a
ratio whose inputs are missing makes the result UNSCREENED (a breached ratio is NON_COMPLIANT whatever else is missing).
Market cap = PIT consensus close x shares outstanding known at that time (latest of the filed line item and the vendor
snapshot). total income = revenue + interest income (an assumption: filed revenue is taken to exclude the interest-income
line). Sector comes from the caller (`sectors`: isin -> sector text); the lake has no sector field, so without it the
business-activity test is SECTOR_UNKNOWN and the status cannot be COMPLIANT."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

import pandas as pd

from egxlab.lakehouse.asof import actions_asof, bars_asof, fundamentals_asof, snapshot_asof
from egxlab.lakehouse.consensus import ConsensusRule, consensus

EXCLUDED_SECTORS = ("conventional banking", "conventional insurance", "alcohol", "tobacco", "gambling", "pork",
                    "adult entertainment", "interest-based finance")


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


def _pick(groups: list[dict], items: tuple[str, ...]):
    """Latest period (consolidated first) whose group has every item; -> {item: row} or None."""
    for g in sorted(groups, key=_group_order, reverse=True):
        if all(i in g["rows"] for i in items):
            return {i: g["rows"][i] for i in items}
    return None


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
    f = facts[(facts["currency"] == "EGP") & (facts["check_status"] != "IDENTITY_FAILED")]
    if len(f) < len(facts):
        reasons.append("FACTS_EXCLUDED:IDENTITY_FAILED_OR_NON_EGP")
    groups = []
    for (pend, ptype, cons), g in f.groupby(["fiscal_period_end", "period_type", "consolidated"], dropna=False, sort=False):
        groups.append({"fiscal_period_end": pend, "consolidated": None if pd.isna(cons) else bool(cons),
                       "rows": {r["line_item"]: r for _, r in g.iterrows()}})
    result = {"isin": isin, "ticker": ticker, "knowledge_ts": knowledge_ts, "rule_version": rule.version, "market_cap": None,
              "debt_ratio": None, "cash_securities_ratio": None, "noncompliant_income_ratio": None, "purification_pct": None,
              "dividend_per_share": None, "purification_per_share": None, "sector": sector}
    # business activity
    if sector is None:
        reasons.append("SECTOR_UNKNOWN")
    elif sector.strip().casefold() in rule.excluded_sectors:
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
        rows = _pick(groups, items)
        if rows is None:
            reasons.append(f"{name.upper()}_UNSCREENED:MISSING_{'+'.join(items)}")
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
    inc = _pick(groups, ("interest_income", "revenue"))
    if inc is None:
        reasons.append("NONCOMPLIANT_INCOME_UNSCREENED:MISSING_interest_income+revenue")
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
    bars = bars_asof(con, knowledge_ts)
    bars = bars[pd.to_datetime(bars["trade_date"]) >= pd.Timestamp((knowledge_ts - timedelta(days=rule.price_lookback_days)).date())]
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
                 for _, r in facts[facts["line_item"] == "shares_outstanding"].iterrows() if r["check_status"] != "IDENTITY_FAILED"]
        cands += [{"value": Decimal(str(r.value)), "available_at": r.available_at, "source": "snapshot"}
                  for r in snap[snap["isin"] == isin].itertuples()]
        shares = max(cands, key=lambda c: c["available_at"]) if cands else None
        if shares:
            shares = {**shares, "available_at": _utc(shares["available_at"])}
        out.append(screen_isin(isin, ticker, knowledge_ts, facts, close=closes.get(isin), shares=shares, sector=sectors.get(isin),
                               dividend=dividends.get(isin), rule=rule,
                               other_noncompliant_income=Decimal(str(other.get(isin, 0)))))
    return pd.DataFrame(out)
