"""DR-012: owner-captured EGX notices as research-only calendar evidence (OWNER_CAPTURE, VERIFIED_OWNER_CAPTURE)."""
import csv
import json
from datetime import date
from decimal import Decimal

import pytest

from egxlab import cli
from egxlab.ops import owner_capture as oc
from egxlab.ops import rules_evidence as RE
from egxlab.staging import admission_evidence as ae
from egxlab.staging.collection import label_finding
from egxlab.staging.core import EgxCalendar, StagedBar

URL = "https://www.egx.com.eg/en/NewsDetails.aspx?id=8oct"
PAGE = ("<html><body><h1>Notice</h1><p>The Exchange will be closed on Thursday 8 October 2026 "
        "in observance of Armed Forces Day.</p><p>Trading on Tuesday 6 October 2026 will proceed as normal.</p></body></html>")
CAL = """kind,date,until,verification,source,note,primary_source
coverage,2026-01-01,2026-12-31,VERIFIED,x,header claims VERIFIED,
holiday,2026-01-07,,UNVERIFIED,aggregators,Coptic Christmas,
uncertain,2026-10-06,,CONFLICT,x,x,
uncertain,2026-10-08,,CONFLICT,x,x,
"""
HOLIDAY_Q = "closed on Thursday 8 October 2026"
SESSION_Q = "Trading on Tuesday 6 October 2026 will proceed"
WHEN = "2026-10-17T10:00:00+03:00"


def _file(tmp_path, name="notice.html", body=PAGE):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def _cap(tmp_path, root=None, file=None, **kw):
    args = dict(rule_id="egx-cal", file=file or _file(tmp_path), url=URL, captured_at=WHEN, captured_by="owner",
                browser="Chrome 130", root=root or tmp_path / "oc") | kw
    return oc.capture(**args)


def _cal(tmp_path, text=CAL):
    p = tmp_path / "cal.csv"
    p.write_text(text, encoding="utf-8")
    return p


def _confirm(tmp_path, root, sha, **kw):
    if "calendar_csv" not in kw:
        kw["calendar_csv"] = _cal(tmp_path)
    args = dict(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=sha, quote=HOLIDAY_Q,
                owner_root=root) | kw
    return ae.confirm_calendar_row_owner_capture(**args)


def _rows(p):
    return list(csv.DictReader(p.read_text(encoding="utf-8").splitlines()))


# ----------------------------------------------------------------------------------------- capture
def test_capture_copies_file_and_writes_sidecar(tmp_path):
    src = _file(tmp_path, "Notice.HTML")
    meta, new = _cap(tmp_path, file=src)
    root = tmp_path / "oc"
    sha = meta["sha256"]
    assert new and src.exists()
    assert (root / "egx-cal" / f"{sha}.html").read_bytes() == src.read_bytes()
    side = json.loads((root / "egx-cal" / f"{sha}.json").read_text(encoding="utf-8"))
    assert side["transport"] == "OWNER_CAPTURE" and side["http_status"] is None and side["host"] == "www.egx.com.eg"
    assert side["rule_id"] == "egx-cal" and side["url"] == URL and side["captured_at"] == WHEN
    assert side["captured_by"] == "owner" and side["browser"] == "Chrome 130" and side["size"] == src.stat().st_size
    assert side["content_type"] == "text/html" and side["archive_file"] == f"{sha}.html" and side["recorded_at"]
    assert "the lab did not fetch it and cannot prove its origin" in side["attestation"]


def test_capture_is_append_only(tmp_path):
    meta, new = _cap(tmp_path)
    side = tmp_path / "oc" / "egx-cal" / f"{meta['sha256']}.json"
    before = side.read_bytes()
    meta2, new2 = _cap(tmp_path)
    assert new and not new2 and side.read_bytes() == before            # same file again: "already recorded", no write
    with pytest.raises(oc.OwnerCaptureRefused, match="already recorded with different"):
        _cap(tmp_path, captured_by="someone else")                     # same bytes, different claims: never overwritten
    assert side.read_bytes() == before
    other = _file(tmp_path, "other.html", PAGE + "<p>more</p>")
    meta3, new3 = _cap(tmp_path, file=other)
    assert new3 and meta3["sha256"] != meta["sha256"]
    assert len(list((tmp_path / "oc" / "egx-cal").glob("*.json"))) == 2


