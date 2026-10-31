"""Acceptance 3 - the saved-question contract rejects what R-36 forbids.

R-36 keeps three registers apart: what the user thinks they concluded (workflow status), what the research
pipeline is allowed to look at (eligibility), and what has been validated for investment. This record carries
only the first. Every rejection below is a *model-level* rejection - the API and the store cannot be talked
around into accepting these payloads.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from egxlab import contracts as C

LENS = date(2026, 3, 2)
KINDS = ("report", "security", "library", "memory", "quant")


def thread_id(question: str, as_of: date | str = LENS, origin: C.Origin | str = C.Origin.DEMO) -> str:
    """The derivation the contract pins: ``campaign.py:266``'s shape with its clock term removed, so the id is
    stable across revisions and a retry cannot mint a second copy of the same question."""
    iso = as_of if isinstance(as_of, str) else as_of.isoformat()   # the model coerces an ISO string; the id follows
    return "t_" + C.content_hash([question, iso, origin.value if isinstance(origin, C.Origin) else origin])[:16]


def sq(**kw: Any) -> C.SavedQuestion:
    """A valid record with one field overridden per test."""
    question = kw.pop("question", "Is the earnings-revision tilt still there after 2024 fees?")
    as_of = kw.pop("as_of_session", LENS)
    origin = kw.pop("origin", C.Origin.DEMO)
    revision = kw.pop("revision", 1)
    tid = kw.pop("thread_id", thread_id(question, as_of, origin))
    body: dict[str, Any] = dict(
        record_key=f"{tid}@r{revision}", thread_id=tid, revision=revision, amends=None,
        question=question, as_of_session=as_of, security_id=None, refs=(),
        conclusion="Left open: the fee assumption is the only input that moved the sign.",
        disposition="OPEN", disposition_reason="", origin=origin)
    body.update(kw)
    return C.SavedQuestion(**body)


def ref(kind: str = "report", rid: str = "rpt_0123456789abcdef", digest: str = "") -> C.Ref:
    return C.Ref(ref_kind=kind, ref_id=rid, ref_digest=digest)


# --------------------------------------------------------------------------------------------- happy path
def test_a_minimal_record_is_a_frozen_digestable_record():
    q = sq()
    assert isinstance(q, C.Record)
    assert q.schema_version == C.SCHEMA_VERSION
    assert len(q.digest()) == 64
    with pytest.raises((TypeError, ValidationError)):          # frozen, like every other Record
        q.disposition = "ANSWERED"                            # type: ignore[misc]
    assert sorted(q.model_dump(mode="json")) == sorted([
        "record_key", "thread_id", "revision", "amends", "question", "as_of_session", "security_id", "refs",
        "conclusion", "disposition", "disposition_reason", "origin", "schema_version"])


def test_ref_is_exactly_the_three_pointer_fields():
    assert sorted(C.Ref(ref_kind="quant", ref_id="mlr_0123456789abcdefgh", ref_digest="").model_dump()) == [
        "ref_digest", "ref_id", "ref_kind"]


def test_the_id_is_derived_from_the_question_and_stable_under_retry():
    a, b = sq(), sq()
    assert a.thread_id == b.thread_id == thread_id(a.question)
    assert a.record_key == f"{a.thread_id}@r1"
    assert sq(question="Same words, different question.").thread_id != a.thread_id
    assert sq(as_of_session=date(2026, 3, 3)).thread_id != a.thread_id
    assert sq(origin=C.Origin.FIXTURE).thread_id != a.thread_id


def test_all_four_workflow_statuses_are_accepted():
    for d in ("OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"):
        sq(disposition=d, disposition_reason="the reason is long enough" if d in ("ABANDONED", "NOT_ACTIONABLE") else "")


def test_every_ref_kind_is_accepted():
    assert [sq(refs=(ref(k),)) for k in KINDS]


# ------------------------------------------------------------------------------------- the register wall
@pytest.mark.parametrize("bad", ["RESEARCH_ONLY", "SIGNAL_STUDY_ONLY", "VERIFIED", "APPROVED", "VALIDATED",
                                 "TRADE_ALLOWED", "ELIGIBLE", "open"])
def test_disposition_refuses_every_label_from_another_register(bad: str):
    with pytest.raises(ValidationError) as e:
        sq(disposition=bad)
    msg = str(e.value)
    assert "register" in msg.lower() and "separate" in msg.lower()
    assert bad in msg                                   # names what it refused
    assert "OPEN" in msg and "NOT_ACTIONABLE" in msg     # and prints the workflow vocabulary it does accept


@pytest.mark.parametrize("field", ["verified", "validation", "approved", "approval", "eligibility",
                                   "research_only", "signal_study_only", "is_tradeable", "trade_allowed", "gate"])
def test_the_record_has_no_slot_for_eligibility_or_validation(field: str):
    with pytest.raises(ValidationError) as e:
        sq(**{field: True})
    assert "extra" in str(e.value).lower()


def test_unknown_fields_are_refused_on_both_models():
    with pytest.raises(ValidationError):
        sq(created_by="owner", created_at="2026-03-02T00:00:00+02:00", report_id="rpt_1")
    with pytest.raises(ValidationError):
        C.Ref(ref_kind="report", ref_id="rpt_1", ref_digest="", note="pointing at the wrong thing")


# -------------------------------------------------------------------------------------- required context
@pytest.mark.parametrize("d", ["ABANDONED", "NOT_ACTIONABLE"])
def test_dropping_a_question_needs_a_reason(d: str):
    with pytest.raises(ValidationError):
        sq(disposition=d, disposition_reason="")
    with pytest.raises(ValidationError):
        sq(disposition=d, disposition_reason="ok")       # under 3 chars is not a reason
    assert sq(disposition=d, disposition_reason="no price history before 2019").disposition == d


@pytest.mark.parametrize("d", ["OPEN", "ANSWERED"])
def test_an_open_or_answered_question_does_not(d: str):
    assert sq(disposition=d, disposition_reason="").disposition_reason == ""


# -------------------------------------------------------------------------------------- text and volume
def test_the_question_is_one_or_two_hundred_chars_of_the_users_own_words():
    assert sq(question="x" * 200)
    with pytest.raises(ValidationError):
        sq(question="x" * 201)
    with pytest.raises(ValidationError):
        sq(question="")
    with pytest.raises(ValidationError):
        sq(question="   \t ")                             # never auto-filled, never blank


def test_the_conclusion_is_one_to_two_thousand_chars():
    assert sq(conclusion="y" * 2000)
    with pytest.raises(ValidationError):
        sq(conclusion="y" * 2001)
    with pytest.raises(ValidationError):
        sq(conclusion="")


def test_twenty_refs_is_the_cap_and_the_message_says_so():
    assert len(sq(refs=tuple(ref("quant", f"mlr_{i:020x}") for i in range(20))).refs) == 20
    with pytest.raises(ValidationError) as e:
        sq(refs=tuple(ref("quant", f"mlr_{i:020x}") for i in range(21)))
    assert "20" in str(e.value)


def test_an_unknown_ref_kind_prints_the_accepted_five():
    with pytest.raises(ValidationError) as e:
        C.Ref(ref_kind="finding", ref_id="fnd_1", ref_digest="")
    msg = str(e.value)
    for kind in KINDS:
        assert kind in msg
    assert "finding" not in msg.split("Input should be")[0]   # the refused value is not one of the five


# ------------------------------------------------------------------------------------------ revision chain
def test_revision_starts_at_one_and_never_rewrites_its_predecessor():
    assert sq(revision=3, amends=f"{thread_id(sq().question)}@r2").revision == 3
    for bad in (0, -1):
        with pytest.raises(ValidationError):
            sq(revision=bad)
    tid = thread_id(sq().question)
    with pytest.raises(ValidationError):
        sq(revision=1, amends=f"{tid}@r0")               # a first revision amends nothing
    with pytest.raises(ValidationError):
        sq(revision=2, amends=None)                      # an amendment says what it amends
    with pytest.raises(ValidationError):
        sq(revision=2, amends=f"{tid}@r1 ")              # and pins it exactly
    with pytest.raises(ValidationError):
        sq(revision=3, amends=f"{tid}@r1")               # no gaps in the chain


def test_record_key_is_thread_id_plus_revision():
    tid = thread_id(sq().question)
    with pytest.raises(ValidationError):
        sq(record_key=f"{tid}@r2")                        # would collide with the next revision
    with pytest.raises(ValidationError):
        sq(record_key=f"{tid}@1")
    with pytest.raises(ValidationError):
        sq(record_key=f"t_deadbeefdeadbeef@r1")           # a key from another thread


def test_thread_id_must_be_what_the_derivation_returns():
    with pytest.raises(ValidationError) as e:
        sq(thread_id="t_" + "0" * 16)
    assert "thread_id" in str(e.value)


# ------------------------------------------------------------------------------------ id and origin shape
def test_ids_have_the_shape_the_reader_assumes():
    with pytest.raises(ValidationError):
        sq(security_id="")                                # an empty join is not a join
    with pytest.raises(ValidationError):
        sq(thread_id="x" * 200)
    for origin in (C.Origin.REAL, C.Origin.MANUAL, C.Origin.FIXTURE, C.Origin.DEMO):
        assert sq(origin=origin).origin is origin
    with pytest.raises(ValidationError):
        sq(origin="OWNER")


def test_as_of_session_is_a_date():
    assert sq(as_of_session="2026-03-02").as_of_session == LENS
    with pytest.raises(ValidationError):
        sq(as_of_session="2026-03-02T15:00:00+02:00")
