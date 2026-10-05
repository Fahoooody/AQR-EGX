from __future__ import annotations

from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.identity.master import ResolutionStatus as RS


def ver(sid, ticker, en=None, ar=None, vf=date(2024, 1, 1), vt=None, status=C.ListingStatus.LISTED, isin=None):
    return C.SecurityVersion(security_id=sid, valid_from=vf, valid_to=vt, ticker=ticker, name_en=en, name_ar=ar, isin=isin,
                             status=status, origin=C.Origin.FIXTURE)


def test_normalize_english():
    assert M.normalize_alias("  Fixture  Alpha-Bank, S.A.E.  ") == "fixture alpha bank s a e"
    assert M.normalize_alias("AT&T Corp") == "at and t corp"
    assert M.normalize_alias("") == ""


def test_normalize_arabic():
    # tashkeel + tatweel stripped; alef variants, ya, ta marbuta unified; Arabic-Indic digits -> ASCII
    assert M.normalize_alias("أَسْمَنْت") == M.normalize_alias("اسمنت") == "اسمنت"
    assert M.normalize_alias("إبسيلون") == M.normalize_alias("ابسيلون")
    assert M.normalize_alias("آمن") == "امن"
    assert M.normalize_alias("مصر") == M.normalize_alias("مصـــر")
    assert M.normalize_alias("على") == M.normalize_alias("علي")
    assert M.normalize_alias("شركة") == M.normalize_alias("شركه") == "شركه"
    assert M.normalize_alias("الشركة ١٢٣ و۴۵") == "الشركه 123 و45"
    assert M.normalize_alias("بنك ألفا، التجريبي") == "بنك الفا التجريبي"


def test_resolve_exact_paths(store):
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank", "بنك ألفا التجريبي", isin="ZZDEMO000001"))
    d = date(2024, 6, 1)
    for q in ("FXA", "fxa", "ZZDEMO000001", "Fixture Alpha Bank", "FIXTURE ALPHA   BANK!", "بنك ألفا التجريبي", "بنك الفا التجريبى"):
        r = M.resolve(store, q, d)
        assert r.status == RS.RESOLVED and r.security_id == "S1", q
    assert M.resolve(store, "FXA", date(2023, 12, 31)).status == RS.NOT_FOUND   # before valid_from
    assert M.resolve(store, "", d).status == RS.NOT_FOUND


def test_fuzzy_is_suggestion_only(store):
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank"))
    r = M.resolve(store, "Fixture Alpha Banc", date(2024, 6, 1))
    assert r.status == RS.NOT_FOUND and r.security_id is None
    assert [c.security_id for c in r.candidates] == ["S1"] and r.candidates[0].match == "fuzzy"
    assert M.resolve(store, "Totally Different Name", date(2024, 6, 1)).candidates == ()


def test_ambiguous_name_and_quarantine(store):
    M.add_version(store, ver("S1", "AAA", "Fixture Holding"))
    M.add_version(store, ver("S2", "BBB", "Fixture Holding"))
    r = M.resolve(store, "fixture holding", date(2024, 6, 1))
    assert r.status == RS.AMBIGUOUS and r.security_id is None and {c.security_id for c in r.candidates} == {"S1", "S2"}
    res, qid = M.resolve_or_quarantine(store, "Fixture Holding", date(2024, 6, 1), record_kind="price_bar", payload={"row": 1})
    assert res.status == RS.AMBIGUOUS and qid
    q = store.quarantined()
    assert len(q) == 1 and "ambiguous" in q[0]["reason"]
    res2, qid2 = M.resolve_or_quarantine(store, "Nope Corp", date(2024, 6, 1), record_kind="price_bar", payload={"row": 2})
    assert res2.status == RS.NOT_FOUND and qid2 and "unknown security" in store.quarantined()[-1]["reason"]


def test_rename_closes_old_version(store):
    M.add_version(store, ver("S1", "OLD", "Old Name Co", "اسم قديم"))
    M.rename(store, "S1", date(2024, 7, 1), ticker="NEW", name_en="New Name Co", name_ar="اسم جديد")
    vs = M.versions_for(store, "S1")
    assert [(v.ticker, v.valid_from, v.valid_to) for v in vs] == [("OLD", date(2024, 1, 1), date(2024, 7, 1)), ("NEW", date(2024, 7, 1), None)]
    assert M.resolve(store, "OLD", date(2024, 6, 30)).security_id == "S1"
    assert M.resolve(store, "OLD", date(2024, 7, 1)).status == RS.NOT_FOUND       # valid_to exclusive
    assert M.resolve(store, "اسم جديد", date(2024, 7, 1)).security_id == "S1"
    assert M.resolve(store, "اسم جديد", date(2024, 6, 30)).status == RS.NOT_FOUND


def test_overlap_and_conflict_refused(store):
    M.add_version(store, ver("S1", "AAA", vf=date(2024, 1, 1), vt=date(2024, 6, 1)))
    assert M.add_version(store, ver("S1", "AAA", vf=date(2024, 1, 1), vt=date(2024, 6, 1))) is False      # identical: no-op
    with pytest.raises(M.IdentityError):
        M.add_version(store, ver("S1", "BBB", vf=date(2024, 3, 1)))             # overlaps
    with pytest.raises(M.IdentityError):
        M.add_version(store, ver("S1", "CCC", vf=date(2024, 1, 1), vt=date(2024, 5, 1)))   # same key, different content
    assert len(M.versions_for(store, "S1")) == 1


def test_isin_beats_name_collision_and_universe_status(store):
    M.add_version(store, ver("S1", "AAA", "One", isin="ZZDEMO000001"))
    M.add_version(store, ver("S2", "BBB", "Two", status=C.ListingStatus.SUSPENDED))
    d = date(2024, 2, 1)
    assert M.universe(store, d) == ["S1"]
    assert M.universe(store, d, include_suspended=True) == ["S1", "S2"]