@pytest.mark.parametrize("kw, msg", [
    (dict(file="notice.exe"), "extension"),
    (dict(captured_at="2026-10-17 10:00"), "ISO"),
    (dict(captured_at="2026-10-17T10:00:00"), "offset"),
    (dict(captured_at="yesterday"), "ISO"),
    (dict(rule_id="../x"), "rule_id"),
    (dict(url="not a url"), "url"),
])
def test_capture_refusals(tmp_path, kw, msg):
    if "file" in kw:
        kw = {"file": _file(tmp_path, kw["file"])}
    with pytest.raises(oc.OwnerCaptureRefused, match=msg):
        _cap(tmp_path, **kw)
    assert not (tmp_path / "oc").exists()


@pytest.mark.parametrize("root, rule_id", [
    ("rule_evidence", "egx-cal"),
    ("rule_evidence/sub", "egx-cal"),
    ("data/verification", "rule_evidence"),                  # root above the archive, rule_id naming it
    ("data/verification/rule_evidence_live_20261017", "egx-cal"),
    ("Rule_Evidence_X", "egx-cal"),
])
def test_capture_refuses_the_live_archive_root(tmp_path, root, rule_id):
    with pytest.raises(oc.OwnerCaptureRefused, match="rule_evidence"):
        _cap(tmp_path, root=tmp_path / root, rule_id=rule_id)
    assert not (tmp_path / "data").exists() and not (tmp_path / "rule_evidence").exists()


@pytest.mark.parametrize("url", ["https://zawya.com\\@www.egx.com.eg/x", "https://www.egx.com.eg/a b", "https://www.egx.com.eg/a\tb",
                                 "https://www.egx.com.eg/a\x01b", "https://user@www.egx.com.eg/x", "https://www.egx.com.eg@zawya.com/x"])
def test_capture_refuses_ambiguous_urls(tmp_path, url):
    with pytest.raises(oc.OwnerCaptureRefused, match="url"):
        _cap(tmp_path, url=url)
    assert not (tmp_path / "oc").exists()


def test_confirmation_refuses_coverage_kind(tmp_path):
    meta, _ = _cap(tmp_path, file=_file(tmp_path, body=PAGE + "<p>The 2026 calendar starts 1 January 2026.</p>"))
    p = _cal(tmp_path)
    with pytest.raises(ae.CalendarConfirmRefused, match="never verifies the coverage"):
        _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=date(2026, 1, 1), kind="coverage",
                 quote="The 2026 calendar starts 1 January 2026.")
    assert p.read_text(encoding="utf-8") == CAL


@pytest.fixture(autouse=True)
def _no_real_paths(tmp_path, monkeypatch):
    """A regression must never write into the real data/ or config/: every default path points at tmp."""
    monkeypatch.setattr(oc, "OWNER_CAPTURE_ROOT", tmp_path / "default_owner_captures")
    monkeypatch.setattr(ae, "EVIDENCE_ROOT", tmp_path / "default_rule_evidence")
    monkeypatch.setattr(ae, "CALENDAR_CSV", tmp_path / "default_calendar.csv")


def _live(tmp_path):
    root = tmp_path / "ev"
    (root / "egx-cal").mkdir(parents=True, exist_ok=True)
    body = PAGE.encode()
    sha = __import__("hashlib").sha256(body).hexdigest()
    (root / "egx-cal" / f"{sha}.html").write_bytes(body)
    (root / "egx-cal" / f"{sha}.json").write_text(json.dumps({
        "rule_id": "egx-cal", "evidence_id": f"egx-cal/{sha}", "url": URL, "http_status": 200, "retrieved_at": "t", "sha256": sha,
        "archive_file": f"{sha}.html", "transport": "LIVE"}), encoding="utf-8")
    return root, sha


def _live_confirm(tmp_path, p, day, kind, quote):
    root, sha = _live(tmp_path)
    return ae.confirm_calendar_row(day=day, kind=kind, evidence_rule_id="egx-cal", evidence=sha, quote=quote,
                                   calendar_csv=p, evidence_root=root)


def _on(p, day):
    return [(r["kind"], r["verification"]) for r in _rows(p) if r["date"] == day]


O6, D6 = date(2026, 10, 6), "2026-10-06"


