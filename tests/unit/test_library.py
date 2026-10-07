"""The governed document library: immutable originals and versions, permission records, point-in-time and holdout
restrictions applied before retrieval, cited passages, abstention, and an assistant that says when it is unavailable.
Synthetic Arabic and English material only; no network and no model calls."""
from __future__ import annotations

import os
import stat
from datetime import date, datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store

T0 = datetime(2026, 3, 1, 9, 0, tzinfo=timezone.utc)
CBE_EN = ("Monetary policy note\n\nThe central bank kept the overnight deposit rate unchanged at 21 percent at its "
          "February meeting, citing easing inflation.\n\nThe next meeting is scheduled for April.")
CBE_EN_REV = ("Monetary policy note (revised)\n\nThe central bank cut the overnight deposit rate by 100 basis points to 20 "
              "percent at its February meeting, citing easing inflation.\n\nThe next meeting is scheduled for April.")
AR = ("نشرة الشركة\n\nأعلنت الشَّركةُ المصريّة للأسمنت عن ارتفاع الأرباح الصافية بنسبة ١٥٪ خلال الربع الأول.\n\n"
      "وقرر مجلس الإدارة توزيع كوبون نقدي.")
BROKER = ("Broker view\n\nAnalysts expect the central bank to raise the overnight deposit rate at the February meeting.")
SECRET = "Final period results\n\nThe zebracorn strategy earned 40 percent in the final holdout period."


