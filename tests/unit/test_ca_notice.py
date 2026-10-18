"""DR-013 v1: notice records (versions, tiers, refusals) and the read-only local-consistency report. Synthetic tmp fixtures only:
no real notice, no data/ folder, no research home, no config/egx_calendar.csv."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from egxlab import cli
from egxlab.db.store import Store
from egxlab.ops import ca_notice as C
from egxlab.ops.owner_capture import capture
from egxlab.quant.panel import sun_thu_sessions
from egxlab.staging import notice_events as N
from egxlab.staging.core import EgxCalendar, StagedBar, StagedSeries, put_series

ISIN = "EGS00000A011"
WHEN = "2026-10-17T10:00:00+03:00"
EXCH, ISSUER_HOST, NEWS = "mcdr.example.eg", "ir.acme.example.eg", "news.example.com"
S = sun_thu_sessions(date(2025, 1, 5), 130)
EX, PREV = S[60], S[59]                      # a stated ex-session and the session before it
PUB = S[40]
CAL_HEADER = "kind,date,until,verification,source,note,primary_source\n"
COVERAGE = "coverage,2026-01-01,2026-12-31,UNVERIFIED,synthetic,synthetic,\n"


def page(url: str) -> str:
    return (f"Source {url}\nAcme Cement. Security ISIN {ISIN} ordinary shares.\n"
            "The board approved a bonus of 1 share for every 10 shares held.\nAlso stated as a bonus of 10% of capital.\n"
            "A share split of 6 for 1 was approved. A reverse split of 1 for 5 was approved.\n"
            "A share split of 103 for 100 was approved. A share split of 106 for 100 was approved.\n"
            "Bonus: one share for every ten shares held.\n"
            f"The ex-date is {EX}. Entitlement is for holders at the close of {PREV}. Published on {PUB}.\n"
            f"Another ex-date is {S[63]}. A third ex-date is {S[100]}. First-bar ex-date is {S[0]}. Friday ex-date is "
            f"{S[60] + timedelta(days=(4 - S[60].weekday()) % 7)}.\n"
            f"Bonus: 0.1 share per share held. Earlier ex-date is {EX - timedelta(days=10)}.\n"
            f"Acme investor relations site {ISSUER_HOST} is the issuer's own site.\n")


class Env:
    def __init__(self, tmp: Path):
        self.tmp, self.cap, self.root = tmp, tmp / "oc", tmp / "notices"
        self.sources = tmp / "sources.json"
        self.set_hosts([EXCH])

    def set_hosts(self, hosts: list[str]) -> None:
        self.sources.write_text(json.dumps({"version": 1, "exchange_or_depository_hosts": hosts}), encoding="utf-8")

    def capture(self, host: str = EXCH, path: str = "n.html", url: str | None = None) -> str:
        url = url or f"https://{host}/{path}"
        f = self.tmp / f"{hashlib.sha1(url.encode()).hexdigest()[:8]}.txt"
        f.write_text(page(url), encoding="utf-8")
        return capture(rule_id="ca-notice", file=f, url=url, captured_at=WHEN, captured_by="owner", browser="x", root=self.cap)[0]["sha256"]

    def kw(self, key="A1", **over):
        d = {"isin": ISIN, "action_key": key, "evidence": self.capture(), "linkage_basis": "ISIN_IN_NOTICE",
             "linkage_quote": f"Security ISIN {ISIN} ordinary shares", "action_type": "BONUS", "convention": "bonus-b-per-n/1",
             "terms": {"bonus_shares": 1, "per_held": 10}, "terms_quote": "a bonus of 1 share for every 10 shares held",
             "dates": {"ex_date_stated": {"date": EX.isoformat(), "quote": f"The ex-date is {EX}"},
                       "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}},
             "interpreted_by": "owner", "recorded_by": "owner", "capture_root": self.cap, "sources_path": self.sources}
        d.update(over)
        return d

    def record(self, key="A1", **over):
        return C.record_notice(self.root, **self.kw(key, **over))[0]

    def register(self, host=ISSUER_HOST, **over):
        kw = {"isin": ISIN, "issuer_name": "Acme Cement", "host": host, "evidence": self.capture(ISSUER_HOST, "profile.html"),
              "quote": f"Acme investor relations site {ISSUER_HOST}", "recorded_by": "owner", "capture_root": self.cap}
        kw.update(over)
        return C.register_issuer(self.root, **kw)[0]


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def bars(n=130, drop_at=None, ratio=Fraction(11, 10), zero=(), skip=(), flags=None) -> list[StagedBar]:
    out = []
    for i, d in enumerate(sun_thu_sessions(date(2025, 1, 5), n)):
        if d in skip:
            continue
        c = Decimal("100") + Decimal("0.2") * ((i * 7) % 5)
        if drop_at and d >= drop_at:
            c = (c * ratio.denominator / ratio.numerator).quantize(Decimal("0.0001"))
        out.append(StagedBar(d, str(c), "0" if d in zero else "100", flags=list((flags or {}).get(d, []))))
    return out


def cal_rows(*rows: str) -> list[dict[str, str]]:
    import csv
    return list(csv.DictReader((CAL_HEADER + COVERAGE + "".join(rows)).splitlines()))


def holiday(d: date, status: str) -> str:
    return f"holiday,{d},,{status},synthetic,synthetic,\n"


CAL = EgxCalendar(frozenset(), date(2026, 1, 1), date(2026, 12, 31), "UNVERIFIED")


def run(versions, b, rows=None, cal=CAL, sha="s" * 64):
    return N.evaluate(versions, b, rows if rows is not None else cal_rows(), sha, cal)


def one(out, key="A1"):
    return next(a for a in out["actions"] if a["action_key"] == key)


# --------------------------------------------------------------------------------------------------------- 1. ratios
def test_ratios_are_exact_fractions_and_a_reverse_split_is_recorded_not_tested(env):
    bonus = env.record("B")
    assert (bonus["share_multiplier"], bonus["price_multiplier"]) == ("11/10", "10/11") and bonus["convention"] == "bonus-b-per-n/1"
    pct = env.record("P", convention="bonus-percent/1", terms={"bonus_percent": 10}, terms_quote="a bonus of 10% of capital")
    assert (pct["share_multiplier"], pct["price_multiplier"]) == ("11/10", "10/11")
    split = env.record("S", action_type="SPLIT", convention="split-after-before/1", terms={"shares_after": 6, "shares_before": 1},
                       terms_quote="A share split of 6 for 1")
    assert (split["share_multiplier"], split["price_multiplier"]) == ("6/1", "1/6")
    rev = env.record("R", action_type="REVERSE_SPLIT", convention="split-after-before/1",
                     terms={"shares_after": 1, "shares_before": 5}, terms_quote="A reverse split of 1 for 5")
    assert rev["share_multiplier"] == "1/5" and rev["research_only"] is True and rev["attestation"].startswith("OWNER_ASSERTED origin")
    out = run([rev], bars(drop_at=EX))
    assert one(out, "R")["reason"] == "UNSUPPORTED_TERMS" and one(out, "R")["result"] == "NOT_TESTED"
    assert one(run([bonus], bars(drop_at=EX)), "B")["result"] == "DROP_SEEN"
    assert {a["reason"] for a in run([bonus, pct], bars(drop_at=EX))["actions"]} == {"overlapping documented actions"}


# ------------------------------------------------------------------------------------------------------- 2. refusals
BAD = {
    "zero": dict(terms={"bonus_shares": 0, "per_held": 10}),
    "negative": dict(terms={"bonus_shares": -1, "per_held": 10}),
    "missing": dict(terms={"bonus_shares": 1}),
    "non_integer": dict(terms={"bonus_shares": 1.5, "per_held": 10}),
    "integers_not_in_quote": dict(terms={"bonus_shares": 2, "per_held": 10}),
    "unknown_type": dict(action_type="MERGER"),
    "unknown_convention": dict(convention="made-up/1"),
    "convention_does_not_fit": dict(action_type="SPLIT"),
    "quote_not_in_page": dict(terms_quote="a bonus of 1 share for every 10 shares, approved by nobody"),
    "linkage_unstated": dict(linkage_quote="Acme Cement ordinary shares are mentioned here"),
    "name_match_alone": dict(linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN"),
    "no_published_date": dict(dates={"ex_date_stated": {"date": EX.isoformat(), "quote": f"The ex-date is {EX}"}}),
    "date_not_in_quote": dict(dates={"notice_published_stated": {"date": "2025-01-01", "quote": f"Published on {PUB}"}}),
    "date_not_iso": dict(dates={"notice_published_stated": {"date": "5 Jan 2025", "quote": f"Published on {PUB}"}}),
    "split_not_greater": dict(action_type="SPLIT", convention="split-after-before/1",
                              terms={"shares_after": 1, "shares_before": 5}, terms_quote="A reverse split of 1 for 5"),
    "words_only_terms": dict(terms={"bonus_shares": 1, "per_held": 10}, terms_quote="one share for every ten shares held"),
    "percent_without_sign": dict(convention="bonus-percent/1", terms={"bonus_percent": 10}, terms_quote="a bonus of 1 share for every 10"),
    "dividend_with_terms": dict(action_type="CASH_DIVIDEND"),
    "missing_reason": dict(kind="CORRECTION", supersedes="x" * 64),
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_refusals(env, name):
    with pytest.raises(C.CaNoticeRefused):
        env.record(**BAD[name])
    assert not (env.root / f"{ISIN}.jsonl").exists()


@pytest.mark.parametrize("url", [f"https://sub.{EXCH}/n.html", f"https://{EXCH.upper()}.evil.example/n.html",
                                 "https://mücdr.example.eg/n.html", "https://xn--mcdr-5qa.example.eg/n.html", f"https://{EXCH}./n.html"])
def test_hosts_must_match_exactly_and_idn_is_refused(env, url):
    with pytest.raises(C.CaNoticeRefused):
        env.record(evidence=env.capture(url=url))


def test_unregistered_issuer_host_is_refused_and_republisher_is_corroborating_only(env):
    with pytest.raises(C.CaNoticeRefused, match="not on the exchange"):
        env.record(evidence=env.capture(NEWS))
    with pytest.raises(C.CaNoticeRefused, match="not on the exchange"):
        env.record(evidence=env.capture(ISSUER_HOST))                       # vendor/issuer host that is not registered
    rep = env.record(evidence=env.capture(NEWS), republisher=True)
    assert rep["tier"] == "REPUBLISHER"
    assert one(run(C.load_versions(env.root, ISIN), bars(drop_at=EX)))["reason"] == "CORROBORATING_ONLY"


def test_capture_that_does_not_load_or_was_modified_is_refused(env):
    sha = env.capture()
    with pytest.raises(C.CaNoticeRefused, match="capture does not load"):
        env.record(evidence="f" * 64)
    next((env.cap / "ca-notice").glob("*.txt")).write_text("tampered", encoding="utf-8")
    with pytest.raises(C.CaNoticeRefused, match="modified"):
        env.record(evidence=sha)


# ------------------------------------------------------------------------------------------------------- 4. history
def test_correction_withdrawal_and_preserved_history(env):
    a = env.record("A1")
    with pytest.raises(C.CaNoticeRefused, match="already has a version"):
        env.record("A1")
    fix = env.record("A1", kind="CORRECTION", supersedes=a["record_id"], reason="owner misread the ratio",
                     relation_quote="Published on", terms={"bonus_shares": 1, "per_held": 10})
    cur = C.current_versions(C.load_versions(env.root, ISIN))["A1"]
    assert [v["record_id"] for v in cur["current"]] == [fix["record_id"]] and cur["superseded"] == [a["record_id"]]
    with pytest.raises(C.CaNoticeRefused, match="already superseded"):
        env.record("A1", kind="CORRECTION", supersedes=a["record_id"], reason="again")
    env.record("A1", kind="WITHDRAWAL", supersedes=fix["record_id"], reason="notice cancelled")
    assert len(C.load_versions(env.root, ISIN)) == 3                                  # nothing rewritten or dropped
    out = run(C.load_versions(env.root, ISIN), bars(drop_at=EX))
    assert one(out)["reason"] == "WITHDRAWN" and one(out)["superseded_ids"] == [a["record_id"], fix["record_id"]]


def test_supersedes_must_be_known_and_of_the_same_action_key(env):
    a = env.record("A1")
    b = env.record("B1")
    with pytest.raises(C.CaNoticeRefused, match="another action_key"):
        env.record("A1", kind="CORRECTION", supersedes=b["record_id"], reason="wrong key")
    with pytest.raises(C.CaNoticeRefused, match="not a recorded version"):
        env.record("A1", kind="CORRECTION", supersedes="0" * 64, reason="unknown")
    with pytest.raises(C.CaNoticeRefused, match="RECORD|already has"):
        env.record("A1", supersedes=a["record_id"])


def test_two_current_versions_are_ambiguous_and_no_relation_is_inferred(env):
    a, b = env.record("A1"), env.record("A2")                                          # identical terms, different keys
    assert len(C.current_versions([a, b])) == 2
    other = {**a, "recorded_at": "2030-01-01T00:00:00+00:00"}
    other["record_id"] = C._id(other, "record_id")
    with (env.root / f"{ISIN}.jsonl").open("a", encoding="utf-8") as fh:               # a valid second current version, no supersedes
        fh.write(C._canon(other) + "\n")
    cur = C.current_versions(C.load_versions(env.root, ISIN))
    assert cur["A1"]["status"] == "AMBIGUOUS" and cur["A2"]["status"] == "CURRENT"
    out = run(C.load_versions(env.root, ISIN), bars(drop_at=EX))
    assert one(out)["reason"] == "DATE_AMBIGUOUS" and len(one(out)["records"]) == 2
    assert one(out, "A2")["reason"] != "DATE_AMBIGUOUS"


def test_modified_history_is_refused_and_an_identical_append_is_a_no_op(env):
    rec = env.record("A1")
    path = env.root / f"{ISIN}.jsonl"
    assert C._append(path, rec, "record_id") is False and len(C.load_versions(env.root, ISIN)) == 1
    path.write_text(path.read_text(encoding="utf-8").replace('"interpreted_by":"owner"', '"interpreted_by":"someone"'), encoding="utf-8")
    with pytest.raises(C.CaNoticeRefused, match="modified"):
        C.load_versions(env.root, ISIN)
    path.write_text("not json\n", encoding="utf-8")
    with pytest.raises(C.CaNoticeRefused, match="modified"):
        C.load_versions(env.root, ISIN)


# --------------------------------------------------------------------------------- 5/6. dates and session context
CUTOFF = {"entitlement_cutoff_stated": {"date": PREV.isoformat(), "quote": f"holders at the close of {PREV}"},
          "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}}


def test_stated_drop_is_drop_seen_and_a_stated_no_move_is_no_drop(env):
    v = [env.record("A1")]
    seen = one(run(v, bars(drop_at=EX)))
    assert (seen["result"], seen["session_basis"], seen["effective_session"]) == ("DROP_SEEN", "STATED", EX.isoformat())
    flat = one(run(v, bars()))
    assert flat["result"] == "NO_DROP" and flat["interpretation"] == \
        "heuristic NO_DROP: inconsistent with the stated session under the existing heuristic (not proof)"


def test_derived_session_is_a_research_assumption_and_its_no_move_only_contradicts_the_assumption(env):
    v = [env.record("A1", dates=CUTOFF)]
    seen = one(run(v, bars(drop_at=EX)))
    assert (seen["result"], seen["session_basis"], seen["effective_session"]) == ("DROP_SEEN", "RESEARCH_ASSUMPTION", EX.isoformat())
    flat = one(run(v, bars()))
    assert flat["result"] == "NO_DROP" and flat["interpretation"] == \
        "heuristic NO_DROP: inconsistent with the assumed session; withholds, not a basis contradiction (not proof)"


def test_neither_date_gives_no_effective_session(env):
    v = [env.record("A1", dates={"notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})]
    assert (one(run(v, bars(drop_at=EX)))["reason"]) == "NO_EFFECTIVE_SESSION"


def test_weekend_between_bars_is_accepted_but_other_missing_days_need_a_verified_holiday_row(env):
    v = [env.record("A1")]
    adjacent = one(run(v, bars(drop_at=EX)))                                           # weekend days between bars are Fri/Sat
    assert adjacent["result"] == "DROP_SEEN"
    assert all(x["status"] == "FRI_SAT_WEEKEND_ASSUMPTION" for x in adjacent["intervening_days"])
    gap_bars = bars(drop_at=EX, skip={S[59]})                                          # prev = S[58]; S[59] is a Sun-Thu day
    for rows, result in (([], "NOT_TESTED"), ([holiday(S[59], "UNVERIFIED")], "NOT_TESTED"),
                         ([holiday(S[59], "VERIFIED")], "DROP_SEEN"), ([holiday(S[59], "VERIFIED_OWNER_CAPTURE")], "DROP_SEEN")):
        r = one(run(v, gap_bars, cal_rows(*rows)))                                     # 2025 days: outside the 2026 coverage
        assert r["result"] == result and (result == "DROP_SEEN" or r["reason"] == "SESSION_UNCERTAIN"), r


def test_calendar_status_change_changes_the_recorded_sha_and_day_status(env):
    v = [env.record("A1")]
    b = bars(drop_at=EX, skip={S[59]})
    results = []
    for status in ("UNVERIFIED", "VERIFIED_OWNER_CAPTURE"):
        rows = cal_rows(holiday(S[59], status))
        csv_text = CAL_HEADER + COVERAGE + holiday(S[59], status)
        results.append(one(run(v, b, rows, sha=hashlib.sha256(csv_text.encode()).hexdigest())))
    assert results[0]["reason"] == "SESSION_UNCERTAIN" and results[1]["result"] == "DROP_SEEN"
    assert results[0]["calendar"]["csv_sha256"] != results[1]["calendar"]["csv_sha256"]
    assert {"date": S[59].isoformat(), "status": "VERIFIED_OWNER_CAPTURE"} in results[1]["intervening_days"]
    assert results[1]["calendar"]["coverage"]["until"] == "2026-12-31"


def test_short_history_and_gap_are_inconclusive(env):
    v = [env.record("A1")]
    short = one(run(v, [x for x in bars(drop_at=EX) if S[55] <= x.session <= S[70]]))
    assert short["result"] == "INCONCLUSIVE" and "no daily sigma" in short["reason"]
    # gap: six Sun-Thu days carry VERIFIED rows (context passes) but the calendar object counts them as sessions. In production both
    # come from one CSV so the heuristic's own gap rule cannot be reached; this checks the result is passed through unchanged.
    skip = set(S[54:60])
    gap = one(run(v, bars(drop_at=EX, skip=skip), cal_rows(*(holiday(d, "VERIFIED") for d in skip))))
    assert gap["result"] == "INCONCLUSIVE" and gap["reason"].startswith("gap:")


# ---------------------------------------------------------------------------------------- 9. review regressions
def _split(env, key, a, c, ex, quote):
    return env.record(key, action_type="SPLIT", convention="split-after-before/1", terms={"shares_after": a, "shares_before": c},
                      terms_quote=quote, dates={"ex_date_stated": {"date": ex.isoformat(), "quote": f"ex-date is {ex}"},
                                                "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})


def test_overlap_same_date_wrong_ratio_duplicates_and_three_days_apart_are_inconclusive_in_either_order(env):
    six = Fraction(106, 100)
    a = _split(env, "X103", 103, 100, EX, "A share split of 103 for 100")
    b = _split(env, "X106", 106, 100, EX, "A share split of 106 for 100")
    assert one(run([b], bars(drop_at=EX, ratio=six)), "X106")["result"] == "DROP_SEEN"     # alone, the 106/100 record fits
    for order in ([a, b], [b, a]):
        out = run(order, bars(drop_at=EX, ratio=six))
        assert {x["reason"] for x in out["actions"]} == {"overlapping documented actions"}
        assert {x["result"] for x in out["actions"]} == {"INCONCLUSIVE"}
    c = env.record("NEAR", dates={"ex_date_stated": {"date": S[63].isoformat(), "quote": f"Another ex-date is {S[63]}"},
                                  "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})
    d = env.record("FAR", dates={"ex_date_stated": {"date": S[100].isoformat(), "quote": f"A third ex-date is {S[100]}"},
                                 "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})
    for order in ([a, c], [c, a]):
        out = run(order, bars(drop_at=EX))
        assert [x["result"] for x in out["actions"]] == ["INCONCLUSIVE", "INCONCLUSIVE"]
    assert one(run([a, d], bars(drop_at=EX, ratio=Fraction(103, 100))), "FAR")["reason"] != "overlapping documented actions"


def test_stale_or_zero_volume_bar_is_session_uncertain_not_no_drop(env):
    v = [env.record("A1")]
    for b in (bars(zero={EX}), bars(zero={PREV}), bars(flags={EX: ["STALE_CARRY"]}), bars(flags={PREV: ["quarantined"]})):
        r = one(run(v, b))
        assert (r["result"], r["reason"]) == ("NOT_TESTED", "SESSION_UNCERTAIN"), r


def test_a_missing_bar_or_first_bar_event_is_never_slid(env):
    v = [env.record("A1")]
    r = one(run(v, bars(drop_at=EX, skip={EX})))                                       # stated date has no bar
    assert (r["result"], r["reason"]) == ("NOT_TESTED", "SESSION_UNCERTAIN") and "no bar on the effective session" in r["detail"]
    fri = S[60] + timedelta(days=(4 - S[60].weekday()) % 7)
    v2 = [env.record("FRI", dates={"ex_date_stated": {"date": fri.isoformat(), "quote": f"Friday ex-date is {fri}"},
                                   "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})]
    assert one(run(v2, bars(drop_at=EX)), "FRI")["reason"] == "SESSION_UNCERTAIN"
    v3 = [env.record("FIRST", dates={"ex_date_stated": {"date": S[0].isoformat(), "quote": f"First-bar ex-date is {S[0]}"},
                                     "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})]
    assert one(run(v3, bars()), "FIRST")["reason"] == "OUTSIDE_SERIES_WINDOW"
    assert one(run(v, bars()[:50]))["reason"] == "OUTSIDE_SERIES_WINDOW"               # after the last bar


def test_percent_bonus_and_words_only_terms(env):
    assert env.record("P", convention="bonus-percent/1", terms={"bonus_percent": 10},
                      terms_quote="a bonus of 10% of capital")["share_multiplier"] == "11/10"
    with pytest.raises(C.CaNoticeRefused, match="record the action as OTHER"):
        env.record("W", terms={"bonus_shares": 1, "per_held": 10}, terms_quote="one share for every ten shares held")
    words = env.record("W", action_type="OTHER", convention=None, terms={}, terms_quote=None)
    assert words["share_multiplier"] is None
    assert one(run([words], bars(drop_at=EX)), "W")["reason"] == "UNSUPPORTED_TERMS"


def test_tier_is_frozen_and_registered_at_is_set_by_the_lab(env):
    before = datetime.now().astimezone() - timedelta(seconds=5)
    reg = env.register()
    assert before <= datetime.fromisoformat(reg["registered_at"]) <= datetime.now().astimezone() + timedelta(seconds=5)
    old = env.record("I1", evidence=env.capture(ISSUER_HOST, "notice.html"))
    assert old["tier"] == "ISSUER_REGISTERED" and old["registry_entry_id"] == reg["entry_id"]
    env.register(revoke=True)
    env.set_hosts([EXCH, ISSUER_HOST])
    new = env.record("I2", evidence=env.capture(ISSUER_HOST, "other.html"))
    assert new["tier"] == "EXCHANGE_OR_DEPOSITORY" and new["host_list_sha256"] != old["host_list_sha256"]
    again = next(v for v in C.load_versions(env.root, ISIN) if v["action_key"] == "I1")
    assert (again["tier"], again["registry_entry_id"], again["host_list_sha256"]) == \
           (old["tier"], old["registry_entry_id"], old["host_list_sha256"])
    with pytest.raises(TypeError):
        C.register_issuer(env.root, registered_at="2020-01-01T00:00:00+00:00", isin=ISIN, issuer_name="x", host=ISSUER_HOST,
                          evidence="x", quote="x", recorded_by="x")


def test_registry_entry_needs_a_verbatim_quote_with_the_host_and_issuer_class_linkage_needs_registration(env):
    with pytest.raises(C.CaNoticeRefused, match="does not contain the host"):
        env.register(quote="Acme Cement. Security ISIN")
    with pytest.raises(C.CaNoticeRefused, match="verbatim"):
        env.register(quote=f"invented sentence naming {ISSUER_HOST}")
    with pytest.raises(C.CaNoticeRefused, match="IDN|exact"):
        env.register(host="xn--mcdr-5qa.example.eg")
    with pytest.raises(C.CaNoticeRefused, match="ISSUER_REGISTERED"):
        env.record(linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    env.register()
    ok = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                    linkage_quote="Acme Cement. Security ISIN")
    assert ok["tier"] == "ISSUER_REGISTERED" and ok["linkage_basis"] == "ISSUER_AND_CLASS_IN_NOTICE"
    assert ok["issuer_name"] == "Acme Cement" and ok["share_class_basis"] == "OWNER_ASSERTED"
    with pytest.raises(C.CaNoticeRefused, match="registered issuer name"):             # verbatim, but without the issuer name
        env.record("Z", evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                   linkage_quote="The board approved a bonus of 1 share")


# ---------------------------------------------------------------------------------------- 7/8. report and lineage
def _store(tmp: Path) -> Path:
    s = Store.open(tmp / "store" / "review.sqlite")
    put_series(s, StagedSeries(source="EGX_PUBLIC_BETA", source_symbol="ACME.CA", isin=ISIN, currency="EGP", price_basis="UNKNOWN",
                               raw_sha256="a" * 64, fetched_at="2025-08-01T17:30:00+00:00", bars=bars(drop_at=EX), raw_verified=True))
    s.close()
    return tmp / "store" / "review.sqlite"


def test_report_is_read_only_and_carries_lineage_and_the_heuristic_statement(env, capsys):
    env.record("A1")
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    sha = hashlib.sha256(store.read_bytes()).hexdigest()
    out = env.tmp / "reports" / "r1"
    cli_args = ["staging", "ca-notice", "report", "--store", str(store), "--isin", ISIN, "--out", str(out), "--root", str(env.root),
                "--calendar", str(cal)]
    with pytest.raises(SystemExit) as e:
        cli.main(cli_args)
    text = capsys.readouterr().out
    assert e.value.code == 0 and "coverage: NOT EVALUATED; series suitability: unchanged" in text
    assert "not proof of the true price basis" in text
    assert hashlib.sha256(store.read_bytes()).hexdigest() == sha
    doc = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert doc["notice_file_sha256"] == hashlib.sha256((env.root / f"{ISIN}.jsonl").read_bytes()).hexdigest()
    assert doc["issuer_registry_sha256"] is None
    assert doc["store_sha256"] == sha and doc["coverage"] == "NOT_EVALUATED" and len(doc["versions"]) == 1
    ev = doc["series"][0]["evaluation"]
    assert doc["series"][0]["series_id"] and ev["series_suitability"].startswith("unchanged") and ev["policy"] == "ca-notice-eval/1"
    a = ev["actions"][0]
    assert a["result"] == "DROP_SEEN" and a["test"]["bar_before"] == PREV.isoformat()
    for k in ("record_id", "evidence_sha256", "host", "tier", "url", "host_list_sha256", "captured_at"):
        assert a["records"][0][k], k
    assert a["calendar"]["csv_sha256"] == hashlib.sha256(cal.read_bytes()).hexdigest() and a["calendar"]["coverage"]["until"] == "2026-12-31"
    assert a["session_basis"] == "STATED" and a["intervening_days"] is not None
    with pytest.raises(C.CaNoticeRefused, match="already exists"):                      # a second run into the same folder
        C.report(store_path=store, isin=ISIN, out=out, root=env.root, calendar=cal)


@pytest.mark.parametrize("parts", [("Research_Home_X", "r"), ("Egx_Collection_V1", "r"), ("research_home_v14", "r"), ("x", "egx_collection_v1", "r"), ("docs", "evidence", "r")])
def test_report_refuses_protected_out_paths(env, parts):
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    out = env.tmp.joinpath(*parts)
    with pytest.raises(C.CaNoticeRefused):
        C.report(store_path=store, isin=ISIN, out=out, root=env.root, calendar=cal)
    assert not out.exists()


def test_report_aborts_if_the_store_changes(env, monkeypatch):
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    real = N.evaluate

    def touch(*a, **k):
        with store.open("ab") as fh:
            fh.write(b"x")
        return real(*a, **k)
    monkeypatch.setattr(N, "evaluate", touch)
    with pytest.raises(RuntimeError, match="changed during a read-only report"):
        C.report(store_path=store, isin=ISIN, out=env.tmp / "o", root=env.root, calendar=cal)


# --------------------------------------------------------------------------------------------------------- the CLI
def test_cli_record_correct_withdraw_and_register(env, capsys):
    def run_cli(*args):
        with pytest.raises(SystemExit) as e:
            cli.main(["staging", "ca-notice", *args])
        return e.value.code, capsys.readouterr().out

    common = ["--root", str(env.root), "--evidence-root", str(env.cap), "--sources", str(env.sources), "--isin", ISIN,
              "--linkage-basis", "ISIN_IN_NOTICE", "--linkage-quote", f"Security ISIN {ISIN} ordinary shares",
              "--interpreted-by", "owner", "--recorded-by", "owner"]
    dates = ["--ex-date-stated", str(EX), "--ex-date-stated-quote", f"The ex-date is {EX}", "--notice-published-stated", str(PUB),
             "--notice-published-stated-quote", f"Published on {PUB}"]
    terms = ["--action-type", "BONUS", "--convention", "bonus-b-per-n/1", "--bonus-shares", "1", "--per-held", "10",
             "--terms-quote", "a bonus of 1 share for every 10 shares held"]
    ev = ["--evidence", env.capture()]
    code, text = run_cli("record", "--action-key", "A1", *common, *ev, *terms, *dates)
    assert code == 0 and "recorded: RECORD" in text
    rid = C.load_versions(env.root, ISIN)[0]["record_id"]
    code, text = run_cli("record", "--action-key", "A1", *common, *ev, *terms, *dates)
    assert code == 2 and text.startswith("REFUSED")
    code, _ = run_cli("correct", "--action-key", "A1", "--supersedes", rid, "--reason", "fix", *common, *ev, *terms, *dates)
    assert code == 0
    code, text = run_cli("register-issuer", "--root", str(env.root), "--evidence-root", str(env.cap), "--isin", ISIN,
                         "--issuer-name", "Acme", "--host", ISSUER_HOST, "--evidence", env.capture(ISSUER_HOST, "p.html"),
                         "--quote", f"Acme investor relations site {ISSUER_HOST}", "--recorded-by", "owner")
    assert code == 0 and "REGISTER" in text


# ----------------------------------------------------------------------------------------------- review fixes (F1-F8)
def _dup(env, key, **over):
    return env.record(key, action_type="SPLIT", convention="split-after-before/1", terms={"shares_after": 106, "shares_before": 100},
                      terms_quote="A share split of 106 for 100", **over)


@pytest.mark.parametrize("kind", ["republisher", "ambiguous", "reverse_split"])
def test_an_excluded_duplicate_on_the_same_session_still_blocks_the_supporting_action(env, kind):
    six = Fraction(106, 100)
    sup = _split(env, "SUP", 103, 100, EX, "A share split of 103 for 100")
    if kind == "republisher":
        other = [_dup(env, "DUP", evidence=env.capture(NEWS), republisher=True)]
    elif kind == "reverse_split":
        other = [env.record("DUP", action_type="REVERSE_SPLIT", convention="split-after-before/1",
                            terms={"shares_after": 1, "shares_before": 5}, terms_quote="A reverse split of 1 for 5")]
    else:
        first = _dup(env, "DUP")
        twin = {**first, "recorded_at": "2030-01-01T00:00:00+00:00"}
        twin["record_id"] = C._id(twin, "record_id")
        other = [first, twin]
    for order in ([sup, *other], [*other, sup]):
        r = one(run(order, bars(drop_at=EX, ratio=six)), "SUP")
        assert (r["result"], r["reason"]) == ("INCONCLUSIVE", "overlapping documented actions"), r


def test_overlap_at_exactly_the_limit_and_a_derived_action_with_a_missing_bar_gap(env):
    from egxlab.staging.collection import EVENT_OVERLAP_DAYS
    a = env.record("A1")
    early = EX - timedelta(days=EVENT_OVERLAP_DAYS)
    b = env.record("EARLY", dates={"ex_date_stated": {"date": early.isoformat(), "quote": f"Earlier ex-date is {early}"},
                                   "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})
    assert {x["result"] for x in run([a, b], bars(drop_at=EX))["actions"]} == {"INCONCLUSIVE"}
    # derived: the first BAR after X is far later (bars missing) but the first Sun-Thu day after X is EX, exactly 10 days from EARLY
    d = env.record("DER", dates=CUTOFF)
    out = run([d, b], bars(drop_at=S[64], skip=set(S[60:64])))
    assert (one(out, "DER")["result"], one(out, "DER")["reason"]) == ("INCONCLUSIVE", "overlapping documented actions")


def test_the_bar_cross_check_never_accepts_other_bars(env, monkeypatch):
    v = [env.record("A1")]
    fake = [{"result": "DROP_SEEN", "reason": "x", "bar_before": "2000-01-01", "first_bar_on_or_after": EX.isoformat()}]
    monkeypatch.setattr(N, "event_drop_tests", lambda *a, **k: fake)
    r = one(run(v, bars(drop_at=EX)))
    assert (r["result"], r["reason"]) == ("NOT_TESTED", "SESSION_UNCERTAIN")
    monkeypatch.setattr(N, "event_drop_tests", lambda *a, **k: [])
    assert one(run(v, bars(drop_at=EX)))["reason"] == "SESSION_UNCERTAIN"


def test_a_derived_session_needs_a_bar_on_the_cutoff_itself(env):
    v = [env.record("A1", dates=CUTOFF)]
    r = one(run(v, bars(drop_at=EX, skip={PREV})))
    assert (r["result"], r["reason"]) == ("NOT_TESTED", "SESSION_UNCERTAIN") and "no bar on the previous session" in r["detail"]


def test_bonus_percent_needs_its_percent_sign_and_isin_must_be_in_the_linkage_quote(env):
    with pytest.raises(C.CaNoticeRefused):
        env.record("P", convention="bonus-percent/1", terms={"bonus_percent": 10}, terms_quote="0.1 share per share held")
    with pytest.raises(C.CaNoticeRefused, match="does not contain"):
        env.record("L", linkage_quote="The board approved a bonus of 1 share")           # the ISIN is on the page, not in the quote


def test_reverse_split_needs_fewer_shares_after_and_non_ascii_urls_are_refused(env):
    with pytest.raises(C.CaNoticeRefused, match="shares_after"):
        env.record("R", action_type="REVERSE_SPLIT", convention="split-after-before/1",
                   terms={"shares_after": 6, "shares_before": 1}, terms_quote="A share split of 6 for 1")
    env.set_hosts(["kmcdr.example.eg"])                                                   # KELVIN SIGN U+212A folds to "k"
    with pytest.raises(C.CaNoticeRefused, match="ASCII"):
        env.record("K", evidence=env.capture(url="https://\u212amcdr.example.eg/n.html"))


def test_registry_revoke_alone_blocks_a_later_record_on_that_host(env):
    env.register()
    assert env.record("I1", evidence=env.capture(ISSUER_HOST, "a.html"))["tier"] == "ISSUER_REGISTERED"
    env.register(revoke=True)
    with pytest.raises(C.CaNoticeRefused, match="not on the exchange"):
        env.record("I2", evidence=env.capture(ISSUER_HOST, "b.html"))


def test_report_uses_a_read_only_store_and_refuses_a_relative_path_into_a_home(env, monkeypatch):
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    sneaky = env.tmp / "ok" / ".." / "research_home_v14" / "r"
    with pytest.raises(C.CaNoticeRefused):
        C.report(store_path=store, isin=ISIN, out=sneaky, root=env.root, calendar=cal)
    calls = []
    real = Store.open_readonly.__func__
    monkeypatch.setattr(Store, "open_readonly", classmethod(lambda cls, p: calls.append(p) or real(cls, p)))
    monkeypatch.setattr(Store, "open", classmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError("opened writable"))))
    C.report(store_path=store, isin=ISIN, out=env.tmp / "fine", root=env.root, calendar=cal)
    assert calls == [store]


def test_the_rule_id_option_is_gone(env, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["staging", "ca-notice", "record", "--rule-id", "other"])
    assert e.value.code == 2
