"""AAOIFI-style Shariah screen (T-144 B5) on a synthetic lakehouse in tmp_path."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse
from egxlab.research.shariah import ShariahRule, screen_lake

UTC = timezone.utc
T = datetime(2024, 6, 1, tzinfo=UTC)
FILED = datetime(2024, 3, 29, 22, tzinfo=UTC)
REC = datetime(2026, 12, 1, tzinfo=UTC)
ISIN = "EG0001"


def put(lake, table, rows, source):
    lake.append(table, pd.DataFrame(rows), source_id=source, source_path="synthetic", source_sha256="x", recorded_at=REC)


def fact(item, value, *, avail=FILED, statement="BS", status="UNCHECKED", mult=1, cons=True, page=1):
    return {"source_id": "F", "isin": ISIN, "ticker": "ABCD", "fiscal_period_end": date(2023, 12, 31), "period_type": "FY",
            "statement": statement, "line_item": item, "value": value, "currency": "EGP", "unit_multiplier": mult, "consolidated": cons,
            "document_sha256": "d" * 64, "page": page, "source_label": item, "extraction_method": "PYMUPDF_TEXT",
            "check_status": status, "source_flags": None, "available_at": avail, "observed_at": None}


GOOD = dict(interest_bearing_debt_short=60_000, interest_bearing_debt_long=40_000, cash_and_equivalents=100_000,
            short_term_investments=50_000, interest_income=10_000, revenue=1_000_000)


def build(tmp_path, *, price=10, shares=100_000, facts=None, avail=FILED, dividend=None, snapshot=True, **over):
    lake = Lakehouse.create(tmp_path / "lake")
    vals = {**GOOD, **over}
    put(lake, "securities", [{"source_id": "SM", "isin": ISIN, "ticker": "ABCD", "name": "Acme", "first_trade_date": date(2010, 1, 1),
                              "last_trade_date": date(2024, 5, 30), "status": "ACTIVE", "available_at": datetime(2024, 5, 31, tzinfo=UTC),
                              "observed_at": None}], "SM")
    put(lake, "fundamentals", facts if facts is not None else [
        fact(k, v, avail=avail, statement="IS" if k in ("interest_income", "revenue") else "BS") for k, v in vals.items()], "F")
    put(lake, "bars_raw", [{"source_id": "B", "isin": ISIN, "ticker": "ABCD", "trade_date": date(2024, 5, 30), "open": None, "high": None,
                            "low": None, "close": price, "volume": None, "value": None, "currency": "EGP", "price_basis": "RAW",
                            "source_flags": None, "available_at": datetime(2024, 5, 30, 13, tzinfo=UTC), "observed_at": None}], "B")
    if snapshot:
        put(lake, "fundamentals_snapshot", [{"source_id": "S", "isin": ISIN, "ticker": "ABCD", "field": "shares_outstanding", "value": shares,
                                             "unit": "shares", "as_of_date": date(2024, 5, 30), "available_at": datetime(2024, 5, 30, 18, tzinfo=UTC),
                                             "observed_at": datetime(2024, 5, 30, 18, tzinfo=UTC)}], "S")
    if dividend:
        put(lake, "corporate_actions", [{"source_id": "A", "isin": ISIN, "ex_date": date(2024, 4, 1), "kind": "DIVIDEND", "split_factor": None,
                                         "cash_amount": dividend, "currency": "EGP", "source_flags": None,
                                         "available_at": datetime(2024, 4, 1, tzinfo=UTC), "observed_at": None}], "A")
    return lake


def screen(lake, ts=T, **kw):
    r = screen_lake(lake.connect(), ts, sectors=kw.pop("sectors", {ISIN: "Food"}), **kw)
    assert len(r) == 1
    return r.iloc[0]


def test_compliant_with_inputs_and_provenance(tmp_path):
    r = screen(build(tmp_path))
    assert r["status"] == "COMPLIANT" and r["reasons"] == [] and r["rule_version"] == "aaoifi-21/1"
    assert r["market_cap"] == Decimal(1_000_000) and r["debt_ratio"] == Decimal("0.1") and r["cash_securities_ratio"] == Decimal("0.15")
    assert r["noncompliant_income_ratio"] == Decimal(10_000) / Decimal(1_000_000)
    used = r["inputs"]["debt"][0]
    assert used["available_at"].startswith("2024-03-29") and used["fiscal_period_end"] == "2023-12-31" and len(used["document_sha256"]) == 64
    assert r["inputs"]["shares_outstanding"]["source"] == "snapshot" and r["inputs"]["close"]["trade_date"] == "2024-05-30"


@pytest.mark.parametrize("over,reason", [
    (dict(interest_bearing_debt_short=300_000, interest_bearing_debt_long=0), "DEBT_BREACH"),          # exactly 30% breaches (< 30% required)
    (dict(cash_and_equivalents=250_000, short_term_investments=50_000), "CASH_SECURITIES_BREACH"),
    (dict(interest_income=50_000), "NONCOMPLIANT_INCOME_BREACH"),                                    # exactly 5%
])
def test_each_ratio_breach_is_non_compliant(tmp_path, over, reason):
    r = screen(build(tmp_path, **over))
    assert r["status"] == "NON_COMPLIANT" and any(x.startswith(reason) for x in r["reasons"])


def test_just_below_thresholds_is_compliant(tmp_path):
    r = screen(build(tmp_path, interest_bearing_debt_short=299_999, interest_bearing_debt_long=0, cash_and_equivalents=299_999,
                     short_term_investments=0, interest_income=49_999))
    assert r["status"] == "COMPLIANT"


def test_excluded_sector_and_unknown_sector(tmp_path):
    lake = build(tmp_path)
    r = screen(lake, sectors={ISIN: "Conventional Banking"})
    assert r["status"] == "NON_COMPLIANT" and "SECTOR_EXCLUDED:Conventional Banking" in r["reasons"]
    r = screen(lake, sectors={})
    assert r["status"] == "UNSCREENED" and "SECTOR_UNKNOWN" in r["reasons"]  # never assumed compliant


def test_missing_inputs_are_unscreened_never_compliant(tmp_path):
    for drop in ("interest_bearing_debt_long", "short_term_investments", "interest_income", "revenue"):
        rows = [fact(k, v) for k, v in GOOD.items() if k != drop]
        r = screen(build(tmp_path / drop, facts=rows))
        assert r["status"] == "UNSCREENED", drop
    r = screen(build(tmp_path / "nosnap", snapshot=False))
    assert r["status"] == "UNSCREENED" and "MARKET_CAP_UNAVAILABLE" in r["reasons"]


def test_breach_stands_even_when_other_inputs_are_missing(tmp_path):
    rows = [fact("interest_bearing_debt_short", 900_000), fact("interest_bearing_debt_long", 0)]
    assert screen(build(tmp_path, facts=rows))["status"] == "NON_COMPLIANT"


def test_identity_failed_facts_are_not_used(tmp_path):
    rows = [fact(k, v, status="IDENTITY_FAILED") for k, v in GOOD.items()]
    r = screen(build(tmp_path, facts=rows))
    assert r["status"] == "UNSCREENED" and any(x.startswith("FACTS_EXCLUDED") for x in r["reasons"])


def test_unit_multiplier_is_applied(tmp_path):
    rows = [fact(k, v / 1000, mult=1000, statement="IS" if k in ("interest_income", "revenue") else "BS") for k, v in GOOD.items()]
    assert screen(build(tmp_path, facts=rows))["debt_ratio"] == Decimal("0.1")


def test_purification_arithmetic(tmp_path):
    r = screen(build(tmp_path, dividend="2"), other_noncompliant_income={ISIN: 5_000})
    pct = Decimal(15_000) / Decimal(1_010_000)  # (interest 10,000 + declared 5,000) / (revenue 1,000,000 + interest income 10,000)
    assert r["purification_pct"] == pct and r["dividend_per_share"] == 2 and r["purification_per_share"] == 2 * pct
    assert r["inputs"]["other_declared_noncompliant_income"] == "5000"


def test_point_in_time_filing_after_knowledge_time_is_not_used(tmp_path):
    lake = build(tmp_path, avail=datetime(2024, 6, 5, tzinfo=UTC))
    r = screen(lake)
    assert r["status"] == "UNSCREENED" and r["debt_ratio"] is None
    later = screen(lake, ts=datetime(2024, 6, 8, tzinfo=UTC))
    assert later["status"] == "COMPLIANT" and later["inputs"]["debt"][0]["available_at"].startswith("2024-06-05")


def test_rule_thresholds_are_versioned_and_configurable(tmp_path):
    r = screen(build(tmp_path), rule=ShariahRule(version="test/1", max_debt_to_market_cap=Decimal("0.05")))
    assert r["rule_version"] == "test/1" and r["status"] == "NON_COMPLIANT"
