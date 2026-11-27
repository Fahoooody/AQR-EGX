"""DR-013 v1 layer B: local consistency of documented notice actions against one staged series (pure, read-only).

For each current notice action the evaluator fixes the effective session, checks the session context itself (bars, trading volume,
calendar status of the days between), and only then calls ``collection.event_drop_tests`` UNCHANGED, once per event. It then
confirms the test used the bars it pre-checked. DROP_SEEN and NO_DROP are outcomes of that existing heuristic, not proof of the true
price basis or of corporate-action correctness; coverage and series suitability are not evaluated or changed here.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

from egxlab.ops.ca_notice import ATTESTATION, HEURISTIC_NOTE, T2_CONVENTIONS, current_versions
from egxlab.staging.collection import EVENT_OVERLAP_DAYS, event_drop_tests
from egxlab.staging.core import EgxCalendar, StagedBar

POLICY = "ca-notice-eval/1"
SUPPORTED = ("BONUS", "SPLIT")
OVERLAPPING = ("BONUS", "SPLIT", "REVERSE_SPLIT")           # any current documented action of these types blocks a neighbour
VERIFIED_ROWS = ("VERIFIED", "VERIFIED_OWNER_CAPTURE")


def _fractional_denominator(v: dict[str, Any]) -> int | None:
    terms = v.get("terms") or {}
    if isinstance(terms.get("per_held"), int) and terms["per_held"] > 0:
        return int(terms["per_held"])
    if isinstance(terms.get("shares_before"), int) and terms["shares_before"] > 0:
        return int(terms["shares_before"])
    sm = v.get("share_multiplier")
    return Fraction(sm).denominator if sm is not None else None


def _apply_fractional_gate(v: dict[str, Any], base: dict[str, Any]) -> tuple[str, str] | None:
    has_t2 = any(c in T2_CONVENTIONS for c in [v["convention"], *(p["convention"] for p in v.get("parallel_versions") or [])])
    fh = v.get("fractional_handling")
    if fh in (None, "NOT_RECORDED"):
        if has_t2 or fh == "NOT_RECORDED":
            return ("FRACTIONAL_HANDLING_NOT_RECORDED",
                    "fractional handling is not recorded (DR-013A stage T3); a T2 or flagged notice is never tested without it")
        return None
    if fh == "NONE_STATED":
        base["multiplier_basis"] = "EXACT (no fractional clause stated)"
        return None
    if fh == "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED":
        n = _fractional_denominator(v)
        if n is not None and n <= 20 and v.get("pooled_exhaustion_stated") is True:
            base["multiplier_basis"] = "NOMINAL (pooled residual allocation not modelled)"
            return None
        return ("UNSUPPORTED_TERMS",
                "pooled small-holder rounding is tested only when N <= 20 and exhaustion of the pool is explicitly stated")
    return ("UNSUPPORTED_TERMS", f"fractional handling {fh} is not supported for event drop testing")


def _lineage(v: dict[str, Any]) -> dict[str, Any]:
    pv = v.get("parallel_versions")
    return {**{k: v.get(k) for k in ("record_id", "evidence_sha256", "host", "tier", "url", "registry_entry_id", "host_list_sha256",
                                     "captured_at", "recorded_at", "transcript_ids", "verification_ids", "text_known_at")},
            "parallel_evidence_sha256": None if pv is None else [p["evidence_sha256"] for p in pv],
            "config_sha256": v.get("config_sha256"),
            "fractional_keywords_sha256": v.get("fractional_keywords_sha256")}


def _trading(b: StagedBar) -> str | None:
    """Why this bar is not a trading observation, or None."""
    try:
        vol = Decimal(str(b.volume))
    except InvalidOperation:
        vol = Decimal(0)
    if not vol.is_finite() or vol <= 0:
        return f"{b.session} has no volume above 0"
    bad = [f for f in b.flags if "STALE" in f.upper() or "QUARANTIN" in f.upper()]
    return f"{b.session} carries flag {bad[0]}" if bad else None


def evaluate(versions: list[dict[str, Any]], bars: list[StagedBar], calendar_rows: list[dict[str, str]],
             calendar_csv_sha256: str, cal: EgxCalendar, transcript_state: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """``transcript_state`` (``ca_transcript.transcript_state``) tells which transcripts, verifications and registry entries are still
    current; None keeps the v1 behaviour. It never changes overlap membership."""
    by_day = {b.session: b for b in bars}
    days = sorted(by_day)
    hol = {r["date"]: r for r in calendar_rows if r.get("kind") == "holiday"}
    ranges = [{k: r.get(k) for k in ("date", "until", "verification")}
              for r in calendar_rows if r.get("kind") == "coverage"]
    calendar = {
        "csv_sha256": calendar_csv_sha256,
        "coverage": {"date": cal.covered_from.isoformat(), "until": cal.covered_to.isoformat(),
                     "verification": cal.verification} if ranges else None,
        "coverage_ranges": ranges,
    }
    results: dict[str, dict[str, Any]] = {}
    live: dict[str, tuple[dict[str, Any], dict[str, Any], date | None, str | None, date | None]] = {}   # key -> (record, base, effective, basis, previous)

    holiday_days = {r["date"] for r in calendar_rows if r.get("kind") == "holiday"}

    def overlap_session(ds: dict[str, Any]) -> date | None:
        """Session used for overlap only: the stated ex-date, or the first Sun-Thu day after the cut-off that is not a holiday row."""
        if "ex_date_stated" in ds:
            return date.fromisoformat(ds["ex_date_stated"]["date"])
        if "entitlement_cutoff_stated" in ds:
            d = date.fromisoformat(ds["entitlement_cutoff_stated"]["date"]) + timedelta(days=1)
            while d.weekday() in (4, 5) or d.isoformat() in holiday_days:
                d += timedelta(days=1)
            return d
        return None

    ov: dict[tuple[str, str], date] = {}        # (action_key, record_id) -> session, for EVERY current non-withdrawn version of any tier

    def done(key: str, base: dict[str, Any], result: str, reason: str, detail: str = "", **more: Any) -> None:
        results[key] = {**base, "result": result, "reason": reason, "detail": detail, "calendar": calendar, **more}

    for key, a in sorted(current_versions(versions).items()):
        cur = a["current"]
        for w in cur:
            if w["kind"] != "WITHDRAWAL" and w["action_type"] in OVERLAPPING and overlap_session(w["dates"]):
                ov[(key, w["record_id"])] = overlap_session(w["dates"])
        base: dict[str, Any] = {"action_key": key, "records": [_lineage(v) for v in cur], "superseded_ids": a["superseded"]}
        if a["status"] == "AMBIGUOUS":
            done(key, base, "NOT_TESTED", "DATE_AMBIGUOUS", "not exactly one current version; record an explained correction")
            continue
        v = cur[0]
        base.update(action_type=v["action_type"], convention=v["convention"], terms=v["terms"],
                    share_multiplier=v["share_multiplier"], price_multiplier=v["price_multiplier"])
        pv = v.get("parallel_versions")
        base.update(terms_status=v.get("terms_status"), version_comparison=v.get("version_comparison"),
                    cross_version_discrepancies=v.get("cross_version_discrepancies"), ratio=v.get("ratio"),
                    parallel_versions=None if pv is None else [{"language": p["language"], "evidence_sha256": p["evidence_sha256"],
                                                                "convention": p["convention"], "share_multiplier": p["share_multiplier"]}
                                                               for p in pv])
        if v.get("fractional_handling") is not None:
            base.update(fractional_handling=v.get("fractional_handling"), fractional_quote=v.get("fractional_quote"),
                        pooled_exhaustion_stated=v.get("pooled_exhaustion_stated"))
        ds = v["dates"]
        st = transcript_state
        if st is not None and (any(i not in st["transcripts"] for i in v.get("transcript_ids") or [])
                               or any(i not in st["verifications"] for i in v.get("verification_ids") or [])):
            done(key, base, "NOT_TESTED", "TEXT_BASIS_SUPERSEDED", "a transcript or verification this record relies on is superseded or revoked")
        elif st is not None and v.get("registry_entry_id") and v["registry_entry_id"] not in st["registry"]:
            done(key, base, "NOT_TESTED", "REGISTRY_SUPERSEDED", "the registry entry this record froze is no longer current")
        elif v["kind"] == "WITHDRAWAL":
            done(key, base, "NOT_TESTED", "WITHDRAWN")
        elif v["tier"] == "REPUBLISHER":
            done(key, base, "NOT_TESTED", "CORROBORATING_ONLY", "a republisher host never supports a test")
        elif v.get("terms_status") == "TERMS_CONFLICT":
            done(key, base, "NOT_TESTED", "TERMS_CONFLICT", "the language versions disagree on terms or dates; withheld and disclosed")
        elif v["action_type"] not in SUPPORTED:
            done(key, base, "NOT_TESTED", "UNSUPPORTED_TERMS", f"{v['action_type']} is never tested in v1")
        elif v["linkage_basis"] == "ISSUER_AND_CLASS_IN_NOTICE" and v["tier"] != "ISSUER_REGISTERED":
            done(key, base, "NOT_TESTED", "LINKAGE_UNRESOLVED")
        elif (frac_fail := _apply_fractional_gate(v, base)) is not None:
            done(key, base, "NOT_TESTED", *frac_fail)
        elif "ex_date_stated" in ds:
            eff = date.fromisoformat(ds["ex_date_stated"]["date"])
            live[key] = (v, base, eff, "STATED", max((d for d in days if d < eff), default=None))
        elif "entitlement_cutoff_stated" in ds:
            x = date.fromisoformat(ds["entitlement_cutoff_stated"]["date"])
            live[key] = (v, base, min((d for d in days if d > x), default=None), "RESEARCH_ASSUMPTION", x)
        else:
            done(key, base, "NOT_TESTED", "NO_EFFECTIVE_SESSION")

    for key, (v, base, eff, basis, prev) in sorted(live.items()):
        sess = {"session_basis": basis, "effective_session": eff.isoformat() if eff else None}
        mine = (key, v["record_id"])
        if mine in ov and any(o != mine and abs((e - ov[mine]).days) <= EVENT_OVERLAP_DAYS for o, e in ov.items()):
            done(key, base, "INCONCLUSIVE", "overlapping documented actions", "another documented action (any tier or state) lies within "
                 f"{EVENT_OVERLAP_DAYS} days or on the same session; neither is tested", **sess)
            continue
        if eff is None or not days or eff <= days[0] or eff > days[-1]:
            done(key, base, "NOT_TESTED", "OUTSIDE_SERIES_WINDOW", "the effective session must be after the first bar and no later "
                 "than the last", **sess)
            continue
        problems = []
        if eff not in by_day:
            problems.append(f"no bar on the effective session {eff}")
        if prev not in by_day:
            problems.append(f"no bar on the previous session {prev}")
        if not problems:
            problems += [p for p in (_trading(by_day[prev]), _trading(by_day[eff])) if p]
        between: list[dict[str, str]] = []
        if not problems:
            d = prev + timedelta(days=1)
            while d < eff:
                row = hol.get(d.isoformat())
                if d.weekday() in (4, 5):
                    between.append({"date": d.isoformat(), "status": "FRI_SAT_WEEKEND_ASSUMPTION"})
                elif row and row["verification"] in VERIFIED_ROWS:
                    between.append({"date": d.isoformat(), "status": row["verification"]})
                else:
                    between.append({"date": d.isoformat(), "status": row["verification"] if row else "NO_HOLIDAY_ROW"})
                    problems.append(f"{d} is a Sun-Thu day without a verified holiday row")
                d += timedelta(days=1)
        sess["intervening_days"] = between
        if problems:
            done(key, base, "NOT_TESTED", "SESSION_UNCERTAIN", "; ".join(problems), **sess)
            continue
        share = Fraction(v["share_multiplier"])
        out = event_drop_tests(bars, [{"date": eff.isoformat(), "numerator": share.numerator, "denominator": share.denominator}], cal)
        if len(out) != 1 or out[0]["bar_before"] != prev.isoformat() or out[0]["first_bar_on_or_after"] != eff.isoformat():
            done(key, base, "NOT_TESTED", "SESSION_UNCERTAIN", "the test did not use the pre-checked bars", test=out, **sess)
            continue
        t = out[0]
        extra = {}
        if t["result"] == "NO_DROP":
            extra["interpretation"] = ("heuristic NO_DROP: inconsistent with the stated session under the existing heuristic (not proof)"
                                       if basis == "STATED" else "heuristic NO_DROP: inconsistent with the assumed session; "
                                       "withholds, not a basis contradiction (not proof)")
        done(key, base, t["result"], t["reason"], test=t, **sess, **extra)
    return {"policy": POLICY, "coverage": "NOT_EVALUATED", "series_suitability": "unchanged (DR-013 v1 changes no eligibility)",
            "heuristic_note": HEURISTIC_NOTE, "attestation": ATTESTATION, "calendar": calendar,
            "actions": [results[k] for k in sorted(results)]}