def test_owner_holiday_cannot_contradict_a_live_verified_session(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    _live_confirm(tmp_path, p, O6, "session", SESSION_Q)
    before = p.read_text(encoding="utf-8")
    with pytest.raises(ae.CalendarConfirmRefused, match="contradicts a LIVE-verified row"):
        _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=O6, kind="holiday",
                 quote="Trading on Tuesday 6 October 2026 will proceed")
    assert p.read_text(encoding="utf-8") == before and _on(p, D6) == [("session_confirmed", "VERIFIED")]


def test_live_session_upgrades_an_owner_confirmed_session_to_one_verified_row(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=O6, kind="session", quote=SESSION_Q)
    _live_confirm(tmp_path, p, O6, "session", SESSION_Q)
    assert _on(p, D6) == [("session_confirmed", "VERIFIED")]


def test_live_holiday_replaces_an_owner_confirmed_session(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=O6, kind="session", quote=SESSION_Q)
    _live_confirm(tmp_path, p, O6, "holiday", SESSION_Q)
    assert _on(p, D6) == [("holiday", "VERIFIED")]


def test_owner_holiday_replaces_an_owner_confirmed_session(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    q = "Trading on Tuesday 6 October 2026 will proceed"
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=O6, kind="session", quote=SESSION_Q)
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=O6, kind="holiday", quote=q)
    assert _on(p, D6) == [("holiday", "VERIFIED_OWNER_CAPTURE")]


def test_live_cannot_contradict_a_live_verified_row(tmp_path):
    p = _cal(tmp_path)
    _live_confirm(tmp_path, p, O6, "session", SESSION_Q)
    with pytest.raises(ae.CalendarConfirmRefused, match="contradicts a LIVE-verified row"):
        _live_confirm(tmp_path, p, O6, "holiday", SESSION_Q)
    assert _on(p, D6) == [("session_confirmed", "VERIFIED")]


# ----------------------------------------------------------------------------------------- confirmation
def test_owner_capture_confirmation_resolves_uncertain_dates_for_research_only(tmp_path):
    meta, _ = _cap(tmp_path)
    sha, root, p = meta["sha256"], tmp_path / "oc", _cal(tmp_path)
    _confirm(tmp_path, root, sha, calendar_csv=p)
    _confirm(tmp_path, root, sha, calendar_csv=p, day=date(2026, 10, 6), kind="session", quote=SESSION_Q)
    by = {(r["kind"], r["date"]): r for r in _rows(p)}
    h = by[("holiday", "2026-10-08")]
    assert h["verification"] == "VERIFIED_OWNER_CAPTURE" and h["verification"] != "VERIFIED"
    assert h["primary_source"] == (f"owner_capture sha256:{sha} {URL} captured_by=owner captured_at={WHEN} "
                                   f"evidence:egx-cal/{sha}")
    assert HOLIDAY_Q in h["note"]
    assert by[("session_confirmed", "2026-10-06")]["verification"] == "VERIFIED_OWNER_CAPTURE"
    cal = EgxCalendar.load(p)
    assert cal.uncertain == frozenset() and date(2026, 10, 8) in cal.holidays and cal.is_session(date(2026, 10, 6))
    assert cal.verification == "UNVERIFIED"


@pytest.mark.parametrize("mutate, msg", [
    ("zawya", "host"),
    ("cairo", "host"),
    ("userinfo", "host"),
    ("suffix", "host"),
    ("host_edit", "inconsistent"),
    ("modified", "modified"),
    ("live", "OWNER_CAPTURE"),
    ("fixture", "OWNER_CAPTURE"),
    ("wrong_rule", "rule_id"),
    ("name", "inconsistent"),
])
def test_confirmation_refuses_bad_evidence(tmp_path, mutate, msg):
    urls = {"zawya": "https://www.zawya.com/en/markets/egx-closed", "cairo": "https://www.cairo.gov.eg/notice",
            "suffix": "https://egx.com.eg.evil.com/x"}
    meta, _ = _cap(tmp_path, url=urls.get(mutate, URL))
    sha, root = meta["sha256"], tmp_path / "oc"
    side = root / "egx-cal" / f"{sha}.json"
    d = json.loads(side.read_text(encoding="utf-8"))
    if mutate == "modified":
        (root / "egx-cal" / f"{sha}.html").write_text(PAGE + " ", encoding="utf-8")
    elif mutate in ("live", "fixture"):
        d["transport"] = mutate.upper()
    elif mutate == "wrong_rule":
        d["rule_id"] = "other"
    elif mutate == "userinfo":                 # hand-edited sidecar (capture itself refuses such a url)
        d["url"], d["host"] = "https://egx.com.eg@zawya.com/x", "zawya.com"
    elif mutate == "host_edit":
        d["url"] = "https://www.zawya.com/x"
    elif mutate == "name":
        d["archive_file"] = "0" * 64 + ".html"
    if mutate in ("live", "fixture", "wrong_rule", "host_edit", "name", "userinfo"):
        side.write_text(json.dumps(d), encoding="utf-8")
    p = _cal(tmp_path)
    with pytest.raises(ae.CalendarConfirmRefused, match=msg):
        _confirm(tmp_path, root, sha, calendar_csv=p)
    assert p.read_text(encoding="utf-8") == CAL


