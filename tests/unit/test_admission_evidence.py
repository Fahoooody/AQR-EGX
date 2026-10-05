"""Owner permitted-use decisions and evidence-derived calendar status, as admission inputs."""
import csv
import json
from datetime import date, datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.discovery.transport import FixtureTransport
from egxlab.ops.rules_evidence import collect_evidence
from egxlab.staging import admission_evidence as ae
from egxlab.staging.core import EgxCalendar, StagedBar, StagedSeries, admission_report, put_series

URL = "https://www.egx.com.eg/en/Trading_Calendar.aspx"
PAGE = ("<html><body><h1>Trading calendar 2026</h1><p>The Exchange will be closed on Thursday 8 October 2026 "
        "in observance of Armed Forces Day.</p><p>Trading on Tuesday 6 October 2026 will proceed as normal.</p></body></html>")
CAL = """kind,date,until,verification,source,note,primary_source
coverage,2026-01-01,2026-12-31,VERIFIED,x,header claims VERIFIED,
holiday,2026-01-07,,UNVERIFIED,aggregators,Coptic Christmas,
uncertain,2026-10-06,,CONFLICT,x,x,
uncertain,2026-10-08,,CONFLICT,x,x,
"""


class _Live:
    origin = C.Origin.REAL

    def __init__(self, inner):
        self.inner = inner

    def get(self, *a, **k):
        return self.inner.get(*a, **k)


def _evidence(tmp_path, live=True):
    fx = tmp_path / "fx"
    fx.mkdir()
    (fx / "a.json").write_text(json.dumps({"url": URL, "status": 200, "headers": {"content-type": "text/html"}, "body": PAGE}), encoding="utf-8")
    t = FixtureTransport(fx)
    root = tmp_path / "ev"
    res = collect_evidence([{"rule_id": "egx-cal", "url": URL, "phrases": ["October"]}], _Live(t) if live else t, root)
    return root, res[0].sha256


def _cal(tmp_path, text=CAL):
    p = tmp_path / "cal.csv"
    p.write_text(text, encoding="utf-8")
    return p


def test_calendar_status_is_derived_from_every_row_not_the_header(tmp_path):
    rows = list(csv.DictReader(CAL.splitlines()))
    status, why = ae.calendar_status(rows)
    assert status == "CONFLICT" and any("2026-10-06" in w for w in why) and any("holiday 2026-01-07" in w for w in why)
    assert EgxCalendar.load(_cal(tmp_path)).verification == "CONFLICT"          # header's VERIFIED claim is ignored
    assert EgxCalendar.load().verification in ("CONFLICT", "UNVERIFIED")         # the shipped calendar is not verified


def test_calendar_confirm_from_live_evidence_resolves_uncertain_dates(tmp_path):
    root, sha = _evidence(tmp_path)
    p = _cal(tmp_path)
    ae.confirm_calendar_row(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=sha,
                            quote="closed on Thursday 8 October 2026", calendar_csv=p, evidence_root=root)
    ae.confirm_calendar_row(day=date(2026, 10, 6), kind="session", evidence_rule_id="egx-cal", evidence=sha,
                            quote="Trading on Tuesday 6 October 2026 will proceed", calendar_csv=p, evidence_root=root)
    rows = list(csv.DictReader(p.read_text(encoding="utf-8").splitlines()))
    by = {(r["kind"], r["date"]): r for r in rows}
    assert by[("holiday", "2026-10-08")]["verification"] == "VERIFIED" and f"sha256:{sha}" in by[("holiday", "2026-10-08")]["primary_source"]
    assert ("session_confirmed", "2026-10-06") in by
    cal = EgxCalendar.load(p)
    assert cal.uncertain == frozenset() and date(2026, 10, 8) in cal.holidays and cal.is_session(date(2026, 10, 6))
    assert cal.verification == "UNVERIFIED"            # Jan 7 and coverage still lack evidence: not VERIFIED overall


@pytest.mark.parametrize("kw, msg", [
    (dict(quote="closed on Friday 9 October 2026"), "verbatim"),
    (dict(quote="in observance of Armed Forces Day"), "does not contain the date"),
    (dict(evidence="0" * 64), "evidence unusable"),
])
def test_calendar_confirm_refusals(tmp_path, kw, msg):
    root, sha = _evidence(tmp_path)
    args = dict(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=sha,
                quote="closed on Thursday 8 October 2026", calendar_csv=_cal(tmp_path), evidence_root=root) | kw
    with pytest.raises(ae.CalendarConfirmRefused, match=msg):
        ae.confirm_calendar_row(**args)


def test_fixture_evidence_cannot_verify_the_calendar(tmp_path):
    root, sha = _evidence(tmp_path, live=False)
    with pytest.raises(ae.CalendarConfirmRefused, match="not a LIVE capture"):
        ae.confirm_calendar_row(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=sha,
                                quote="closed on Thursday 8 October 2026", calendar_csv=_cal(tmp_path), evidence_root=root)


def test_permissions_require_an_explicit_recorded_owner_decision(tmp_path, monkeypatch, store):
    reg = tmp_path / "perm.csv"
    reg.write_text("source,decision,use,decided_by,decided_at,evidence,notes\n"
                   "A,UNDECIDED,,,,,\n"
                   "B,PERMITTED,recommendation,,,,no who/when\n"
                   "C,PERMITTED,research,owner,2026-10-05,,research only\n"
                   "EGX_PUBLIC_BETA,PERMITTED,research|recommendation,owner,2026-10-05,terms reviewed,\n", encoding="utf-8")
    assert ae.permitted_for_recommendation(reg) == frozenset({"EGX_PUBLIC_BETA"})
    assert ae.permitted_for_recommendation() == frozenset()           # shipped registry: every source UNDECIDED
    put_series(store, StagedSeries("EGX_PUBLIC_BETA", "COMI.CA", "EGS60121C018", "EGP", "RAW", "abc", None,
                                   [StagedBar(date(2026, 10, 5), "10", "1", "9", "11", "8")], raw_verified=True))
    now = datetime(2026, 10, 5, 14, tzinfo=timezone.utc)
    shipped = admission_report(store, ["EGS60121C018"], now=now, calendar=EgxCalendar.load())[0]
    assert any(r.startswith("PERMISSION:") for r in shipped.reasons)
    monkeypatch.setattr(ae, "PERMISSIONS_CSV", reg)
    decided = admission_report(store, ["EGS60121C018"], now=now, calendar=EgxCalendar.load())[0]
    assert not any(r.startswith("PERMISSION:") for r in decided.reasons)
    assert not decided.admitted                                         # other gates (calendar, identity) still hold
