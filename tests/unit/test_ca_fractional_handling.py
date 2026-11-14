"""DR-013A Stage T3: fractional-entitlement handling in notice recording and staged evaluation."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from egxlab import cli
from egxlab.ops import ca_notice as C
from egxlab.ops.owner_capture import capture
from egxlab.quant.panel import sun_thu_sessions
from egxlab.staging import notice_events as N
from egxlab.staging.core import EgxCalendar, StagedBar

ISIN = "EGS00000A011"
EXCH = "mcdr.example.eg"
WHEN = "2026-10-17T10:00:00+03:00"
S = sun_thu_sessions(date(2025, 1, 5), 130)
EX, PREV, PUB = S[60], S[59], S[40]
CAL = EgxCalendar(frozenset(), date(2026, 1, 1), date(2026, 12, 31), "UNVERIFIED")
CAL_ROWS = list(csv.DictReader(
    ("kind,date,until,verification,source,note,primary_source\n"
     "coverage,2026-01-01,2026-12-31,UNVERIFIED,synthetic,synthetic,\n").splitlines()
))


class _Env:
    def __init__(self, tmp: Path):
        self.tmp, self.cap, self.root = tmp, tmp / "oc", tmp / "notices"
        self.sources = tmp / "sources.json"
        self.sources.write_text(json.dumps({"version": 1, "exchange_or_depository_hosts": [EXCH]}), encoding="utf-8")

    def cap_page(self, path: str, body: str) -> str:
        body_id = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
        url = f"https://{EXCH}/{body_id}.html"
        f = self.tmp / f"{hashlib.sha1(url.encode()).hexdigest()[:8]}.txt"
        f.write_text(body, encoding="utf-8")
        return capture(rule_id="ca-notice", file=f, url=url, captured_at=WHEN, captured_by="owner", browser="x", root=self.cap)[0]["sha256"]

    def rec(self, key: str, body: str, **over):
        sha = self.cap_page(f"{key}.html", body)
        kw = {
            "isin": ISIN, "action_key": key, "evidence": sha, "linkage_basis": "ISIN_IN_NOTICE",
            "linkage_quote": f"Security ISIN {ISIN} ordinary shares", "action_type": "BONUS",
            "convention": "bonus-words/1", "terms": {"bonus_shares": 1, "per_held": 10},
            "terms_quote": "one bonus share for every ten shares held",
            "dates": {"ex_date_stated": {"date": EX.isoformat(), "quote": f"The ex-date is {EX}"},
                      "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}},
            "interpreted_by": "owner", "recorded_by": "owner", "capture_root": self.cap,
            "sources_path": self.sources, "primary_language": "en", "all_captured_versions_included": True,
        }
        kw.update(over)
        return C.record_notice(self.root, **kw)[0]


def _bars(ratio=Fraction(11, 10)) -> list[StagedBar]:
    out = []
    for i, d in enumerate(S):
        c = Decimal("100") + Decimal("0.2") * ((i * 7) % 5)
        if d >= EX:
            c = (c * ratio.denominator / ratio.numerator).quantize(Decimal("0.0001"))
        out.append(StagedBar(d, str(c), "100"))
    return out


CLEAN_EN = (
    f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
    f"Approved one bonus share for every ten shares held.\n"
    f"The ex-date is {EX}. Published on {PUB}.\n"
)

POOLED_EN = (
    f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
    f"Approved one bonus share for every ten shares held.\n"
    f"Fractional shares shall be rounded in favour of small holders until the distributable pool is exhausted.\n"
    f"The ex-date is {EX}. Published on {PUB}.\n"
)

CASH_EN = (
    f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
    f"Approved one bonus share for every ten shares held.\n"
    f"Fractional shares will be settled in cash in lieu at market price.\n"
    f"The ex-date is {EX}. Published on {PUB}.\n"
)

AR_FRAC = (
    f"شركة أسمنت. Security ISIN {ISIN} ordinary shares.\n"
    f"تقرر توزيع 1 سهم مجاني لكل 10 أسهم.\n"
    f"سيتم جبر الكسور لصالح صغار المساهمين لحين نفاد الكمية.\n"
    f"تاريخ الاستحقاق {EX}. نشر في {PUB}.\n"
)


def test_fractional_keywords_config_and_vocab():
    cfg = C.load_fractional_keywords()
    assert cfg["version"] == "fractional-keywords/1"
    assert len(cfg["config_sha256"]) == 64
    assert set(C.FRACTIONAL_HANDLINGS) == {
        "NONE_STATED",
        "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
        "ROUNDED_PER_HOLDER",
        "CASH_IN_LIEU",
        "SOLD_PROCEEDS_DISTRIBUTED",
        "OTHER_STATED",
    }


def test_none_stated_and_pooled_unblock_staging_with_explicit_basis(tmp_path):
    env = _Env(tmp_path)
    v_none = env.rec("N1", CLEAN_EN, fractional_handling="NONE_STATED")
    assert v_none["fractional_handling"] == "NONE_STATED"
    assert v_none["fractional_keywords_sha256"]
    out_none = N.evaluate([v_none], _bars(), CAL_ROWS, "s" * 64, CAL)
    act_none = out_none["actions"][0]
    assert act_none["result"] == "DROP_SEEN"
    assert act_none["multiplier_basis"] == "EXACT (no fractional clause stated)"
    assert act_none["fractional_handling"] == "NONE_STATED"

    v_pool = env.rec(
        "P1", POOLED_EN,
        fractional_handling="ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
        fractional_quote="Fractional shares shall be rounded in favour of small holders until the distributable pool is exhausted",
        pooled_exhaustion_stated=True,
    )
    out_pool = N.evaluate([v_pool], _bars(), CAL_ROWS, "s" * 64, CAL)
    act_pool = out_pool["actions"][0]
    assert act_pool["result"] == "DROP_SEEN"
    assert act_pool["multiplier_basis"] == "NOMINAL (pooled residual allocation not modelled)"
    assert act_pool["fractional_handling"] == "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED"


def test_unsupported_fractional_terms_and_missing_exhaustion_or_large_n_stay_not_tested(tmp_path):
    env = _Env(tmp_path)
    # Pool without explicit exhaustion statement -> NOT_TESTED UNSUPPORTED_TERMS
    v_no_ex = env.rec(
        "P2", POOLED_EN,
        fractional_handling="ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
        fractional_quote="Fractional shares shall be rounded in favour of small holders",
        pooled_exhaustion_stated=False,
    )
    a_no_ex = N.evaluate([v_no_ex], _bars(), CAL_ROWS, "s" * 64, CAL)["actions"][0]
    assert (a_no_ex["result"], a_no_ex["reason"]) == ("NOT_TESTED", "UNSUPPORTED_TERMS")

    # n > 20 -> NOT_TESTED UNSUPPORTED_TERMS
    body_25 = (
        f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
        f"Approved 1 bonus share for every 25 shares held.\n"
        f"Fractional shares shall be rounded in favour of small holders until the distributable pool is exhausted.\n"
        f"The ex-date is {EX}. Published on {PUB}.\n"
    )
    v_big_n = env.rec(
        "P25", body_25,
        convention="bonus-b-per-n/1", terms={"bonus_shares": 1, "per_held": 25},
        terms_quote="1 bonus share for every 25 shares held",
        fractional_handling="ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
        fractional_quote="Fractional shares shall be rounded in favour of small holders until the distributable pool is exhausted",
        pooled_exhaustion_stated=True,
    )
    a_big_n = N.evaluate([v_big_n], _bars(Fraction(26, 25)), CAL_ROWS, "s" * 64, CAL)["actions"][0]
    assert (a_big_n["result"], a_big_n["reason"]) == ("NOT_TESTED", "UNSUPPORTED_TERMS")

    # CASH_IN_LIEU -> NOT_TESTED UNSUPPORTED_TERMS
    v_cash = env.rec(
        "C1", CASH_EN,
        fractional_handling="CASH_IN_LIEU",
        fractional_quote="Fractional shares will be settled in cash in lieu at market price",
    )
    a_cash = N.evaluate([v_cash], _bars(), CAL_ROWS, "s" * 64, CAL)["actions"][0]
    assert (a_cash["result"], a_cash["reason"]) == ("NOT_TESTED", "UNSUPPORTED_TERMS")

    # NOT_RECORDED -> NOT_TESTED FRACTIONAL_HANDLING_NOT_RECORDED
    v_nr = env.rec("NR1", CLEAN_EN, fractional_handling="NOT_RECORDED")
    a_nr = N.evaluate([v_nr], _bars(), CAL_ROWS, "s" * 64, CAL)["actions"][0]
    assert (a_nr["result"], a_nr["reason"]) == ("NOT_TESTED", "FRACTIONAL_HANDLING_NOT_RECORDED")


def test_refuses_keyword_bypass_missing_quote_and_cross_version_disagreement(tmp_path):
    env = _Env(tmp_path)
    with pytest.raises(C.CaNoticeRefused, match="FRACTIONAL_KEYWORD"):
        env.rec("K1", CASH_EN, fractional_handling="NONE_STATED")
    with pytest.raises(C.CaNoticeRefused, match="FRACTIONAL_KEYWORD"):
        env.rec("K2", POOLED_EN, fractional_handling=None)
    with pytest.raises(C.CaNoticeRefused, match="FRACTIONAL_KEYWORD"):
        env.rec("K3", AR_FRAC, primary_language="ar", convention="bonus-b-per-n/1",
                terms={"bonus_shares": 1, "per_held": 10}, terms_quote="تقرر توزيع 1 سهم مجاني لكل 10 أسهم",
                fractional_handling="NONE_STATED",
                dates={"ex_date_stated": {"date": EX.isoformat(), "quote": f"تاريخ الاستحقاق {EX}"},
                       "notice_published_stated": {"date": PUB.isoformat(), "quote": f"نشر في {PUB}"}})
    with pytest.raises(C.CaNoticeRefused, match="fractional_quote"):
        env.rec("Q1", CASH_EN, fractional_handling="CASH_IN_LIEU")
    with pytest.raises(C.CaNoticeRefused, match="pooled_exhaustion_stated"):
        env.rec("E1", CASH_EN, fractional_handling="CASH_IN_LIEU",
                fractional_quote="Fractional shares will be settled in cash in lieu",
                pooled_exhaustion_stated=True)

    # Parallel conflict between English (NONE_STATED) and Arabic (ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED)
    ar_sha = env.cap_page("ar_frac.html", AR_FRAC)
    v_con = env.rec(
        "PC1", CLEAN_EN, fractional_handling="NONE_STATED",
        parallel_versions=[{
            "evidence": ar_sha, "language": "ar",
            "linkage_quote": f"Security ISIN {ISIN} ordinary shares",
            "convention": "bonus-b-per-n/1",
            "terms": {"bonus_shares": 1, "per_held": 10},
            "terms_quote": "تقرر توزيع 1 سهم مجاني لكل 10 أسهم",
            "dates": {"ex_date_stated": {"date": EX.isoformat(), "quote": f"تاريخ الاستحقاق {EX}"},
                      "notice_published_stated": {"date": PUB.isoformat(), "quote": f"نشر في {PUB}"}},
            "fractional_handling": "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
            "fractional_quote": "سيتم جبر الكسور لصالح صغار المساهمين لحين نفاد الكمية",
            "pooled_exhaustion_stated": True,
        }],
    )
    assert v_con["terms_status"] == "TERMS_CONFLICT"
    assert v_con["version_comparison"]["fractional_handling"] == "FRACTIONAL_HANDLING_DISAGREE"
    act_con = N.evaluate([v_con], _bars(), CAL_ROWS, "s" * 64, CAL)["actions"][0]
    assert act_con["result"] == "NOT_TESTED" and act_con["reason"] == "TERMS_CONFLICT"


def test_cli_record_fractional_flags(tmp_path):
    env = _Env(tmp_path)
    sha = env.cap_page("cli.html", POOLED_EN)
    with pytest.raises(SystemExit) as ex:
        cli.main([
            "staging", "ca-notice", "record",
            "--root", str(env.root), "--evidence-root", str(env.cap), "--sources", str(env.sources),
            "--isin", ISIN, "--action-key", "CLI1", "--evidence", sha,
            "--linkage-basis", "ISIN_IN_NOTICE", "--linkage-quote", f"Security ISIN {ISIN} ordinary shares",
            "--action-type", "BONUS", "--convention", "bonus-words/1",
            "--bonus-shares", "1", "--per-held", "10",
            "--terms-quote", "one bonus share for every ten shares held",
            "--ex-date-stated", EX.isoformat(), "--ex-date-stated-quote", f"The ex-date is {EX}",
            "--notice-published-stated", PUB.isoformat(), "--notice-published-stated-quote", f"Published on {PUB}",
            "--primary-language", "en", "--all-captured-versions-included",
            "--fractional-handling", "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
            "--fractional-quote", "Fractional shares shall be rounded in favour of small holders until the distributable pool is exhausted",
            "--pooled-exhaustion-stated",
            "--interpreted-by", "owner", "--recorded-by", "owner",
        ])
    assert ex.value.code == 0
    recs = C.load_versions(env.root, ISIN)
    assert len(recs) == 1
    assert recs[0]["fractional_handling"] == "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED"
    assert recs[0]["pooled_exhaustion_stated"] is True
    assert recs[0]["fractional_keywords_sha256"]
