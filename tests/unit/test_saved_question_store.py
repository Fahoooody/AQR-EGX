"""Acceptance 2 - append-only revisions, an idempotent retry, and no rewrite.

The thread id comes from the question itself, so a double-click lands on the same `(kind, id)` and the answer is
"already recorded". An edit is a new revision beside the old one, never a change to it, and the `docs` triggers are
what makes that a property of the database rather than a promise in the code.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.pipeline import DailyReport
from egxlab.research import question as Q

CAIRO = ZoneInfo("Africa/Cairo")
LENS = date(2024, 6, 1)
QUESTION = "Is the earnings-revision tilt still there after 2024 fees?"
CONCLUSION = "Not on this lens: the sign flips the moment fees enter."


def ver(sid, ticker, en=None, isin=None, vf=date(2024, 1, 1), vt=None):
    return C.SecurityVersion(security_id=sid, valid_from=vf, valid_to=vt, ticker=ticker, name_en=en, isin=isin,
                             status=C.ListingStatus.LISTED, origin=C.Origin.FIXTURE)


def ask(store, **kw):
    body = dict(question=QUESTION, as_of_session=LENS, conclusion=CONCLUSION, disposition="OPEN",
                disposition_reason="", refs=(), origin=C.Origin.FIXTURE)
    body.update(kw)
    return Q.save(store, **body)


def rows(store, thread=None):
    sql, params = "SELECT id FROM docs WHERE kind='SavedQuestion'", ()
    if thread:
        sql, params = "SELECT id FROM docs WHERE kind='SavedQuestion' AND json_extract(payload,'$.thread_id')=?", (thread,)
    return sorted(r[0] for r in store.conn.execute(sql, params))


# --------------------------------------------------------------------- the retry and the amendment
def test_saving_the_same_thing_twice_writes_one_row_and_says_so(store):
    ok1, msg1, first = ask(store)
    ok2, msg2, again = ask(store)
    assert ok1 and ok2
    assert first.record_key == again.record_key == f"{first.thread_id}@r1"
    assert "already recorded" in msg2.lower() and "already recorded" not in msg1.lower()
    assert rows(store) == [first.record_key]


def test_an_edit_writes_the_next_revision_and_leaves_the_first_readable(store):
    _, _, one = ask(store)
    ok, msg, two = ask(store, conclusion="Re-checked with the 2025 prints: still flipped.")
    assert ok and two.record_key == f"{one.thread_id}@r2" and two.amends == one.record_key
    assert "r2" in msg
    assert rows(store) == sorted([one.record_key, two.record_key])
    history = Q.revisions(store, one.thread_id)
    assert [(r.revision, r.amends) for r in history] == [(1, None), (2, one.record_key)]
    assert Q.latest(store, one.thread_id).record_key == two.record_key
    assert store.get(C.SavedQuestion, one.record_key) == one            # the original, untouched


def test_the_first_revision_is_never_rewritten(store):
    _, _, one = ask(store)
    before = one.digest()
    ask(store, conclusion="Amended wording.")
    ask(store, conclusion="Amended again.", disposition="ANSWERED")
    assert store.get(C.SavedQuestion, one.record_key).digest() == before
    assert [r.revision for r in Q.revisions(store, one.thread_id)] == [1, 2, 3]


def test_update_and_delete_on_a_saved_question_are_refused_by_the_trigger(store):
    _, _, rec = ask(store)
    for sql in ("UPDATE docs SET payload='{}' WHERE kind='SavedQuestion'",
                "DELETE FROM docs WHERE kind='SavedQuestion'"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            store.conn.execute(sql)
    assert rows(store) == [rec.record_key]


def test_list_latest_shows_one_row_per_thread_newest_first(store):
    _, _, first = ask(store)
    _, _, second = ask(store, question="Does the same tilt work on the equal-weight index?")
    ask(store, question="Does the same tilt work on the equal-weight index?", conclusion="Amended answer.")
    shown = Q.list_latest(store)
    assert len(shown) == 2, "one row per thread, not one per revision"
    keys = {r.record_key for r, _stamp in shown}
    assert keys == {first.record_key, f"{second.thread_id}@r2"}, "the amended thread shows r2, not r1"
    stamps = [stamp for _r, stamp in shown]
    assert stamps == sorted(stamps, reverse=True), "newest recording first"


# ------------------------------------------------------------------------ the join, or no join
def test_a_verified_isin_sets_the_join_and_the_column(store):
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank", isin="ZZDEMO000001"))
    _, _, rec = ask(store, refs=[("security", "ZZDEMO000001")])
    assert rec.security_id == "S1"
    col = store.conn.execute("SELECT security_id, as_of FROM docs WHERE id=?", (rec.record_key,)).fetchone()
    assert col[0] == "S1" and col[1] == LENS.isoformat(), "the record rides the existing columns (store.py:174,:176)"


def test_a_ticker_or_a_name_keeps_what_the_owner_typed_and_joins_nothing(store):
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank", isin="ZZDEMO000001"))
    _, _, rec = ask(store, refs=[("security", "FXA")])
    assert rec.security_id is None
    assert [r.ref_id for r in rec.refs] == ["FXA"], "refusing to join is not a licence to drop what was typed"
    assert Q.verified_join(store, rec.refs[0].ref_id, rec.as_of_session) == (None, "NOT_A_KEY")


def test_an_ambiguous_isin_joins_nothing(store):
    shared = "ZZSHARED0001"
    M.add_version(store, ver("S1", "AAA", "First Shared", isin=shared))
    M.add_version(store, ver("S2", "BBB", "Second Shared", isin=shared))
    _, _, rec = ask(store, refs=[("security", shared)])
    assert rec.security_id is None and [r.ref_id for r in rec.refs] == [shared]
    assert Q.verified_join(store, shared, LENS) == (None, "AMBIGUOUS")


def test_two_conflicting_joins_leave_the_row_unresolved_rather_than_guessing(store):
    M.add_version(store, ver("S1", "AAA", "One", isin="ZZDEMO000010"))
    M.add_version(store, ver("S2", "BBB", "Two", isin="ZZDEMO000011"))
    _, _, rec = ask(store, refs=[("security", "ZZDEMO000010"), ("security", "ZZDEMO000011")])
    assert rec.security_id is None and len(rec.refs) == 2


# ------------------------------------------------------------------------------------ pointers saved
def test_a_missing_pointer_saves_anything_and_reports_not_found(store):
    ok, _msg, rec = ask(store, refs=[("report", "rpt_absent")])
    assert ok and rec.refs[0].ref_digest == ""
    assert Q.check_ref(store, rec.refs[0]) == "NOT_FOUND"


def test_a_quant_pointer_saves_without_a_second_database(store):
    ok, _msg, rec = ask(store, refs=[("quant", "mlr_" + "0" * 20)])
    assert ok, "saving must not fail because the quant home is absent"
    assert Q.check_ref(store, rec.refs[0]) == "NOT_CHECKED"
    assert rec.refs[0].ref_digest == ""


def test_the_digest_pins_the_record_that_was_standing_there(store):
    from egxlab import library as L
    now = datetime(2024, 6, 1, 12, 0, tzinfo=CAIRO)
    rpt = DailyReport(report_id="rpt_deadbeef", run_id="run_1", as_of_session=LENS, issued_at=now, mode="demo",
                      origin=C.Origin.DEMO, body={}, numeric_hash="0" * 64)
    store.put(rpt, id_field="report_id")
    lib = L.LibraryVersion(version_id="libv_deadbeef", doc_key="doc_key_1", version=1, title="Rules",
                           file_name="r.pdf", original_sha256="a" * 64, extension="pdf", media_type="application/pdf",
                           source="exchange", available_at=now, recorded_at=now, text_sha256="b" * 64, passages=1,
                           extractor="test", origin=C.Origin.FIXTURE)
    store.put(lib, id_field="version_id")
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank", isin="ZZDEMO000001"))
    _, _, rec = ask(store, refs=[("report", "rpt_deadbeef"), ("library", "libv_deadbeef"),
                                  ("security", "ZZDEMO000001")])
    assert rec.refs[0].ref_digest == rpt.digest()
    assert rec.refs[1].ref_digest == lib.digest()
    version = M.version_on(store, "S1", LENS)
    assert rec.refs[2].ref_digest == version.digest(), "which dated version was meant, not just which security"
    assert len({r.ref_digest for r in rec.refs}) == 3, "distinct records, distinct pins"


def test_an_unknown_ref_kind_is_refused_before_anything_is_written(store):
    with pytest.raises(ValueError, match="ref_kind"):
        ask(store, refs=[("finding", "fnd_1")])
    assert rows(store) == []


def test_the_contract_rejects_the_payload_before_the_store_is_touched(store):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ask(store, question="   ")
    with pytest.raises(ValidationError):
        ask(store, disposition="RESEARCH_ONLY")
    assert rows(store) == []


# ------------------------------------------------------------------------------- threads and empties
def test_the_thread_is_the_question_under_a_lens(store):
    _, _, a = ask(store)
    _, _, b = ask(store, as_of_session=date(2025, 1, 2))
    assert a.thread_id != b.thread_id
    assert len(Q.list_latest(store)) == 2
    assert Q.latest(store, b.thread_id).as_of_session == date(2025, 1, 2)


def test_a_home_with_no_saved_questions_reads_back_empty(store):
    assert Q.list_latest(store) == []
    assert Q.latest(store, "t_" + "0" * 16) is None
    assert Q.revisions(store, "t_" + "0" * 16) == []


def test_origin_comes_from_the_session_and_is_stored_on_the_row(store):
    _ok, _msg, rec = ask(store, origin=C.Origin.DEMO)
    assert rec.origin is C.Origin.DEMO
    assert C.question_thread_id(QUESTION, LENS, C.Origin.DEMO) != C.question_thread_id(QUESTION, LENS, C.Origin.FIXTURE)
    assert rec.thread_id == C.question_thread_id(QUESTION, LENS, C.Origin.DEMO)
