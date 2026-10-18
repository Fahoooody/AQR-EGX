"""Reviewer probes (scratch only). Each prints what it observed; asserts describe the CURRENT behaviour being demonstrated."""
from __future__ import annotations

import json
import os
from datetime import timedelta
from fractions import Fraction
from pathlib import Path

import pytest

from egxlab.ops import ca_notice as C
from egxlab.ops.owner_capture import capture
from tests.unit.test_ca_notice import (EX, ISIN, ISSUER_HOST, NEWS, PREV, PUB, S, WHEN, Env, _split, bars, cal_rows, one, run,
                                       CAL_HEADER, COVERAGE, _store)


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_p1_republisher_duplicate_does_not_trigger_overlap(env):
    """DR s3 overlap: 'all current records of the ISIN, same date included'. 103/100 supporting + 106/100 republisher, real 6% move."""
    a = _split(env, "X103", 103, 100, EX, "A share split of 103 for 100")
    rep = env.record("X106", evidence=env.capture(NEWS), republisher=True, action_type="SPLIT", convention="split-after-before/1",
                     terms={"shares_after": 106, "shares_before": 100}, terms_quote="A share split of 106 for 100")
    out = run([a, rep], bars(drop_at=EX, ratio=Fraction(106, 100)))
    print("P1", [(x["action_key"], x["result"], x["reason"]) for x in out["actions"]])
    assert one(out, "X103")["result"] == "DROP_SEEN"          # wrong-ratio record passes against a 6% move


def test_p1b_ambiguous_duplicate_does_not_trigger_overlap(env):
    a = _split(env, "X103", 103, 100, EX, "A share split of 103 for 100")
    b = _split(env, "AMB", 106, 100, EX, "A share split of 106 for 100")
    b2 = {**b, "recorded_at": "2030-01-01T00:00:00+00:00"}
    b2["record_id"] = C._id(b2, "record_id")
    out = run([a, b, b2], bars(drop_at=EX, ratio=Fraction(106, 100)))
    print("P1b", [(x["action_key"], x["result"], x["reason"]) for x in out["actions"]])
    assert one(out, "X103")["result"] == "DROP_SEEN"


def test_p1c_reverse_split_same_day_does_not_trigger_overlap(env):
    a = _split(env, "X103", 103, 100, EX, "A share split of 103 for 100")
    r = env.record("R", action_type="REVERSE_SPLIT", convention="split-after-before/1", terms={"shares_after": 1, "shares_before": 5},
                   terms_quote="A reverse split of 1 for 5")
    out = run([a, r], bars(drop_at=EX, ratio=Fraction(103, 100)))
    print("P1c", [(x["action_key"], x["result"], x["reason"]) for x in out["actions"]])
    assert one(out, "X103")["reason"] != "overlapping documented actions"


def test_p2_kelvin_sign_host_is_folded_to_ascii(env):
    url = "https://Kib.example.eg/n.html"          # KELVIN SIGN, not ASCII K
    try:
        sha = env.capture(url=url)
    except Exception as e:                                # noqa: BLE001
        print("P2 capture refused:", e)
        return
    env.set_hosts(["kib.example.eg"])
    try:
        rec = env.record(evidence=sha)
        print("P2 recorded host", rec["host"], "tier", rec["tier"], "url", ascii(rec["url"]))
    except C.CaNoticeRefused as e:
        print("P2 refused:", e)


