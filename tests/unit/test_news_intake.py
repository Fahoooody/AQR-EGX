"""Manual and watched intake: the route for a source we cannot reach, and the discipline that it borrows nothing.

A person who is allowed to hold a filing drops it in a folder; intake takes it from there through the same
capture path a fetch uses. The tests here exist to pin the asymmetry that makes that honest rather than a
shortcut: manual material becomes evidence about the issuer, and never evidence about a feed. So the
intake instant is the only clock that can make a document available, a typed or printed date stays a
``PublicationClaim``, ``valid_content`` stays false while ``evidence_held`` is true, source health refuses
to read a busy drop folder as a working route, and a saved block page is still a block page no matter what
the caller declared.

Everything here is synthetic material written into a temporary home. No network, no model, no real
publisher content, and no schedule: a scan is one walk of one folder, called by whoever calls it.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.newsdoc import capture as cap
from egxlab.newsdoc import export as X
from egxlab.newsdoc import health as H
from egxlab.newsdoc import intake as I
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, PublicationClaim
from tests.conftest import WRITE_EPOCH
from tests.newsdelivery import chain_claim

CAIRO = timezone(timedelta(hours=2))
T0 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
T_LATER = T0 + timedelta(hours=6)

SOURCE = "manual:cib-ir"
RUN = "intake-run-1"
STATEMENT = "Consolidated results for the year ended 31 December 2025. Net profit EGP 1,250 million.\n"
WAF_TEXT = ("<html><head><title>Request Rejected</title></head><body>The requested URL was rejected by the web"
            " application firewall. Quote the following support ID: <b>987654321</b></body></html>")
SHELL_HTML = ("<html><head><script>var x = 1;</script></head><body>   </body></html>")

GRANT = dict(granted_by="Owner", retention_basis="synthetic test material", source_identity="Fictional Issuer IR")


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s, tmp_path
    s.close()


def drop(tmp_path, name, text=STATEMENT) -> Path:
    p = Path(tmp_path) / "drop" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def take(st, s, path, *, at=T0, claim=True, **kw) -> I.IntakeResult:
    """Hand one file in the way a person who has looked at the record does.

    A corrected re-drop revises a document the record already holds, and G2-1 is the rule that the hand-in has to
    *say* which version it revises: the intake instant is a clock the caller declares, so it can no more put a
    delivery after the head than a fetch's ``responded_at`` can. ``claim=False`` is the refused shape the review
    found, and a test that wants to name some other version passes ``expected_predecessor`` itself.
    """
    for name in ("granted_by", "retention_basis", "source_identity"):
        kw.setdefault(name, GRANT[name])
    file = Path(path)
    if claim and "expected_predecessor" not in kw and file.is_file():
        kw["expected_predecessor"] = chain_claim(
            s, source_id=kw.get("source_id", SOURCE), requested_at=at, body=file.read_bytes(),
            doc_key=(kw.get("doc_key") or file.stem).strip(), file_name=file.name)
    return I.intake_file(s, st, path=path, source_id=kw.pop("source_id", SOURCE),
                         run_id=kw.pop("run_id", RUN), intake_at=at, **kw)


def attempts(store):
    return store.query(FetchAttempt)


def obs_count(store):
    return store.conn.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"]


def versions(store, key):
    return L.versions(store, key)


def originals(st):
    return sorted(p.name for p in (L.library_dir(st) / "originals").glob("*"))


# ------------------------------------------------------------------------------- nothing is taken on trust
@pytest.mark.parametrize("missing", ["granted_by", "retention_basis", "source_identity", "run_id"])
def test_intake_writes_nothing_until_every_answer_is_stated(home, missing):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    kw = {**GRANT, "run_id": RUN}
    kw[missing] = "   "
    out = take(st, s, path, **kw)
    assert out.status is I.IntakeStatus.REFUSED
    assert out.reason.startswith(f"{missing} is blank")
    assert attempts(s) == [] and obs_count(s) == 0 and versions(s, "issuer-2025-fy") == []
    assert originals(st) == [], "a refusal must not leave bytes in the store"


def test_a_blank_answer_names_the_field_that_is_missing_rather_than_the_first_one_it_tried(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), granted_by="", retention_basis="", source_identity="")
    assert "granted_by is blank" in out.reason and "on trust" in out.reason


def test_a_naive_intake_instant_is_refused_because_it_cannot_become_availability(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), at=datetime(2026, 11, 3, 9, 0))
    assert out.status is I.IntakeStatus.REFUSED
    assert "timezone-aware" in out.reason and "available_at" in out.reason
    assert attempts(s) == [] and originals(st) == []


# ------------------------------------------------------------------------------------------------- the file
def test_an_unsupported_type_is_refused_with_the_accepted_list(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.docx", "text that would parse"))
    assert out.status is I.IntakeStatus.REFUSED
    assert ".docx" in out.reason and ".pdf" in out.reason
    assert originals(st) == []


def test_a_file_with_no_bytes_is_refused_rather_than_held_as_content(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt", "   \n"))
    assert out.status is I.IntakeStatus.REFUSED and "no bytes" in out.reason
    assert obs_count(s) == 0


def test_a_missing_file_and_a_subfolder_are_each_refused_by_name(home):
    st, s, tmp = home
    missing = take(st, s, Path(tmp) / "drop" / "never-arrived.txt")
    assert missing.status is I.IntakeStatus.REFUSED and "no such file" in missing.reason
    drop(tmp, "sub/nested.txt")
    folder = take(st, s, Path(tmp) / "drop" / "sub")
    assert folder.status is I.IntakeStatus.REFUSED and "not a regular file" in folder.reason


def test_the_file_name_is_the_key_and_a_name_that_breaks_the_rule_is_refused(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "Issuer 2025 FY.txt"))
    assert out.status is I.IntakeStatus.REFUSED
    assert "'Issuer 2025 FY'" in out.reason and "lowercase" in out.reason
    assert versions(s, "Issuer 2025 FY") == []


def test_an_oversized_file_is_refused_before_anything_is_written(home, tmp_path, monkeypatch):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    path.write_bytes(b"0" * 40)
    monkeypatch.setattr(L, "MAX_BYTES", 16)
    out = take(st, s, path)
    assert out.status is I.IntakeStatus.REFUSED and "larger than" in out.reason
    assert originals(st) == []


# ----------------------------------------------------------------------------------- what one held file writes
def test_a_held_file_writes_one_attempt_one_observation_and_version_one(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    out = take(st, s, path)
    assert out.status is I.IntakeStatus.HELD
    assert len(attempts(s)) == 1 and obs_count(s) == 1 and len(versions(s, "issuer-2025-fy")) == 1
    a = out.attempt
    assert a.outcome is AttemptOutcome.MANUAL_INTAKE and a.outcome.is_promotable
    assert a.origin is C.Origin.MANUAL
    assert s.get_observation(a.observation_id).origin is C.Origin.MANUAL
    # the bytes we hold are exactly the bytes the person gave us, not a re-encoding of them
    assert (st.home / a.raw_relpath).read_bytes() == path.read_bytes()
    assert a.content_sha == hashlib.sha256(path.read_bytes()).hexdigest() == out.version.original_sha256


def test_the_record_says_a_person_brought_this_and_never_claims_a_request_was_made(home):
    st, s, tmp = home
    a = take(st, s, drop(tmp, "issuer-2025-fy.txt")).attempt
    assert a.url == f"manual://{SOURCE}/issuer-2025-fy.txt"
    assert a.http_status is None and a.final_url is None
    assert "no request was made" in a.notes


def test_manual_material_is_usable_without_ever_reading_as_a_working_route(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"))
    assert out.attempt.outcome.is_promotable and not out.attempt.outcome.is_content
    assert out.status is I.IntakeStatus.HELD, "the held file is the evidence that promotable material landed"
    # the two capture answers must disagree, and the disagreement is the whole design
    assert cap.CaptureResult(attempt=out.attempt, outcome=out.attempt.outcome).valid_content is False
    assert cap.CaptureResult(attempt=out.attempt, outcome=out.attempt.outcome,
                             observation=s.get_observation(out.attempt.observation_id)).evidence_held is True
    assert AttemptOutcome.CHALLENGE.is_promotable is False


def test_a_real_fetch_that_never_arrived_is_still_not_promotable(home):
    """The declared branch is the only thing that makes manual bytes promotable; a status-less fetch stays a failure."""
    st, s, tmp = home
    body = drop(tmp, "issuer-2025-fy.txt").read_bytes()
    res = cap.capture(s, st, source_id=SOURCE, url="https://example.invalid/x.txt", body=body,
                      requested_at=T0, run_id=RUN, status=None, doc_key="never", **GRANT)
    assert res.outcome is AttemptOutcome.TRANSPORT_ERROR
    assert res.evidence_held is False and res.version is None and obs_count(s) == 0


def test_the_grant_and_basis_are_recorded_rather_than_assumed(home):
    st, s, tmp = home
    take(st, s, drop(tmp, "issuer-2025-fy.txt"), granted_by="Owner", retention_basis="owner-held copy, search only")
    perms = L.permissions(s, "issuer-2025-fy")
    assert len(perms) == 1
    assert perms[0].granted_by == "Owner" and perms[0].basis == "owner-held copy, search only"


# ---------------------------------------------------------------------- the clock: intake instant only, ever
def test_the_intake_instant_is_the_only_clock_that_makes_the_document_available(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), published_claim="2025-12-31")
    v = out.version
    assert v.available_at == T0 and v.recorded_at == T0
    assert v.published_at is None, "a date a page prints or a person types never becomes the library's publication time"


def test_a_typed_date_becomes_a_claim_with_its_ambiguity_written_down(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), published_claim="2025-12-31")
    claim = out.claim
    assert claim is not None and claim.origin is C.Origin.MANUAL
    assert claim.raw_value == "2025-12-31" and claim.timezone_basis == "NAIVE_ASSERTED"
    assert "date only" in claim.ambiguity
    assert claim.parsed_at == cap.end_of_day_cairo(date(2025, 12, 31))
    assert claim.observed_at == T0
    assert s.query(PublicationClaim) == [claim]


def test_an_unparseable_typed_date_is_recorded_as_unparseable_rather_than_dropped(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), published_claim="31/02/2025")
    assert out.status is I.IntakeStatus.HELD
    assert out.claim.timezone_basis == "UNPARSEABLE" and out.claim.parsed_at is None
    assert "impossible date" in out.claim.ambiguity
    assert len(s.query(PublicationClaim)) == 1


def test_a_claimed_date_after_the_intake_is_flagged_as_impossible_in_the_claim(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), published_claim="2027-01-01")
    assert "after we observed it" in out.claim.ambiguity


def test_no_claim_is_written_when_the_person_did_not_offer_a_date(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"))
    assert out.claim is None and s.query(PublicationClaim) == []


# --------------------------------------------------------------------- a declaration cannot buy a promotion
def test_a_block_page_saved_from_a_browser_is_refused_even_though_it_was_declared_manual(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt", WAF_TEXT))
    assert out.status is I.IntakeStatus.REFUSED
    assert out.attempt.outcome is AttemptOutcome.CHALLENGE
    assert out.attempt.challenge_marker == "F5_BIGIP_ASM"
    assert "F5_BIGIP_ASM" in out.reason
    assert obs_count(s) == 0 and versions(s, "issuer-2025-fy") == []
    assert len(attempts(s)) == 1, "the refusal is on the record as evidence of what the folder held"


def test_an_empty_shell_is_refused_as_an_empty_template_not_as_material(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.html", SHELL_HTML))
    assert out.status is I.IntakeStatus.REFUSED and out.attempt.outcome is AttemptOutcome.EMPTY_TEMPLATE
    assert obs_count(s) == 0


def test_capture_refuses_to_declare_any_outcome_other_than_manual_intake(home):
    st, s, tmp = home
    with pytest.raises(ValueError, match="only MANUAL_INTAKE may be declared"):
        cap.capture(s, st, source_id=SOURCE, url="https://example.invalid/x.txt", body=STATEMENT.encode(),
                    granted_by="synthetic test harness",
                    requested_at=T0, run_id=RUN, status=200, declared_outcome=AttemptOutcome.CONTENT)
    with pytest.raises(ValueError, match="no HTTP status"):
        cap.capture(s, st, source_id=SOURCE, url=f"manual://{SOURCE}/x.txt", body=STATEMENT.encode(),
                    granted_by="synthetic test harness",
                    requested_at=T0, run_id=RUN, status=200, declared_outcome=AttemptOutcome.MANUAL_INTAKE)
    assert attempts(s) == [] and obs_count(s) == 0


# --------------------------------------------------------------------- health must not read a folder as a feed
def test_a_source_that_only_received_manual_files_is_unknown_not_healthy(home):
    st, s, tmp = home
    take(st, s, drop(tmp, "issuer-2025-fy.txt"))
    h = H.derive(s, source_id=SOURCE, as_of=T_LATER)
    assert h.state is H.SourceState.UNKNOWN
    assert "excluded from this judgement" in h.reason
    assert h.by_outcome == {"MANUAL_INTAKE": 1}, "the manual rows are counted, they are just not believed about the route"


def test_a_manual_drop_does_not_lift_a_blocked_route_out_of_blocked(home):
    st, s, tmp = home
    cap.capture(s, st, source_id=SOURCE, url="https://cib.invalid/ir", body=WAF_TEXT.encode(),
                granted_by="synthetic test harness", retention_basis="synthetic test material",
                requested_at=T0, responded_at=T0, run_id="probe-1", status=200, headers={"content-type": "text/html"})
    take(st, s, drop(tmp, "issuer-2025-fy.txt"), at=T_LATER)
    h = H.derive(s, source_id=SOURCE, as_of=T_LATER + timedelta(hours=1))
    assert h.state is H.SourceState.BLOCKED
    assert "excluded from this judgement" in h.reason
    assert h.attempts == 2 and h.by_outcome == {"CHALLENGE": 1, "MANUAL_INTAKE": 1}


def test_a_manual_drop_does_not_change_a_healthy_route_either(home):
    st, s, tmp = home
    cap.capture(s, st, source_id=SOURCE, url="https://cib.invalid/ir.txt", body=STATEMENT.encode(),
                requested_at=T0, responded_at=T0, run_id="probe-1", status=200, headers={"content-type": "text/plain"},
                **GRANT)
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path, source_id="manual:another", at=T_LATER)
    take(st, s, path, source_id="manual:another", at=T_LATER + timedelta(minutes=1))
    h = H.derive(s, source_id=SOURCE, as_of=T_LATER + timedelta(hours=1))
    assert h.state is H.SourceState.HEALTHY and "excluded" not in h.reason and h.attempts == 1
    other = H.derive(s, source_id="manual:another", as_of=T_LATER + timedelta(hours=1))
    assert other.state is H.SourceState.UNKNOWN and "2 manual intake attempt" in other.reason


# ------------------------------------------------------------------------------ repeats must not rewrite history
def test_the_same_file_dropped_twice_is_one_version_and_two_attempt_rows(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    first = take(st, s, path)
    second = take(st, s, path, at=T_LATER)
    assert first.status is I.IntakeStatus.HELD and second.status is I.IntakeStatus.REPLAYED
    vs = versions(s, "issuer-2025-fy")
    assert [v.version for v in vs] == [1]
    assert vs[0].original_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert "nothing was overwritten" in second.reason
    assert len(attempts(s)) == 2
    assert {a.attempt_id for a in attempts(s)} == {first.attempt.attempt_id, second.attempt.attempt_id}
    # each delivery is its own observation — that is the append-only rule capture already follows — while the
    # library holds one version of one document, so nothing is counted twice as material
    assert obs_count(s) == 2 and first.attempt.observation_id != second.attempt.observation_id


def test_changed_bytes_need_a_reason_and_make_a_new_version_without_touching_the_first(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path)
    first_bytes = path.read_bytes()
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    out = take(st, s, path, at=T_LATER, revision_reason="restated net profit in the signed filing")
    assert out.status is I.IntakeStatus.HELD and out.version.version == 2
    assert "a revision" in out.reason
    vs = versions(s, "issuer-2025-fy")
    assert [v.version for v in vs] == [1, 2]
    assert vs[0].original_sha256 == hashlib.sha256(first_bytes).hexdigest()
    assert vs[1].original_sha256 == hashlib.sha256(path.read_bytes()).hexdigest() != vs[0].original_sha256
    assert vs[1].revision_reason == "restated net profit in the signed filing"
    assert (st.home / f"library/demo/originals/{vs[0].original_sha256}.txt").read_bytes() == first_bytes


def test_changed_bytes_without_a_reason_keep_the_evidence_and_say_why_nothing_was_registered(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path)
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    out = take(st, s, path, at=T_LATER)
    assert out.status is I.IntakeStatus.RETAINED_NOT_REGISTERED
    assert out.version is None and len(versions(s, "issuer-2025-fy")) == 1
    assert "not promoted to a library version" in out.reason and "give a reason" in out.reason
    assert out.attempt is not None and obs_count(s) == 2, "the restated page is held even though it is not registered"


def test_identical_bytes_offered_as_a_revision_are_said_not_silently_dropped(home):
    """A person can hand back the same file and call it a correction; the bytes decide, and the reason stays visible.

    The library makes no version from identical bytes, so the revision reason would vanish if intake reported
    only "already held". It reports the disagreement instead: the reason is on the result, the attempt row is
    still written, and no version claims a change that the bytes do not show.
    """
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path)
    out = take(st, s, path, at=T_LATER, revision_reason="issuer re-published the same PDF with a cover note")
    assert out.status is I.IntakeStatus.REPLAYED
    assert [v.version for v in versions(s, "issuer-2025-fy")] == [1]
    assert versions(s, "issuer-2025-fy")[0].revision_reason is None
    assert "offered as a revision" in out.reason and "issuer re-published the same PDF" in out.reason
    assert len(attempts(s)) == 2, "the repeat delivery is still evidence that it was handed to us"


def test_reverting_to_earlier_bytes_is_a_new_version_with_a_reason_not_a_replay(home):
    """The replay test reads the *last* version, so old bytes coming back are a revision rather than a repeat.

    That is the append-only rule working: v1 and v2 stay held and v3 says which bytes it is, so a reader can see
    the document move back without any version being rewritten.
    """
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path)
    v1 = path.read_bytes()
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    take(st, s, path, at=T_LATER, revision_reason="restated net profit")
    path.write_bytes(v1)
    out = take(st, s, path, at=T_LATER + timedelta(hours=3),
               revision_reason="the restatement was withdrawn and the original figure stands")
    assert out.status is I.IntakeStatus.HELD and out.version.version == 3
    vs = versions(s, "issuer-2025-fy")
    assert [v.version for v in vs] == [1, 2, 3]
    assert vs[2].original_sha256 == vs[0].original_sha256 != vs[1].original_sha256
    assert "a revision" in out.reason


def test_a_hand_in_that_names_no_predecessor_is_refused_and_a_claimed_re_drop_registers(home):
    """G2-2's second half, closed: the route a person hands material in carries the same ordering contract.

    ``intake.py`` used to tell the reader to re-offer with ``expected_predecessor`` while ``intake_file`` had no
    such parameter, so the advice could not be followed on the only route where historic material actually
    arrives. Both arms are on the signature now, and the verdict is the chain's, not the calendar's: naming
    nothing is refused, naming a version the record does not hold as the head is refused too, and naming the head
    registers — each refusal quoting the version id the person has to read off the record and re-offer.
    """
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path)
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    refused = take(st, s, path, at=T_LATER, claim=False, revision_reason="restated net profit")
    assert refused.status is I.IntakeStatus.RETAINED_NOT_REGISTERED
    assert "no predecessor" in refused.reason, refused.reason
    assert [v.version for v in versions(s, "issuer-2025-fy")] == [1], "the hand-in moved the document on a guess"
    head = versions(s, "issuer-2025-fy")[0]
    assert head.version_id in refused.reason, "and the refusal says which version to name"
    wrong = take(st, s, path, at=T_LATER + timedelta(minutes=5), revision_reason="restated net profit",
                 expected_predecessor="libv_some_version_this_record_does_not_hold")
    assert wrong.status is I.IntakeStatus.RETAINED_NOT_REGISTERED and "names" in wrong.reason
    assert [v.version for v in versions(s, "issuer-2025-fy")] == [1]
    right = take(st, s, path, at=T_LATER + timedelta(minutes=10), revision_reason="restated net profit",
                 expected_predecessor=head.version_id)
    assert right.status is I.IntakeStatus.HELD and right.version.version == 2
    assert [v.version for v in versions(s, "issuer-2025-fy")] == [1, 2]
    assert len(attempts(s)) == 4, "every claim about one moment stays on the record, including the refused ones"


def test_the_ordering_verdict_does_not_change_with_the_instant_the_writes_used(home, clock):
    """G2-2: the same historic revision used to register under the 1970 pin and be refused under today's date.

    That gap was not a bug in a corner case — it was the ordering rule reading the write clock, which a test
    fixture can move and an operator cannot. The repair makes the verdict the chain's instead of the calendar's,
    so the honest regression is one scenario run twice inside a single test: once with the pin, once with
    ``records.write_clock()`` answering for real, which under the old rule is the refusing side. Every status,
    version number and refusal kind has to come out the same, and the write instants have to come out different
    — otherwise the second run proved nothing about the real clock. The two runs use their own documents and
    their own figures, because the record refuses to merge two deliveries that would share an observation id
    while saying different things, and that rule is tested on its own above.
    """
    def run(key: str, drop_name: str, figure: str) -> list[tuple]:
        path = drop(tmp_path, drop_name, STATEMENT.replace("1,250", figure))
        first = take(st, s, path, at=T0, doc_key=key)
        path.write_text(STATEMENT.replace("1,250", figure.replace("5", "6")), encoding="utf-8")
        head = versions(s, key)[0]
        bare = take(st, s, path, at=T_LATER, doc_key=key, claim=False, revision_reason="restated net profit")
        claimed = take(st, s, path, at=T_LATER + timedelta(minutes=10), doc_key=key,
                       revision_reason="restated net profit", expected_predecessor=head.version_id)
        return [(r.status.value, r.version.version if r.version else None,
                 "no predecessor" in (r.reason or "") or "names" in (r.reason or ""))
                for r in (first, bare, claimed)]

    st, s, tmp_path = home
    pinned = run("issuer-pinned", "issuer-pinned.txt", "1,250")
    assert [a.persisted_at for a in attempts(s)] == [clock.now] * 3, "the pinned run wrote at the 1970 pin"
    wrote_at = clock.production()
    real = run("issuer-real", "issuer-real.txt", "1,251")
    stamped = {a.doc_key: a.persisted_at for a in attempts(s) if a.doc_key}
    assert real == pinned, "the order a delivery claims is the answer; the write instant is not part of it"
    assert pinned[1][2] and real[1][2], "the unclaimed revision is refused on both clocks, not only the pin"
    assert [v.version for v in versions(s, "issuer-real")] == [1, 2]
    assert stamped["issuer-pinned"] == WRITE_EPOCH < wrote_at <= stamped["issuer-real"] <= C.utcnow(), \
        "handing the clock back changed the instants, which is what makes the second run evidence"
    assert versions(s, "issuer-pinned")[-1].recorded_at == T_LATER + timedelta(minutes=10)
    assert versions(s, "issuer-real")[-1].recorded_at > T_LATER, \
        "the same delivery is bounded by today's write under the real clock and by the declared instant under the pin"


def test_an_original_that_fails_its_own_hash_is_refused_not_blindly_rewritten(home):
    """Same bytes, different hash on disk: intake names the byte-store refusal instead of trusting either."""
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    held = take(st, s, path)
    stored = st.home / held.attempt.raw_relpath
    os.chmod(stored, 0o600)
    stored.write_bytes(b"somebody edited the original")
    os.chmod(stored, 0o400)
    out = take(st, s, path, at=T_LATER)
    assert out.status is I.IntakeStatus.REFUSED
    assert "fails its hash check" in out.reason
    assert obs_count(s) == 1, "the corrupt store is refused before a second observation is written"


# -------------------------------------------------------------------------------- the id collision, answered
def test_two_deliveries_that_would_share_an_observation_id_are_refused_rather_than_merged(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    first = take(st, s, path, source_identity="Fictional Issuer IR")
    assert first.status is I.IntakeStatus.HELD
    # same bytes, same instant, same source id, same file name: the id is identical while the payload is not,
    # because the observation keeps the identity of who sent it.
    clash = take(st, s, path, source_identity="A different desk at the same issuer")
    assert clash.status is I.IntakeStatus.REFUSED
    assert "discriminator" in clash.reason and "refuses" in clash.reason
    assert obs_count(s) == 1 and len(attempts(s)) == 1
    assert s.get_observation(first.attempt.observation_id).source_identity == "Fictional Issuer IR"


def test_a_named_drop_zone_keeps_two_deliveries_apart(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    a = take(st, s, path, discriminator="inbox-ciro", source_identity="Fictional Issuer IR")
    b = take(st, s, path, discriminator="inbox-email", source_identity="A different desk at the same issuer")
    assert a.status is I.IntakeStatus.HELD and b.status is I.IntakeStatus.REPLAYED
    assert obs_count(s) == 2 and len(attempts(s)) == 2
    assert a.attempt.observation_id != b.attempt.observation_id
    assert len(versions(s, "issuer-2025-fy")) == 1, "one file, one document: two zones do not make two filings"


# ------------------------------------------------------------------- the grant a hand-in carries (N-01 repair)
ALICE = "Alice, issuer IR officer, 2026-11-03"
BOB = "Bob, new compliance lead, 2026-12-13"


def _hold_write_lock(store):
    """The real SQLite write lock, held from another connection: no monkeypatching of the failure."""
    store.conn.execute("PRAGMA busy_timeout=200")
    other = sqlite3.connect(store.path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    other.execute("CREATE TABLE _another_writer_holds_this (x)")
    return other


def _release_write_lock(other):
    other.execute("ROLLBACK")
    other.close()


def test_a_folder_the_store_refused_is_reported_file_by_file_not_stopped_at_the_first(home):
    """Finding 1, folder half: an uncaught write error used to abort the scan mid-folder, silently.

    The person watching the drop zone needs to know which of the day's files landed. A locked store refuses
    every one of them, so every one is reported, and the same scan run again once the store is writable
    takes all three — a rolled-back delivery leaves nothing a retry collides with.
    """
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    drop(tmp, "bbb.txt", "Revenue EGP 3,400 million for the year ended 31 December 2025.\n")
    drop(tmp, "ccc.txt", "Total assets EGP 9,100 million for the year ended 31 December 2025.\n")
    other = _hold_write_lock(s)
    try:
        blocked = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    finally:
        _release_write_lock(other)
    assert blocked.counts == {"seen": 3, "REFUSED": 3}
    text = blocked.summary()
    for name in ("aaa.txt", "bbb.txt", "ccc.txt"):
        assert name in text, f"{name} was seen and must be named"
    assert "the store refused" in text and "Re-run" in text
    assert attempts(s) == [] and obs_count(s) == 0 and versions(s, "aaa") == []
    assert versions(s, "bbb") == [] and versions(s, "ccc") == []
    assert len(originals(st)) == 3, ("the retained bytes stay — an orphan file is what the byte store already "
                                     "calls harmless — while nothing in the database refers to them")

    taken = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert taken.counts == {"seen": 3, "HELD": 3}
    assert len(attempts(s)) == 3 and obs_count(s) == 3
    assert [len(versions(s, k)) for k in ("aaa", "bbb", "ccc")] == [1, 1, 1]


def test_a_locked_store_refuses_a_file_that_could_never_be_promoted_too(home):
    """Blocker 4: the rejected-capture arm wrote its attempt row outside the transaction and without a guard.

    A WAF page saved into the drop folder is refused before any library write, so the only row it makes is the
    attempt — and a locked store turned that one write into an uncaught ``sqlite3.OperationalError`` that stopped
    the whole scan. Every file still has to be accounted for, including the ones that were never going to become
    documents.
    """
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    drop(tmp, "waf-page.html", WAF_TEXT)
    other = _hold_write_lock(s)
    try:
        blocked = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    finally:
        _release_write_lock(other)
    assert blocked.counts == {"seen": 2, "REFUSED": 2}, blocked.summary()
    assert attempts(s) == [] and obs_count(s) == 0, "the refused scan wrote nothing anywhere"
    text = blocked.summary()
    for name in ("aaa.txt", "waf-page.html"):
        assert name in text, f"{name} was seen and must be named"

    again = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0 + timedelta(hours=1),
                         **GRANT)
    assert again.counts == {"seen": 2, "HELD": 1, "REFUSED": 1}, again.summary()
    refused = [r for r in again.results if r.status is I.IntakeStatus.REFUSED][0]
    assert "CHALLENGE" in refused.reason and "waf-page" in refused.path
    assert len(attempts(s)) == 2 and len(versions(s, "aaa")) == 1


def test_a_publication_claim_the_store_refused_is_a_partial_intake_not_a_held_file(home):
    """The claim is a deliberately separate follow-up write, so its failure has to be said out loud.

    Capture commits the delivery in one transaction; the ``PublicationClaim`` is then written on its own, because
    a printed date is a claim about the source rather than part of the delivery. When that second write fails the
    document genuinely is held and the claim genuinely is missing — reporting plain ``HELD`` would lose the gap,
    and reporting ``REFUSED`` would deny a document that is on the record. ``PARTIAL`` names both halves and the
    re-run that completes them.
    """
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    held = take(st, s, path)
    assert held.status is I.IntakeStatus.HELD
    other = _hold_write_lock(s)
    try:
        out = take(st, s, path, published_claim="2025-12-31")
    finally:
        _release_write_lock(other)
    assert out.status is I.IntakeStatus.PARTIAL, out.reason
    assert "publication claim" in out.reason and "not recorded" in out.reason
    assert s.query(PublicationClaim) == []
    assert len(attempts(s)) == 1 and len(versions(s, "issuer-2025-fy")) == 1
    assert len(L.permissions(s, "issuer-2025-fy")) == 1, "a refused follow-up write touches no grant either"

    done = take(st, s, path, published_claim="2025-12-31")
    assert done.status is I.IntakeStatus.REPLAYED and done.claim is not None
    claims = s.query(PublicationClaim)
    assert len(claims) == 1 and claims[0].parsed_at is not None
    assert len(attempts(s)) == 1 and len(versions(s, "issuer-2025-fy")) == 1, "the retry completed without duplicating"
    assert "already on the record" in done.reason


def test_a_scan_reports_a_partial_file_as_partial(home):
    """A scan's counts are how the person watching the drop zone learns what to re-run, so the new state rides them.

    ``intake_dir`` takes no folder-wide publication date — a printed date belongs to one file, not to a set — so
    the two results here are real deliveries assembled into the one walk that would have made them.
    """
    st, s, tmp = home
    path = drop(tmp, "aaa.txt")
    take(st, s, path)
    other = _hold_write_lock(s)
    try:
        partial = take(st, s, path, published_claim="2025-12-31")
    finally:
        _release_write_lock(other)
    held = take(st, s, drop(tmp, "bbb.txt"), at=T_LATER)
    scan = I.IntakeScan(source_id=SOURCE, intake_at=T0, results=(partial, held))
    assert scan.counts == {"seen": 2, "PARTIAL": 1, "HELD": 1}
    text = scan.summary()
    assert "1 partial" in text and "aaa.txt" in text and "publication claim" in text
    assert "all complete" not in text.lower()


def test_intake_reports_the_grant_a_restated_file_could_not_record(home):
    """Finding 2, reporting half: the file is held, and the reason says the access decision did not move."""
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path, granted_by=ALICE, promote_uses=("search", "assistant_context"))
    L.set_permission(s, "issuer-2025-fy", uses=[], granted_by=ALICE,
                     basis="withdrawn at the issuer's request", now=T0 + timedelta(minutes=30))
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    out = take(st, s, path, at=T_LATER, granted_by=BOB, revision_reason="restated net profit",
               promote_uses=("search", "assistant_context"))
    assert out.status is I.IntakeStatus.HELD and out.version.version == 2
    assert "grants no use at all" in out.reason, out.reason
    held, _ = L.eligible(s, st, L.Scope(as_of=T_LATER + timedelta(hours=1), use="search"))
    assert held == [], "the withdrawal the owner wrote still governs the restated document"


def test_a_restatement_handed_in_without_a_new_grant_keeps_the_standing_one(home):
    """Should-fix 7: a folder re-drop of a corrected file used to narrow every document to ``search``."""
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path, granted_by=ALICE, promote_uses=("search", "assistant_context"))
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    out = take(st, s, path, at=T_LATER, granted_by=ALICE, revision_reason="restated net profit")
    assert out.version.version == 2
    assert len(L.permissions(s, "issuer-2025-fy")) == 1, "no row, because no grant changed"
    held, _ = L.eligible(s, st, L.Scope(as_of=T_LATER + timedelta(hours=1), use="assistant_context"))
    assert [v.version for v in held] == [2]


def test_a_hand_in_can_narrow_a_grant_when_the_person_states_it(home):
    st, s, tmp = home
    path = drop(tmp, "issuer-2025-fy.txt")
    take(st, s, path, granted_by=ALICE, promote_uses=("search", "assistant_context"))
    path.write_text(STATEMENT.replace("1,250", "1,254"), encoding="utf-8")
    out = take(st, s, path, at=T_LATER, granted_by=BOB, revision_reason="restated net profit",
               promote_uses=("search",))
    assert out.version.version == 2
    perms = L.permissions(s, "issuer-2025-fy")
    assert [p.granted_by for p in perms] == [ALICE, BOB] and perms[-1].uses == ["search"]
    blocked, why = L.eligible(s, st, L.Scope(as_of=T_LATER + timedelta(hours=1), use="assistant_context"))
    assert blocked == [] and why["NO_PERMISSION"] == 1


# ------------------------------------------------------------------------------------------- the folder scan
def test_a_scan_reports_every_file_it_saw_with_counts_and_reasons(home):
    st, s, tmp = home
    drop(tmp, "aaa-good.txt")
    drop(tmp, "bbb-blocked.txt", WAF_TEXT)
    drop(tmp, "ccc-empty.txt", "")
    drop(tmp, "ddd-unsupported.docx", "whatever")
    scan = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert scan.counts == {"seen": 4, "HELD": 1, "REFUSED": 3}
    text = scan.summary()
    assert "4 file(s) seen in one scan" in text
    for name in ("bbb-blocked.txt", "ccc-empty.txt", "ddd-unsupported.docx"):
        assert name in text, f"{name} was seen and must be named"
    assert len(attempts(s)) == 2, "the empty and unsupported files were refused before any write"
    assert obs_count(s) == 1 and len(versions(s, "aaa-good")) == 1


def test_a_subfolder_is_refused_by_name_instead_of_skipped(home):
    st, s, tmp = home
    drop(tmp, "aaa-good.txt")
    (Path(tmp) / "drop" / "nested").mkdir()
    scan = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert scan.counts["seen"] == 2
    assert any(r.path.endswith("/nested") and "not a regular file" in r.reason for r in scan.refusals)


def test_the_folder_name_is_the_default_discriminator_so_two_zones_cannot_collide(home):
    st, s, tmp = home
    inbox = drop(tmp, "issuer-2025-fy.txt")
    first_dir = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert first_dir.results[0].status is I.IntakeStatus.HELD

    other = Path(tmp) / "drop2"
    other.mkdir()
    shutil.copy2(inbox, other / inbox.name)
    second = I.intake_dir(s, st, drop_dir=other, source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert second.results[0].status is I.IntakeStatus.REPLAYED, "one file is still one document in the library"
    assert obs_count(s) == 2 and len(versions(s, "issuer-2025-fy")) == 1
    assert first_dir.results[0].attempt.observation_id != second.results[0].attempt.observation_id


def test_a_second_scan_of_an_unchanged_folder_holds_nothing_new_and_eats_nothing(home):
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    drop(tmp, "bbb.txt", "Revenue EGP 3,400 million for the year ended 31 December 2025.\n")
    first = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    second = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T_LATER, **GRANT)
    assert first.counts == {"seen": 2, "HELD": 2}
    assert second.counts == {"seen": 2, "REPLAYED": 2}
    assert "HELD" not in second.counts
    assert sorted(p.name for p in (tmp / "drop").iterdir()) == ["aaa.txt", "bbb.txt"], "intake does not consume the folder"
    assert len(attempts(s)) == 4
    assert len(versions(s, "aaa")) == len(versions(s, "bbb")) == 1


def test_a_folder_offered_as_a_revision_reaches_the_files_and_not_only_the_single_file_arm(home):
    """``intake_file`` discloses a revision reason the bytes refused to act on; a folder scan must not lose it.

    The watched-folder arm is the one a person with a restated set actually uses, so if ``intake_dir`` did not
    forward ``revision_reason`` the disclosure would exist only on the path nobody walks, and a repeat delivery
    would be reported as a plain replay.
    """
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    second = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T_LATER,
                          revision_reason="issuer re-issued the set with a corrected statement date", **GRANT)
    assert second.counts == {"seen": 1, "REPLAYED": 1}
    assert "offered as a revision" in second.results[0].reason
    assert "corrected statement date" in second.results[0].reason
    assert len(versions(s, "aaa")) == 1, "unchanged bytes still make no version, folder arm or not"


def test_a_scan_never_returns_a_label_without_its_counts(home):
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    scan = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    for forbidden in ("all complete", "complete", "finished", "done", "ok"):
        assert forbidden not in scan.summary().lower(), forbidden
    assert "1 file(s) seen" in scan.summary() and "1 held" in scan.summary()


def test_an_empty_folder_and_a_missing_folder_are_stated_as_they_are(home):
    st, s, tmp = home
    (tmp / "drop").mkdir()
    empty = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert empty.counts == {"seen": 0} and "0 file(s) seen" in empty.summary()
    missing = I.intake_dir(s, st, drop_dir=tmp / "nope", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert missing.counts == {"seen": 1, "REFUSED": 1}
    assert "no drop folder" in missing.summary()


def test_a_scan_without_the_grant_refuses_once_rather_than_reading_the_folder(home):
    st, s, tmp = home
    drop(tmp, "aaa.txt")
    scan = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0,
                        granted_by="", retention_basis=GRANT["retention_basis"],
                        source_identity=GRANT["source_identity"])
    assert scan.counts == {"seen": 1, "REFUSED": 1}
    assert attempts(s) == [] and obs_count(s) == 0
    assert "granted_by is blank" in scan.summary()


# ---------------------------------------------------------------------- nothing here may run by itself
def test_the_module_exposes_no_way_to_run_unattended():
    banned = re.compile(r"sched|watch|loop|timer|daemon|cron|forever|poll|start|serve", re.I)
    exposed = [name for name in vars(I) if not name.startswith("_") and not banned.search(name)]
    assert set(exposed) <= {"INTAKE_VERSION", "IntakeStatus", "IntakeResult", "IntakeScan", "intake_file",
                           "intake_dir", "dataclass", "replace", "datetime", "Path", "Callable", "Enum",
                           "annotations", "C", "library", "Settings", "Store", "IdempotencyConflict", "capture",
                           "sqlite3", "AttemptOutcome", "FetchAttempt", "PublicationClaim"}
    assert not [name for name in vars(I) if banned.search(name)], f"{name} would be a recurring entry point"


def test_a_held_manual_file_is_filed_under_the_homes_origin_and_says_so(home):
    st, s, tmp = home
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"))
    assert out.version.origin is C.Origin.DEMO, "the home decides the library's origin; intake does not claim REAL"
    assert out.attempt.origin is C.Origin.MANUAL
    assert "MANUAL" in out.reason and "DEMO" in out.reason


# --------------------------------------------------- the write clock on the route a person hands material in
def test_a_hand_in_is_placed_at_the_instant_it_landed_not_the_instant_the_caller_stated(home, clock):
    """Intake borrows no clock from the fetch path, so it must carry its own write instant.

    ``intake_at`` is a statement about the folder — "this is when the person says it arrived" — and a person can
    state it wrong or restate an old drop under an old date. The three times here are deliberately three different
    things: what the caller declared, when this system wrote the row, and what an earlier view is therefore allowed
    to show. Nothing in this file asserted the middle one before, which made the whole manual route rest on capture's
    tests to prove it stamps at all.
    """
    st, s, tmp = home
    clock.at(T_LATER)
    out = take(st, s, drop(tmp, "issuer-2025-fy.txt"), at=T0)
    assert out.status is I.IntakeStatus.HELD, out.reason
    assert out.attempt.persisted_at == T_LATER, "the writer stamped the instant it landed, not the instant stated"
    assert out.attempt.requested_at == out.attempt.responded_at == T0, "the declared clocks stay what the caller gave"
    assert out.version.available_at == out.version.recorded_at == T_LATER, "and the library row is bounded by it"

    assert X.snapshot(s, T0 + timedelta(hours=1))["documents"] == [], \
        "a view an hour after the stated instant cannot show material this system had not written yet"
    assert [d["doc_key"] for d in X.snapshot(s, T_LATER)["documents"]] == ["issuer-2025-fy"]


def test_a_scan_stamps_every_file_with_the_instant_the_scan_wrote_it(home, clock):
    """The folder arm goes through the same seam, file by file, and the scan is one writer."""
    st, s, tmp = home
    drop(tmp, "aaa-2025.txt")
    drop(tmp, "bbb-2025.txt", "Consolidated results for the year ended 31 December 2024. Net profit EGP 1,180 million.\n")
    clock.at(T_LATER)
    scan = I.intake_dir(s, st, drop_dir=tmp / "drop", source_id=SOURCE, run_id=RUN, intake_at=T0, **GRANT)
    assert scan.counts == {"seen": 2, "HELD": 2}, scan.summary()
    rows = attempts(s)
    assert len(rows) == 2
    assert {a.persisted_at for a in rows} == {T_LATER}, "every file in the scan carries the scan's write instant"
    assert {a.requested_at for a in rows} == {T0}, "while each still declares the intake instant the caller gave"
    assert X.snapshot(s, T0 + timedelta(hours=1))["documents"] == []
    assert len(X.snapshot(s, T_LATER)["documents"]) == 2


def test_a_typed_publication_date_stays_a_claim_while_the_write_clock_bounds_the_view(home, clock):
    """Three times, three jobs: the date the page prints, the intake instant, and the instant this system wrote.

    A typed "31 December 2024" is the most tempting way to make a hand-in look older than it is, and the claim
    record exists to keep that temptation honest: it is stored, cited and never used as availability. The bound a
    view applies to the document is the write clock, so the typed date cannot pull the file into an earlier instant.
    """
    st, s, tmp = home
    clock.at(T_LATER)
    out = take(st, s, drop(tmp, "issuer-2024-fy.txt"), at=T0, published_claim="31 December 2024")
    assert out.status is I.IntakeStatus.HELD, out.reason
    assert out.claim is not None and out.claim.raw_value == "31 December 2024"
    assert out.claim.observed_at == T0, "the claim states when we read it, which is the declared intake instant"
    assert out.attempt.persisted_at == T_LATER
    assert out.version.available_at == T_LATER, "and no typed date moved the document's availability"

    early = X.snapshot(s, T0 + timedelta(hours=1))
    assert early["documents"] == [] and early["counts"]["documents"] == 0
    assert len([c for c in s.query(PublicationClaim)]) == 1, "the claim is on the record even while the view is empty"