@pytest.mark.parametrize("kw, msg", [
    (dict(quote=""), "too short"),
    (dict(quote="closed"), "too short"),
    (dict(quote="closed on Friday 9 October 2026"), "verbatim"),
    (dict(quote="in observance of Armed Forces Day"), "does not contain the date"),
    (dict(kind="coverage"), "coverage"),
    (dict(kind="other"), "unknown kind"),
    (dict(evidence="0" * 64), "evidence unusable"),
])
def test_confirmation_refuses_bad_requests(tmp_path, kw, msg):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    with pytest.raises(ae.CalendarConfirmRefused, match=msg):
        _confirm(tmp_path, tmp_path / "oc", kw.pop("evidence", meta["sha256"]), calendar_csv=p, **kw)
    assert p.read_text(encoding="utf-8") == CAL


def test_owner_capture_never_overwrites_a_live_verified_row(tmp_path):
    meta, _ = _cap(tmp_path)
    live = CAL.replace("uncertain,2026-10-08,,CONFLICT,x,x,", "holiday,2026-10-08,,VERIFIED,x,x,https://e sha256:" + "a" * 64)
    p = _cal(tmp_path, live)
    with pytest.raises(ae.CalendarConfirmRefused, match="already VERIFIED"):
        _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p)
    assert p.read_text(encoding="utf-8") == live


def test_a_later_live_confirmation_may_upgrade_an_owner_captured_row(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p)
    live_root = tmp_path / "ev"
    (live_root / "egx-cal").mkdir(parents=True)
    body = PAGE.encode()
    sha = __import__("hashlib").sha256(body).hexdigest()
    (live_root / "egx-cal" / f"{sha}.html").write_bytes(body)
    (live_root / "egx-cal" / f"{sha}.json").write_text(json.dumps({
        "rule_id": "egx-cal", "evidence_id": f"egx-cal/{sha}", "url": URL, "http_status": 200, "retrieved_at": "t", "sha256": sha,
        "archive_file": f"{sha}.html", "transport": "LIVE"}), encoding="utf-8")
    ae.confirm_calendar_row(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=sha, quote=HOLIDAY_Q,
                            calendar_csv=p, evidence_root=live_root)
    row = next(r for r in _rows(p) if r["date"] == "2026-10-08")
    assert row["verification"] == "VERIFIED"


def test_the_live_loader_refuses_an_owner_capture_sidecar(tmp_path):
    meta, _ = _cap(tmp_path)
    with pytest.raises(RE.ConfirmRefused):
        RE._load_evidence(tmp_path / "oc", "egx-cal", meta["sha256"])
    with pytest.raises(ae.CalendarConfirmRefused):
        ae.confirm_calendar_row(day=date(2026, 10, 8), kind="holiday", evidence_rule_id="egx-cal", evidence=meta["sha256"],
                                quote=HOLIDAY_Q, calendar_csv=_cal(tmp_path), evidence_root=tmp_path / "oc")


# ----------------------------------------------------------------------------------------- research effect only
def test_owner_captured_rows_keep_calendar_status_unverified(tmp_path):
    sha = "sha256:" + "a" * 64
    ok = ("kind,date,until,verification,source,note,primary_source\n"
          f"coverage,2026-01-01,2026-12-31,VERIFIED,x,x,u {sha}\n"
          f"holiday,2026-01-07,,VERIFIED,x,x,u {sha}\n"
          f"holiday,2026-10-08,,VERIFIED,x,x,u {sha}\n")
    assert ae.calendar_status(_rows(_cal(tmp_path, ok)))[0] == "VERIFIED"       # control: all LIVE rows
    owner = ok.replace("holiday,2026-10-08,,VERIFIED", "holiday,2026-10-08,,VERIFIED_OWNER_CAPTURE")
    p = _cal(tmp_path, owner)
    status, why = ae.calendar_status(_rows(p))
    assert status == "UNVERIFIED" and any("2026-10-08" in w for w in why)
    assert EgxCalendar.load(p).verification == "UNVERIFIED"