def test_p3_percent_without_sign_as_decimal(env):
    f = env.tmp / "pct.txt"
    f.write_text(f"Security ISIN {ISIN} ordinary shares. A bonus of 0.1 share per share held. Published on {PUB}.", encoding="utf-8")
    sha = capture(rule_id="ca-notice", file=f, url="https://mcdr.example.eg/p.html", captured_at=WHEN, captured_by="o", browser="x",
                  root=env.cap)[0]["sha256"]
    try:
        r = env.record("P", evidence=sha, convention="bonus-percent/1", terms={"bonus_percent": 10},
                       terms_quote="A bonus of 0.1 share per share held", dates={"notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})
        print("P3 accepted without a % sign:", r["share_multiplier"])
    except C.CaNoticeRefused as e:
        print("P3 refused:", e)


def test_p4_issuer_class_linkage_quote_unchecked(env):
    env.register()
    r = env.record(evidence=env.capture(ISSUER_HOST, "n3.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                   linkage_quote="A reverse split of 1 for 5 was approved")
    print("P4 accepted ISSUER_AND_CLASS with a quote naming neither issuer nor class:", r["tier"], r["linkage_quote"])


def test_p5_bool_term(env):
    try:
        env.record(terms={"bonus_shares": True, "per_held": 10})
    except C.CaNoticeRefused as e:
        print("P5 refused:", e)


def test_p6_deleted_correction_line_is_undetected(env):
    a = env.record("A1")
    fix = env.record("A1", kind="CORRECTION", supersedes=a["record_id"], reason="r", action_type="OTHER", convention=None, terms={},
                     terms_quote=None)
    p = env.root / f"{ISIN}.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    p.write_text(lines[0] + "\n", encoding="utf-8")
    cur = C.current_versions(C.load_versions(env.root, ISIN))
    print("P6 after deleting the correction line, current =", [v["kind"] for v in cur["A1"]["current"]])


def test_p7_out_path_variants(env, tmp_path):
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    base = tmp_path / "proj"
    (base / "docs" / "evidence").mkdir(parents=True)
    (base / "Research_Home_v14").mkdir()
    (base / "egx_collection_v1").mkdir()
    os.chdir(base / "docs")
    variants = {
        "relative evidence": Path("evidence") / "r1",
        "dotdot": Path("..") / "docs" / "evidence" / "r2",
        "upper case": base / "DOCS" / "EVIDENCE" / "r3",
        "trailing dot": Path(str(base / "docs" / "evidence.") ) / "r4",
        "trailing space": Path(str(base / "docs" / "evidence ")) / "r5",
        "home mixed case": base / "Research_Home_v14" / "r6",
        "collector rel": Path("..") / "egx_collection_v1" / "r7",
        "data dir allowed?": base / "data" / "verification" / "ca_notices" / "r8",
    }
    import subprocess
    sn = subprocess.run(["cmd", "/c", "dir", "/x", str(base / "docs")], capture_output=True, text=True).stdout
    short = [w for line in sn.splitlines() if "evidence" in line.lower() for w in line.split() if "~" in w]
    if short:
        variants["8.3 short name"] = base / "docs" / short[0] / "r9"
    for name, out in variants.items():
        try:
            C.report(store_path=store, isin=ISIN, out=out, root=env.root, calendar=cal)
            print(f"P7 {name}: WRITTEN to {Path(out).resolve()}")
        except C.CaNoticeRefused as e:
            print(f"P7 {name}: refused ({e})")
    print("P7 short names found:", short)


def test_p8_derived_session_slides_past_overlap(env):
    """B stated at EX; A cutoff at S[62] (true first session S[63], 3 days after B); bars S[63..75] missing -> eff_A = S[76]."""
    b = env.record("B")
    a = env.record("A", dates={"entitlement_cutoff_stated": {"date": S[62].isoformat(), "quote": f"Another ex-date is {S[63]}"}}
                   ) if False else None
    # the page has no quote for S[62]; build a cutoff version by hand with a valid id (as the worker does for AMBIGUOUS)
    a = {**b, "action_key": "A", "dates": {"entitlement_cutoff_stated": {"date": S[62].isoformat(), "quote": "x"},
                                            "notice_published_stated": b["dates"]["notice_published_stated"]}}
    a["record_id"] = C._id(a, "record_id")
    bb = bars(drop_at=EX, skip=set(S[63:76]))
    out = run([b, a], bb)
    print("P8", [(x["action_key"], x["result"], x["reason"], x.get("effective_session")) for x in out["actions"]])


def test_p9_zero_close_bar(env):
    v = [env.record("A1")]
    b = bars(drop_at=EX)
    for x in b:
        if x.session == EX:
            x.close = "0"
    r = one(run(v, b))
    print("P9 zero close on the effective session:", r["result"], r["reason"], r["detail"])


def noisy(ratio, drop_at=EX):
    import math
    from decimal import Decimal
    from egxlab.quant.panel import sun_thu_sessions
    from egxlab.staging.core import StagedBar
    from datetime import date
    out, c = [], 100.0
    for i, d in enumerate(sun_thu_sessions(date(2025, 1, 5), 130)):
        c *= math.exp(0.006 * (1 if (i * 7919) % 3 == 0 else -1) * ((i % 4) + 1) / 2.5)
        v = c / float(ratio) if d >= drop_at else c
        out.append(StagedBar(d, str(Decimal(v).quantize(Decimal("0.0001"))), "100"))
    return out


def test_p1n_noisy_series(env):
    six = Fraction(106, 100)
    a = _split(env, "X103", 103, 100, EX, "A share split of 103 for 100")
    b = _split(env, "X106", 106, 100, EX, "A share split of 106 for 100")
    print("P1n alone 103:", one(run([a], noisy(six)), "X103")["result"], "| both supporting:",
          [(x["action_key"], x["result"]) for x in run([a, b], noisy(six))["actions"]])
    rep = env.record("R106", evidence=env.capture(NEWS), republisher=True, action_type="SPLIT", convention="split-after-before/1",
                     terms={"shares_after": 106, "shares_before": 100}, terms_quote="A share split of 106 for 100")
    print("P1n supporting 103 + republisher 106:", [(x["action_key"], x["result"], x["reason"]) for x in run([a, rep], noisy(six))["actions"]])
    b2 = {**b, "action_key": "AMB", "recorded_at": "2030-01-01T00:00:00+00:00"}
    b2["record_id"] = C._id(b2, "record_id")
    b3 = {**b2, "recorded_at": "2031-01-01T00:00:00+00:00"}
    b3["record_id"] = C._id(b3, "record_id")
    print("P1n supporting 103 + AMBIGUOUS 106:", [(x["action_key"], x["result"], x["reason"]) for x in run([a, b2, b3], noisy(six))["actions"]])
    r = env.record("REV", action_type="REVERSE_SPLIT", convention="split-after-before/1", terms={"shares_after": 1, "shares_before": 5},
                   terms_quote="A reverse split of 1 for 5")
    print("P1n supporting 103 + REVERSE_SPLIT same day:", [(x["action_key"], x["result"], x["reason"]) for x in run([a, r], noisy(six))["actions"]])
