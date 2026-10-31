"""Acceptance 4 - the saved-question routes behave like the app's other routes.

The same origin allowlist, session token, JSON-only, size cap and plain 422 as every other write; the read projects
each record with **two vocabularies that are never merged** - the row's join state (``JOINED``/``AMBIGUOUS``/
``NOT_A_KEY``, from ``verified_join``) and each pointer's reachability (``RESOLVED``/``NOT_FOUND``/``NOT_CHECKED``, from
``check_ref``). Nothing here computes a number. Isolated DEMO homes in temp folders; no network, no live home.
"""
from __future__ import annotations

import re
import socket
import typing
import warnings
from datetime import date

import pytest
from pydantic import ValidationError

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store, WriterLocked
from egxlab.ops import demo
from egxlab.pipeline import DailyReport

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api import contracts as A  # noqa: E402
from egxlab.api import question_view as QV  # noqa: E402
from egxlab.api.app import MAX_BODY, WRITE_ACTIONS, create_app  # noqa: E402
from egxlab.identity import master as M  # noqa: E402
from egxlab.research import question as Q  # noqa: E402

PORT = 8802
ORIGIN = f"http://127.0.0.1:{PORT}"
W = {"origin": ORIGIN, "x-egx-session": "tok-q"}
LENS = date(2026, 1, 1)                      # any lens on which the demo and fixture versions are valid
SENTENCE = "does not validate a strategy, change any gate, or authorise trading"
SHARED_ISIN = "ZZSHARED0001"                 # 12 characters: a longer key would be swallowed by the shape gate


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("qhome")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 2)
        for sid, ticker in (("QFIX1", "FXTA"), ("QFIX2", "FXTB")):
            M.add_version(s, C.SecurityVersion(security_id=sid, valid_from=date(2020, 1, 1), ticker=ticker,
                                               name_en=f"Fixture {ticker}", isin=SHARED_ISIN,
                                               status=C.ListingStatus.LISTED, origin=C.Origin.FIXTURE))
    finally:
        s.close()
    return h