def test_owner_capture_explains_a_quote_labelled_7_oct_written_11_oct(tmp_path):
    meta, _ = _cap(tmp_path)
    p = _cal(tmp_path)
    hist = {date(2026, 10, 7): StagedBar(date(2026, 10, 7), "50.00"), date(2026, 10, 11): StagedBar(date(2026, 10, 11), "52.00")}
    args = (date(2026, 10, 7), date(2026, 10, 11), Decimal("52.00"), Decimal("50.00"), Decimal("1000"), hist)
    before = label_finding(*args, EgxCalendar.load(p))
    assert before["finding"] == "UNEXPLAINED"                                    # 8 Oct uncertain counts as a session
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p)
    _confirm(tmp_path, tmp_path / "oc", meta["sha256"], calendar_csv=p, day=date(2026, 10, 6), kind="session", quote=SESSION_Q)
    cal = EgxCalendar.load(p)
    after = label_finding(*args, cal)
    assert after["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL" and after["candidate_session"] == "2026-10-11"
    assert after["status"] == "PROVISIONAL" and "calendar UNVERIFIED" in after["provisional_because"]


# ----------------------------------------------------------------------------------------- CLI
def test_cli_end_to_end(tmp_path, capsys):
    src = _file(tmp_path)
    root, p = tmp_path / "oc", _cal(tmp_path)
    with pytest.raises(SystemExit) as e:
        cli.main(["rules", "owner-capture", "--rule-id", "egx-cal", "--file", str(src), "--url", URL, "--captured-at", WHEN,
                  "--captured-by", "owner", "--browser", "Chrome 130", "--evidence-root", str(root)])
    assert e.value.code == 0
    sha = next((root / "egx-cal").glob("*.json")).stem
    with pytest.raises(SystemExit) as e:                                         # second run: already recorded
        cli.main(["rules", "owner-capture", "--rule-id", "egx-cal", "--file", str(src), "--url", URL, "--captured-at", WHEN,
                  "--captured-by", "owner", "--browser", "Chrome 130", "--evidence-root", str(root)])
    assert e.value.code == 0 and "already recorded" in capsys.readouterr().out
    cli.main(["staging", "calendar-confirm", "--owner-capture", "--date", "2026-10-08", "--kind", "holiday", "--evidence-rule-id",
              "egx-cal", "--evidence", sha, "--quote", HOLIDAY_Q, "--calendar", str(p), "--evidence-root", str(root)])
    assert any(r["date"] == "2026-10-08" and r["verification"] == "VERIFIED_OWNER_CAPTURE" for r in _rows(p))
    with pytest.raises(SystemExit) as e:                                         # LIVE route refuses the same item
        cli.main(["staging", "calendar-confirm", "--date", "2026-10-08", "--kind", "holiday", "--evidence-rule-id", "egx-cal",
                  "--evidence", sha, "--quote", HOLIDAY_Q, "--calendar", str(p), "--evidence-root", str(root)])
    assert e.value.code == 2 and "REFUSED" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:                                         # refusal exits 2
        cli.main(["staging", "calendar-confirm", "--owner-capture", "--date", "2026-10-06", "--kind", "coverage",
                  "--evidence-rule-id", "egx-cal", "--evidence", sha, "--quote", SESSION_Q, "--calendar", str(p),
                  "--evidence-root", str(root)])
    assert e.value.code == 2


def test_cli_capture_refusal_exits_2(tmp_path, capsys):
    src = _file(tmp_path, "x.exe")
    with pytest.raises(SystemExit) as e:
        cli.main(["rules", "owner-capture", "--rule-id", "egx-cal", "--file", str(src), "--url", URL, "--captured-at", WHEN,
                  "--captured-by", "owner", "--browser", "Chrome", "--evidence-root", str(tmp_path / "oc")])
    assert e.value.code == 2 and "REFUSED" in capsys.readouterr().out