@pytest.fixture
def lib(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    s = Store.open(st.db_path)
    yield st, s
    s.close()


def _add(st, s, tmp_path, name, text, **kw):
    p = tmp_path / name
    p.write_bytes(text.encode("utf-8"))
    kw.setdefault("source", "fictional test source")
    kw.setdefault("granted_by", "Owner")
    kw.setdefault("basis", "synthetic test material")
    kw.setdefault("now", T0)
    return L.add_document(s, st, p, **kw)


def _scope(at=T0 + timedelta(days=30), **kw):
    return L.Scope(as_of=at, **kw)


def test_originals_are_kept_byte_for_byte_read_only_and_reimport_is_idempotent(lib, tmp_path):
    st, s = lib
    r = _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    assert r.created and r.version.version == 1 and r.version.passages >= 2
    orig = L.original_path(st, r.version.original_sha256, ".md")
    assert orig.read_bytes() == CBE_EN.encode("utf-8") and not os.access(orig, os.W_OK)
    again = _add(st, s, tmp_path, "cbe-copy.md", CBE_EN, doc_key="cbe-feb", now=T0 + timedelta(days=1))
    assert not again.created and again.version.version_id == r.version.version_id
    assert len(L.versions(s, "cbe-feb")) == 1 and L.verify(s, st) == []
    os.chmod(orig, stat.S_IWRITE | stat.S_IREAD)
    assert L.catalogue(s, st)[0]["original_intact"]
    orig.write_bytes(b"tampered")
    assert any("cbe-feb" in p and "hash" in p for p in L.verify(s, st))
    assert not L.catalogue(s, st)[0]["original_intact"]                       # shown as failing, not as "kept"


def test_a_revision_appends_a_version_and_point_in_time_retrieval_uses_the_version_known_then(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "a.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    with pytest.raises(L.LibraryError, match="reason"):
        _add(st, s, tmp_path, "b.md", CBE_EN_REV, doc_key="cbe-feb", now=T0 + timedelta(days=10))
    r2 = _add(st, s, tmp_path, "b.md", CBE_EN_REV, doc_key="cbe-feb", now=T0 + timedelta(days=10),
              reason="publisher corrected the rate decision")
    assert r2.version.version == 2 and r2.version.supersedes == L.versions(s, "cbe-feb")[0].version_id
    before = L.ask(s, st, "overnight deposit rate decision", _scope(T0 + timedelta(days=5)))
    after = L.ask(s, st, "overnight deposit rate decision", _scope(T0 + timedelta(days=20)))
    assert before.outcome == after.outcome == "CITED_PASSAGES"
    assert all(p.version == 1 for p in before.passages) and "unchanged at 21" in before.passages[0].text
    assert all(p.version == 2 for p in after.passages) and "cut" in after.passages[0].text
    assert after.passages[0].revision_reason == "publisher corrected the rate decision"
    assert [v.version for v in L.versions(s, "cbe-feb")] == [1, 2]          # the earlier version is kept


def test_conflicting_documents_are_cited_separately_and_never_reconciled(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    _add(st, s, tmp_path, "broker.md", BROKER, doc_key="broker-view", published_at=date(2026, 2, 10))
    a = L.ask(s, st, "central bank overnight deposit rate February meeting", _scope())
    assert {p.doc_key for p in a.passages} == {"cbe-feb", "broker-view"}
    assert a.sources == 2 and "not reconciled" in a.conflict_note
    assert a.answer is None                                                  # nothing is composed from them


def test_arabic_spelling_variants_and_the_definite_article_still_match(lib, tmp_path):
    st, s = lib
    r = _add(st, s, tmp_path, "ar.md", AR.replace("\n", "\r\n"), doc_key="cement-q1", published_at=date(2026, 2, 1))
    assert r.version.language == "ar" and r.version.passages == 2              # Windows line endings split the same way
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    for q in ("ارباح الشركه المصريه للاسمنت", "أرباح الشركة المصرية للأسمنت", "الأرباح الصافية"):
        a = L.ask(s, st, q, _scope())
        assert a.outcome == "CITED_PASSAGES" and a.passages[0].doc_key == "cement-q1", q
        assert "الشَّركةُ" in a.passages[0].text                                # cited exactly as stored
    assert L.ask(s, st, "deposit rate", _scope()).passages[0].doc_key == "cbe-feb"


def test_time_cutoffs_apply_before_retrieval_and_late_recorded_documents_are_not_backdated(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    _add(st, s, tmp_path, "late.md", BROKER, doc_key="broker-view", published_at=date(2026, 2, 10),
         now=T0 + timedelta(days=40))                                        # published earlier, recorded much later
    a = L.ask(s, st, "overnight deposit rate", _scope(datetime(2026, 2, 15, tzinfo=timezone.utc)))
    assert a.outcome == "ABSTAIN" and a.excluded.get("AVAILABLE_AFTER_CUTOFF") == 1
    assert a.excluded.get("RECORDED_AFTER_CUTOFF") == 1
    a = L.ask(s, st, "overnight deposit rate", _scope(T0 + timedelta(days=10)))
    assert {p.doc_key for p in a.passages} == {"cbe-feb"} and a.excluded.get("RECORDED_AFTER_CUTOFF") == 1


def test_restricted_and_holdout_material_never_reaches_the_index(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    baseline = L.ask(s, st, "overnight deposit rate zebracorn", _scope())
    _add(st, s, tmp_path, "secret.md", SECRET + " overnight deposit rate", doc_key="final-results", sensitivity="holdout")
    _add(st, s, tmp_path, "lic.md", SECRET.replace("zebracorn", "quokka"), doc_key="licensed", sensitivity="restricted")
    a = L.ask(s, st, "zebracorn final holdout", _scope())
    assert a.outcome == "ABSTAIN" and a.excluded == {"HOLDOUT": 1, "RESTRICTED": 1}
    b = L.ask(s, st, "overnight deposit rate zebracorn", _scope())
    assert [(p.passage_id, p.score) for p in b.passages] == [(p.passage_id, p.score) for p in baseline.passages]


def test_a_later_normal_version_never_reopens_an_earlier_restricted_or_holdout_one(lib, tmp_path):
    st, s = lib
    for key, mark in (("leak-restricted", "restricted"), ("leak-holdout", "holdout")):
        _add(st, s, tmp_path, f"{key}.md", f"Secret note\n\nThe zebracode figure was 42 for {key}.", doc_key=key,
             sensitivity=mark)
        _add(st, s, tmp_path, f"{key}-2.md", f"Public note\n\nThe zebracode figure is withheld for {key}.", doc_key=key,
             now=T0 + timedelta(days=60), reason="declassified")
    early = L.ask(s, st, "zebracode figure", _scope(T0 + timedelta(days=10)))      # only the marked version was known
    assert early.outcome == "ABSTAIN" and early.excluded == {"HOLDOUT": 1, "RESTRICTED": 1}
    late = L.ask(s, st, "zebracode figure", _scope(T0 + timedelta(days=90)))
    assert {(p.doc_key, p.version) for p in late.passages} == {("leak-restricted", 2), ("leak-holdout", 2)}
    assert all("42" not in p.text for p in late.passages)


def test_marking_an_existing_document_is_a_new_version_with_a_reason_and_applies_to_every_later_use(lib, tmp_path):
    st, s = lib
    first = _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    with pytest.raises(L.LibraryError, match="reason"):
        _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", sensitivity="restricted", now=T0 + timedelta(days=1))
    r = _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", sensitivity="restricted", now=T0 + timedelta(days=1),
             reason="licence terms forbid reuse")
    assert r.created and r.version.version == 2 and r.version.original_sha256 == first.version.original_sha256
    assert not _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", sensitivity="restricted",
                    now=T0 + timedelta(days=2), reason="again").created
    assert L.ask(s, st, "deposit rate", _scope(T0 + timedelta(hours=1))).excluded == {"RESTRICTED": 1}


def test_permissions_are_appended_and_decide_each_use(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    assert L.ask(s, st, "deposit rate", _scope()).outcome == "CITED_PASSAGES"
    assert L.ask(s, st, "deposit rate", _scope(use="assistant_context")).excluded == {"NO_PERMISSION": 1}
    L.set_permission(s, "cbe-feb", uses=["search", "assistant_context"], granted_by="Owner", basis="my own notes", now=T0)
    assert L.ask(s, st, "deposit rate", _scope(use="assistant_context")).outcome == "CITED_PASSAGES"
    L.set_permission(s, "cbe-feb", uses=[], granted_by="Owner", basis="withdrawn", now=T0 + timedelta(days=2))
    a = L.ask(s, st, "deposit rate", _scope())
    assert a.outcome == "ABSTAIN" and a.excluded == {"NO_PERMISSION": 1}
    hist = L.permissions(s, "cbe-feb")
    assert [p.uses for p in hist] == [["search"], ["search", "assistant_context"], []]
    assert hist[2].supersedes == hist[1].permission_id
    # a withdrawal governs every later use, whatever date the question is asked "as of"
    assert L.ask(s, st, "deposit rate", _scope(T0 + timedelta(days=1))).excluded == {"NO_PERMISSION": 1}
    with pytest.raises(L.LibraryError):
        L.set_permission(s, "no-such-doc", uses=["search"], granted_by="Owner", basis="x", now=T0)


def test_a_campaign_scope_uses_its_research_end_and_its_origin(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    early = L.Scope(as_of=T0 + timedelta(days=30), research_end=date(2026, 2, 25))
    assert L.ask(s, st, "deposit rate", early).excluded == {"RECORDED_AFTER_CUTOFF": 1}
    real = L.Scope(as_of=T0 + timedelta(days=30), origin=C.Origin.REAL)
    assert L.ask(s, st, "deposit rate", real).excluded == {"OTHER_ORIGIN": 1}


def test_abstains_without_support_and_the_assistant_says_it_is_unavailable(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    a = L.ask(s, st, "What is the dividend of the cement company?", _scope())
    assert a.outcome == "ABSTAIN" and a.passages == [] and a.abstain_reason
    assert L.ask(s, st, "the of and في من", _scope()).outcome == "ABSTAIN"
    one_of_three = L.ask(s, st, "deposit dividend cement", _scope())       # a passage holds only one of three words
    assert one_of_three.outcome == "ABSTAIN" and one_of_three.passages == []
    assert not a.assistant.available and "No AI model is configured" in a.assistant.reason
    mock = load_settings(None, home=st.home, mode="demo")
    object.__setattr__(mock, "ai", type(mock.ai)(provider="mock"))
    assert not L.ask(s, mock, "deposit rate", _scope()).assistant.available    # generation is not part of this build


def test_everything_survives_a_restart_and_reads_need_no_writer(lib, tmp_path):
    st, s = lib
    _add(st, s, tmp_path, "cbe.md", CBE_EN, doc_key="cbe-feb", published_at=date(2026, 2, 20))
    _add(st, s, tmp_path, "ar.md", AR, doc_key="cement-q1", published_at=date(2026, 2, 1))
    first = L.ask(s, st, "deposit rate", _scope())
    s.close()
    with Store.open_readonly(st.db_path) as ro:
        again = L.ask(ro, st, "deposit rate", _scope())
        cat = L.catalogue(ro, st)
    assert [(p.passage_id, p.score) for p in again.passages] == [(p.passage_id, p.score) for p in first.passages]
    assert {d["doc_key"] for d in cat} == {"cbe-feb", "cement-q1"}
    s2 = Store.open(st.db_path)                    # reopen for the fixture's close
    s2.close()


def test_unsupported_files_and_bad_keys_are_refused(lib, tmp_path):
    st, s = lib
    with pytest.raises(L.LibraryError, match="file type"):
        _add(st, s, tmp_path, "x.exe", "MZ", doc_key="bad-type")
    with pytest.raises(L.LibraryError, match="key"):
        _add(st, s, tmp_path, "x.md", "text", doc_key="../escape")
    with pytest.raises(L.LibraryError, match="empty"):
        _add(st, s, tmp_path, "e.md", "   \n", doc_key="empty-doc")