@pytest.fixture
def no_network(monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


def _client(h):
    st = load_settings(None, home=h, mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok-q"), base_url=ORIGIN), st


def _post(c, body, **kw):
    headers = dict(W)
    headers.update(kw.pop("headers", {}))
    return c.post("/api/v1/actions/save-question", json=body, headers=headers, **kw)


def _ask(c, question="Which names look worth a closer look?", refs=(), **kw):
    return _post(c, {"question": question, "as_of_session": LENS.isoformat(), "refs": list(refs),
                     "conclusion": kw.pop("conclusion", "Two candidates, no conclusion yet."),
                     "disposition": kw.pop("disposition", "OPEN"), **kw})


def _rows(c):
    r = c.get("/api/v1/questions")
    assert r.status_code == 200, r.text
    return r.json()["data"]["questions"]


def _row(c, question):
    return next(r for r in _rows(c) if r["question"] == question)


def _count(st):
    with Store.open_readonly(st.db_path) as s:
        return s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='SavedQuestion'").fetchone()[0]


def _key(msg: str) -> str:
    m = re.search(r"Recorded as (t_[0-9a-f]{16}@r\d+)", msg)
    assert m, msg
    return m.group(1)


def _one_isin(st):
    return _joining_isins(st, 1)[0]


def _joining_isins(st, n):
    """The first ``n`` keys in this home that ``verified_join`` actually joins on this lens - measured, not assumed."""
    with Store.open_readonly(st.db_path) as s:
        rows = s.conn.execute("SELECT security_id, isin FROM security_versions WHERE isin IS NOT NULL "
                              "ORDER BY security_id").fetchall()
        out = []
        for r in rows:
            sid, status = Q.verified_join(s, r["isin"], LENS)
            if status == "JOINED" and sid == r["security_id"]:
                out.append((r["security_id"], r["isin"]))
                if len(out) == n:
                    break
    assert len(out) == n, f"only {len(out)} of this home's keys join on {LENS}"
    return out


# ------------------------------------------------------------------ the write guards (same as every other write)
def test_a_foreign_origin_is_refused_and_nothing_is_written(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = c.post("/api/v1/actions/save-question", json={"question": "q", "as_of_session": LENS.isoformat(),
                                                      "conclusion": "c", "disposition": "OPEN"},
               headers={"x-egx-session": "tok-q"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin", r.text
    assert _count(st) == before


def test_a_wrong_session_token_is_refused(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _post(c, {"question": "q", "as_of_session": LENS.isoformat(), "conclusion": "c", "disposition": "OPEN"},
              headers={"x-egx-session": "not-the-token"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "session", r.text
    assert _count(st) == before


def test_a_non_json_body_is_refused(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = c.post("/api/v1/actions/save-question", content="question=hello",
               headers={"origin": ORIGIN, "x-egx-session": "tok-q", "content-type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415 and r.json()["error"]["code"] == "content_type", r.text
    assert _count(st) == before


def test_a_body_above_the_cap_is_refused_before_parsing(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = c.post("/api/v1/actions/save-question", content=b'{"question":"' + b"x" * (MAX_BODY + 1000) + b'"}',
               headers={**W, "content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large", r.text
    assert _count(st) == before


def test_an_unknown_field_gets_a_plain_422(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _post(c, {"question": "q", "as_of_session": LENS.isoformat(), "conclusion": "c", "disposition": "OPEN",
                  "approved_by": "owner"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid", r.text
    assert "approved_by" in r.json()["error"]["message"]
    assert _count(st) == before


def test_a_caller_supplied_security_id_is_refused(home, no_network):
    """The row's identity is a verified join or nothing; a caller cannot assert one (R-35, R-36)."""
    c, st = _client(home)
    before = _count(st)
    r = _post(c, {"question": "q", "as_of_session": LENS.isoformat(), "conclusion": "c", "disposition": "OPEN",
                  "security_id": "QFIX1"})
    assert r.status_code == 422, r.text
    assert "security_id" in r.json()["error"]["message"]
    assert _count(st) == before


def test_a_lens_that_is_not_a_date_is_refused(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _post(c, {"question": "q", "as_of_session": "2026-01-01T09:00:00", "conclusion": "c", "disposition": "OPEN"})
    assert r.status_code == 422, r.text
    assert "as_of_session" in r.json()["error"]["message"]
    assert _count(st) == before


def test_a_research_or_validation_word_is_refused_with_the_four_allowed(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _ask(c, disposition="RESEARCH_ONLY")
    assert r.status_code == 422, r.text
    m = r.json()["error"]["message"]
    for word in ("OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"):
        assert word in m, m
    assert _count(st) == before


def test_more_than_twenty_pointers_is_refused_naming_the_cap(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _ask(c, refs=[{"ref_kind": "memory", "ref_id": f"m{i}"} for i in range(21)])
    assert r.status_code == 422, r.text
    assert "20" in r.json()["error"]["message"]
    assert _count(st) == before


def test_an_unknown_pointer_kind_is_refused_not_defaulted(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _ask(c, refs=[{"ref_kind": "portfolio", "ref_id": "p-1"}])
    assert r.status_code == 422, r.text
    m = r.json()["error"]["message"]
    for kind in ("report", "security", "library", "memory", "quant"):
        assert kind in m, m
    assert _count(st) == before


def test_abandoned_without_a_reason_is_refused(home, no_network):
    c, st = _client(home)
    before = _count(st)
    q = "Closed as not actionable?"
    assert _ask(c, question=q, disposition="ABANDONED").status_code == 422
    assert _ask(c, question=q, disposition="ABANDONED", disposition_reason="ab").status_code == 422
    assert _ask(c, question=q, disposition="ABANDONED", disposition_reason="no data for that lens").status_code == 200
    assert _count(st) == before + 1


def test_a_blank_question_is_refused(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _ask(c, question="   ")
    assert r.status_code == 422 and "blank" in r.json()["error"]["message"], r.text
    assert _count(st) == before


# ------------------------------------------------------------------- the write succeeding
def test_saving_says_what_it_changed_and_no_more(home, no_network):
    c, st = _client(home)
    before = _count(st)
    r = _ask(c)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["ok"] is True and SENTENCE in d["message"]
    assert _key(d["message"]).endswith("@r1")
    assert "gate" in d["effect"].lower() and "comput" in d["effect"].lower(), d["effect"]
    assert _count(st) == before + 1


def test_the_record_carries_the_homes_own_origin(home, no_network):
    """Origin comes from the session mode, never from the caller: a demo-home record is a demo record."""
    c, _ = _client(home)
    assert _ask(c, question="Whose origin?").status_code == 200
    row = _row(c, "Whose origin?")
    assert row["origin"] == "DEMO" and row["as_of_session"] == LENS.isoformat()


def test_repeating_the_same_question_writes_one_row_and_says_so(home, no_network):
    c, st = _client(home)
    before = _count(st)
    assert _ask(c, question="Is this the same question twice?").status_code == 200
    r = _ask(c, question="Is this the same question twice?")
    assert r.status_code == 200 and r.json()["data"]["ok"] is True
    assert "already recorded" in r.json()["data"]["message"].lower()
    assert _count(st) == before + 1


def test_amending_writes_the_next_revision_and_keeps_the_first_readable(home, no_network):
    c, st = _client(home)
    before = _count(st)
    q = "Does an amendment replace the first answer?"
    key1 = _key(_ask(c, question=q).json()["data"]["message"])
    r = _ask(c, question=q, conclusion="No: the first answer stays, this one adds to it.")
    assert _key(r.json()["data"]["message"]) == f"{key1.split('@')[0]}@r2"
    assert _count(st) == before + 2
    d = c.get(f"/api/v1/questions/{key1.split('@')[0]}").json()["data"]
    thread = d["question"]["thread_id"]
    assert [h["record_key"] for h in d["history"]] == [f"{thread}@r1", f"{thread}@r2"]
    assert d["question"]["record_key"].endswith("@r2") and d["question"]["amends"].endswith("@r1")
    assert d["history"][0]["conclusion"] == "Two candidates, no conclusion yet.", "the first answer is unchanged"


def test_a_locked_database_names_the_thread_rule_not_a_submission_id(home, no_network, monkeypatch):
    def locked(cls, path, **kw):
        raise WriterLocked("the daily job holds it")
    monkeypatch.setattr(Store, "open", classmethod(locked))
    c, _ = _client(home)
    d = _ask(c, question="Locked while the daily job runs?").json()["data"]
    assert d["ok"] is False and "write lock" in d["message"].lower()
    assert "submission" not in d["message"], "this record carries no submission id; the message must not thank one"
    assert "thread" in d["message"].lower()


# ---------------------------------------------------------------------------- the reads: two vocabularies, unmerged
def test_an_exact_isin_joins_and_the_pointer_resolves(home, no_network):
    c, st = _client(home)
    sid, isin = _one_isin(st)
    assert _ask(c, question="Joined by key?", refs=[{"ref_kind": "security", "ref_id": isin}]).status_code == 200
    row = _row(c, "Joined by key?")
    assert row["join_status"] == "JOINED" and row["security_id"] == sid
    assert row["refs"][0]["pointer_status"] == "RESOLVED", "an ISIN text must not read NOT_FOUND beside a join"
    assert row["security_label"], "the page shows which name the key joined to"


def test_a_ticker_or_name_joins_nothing_and_its_pointer_is_not_checked(home, no_network):
    c, _ = _client(home)
    assert _ask(c, question="Typed a ticker instead?",
                refs=[{"ref_kind": "security", "ref_id": "EWFA"}]).status_code == 200
    row = _row(c, "Typed a ticker instead?")
    assert row["join_status"] == "NOT_A_KEY" and row["security_id"] is None
    assert row["refs"][0]["ref_id"] == "EWFA", "the text the owner typed is kept verbatim"
    assert row["refs"][0]["pointer_status"] == "NOT_CHECKED"
    assert "not" in row["refs"][0]["pointer_note"].lower()


def test_two_securities_sharing_a_key_join_nothing(home, no_network):
    c, _ = _client(home)
    assert _ask(c, question="Two names hold this key?",
                refs=[{"ref_kind": "security", "ref_id": SHARED_ISIN}]).status_code == 200
    row = _row(c, "Two names hold this key?")
    assert row["join_status"] == "AMBIGUOUS" and row["security_id"] is None
    assert row["refs"][0]["pointer_status"] == "NOT_CHECKED", "no identity was resolved, so no record was looked up"


def test_two_keys_naming_two_securities_leave_the_row_unresolved(home, no_network):
    c, st = _client(home)
    (_sid_a, isin_a), (_sid_b, isin_b) = _joining_isins(st, 2)
    assert _ask(c, question="Two joins, one row?",
                refs=[{"ref_kind": "security", "ref_id": isin_a},
                      {"ref_kind": "security", "ref_id": isin_b}]).status_code == 200
    row = _row(c, "Two joins, one row?")
    assert row["security_id"] is None and row["join_status"] == "AMBIGUOUS"
    assert [r["pointer_status"] for r in row["refs"]] == ["RESOLVED", "RESOLVED"], "each key is still checked alone"


def test_a_question_with_no_security_line_has_no_join_state(home, no_network):
    c, _ = _client(home)
    assert _ask(c, question="No security at all here?").status_code == 200
    row = _row(c, "No security at all here?")
    assert row["join_status"] is None and row["security_id"] is None and row["refs"] == []


def test_a_missing_report_pointer_reads_not_found(home, no_network):
    c, _ = _client(home)
    assert _ask(c, question="A pointer to a report that is not here?",
                refs=[{"ref_kind": "report", "ref_id": "rep-not-here"}]).status_code == 200
    assert _row(c, "A pointer to a report that is not here?")["refs"][0]["pointer_status"] == "NOT_FOUND"


def test_a_stored_report_pointer_resolves_and_pins_its_digest(home, no_network):
    c, st = _client(home)
    with Store.open_readonly(st.db_path) as s:
        rec = s.get(DailyReport, c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"])
    assert _ask(c, question="A pointer to a report that is here?",
                refs=[{"ref_kind": "report", "ref_id": rec.report_id}]).status_code == 200
    row = _row(c, "A pointer to a report that is here?")
    assert row["refs"][0]["pointer_status"] == "RESOLVED" and row["refs"][0]["ref_digest"] == rec.digest()


def test_a_quant_pointer_is_checked_only_where_a_register_exists(tmp_path, no_network):
    """One pointer, two homes: the state changes because a second database appeared, not because the id did."""
    st = load_settings(None, home=tmp_path, mode="demo")
    c, _ = _client(tmp_path)
    assert _ask(c, question="A pointer across to the quant bench?",
                refs=[{"ref_kind": "quant", "ref_id": "qexp_absent"}]).status_code == 200
    row = _rows(c)[0]
    assert row["refs"][0]["pointer_status"] == "NOT_CHECKED", "a missing second file is not a missing record"
    assert "quant home" in row["refs"][0]["pointer_note"]
    assert _count(st) == 1, "saving never fails because a second database is absent"
    Store.open(st.home / "quant_workbench" / "quant.sqlite").close()
    fresh, _ = _client(tmp_path)
    row = _rows(fresh)[0]
    assert row["refs"][0]["pointer_status"] == "NOT_FOUND", "now the check ran and the id is genuinely absent"
    assert "quant register" in row["refs"][0]["pointer_note"], "the note says where it looked, not that the home lacks it"


# -------------------------------------------------------------------------------------- routes and session
def test_save_question_is_a_write_action_on_its_own_route(home, no_network):
    assert "save-question" in WRITE_ACTIONS
    st = load_settings(None, home=home, mode="demo")
    app = create_app(st, port=PORT, token="tok-q")
    assert "/api/v1/actions/save-question" in {getattr(r, "path", "") for r in app.routes}


def test_the_session_advertises_save_question(home, no_network):
    """Only that, and nothing more.

    The acceptance clause "absent-button for a read-only session" is neither implemented nor tested here: the
    application has no read-only session at all (``WRITE_ACTIONS`` is one constant list, returned verbatim at
    ``api/app.py:186``) and no page reads ``write_actions``, so there is no state in which a button could be hidden.
    The 403s this file does test are the Origin and session-token checks; they are not read-only permissions and are
    not offered as evidence of any. The clause stands as proposed amendment A-1 in the task file, open until an
    independent reviewer has assessed it."""
    c, _ = _client(home)
    actions = c.get("/api/v1/session").json()["data"]["write_actions"]
    assert actions == WRITE_ACTIONS and "save-question" in actions


def test_the_list_shows_one_revision_per_thread_newest_first(home, no_network):
    c, _ = _client(home)
    _ask(c, question="First of two threads.")
    _ask(c, question="Second of two threads.")
    _ask(c, question="Second of two threads.", conclusion="Amended, so the head moves to r2.")
    rows = _rows(c)
    assert len({r["thread_id"] for r in rows if r["question"].startswith(("First", "Second"))}) == 2
    assert rows[0]["question"] == "Second of two threads." and rows[0]["revision"] == 2
    assert len([r for r in rows if r["question"] == "Second of two threads."]) == 1, "one entry per thread"
    assert [r["recorded_at"] for r in rows] == sorted((r["recorded_at"] for r in rows), reverse=True)


def test_records_of_another_origin_are_not_listed(home, no_network):
    st = load_settings(None, home=home, mode="demo")
    with Store.open(st.db_path) as s:
        Q.save(s, question="A real-origin question in a demo home", as_of_session=LENS, conclusion="note",
               disposition="OPEN", origin=C.Origin.REAL)
    c, _ = _client(home)
    body = c.get("/api/v1/questions").json()["data"]
    assert "A real-origin question in a demo home" not in [r["question"] for r in body["questions"]]
    assert body["excluded_other_origin"] >= 1


def test_a_malformed_thread_id_is_refused_before_any_query(home, no_network, monkeypatch):
    c, _ = _client(home)

    def boom(*a, **k):
        raise AssertionError("a malformed address key reached the read")
    monkeypatch.setattr(Q, "revisions", boom)
    for bad in ("t_zzzz", "not-a-thread", "t_" + "0" * 15, "t_" + "0" * 17, "QFIX1@r1", "t_" + "A" * 16, ""):
        r = c.get(f"/api/v1/questions/{bad or 'x'}")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", bad


def test_an_unknown_but_well_formed_thread_is_404(home, no_network):
    c, _ = _client(home)
    r = c.get(f"/api/v1/questions/t_{'0' * 16}")
    assert r.status_code == 404 and "not stored in this home" in r.json()["error"]["message"]


def test_the_detail_of_a_saved_thread_returns_its_question_and_history(home, no_network):
    c, _ = _client(home)
    key = _key(_ask(c, question="Detail view?").json()["data"]["message"])
    r = c.get(f"/api/v1/questions/{key.split('@')[0]}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["context"] == "RESEARCH" and body["meta"]["demo"] is True
    d = body["data"]
    assert d["question"]["record_key"] == key and [h["record_key"] for h in d["history"]] == [key]
    # The R-36 sentence is authored here and shipped in the row, so the page has no copy that could drift.
    assert d["question"]["effect_note"] == QV.SAVED_SENTENCE


# ------------------------------------------------------------- the served vocabularies cannot drift silently
def _members(model, field):
    args = typing.get_args(model.model_fields[field].annotation)
    lit = next((a for a in args if typing.get_origin(a) is typing.Literal), None)
    return set(typing.get_args(lit)) if lit is not None else {a for a in args if a is not type(None)}


def test_the_served_sentence_cannot_be_omitted_or_left_empty(home, no_network):
    """The one sentence saying what this record does not do has no silent path.

    Taking the row the route actually served and removing or blanking that one field isolates the constraint without
    restating the payload: a row that cannot say it is refused at construction, so the page never has to print nothing
    and never keeps a copy to fall back on.
    """
    c, _ = _client(home)
    key = _key(_ask(c, question="Can the sentence go missing?").json()["data"]["message"])
    row = c.get(f"/api/v1/questions/{key.split('@')[0]}").json()["data"]["question"]
    for payload in ({k: v for k, v in row.items() if k != "effect_note"}, {**row, "effect_note": ""}):
        with pytest.raises(ValidationError) as err:
            A.SavedQuestionRow.model_validate(payload)
        # the refusal must name *this* field: an error raised by any other clause would leave the sentence unpinned
        # while the test still passed.
        assert {e["loc"] for e in err.value.errors()} == {("effect_note",)}



def test_the_served_join_and_pointer_vocabularies_are_the_service_tuples():
    assert _members(A.SavedQuestionRow, "join_status") == set(Q.JOIN_STATUSES)
    assert _members(A.SavedQuestionRefRow, "pointer_status") == set(Q.POINTER_STATUSES)
    assert _members(A.SavedQuestionRow, "disposition") == set(C.DISPOSITIONS)
    # a question with no security line has no join state at all, so that one field must stay nullable
    assert type(None) in typing.get_args(A.SavedQuestionRow.model_fields["join_status"].annotation)
    assert type(None) not in typing.get_args(A.SavedQuestionRefRow.model_fields["pointer_status"].annotation)


def test_the_write_model_offers_nothing_the_record_refuses():
    assert set(A.SavedQuestionIn.model_fields) == {"question", "as_of_session", "conclusion", "disposition",
                                                   "disposition_reason", "refs"}
    assert set(A.RefIn.model_fields) == {"ref_kind", "ref_id"}
    assert typing.get_args(A.RefIn.model_fields["ref_kind"].annotation) == \
        typing.get_args(C.Ref.model_fields["ref_kind"].annotation)


def test_the_served_row_exposes_no_slot_for_another_register():
    for field in ("verified", "approved", "eligibility", "gate", "admission", "validation", "trade", "action"):
        assert not any(field in name.lower() for name in A.SavedQuestionRow.model_fields), field
    # This one line compares this test's copy with the route's constant. It says nothing about the page, which no
    # Python test can reach: what the page prints is proved in web/src/savedQuestion.test.tsx.
    assert SENTENCE in QV.SAVED_SENTENCE
