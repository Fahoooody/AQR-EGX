"""Forward scorecard (``scorecard/1``): frozen dated selections and as-of evaluation. Synthetic FIXTURE data, an isolated
store and a controlled clock only. Passing these tests is software verification, not forward performance."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.db.store import IdempotencyConflict
from egxlab.marketdata import Bar, put_bars
from egxlab.research import scorecard as SC
from egxlab.staging.core import EgxCalendar
from tests.conftest import fixture_obs

CAIRO = ZoneInfo("Africa/Cairo")
# Sun-Thu sessions. Oct 2026: 8 Thu, 11 Sun, 12 Mon, 13 Tue, 14 Wed, 15 Thu, 18 Sun
CAL = EgxCalendar(holidays=frozenset(), covered_from=date(2026, 1, 1), covered_to=date(2026, 12, 31),
                  verification="VERIFIED")
COST = SC.CostAssumption(round_trip_bps=Decimal("30"), basis="SCENARIO_ASSUMPTION: editable example, not a verified fee schedule")


def t(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 10, day, hh, mm, tzinfo=CAIRO)


@pytest.fixture
def clock(monkeypatch):
    import egxlab.db.store as store_mod
    import egxlab.marketdata as md

    c = {"now": t(8, 16)}
    monkeypatch.setattr(md, "utcnow", lambda: c["now"])
    monkeypatch.setattr(store_mod, "utcnow", lambda: c["now"])
    return c


def bar(sec: str, d: date, close: str | None) -> Bar:
    v = Decimal(close) if close is not None else None
    return Bar(sec, d, v, v, v, v, Decimal("1000"))


REAL_BARS = {"origin": C.Origin.REAL, "verification": C.Verification.VERIFIED}   # synthetic rows labelled as real ones


def put(store, clock, when: datetime, sec: str, d: date, close: str | None, oid: str, real: bool = False) -> None:
    clock["now"] = when
    obs = fixture_obs(oid, origin=C.Origin.REAL) if real else fixture_obs(oid)
    put_bars(store, [bar(sec, d, close)], obs, available_at=when,
             verification=C.Verification.VERIFIED if real else C.Verification.UNVERIFIED)


def seed_anchor(store, clock, real: bool = False) -> None:
    put(store, clock, t(8, 16), "FX-A", date(2026, 10, 8), "10", "a8", real)
    put(store, clock, t(8, 16), "FX-B", date(2026, 10, 8), "20", "b8", real)
    put(store, clock, t(8, 16), "FX-C", date(2026, 10, 8), "30", "c8", real)


def freeze(store, clock, **kw) -> SC.ScorecardSelection:
    clock["now"] = kw.pop("stored_at", t(8, 20))
    base = dict(scorecard_id="sc-demo", process_frozen_at=t(8, 12), issued_at=t(8, 20), origin=C.Origin.FIXTURE,
                anchor_session=date(2026, 10, 8), horizon_sessions=2, model_id="mom-fixture", model_config_hash="cfg1",
                engine_version="momentum/1", baseline_model_id="hold-all", cost=COST,
                directions={"FX-A": "LONG", "FX-B": "FLAT", "FX-C": ("ABSTAIN", "fewer than 60 sessions of history")},
                baseline_directions={"FX-A": "LONG", "FX-B": "LONG", "FX-C": "LONG"})
    base.update(kw)
    return SC.freeze_selection(store, **base)


def seed_outcomes(store, clock, real: bool = False, skip: tuple[str, ...] = ()) -> None:
    # issued Thu 8 Oct 20:00 -> first eligible fill Sun 11 Oct (after anchor and after the Cairo issue date);
    # exit two sessions later: Tue 13 Oct
    for sec, c11, c13, oid in (("FX-A", "10", "11", "a"), ("FX-B", "20", "22", "b"), ("FX-C", "30", "60", "c")):
        if sec in skip:
            continue
        put(store, clock, t(11, 16), sec, date(2026, 10, 11), c11, oid + "11", real)
        put(store, clock, t(13, 16), sec, date(2026, 10, 13), c13, oid + "13", real)


def by_sec(rep: SC.ScorecardReport) -> dict[str, SC.EntryOutcome]:
    return {e.security_id: e for e in rep.entries}


# ------------------------------------------------------------------------------------------------ freezing


def test_a_frozen_selection_records_its_inputs_model_settings_baseline_and_cost(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock)
    assert sel.selection_id == "sc-demo@2026-10-08#r0" and sel.revision == 0 and sel.supersedes is None
    assert sel.contract_version == SC.CONTRACT_VERSION == "scorecard/1"
    assert (sel.model_id, sel.model_config_hash, sel.engine_version, sel.baseline_model_id) == (
        "mom-fixture", "cfg1", "momentum/1", "hold-all")
    assert sel.cost.round_trip_bps == Decimal("30") and sel.cost.basis.startswith("SCENARIO_ASSUMPTION")
    e = {x.security_id: x for x in sel.entries}
    assert e["FX-A"].direction == "LONG" and e["FX-A"].input_bar_version == 1
    assert e["FX-A"].input_recorded_at == t(8, 16)
    assert e["FX-C"].direction == "ABSTAIN" and e["FX-C"].abstain_reason
    assert store.get(SC.ScorecardSelection, sel.selection_id) == sel


def test_inputs_are_the_bar_versions_held_at_issue_not_later_revisions(store, clock):
    seed_anchor(store, clock)
    put(store, clock, t(9, 10), "FX-A", date(2026, 10, 8), "10.5", "a8rev")      # revision arrives after the issue
    sel = freeze(store, clock, stored_at=t(9, 11))   # stored late, but issued 8 Oct 20:00: v1 is what was held then
    e = {x.security_id: x for x in sel.entries}
    assert e["FX-A"].input_bar_version == 1 and e["FX-A"].input_recorded_at == t(8, 16)


def test_a_position_without_a_held_input_must_abstain_explicitly(store, clock):
    seed_anchor(store, clock)
    with pytest.raises(ValueError, match="NO_INPUT_HELD"):
        freeze(store, clock, directions={"FX-Z": "LONG"}, baseline_directions={"FX-Z": "LONG"})


def test_shorts_are_not_accepted_while_repo_rule_7_is_unamended(store, clock):
    seed_anchor(store, clock)
    with pytest.raises(ValueError, match="is not LONG, FLAT"):
        freeze(store, clock, directions={"FX-A": "SHORT"}, baseline_directions={"FX-A": "LONG"})


def test_baseline_must_cover_the_same_securities(store, clock):
    seed_anchor(store, clock)
    with pytest.raises(ValueError, match="baseline"):
        freeze(store, clock, baseline_directions={"FX-A": "LONG"})


def test_naive_times_are_refused(store, clock):
    seed_anchor(store, clock)
    with pytest.raises(ValueError, match="timezone-aware"):
        freeze(store, clock, issued_at=datetime(2026, 10, 8, 20, 0))


def test_the_selection_id_is_bound_to_its_slot_and_scorecard_ids_cannot_forge_one(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock)
    with pytest.raises(ValueError, match="slot id"):
        SC.ScorecardSelection(**{**sel.model_dump(), "selection_id": "sc-demo@2026-10-08#r5"})
    with pytest.raises(ValueError, match="neither"):
        freeze(store, clock, scorecard_id="sc@2026-10-08#r0")


# --------------------------------------------------------------------------------------------- no rewrites


def test_a_different_second_selection_for_the_same_slot_is_refused(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    assert freeze(store, clock) == first                                     # identical re-freeze is a no-op
    with pytest.raises(IdempotencyConflict):
        freeze(store, clock, directions={"FX-A": "FLAT", "FX-B": "FLAT", "FX-C": "FLAT"})
    assert store.get(SC.ScorecardSelection, first.selection_id) == first


def test_a_correction_is_a_new_revision_and_the_original_is_preserved_and_still_scored(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    with pytest.raises(ValueError, match="reason"):
        freeze(store, clock, supersedes=first.selection_id, issued_at=t(8, 21), stored_at=t(8, 21))
    fix = freeze(store, clock, supersedes=first.selection_id, correction_reason="FX-B direction entered wrongly",
                 issued_at=t(8, 21), stored_at=t(8, 21),
                 directions={"FX-A": "LONG", "FX-B": "LONG", "FX-C": ("ABSTAIN", "short history")})
    assert fix.selection_id == "sc-demo@2026-10-08#r1" and fix.supersedes == first.selection_id
    assert store.get(SC.ScorecardSelection, first.selection_id) == first
    assert [s.revision for s in SC.selection_history(store, "sc-demo", date(2026, 10, 8))] == [0, 1]
    seed_outcomes(store, clock)
    assert by_sec(SC.evaluate(store, first.selection_id, as_of=t(13, 17), calendar=CAL))["FX-B"].direction == "FLAT"


def test_a_correction_issued_after_the_outcome_is_judged_from_its_own_time_and_cannot_count(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    seed_outcomes(store, clock)
    late = freeze(store, clock, supersedes=first.selection_id, correction_reason="hindsight",
                  issued_at=t(13, 18), stored_at=t(13, 18))
    rep = SC.evaluate(store, late.selection_id, as_of=t(18, 17), calendar=CAL)
    # issued after 8 Oct anchor on Tue 13 Oct evening: its own first eligible fill is Wed 14 Oct, so nothing has the
    # old outcome; with no 14/18 Oct bars the LONG entry is unavailable, and FLAT (cash) matures at zero
    assert rep.entry_session == date(2026, 10, 14)
    e = by_sec(rep)
    assert e["FX-A"].status == "UNAVAILABLE" and e["FX-A"].gross_return is None
    assert e["FX-B"].status == "MATURED" and e["FX-B"].gross_return == Decimal("0")
    assert e["FX-C"].status == "ABSTAINED"
    assert rep.mean_net_return == Decimal("0")       # the old +10% FX-A move is not reachable from the correction


def test_a_correction_must_name_an_existing_prior_revision_with_a_later_issue_time(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    with pytest.raises(KeyError):
        freeze(store, clock, supersedes="sc-demo@2026-10-08#r7", correction_reason="x")
    with pytest.raises(ValueError, match="after"):
        freeze(store, clock, supersedes=first.selection_id, correction_reason="x", issued_at=t(8, 20))


# ------------------------------------------------------------------------------------------- evaluation


def test_pending_matured_and_abstained_are_separate_and_abstentions_are_not_zero(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock)
    seed_outcomes(store, clock)
    early = SC.evaluate(store, sel.selection_id, as_of=t(12, 10), calendar=CAL)
    assert early.counts == {"PENDING": 2, "MATURED": 0, "ABSTAINED": 1, "UNAVAILABLE": 0}
    assert early.mean_net_return is None and early.baseline_mean_net_return is None
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.counts == {"PENDING": 0, "MATURED": 2, "ABSTAINED": 1, "UNAVAILABLE": 0}
    e = by_sec(rep)
    assert (rep.entry_session, rep.exit_session) == (date(2026, 10, 11), date(2026, 10, 13))
    # hand-calculated: FX-A long 10 -> 11 = +10%, less 30 bps round trip = 0.097; FX-B flat = 0 gross and 0 cost
    assert e["FX-A"].gross_return == Decimal("0.1") and e["FX-A"].net_return == Decimal("0.097")
    assert e["FX-B"].gross_return == Decimal("0") and e["FX-B"].net_return == Decimal("0")
    assert e["FX-C"].status == "ABSTAINED" and e["FX-C"].net_return is None   # its +100% move is not in any mean
    assert rep.mean_net_return == Decimal("0.0485")                          # (0.097 + 0) / 2
    # baseline on the same matured slots only (FX-A, FX-B; FX-C excluded): (0.097 + 0.097) / 2
    assert rep.baseline_mean_net_return == Decimal("0.097")


def test_later_data_is_excluded_and_replay_at_the_same_time_is_identical(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock)
    seed_outcomes(store, clock)
    before = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    put(store, clock, t(15, 9), "FX-A", date(2026, 10, 13), "12", "a13rev")  # revision recorded after as_of
    again = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert again == before
    later = SC.evaluate(store, sel.selection_id, as_of=t(15, 10), calendar=CAL)
    assert by_sec(later)["FX-A"].gross_return == Decimal("0.2") and by_sec(later)["FX-A"].exit_bar_version == 2


def test_a_selection_stored_after_the_evaluation_time_is_not_visible(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock, stored_at=t(8, 22))
    with pytest.raises(ValueError, match="NOT_YET_STORED"):
        SC.evaluate(store, sel.selection_id, as_of=t(8, 21), calendar=CAL)


def test_a_missing_or_late_outcome_bar_is_pending_then_unavailable_never_zero(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock, directions={"FX-A": "LONG"}, baseline_directions={"FX-A": "LONG"})
    put(store, clock, t(11, 16), "FX-A", date(2026, 10, 11), "10", "a11")
    gone = SC.evaluate(store, sel.selection_id, as_of=t(14, 9), calendar=CAL)  # matured, but no 13 Oct bar held
    assert by_sec(gone)["FX-A"].status == "UNAVAILABLE" and by_sec(gone)["FX-A"].net_return is None
    assert gone.mean_net_return is None
    put(store, clock, t(14, 10), "FX-A", date(2026, 10, 13), "9", "a13late")   # arrives late
    late = SC.evaluate(store, sel.selection_id, as_of=t(14, 11), calendar=CAL)
    assert by_sec(late)["FX-A"].status == "MATURED" and by_sec(late)["FX-A"].gross_return == Decimal("-0.1")


def test_entry_never_fills_at_the_anchor_close_or_on_the_issue_date(store, clock):
    seed_anchor(store, clock)
    # issued on Sun 11 Oct from the Thu 8 Oct anchor: the first eligible fill is Mon 12 Oct, not 11 Oct
    sel = freeze(store, clock, issued_at=t(11, 9), stored_at=t(11, 9))
    rep = SC.evaluate(store, sel.selection_id, as_of=t(11, 10), calendar=CAL)
    assert rep.entry_session == date(2026, 10, 12) and rep.exit_session == date(2026, 10, 14)


# ------------------------------------------------------------------------------------- evidence labelling


def test_fixture_results_are_software_verification_only_and_carry_forward_eligibility(store, clock):
    seed_anchor(store, clock)
    sel = freeze(store, clock)
    seed_outcomes(store, clock)
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.evidence_class == "SOFTWARE_VERIFICATION_ONLY"
    assert rep.historical_evaluation.startswith("NOT_APPLICABLE")
    e = by_sec(rep)
    assert e["FX-A"].forward_status == "PROSPECTIVE" and e["FX-A"].forward_version == "forward-evidence/1"
    assert e["FX-C"].forward_status is None
    assert any("intraday" in x for x in rep.limitations) and any("SCENARIO_ASSUMPTION" in x for x in rep.limitations)


def test_real_origin_is_forward_evidence_only_when_every_matured_entry_is_prospective(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL)
    seed_outcomes(store, clock, real=True)
    ok = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert ok.evidence_class == "FORWARD_PROSPECTIVE" and ok.evidence_reasons == ()
    assert by_sec(ok)["FX-A"].bar_origins == ("REAL",) and by_sec(ok)["FX-A"].bars_verified
    unverified = EgxCalendar(holidays=frozenset(), covered_from=date(2026, 1, 1), covered_to=date(2026, 12, 31),
                             verification="CONFLICT")
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=unverified)
    assert rep.evidence_class == "FORWARD_WITHHELD"
    assert by_sec(rep)["FX-A"].forward_status == "WITHHELD"
    assert any("CALENDAR" in r for r in by_sec(rep)["FX-A"].forward_reasons)
    assert any("PROVISIONAL" in x or "calendar" in x.lower() for x in rep.limitations)


def test_no_matured_entries_is_not_forward_evidence(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL)
    assert SC.evaluate(store, sel.selection_id, as_of=t(9, 9), calendar=CAL).evidence_class == "FORWARD_PENDING"


# --------------------------------------------------------------- review of 705fe04 (Sonnet 5.5): regressions


def test_review_1_a_real_selection_on_fixture_bars_is_software_verification_only(store, clock):
    seed_anchor(store, clock)                                   # FIXTURE bars
    sel = freeze(store, clock, origin=C.Origin.REAL)
    seed_outcomes(store, clock)
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.evidence_class == "SOFTWARE_VERIFICATION_ONLY" and "FIXTURE/DEMO" in rep.evidence_reasons[0]


def test_review_1_unverified_real_bars_and_manual_origin_are_withheld(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL)
    for sec, c11, c13, oid in (("FX-A", "10", "11", "a"), ("FX-B", "20", "22", "b"), ("FX-C", "30", "60", "c")):
        clock["now"] = t(11, 16)
        put_bars(store, [bar(sec, date(2026, 10, 11), c11)], fixture_obs(oid + "11", origin=C.Origin.REAL),
                 available_at=t(11, 16))                         # REAL but UNVERIFIED
        clock["now"] = t(13, 16)
        put_bars(store, [bar(sec, date(2026, 10, 13), c13)], fixture_obs(oid + "13", origin=C.Origin.REAL),
                 available_at=t(13, 16))
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.evidence_class == "FORWARD_WITHHELD" and any("not VERIFIED" in r for r in rep.evidence_reasons)
    man = freeze(store, clock, scorecard_id="sc-manual", origin=C.Origin.MANUAL)
    rep = SC.evaluate(store, man.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.evidence_class == "FORWARD_WITHHELD" and any("not REAL" in r for r in rep.evidence_reasons)


def test_review_2_unavailable_entries_withhold_forward_evidence_no_survivor_mean(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL, directions={"FX-A": "LONG", "FX-B": "LONG", "FX-C": "LONG"})
    seed_outcomes(store, clock, real=True, skip=("FX-B", "FX-C"))
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.counts == {"PENDING": 0, "MATURED": 1, "ABSTAINED": 0, "UNAVAILABLE": 2}
    assert rep.evidence_class == "FORWARD_WITHHELD" and any("survivors" in r for r in rep.evidence_reasons)


def test_review_8_an_unavailable_baseline_slot_gives_no_baseline_mean(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL, directions={"FX-A": "LONG", "FX-B": "FLAT", "FX-C": "FLAT"})
    seed_outcomes(store, clock, real=True, skip=("FX-B",))
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert by_sec(rep)["FX-B"].status == "MATURED"                        # cash needs no price
    assert {b.security_id: b.status for b in rep.baseline_entries}["FX-B"] == "UNAVAILABLE"
    assert rep.baseline_mean_net_return is None and rep.evidence_class == "FORWARD_WITHHELD"


def test_review_3_a_real_correction_after_the_outcome_is_not_forward_evidence(store, clock):
    seed_anchor(store, clock, real=True)
    first = freeze(store, clock, origin=C.Origin.REAL)
    seed_outcomes(store, clock, real=True)
    late = freeze(store, clock, origin=C.Origin.REAL, supersedes=first.selection_id, correction_reason="hindsight",
                  issued_at=t(13, 18), stored_at=t(13, 18))
    rep = SC.evaluate(store, late.selection_id, as_of=t(18, 17), calendar=CAL)
    assert rep.evidence_class != "FORWARD_PROSPECTIVE"
    assert rep.entry_session == date(2026, 10, 14)                     # it cannot reach the 11-13 Oct outcome


def test_review_3_a_backdated_issue_time_gains_no_earlier_fill(store, clock):
    seed_anchor(store, clock, real=True)
    seed_outcomes(store, clock, real=True)
    # claims issue 8 Oct 20:00 but is stored on Tue 13 Oct after the close: it fills from 14 Oct, not 11 Oct
    sel = freeze(store, clock, origin=C.Origin.REAL, stored_at=t(13, 18))
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 19), calendar=CAL)
    assert rep.entry_session == date(2026, 10, 14)
    assert rep.counts["MATURED"] == 0 and rep.mean_net_return is None and rep.evidence_class == "FORWARD_PENDING"


def test_review_5_the_report_names_a_correction_stored_by_as_of(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    fix = freeze(store, clock, supersedes=first.selection_id, correction_reason="typo", issued_at=t(9, 9),
                 stored_at=t(9, 9))
    seed_outcomes(store, clock)
    assert SC.evaluate(store, first.selection_id, as_of=t(9, 8), calendar=CAL).superseded_by is None
    assert SC.evaluate(store, first.selection_id, as_of=t(13, 17), calendar=CAL).superseded_by == fix.selection_id
    assert SC.evaluate(store, fix.selection_id, as_of=t(13, 17), calendar=CAL).superseded_by is None


def test_review_7_a_stale_correction_is_refused_clearly(store, clock):
    seed_anchor(store, clock)
    first = freeze(store, clock)
    freeze(store, clock, supersedes=first.selection_id, correction_reason="one", issued_at=t(8, 21), stored_at=t(8, 21))
    with pytest.raises(ValueError, match="STALE_CORRECTION"):
        freeze(store, clock, supersedes=first.selection_id, correction_reason="two", issued_at=t(8, 22),
               stored_at=t(8, 22))
    # re-review M1: re-running the identical correction is still a no-op
    again = freeze(store, clock, supersedes=first.selection_id, correction_reason="one", issued_at=t(8, 21),
                   stored_at=t(8, 21))
    assert again.selection_id == "sc-demo@2026-10-08#r1"


def test_rereview_2_a_flat_entry_on_an_unverified_exit_bar_is_withheld(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL, directions={"FX-A": "FLAT"}, baseline_directions={"FX-A": "FLAT"})
    clock["now"] = t(13, 16)
    put_bars(store, [bar("FX-A", date(2026, 10, 13), "11")], fixture_obs("a13u", origin=C.Origin.REAL),
             available_at=t(13, 16))                                          # REAL but UNVERIFIED exit bar
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert by_sec(rep)["FX-A"].status == "MATURED" and not by_sec(rep)["FX-A"].bars_verified
    assert rep.evidence_class == "FORWARD_WITHHELD"


def test_rereview_3_an_all_abstained_selection_says_nothing_is_scoreable(store, clock):
    seed_anchor(store, clock, real=True)
    sel = freeze(store, clock, origin=C.Origin.REAL, directions={"FX-A": ("ABSTAIN", "no signal")},
                 baseline_directions={"FX-A": ("ABSTAIN", "no signal")})
    rep = SC.evaluate(store, sel.selection_id, as_of=t(13, 17), calendar=CAL)
    assert rep.evidence_class == "FORWARD_PENDING" and "nothing scoreable" in rep.evidence_reasons[0]
