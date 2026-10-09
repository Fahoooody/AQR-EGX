"""Forward-evidence contract (``forward-evidence/1``): what may count as prospective confirmation.

A session first *recorded* after a campaign was created is not prospective evidence: an old outcome downloaded late was
already known to the world. Prospective evidence needs a final strategy/process freeze, then a stored immutable
prediction issued from inputs the system actually held, then the predicted outcome, then a score after the outcome
matured. Synthetic, timezone-aware chronologies and an isolated FIXTURE store only."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.marketdata import Bar, put_bars
from egxlab.research import prospective as PR
from egxlab.staging.core import EgxCalendar
from tests.conftest import fixture_obs

pytestmark = pytest.mark.invariant
CAIRO = ZoneInfo("Africa/Cairo")


def t(day: int, hh: int, mm: int = 0, month: int = 10) -> datetime:
    return datetime(2026, month, day, hh, mm, tzinfo=CAIRO)


def chron(**kw) -> PR.Chronology:
    """A genuinely prospective record: frozen 8 Oct 12:00, prediction stored 8 Oct 20:00 for the 11 Oct close."""
    base = dict(campaign_created_at=t(1, 9), process_frozen_at=t(8, 12), prediction_issued_at=t(8, 20),
                prediction_stored_at=t(8, 20, 1), inputs_recorded_by=t(8, 16), outcome_at=t(11, 14, 30),
                outcome_observed_at=t(11, 16), matures_at=t(11, 14, 30), scored_at=t(11, 17), outcome_session_verified=True)
    base.update(kw)
    return PR.Chronology(**base)


def codes(r: PR.ForwardEligibility) -> set[str]:
    return {x.split(":", 1)[0] for x in r.reasons}


def test_genuinely_post_freeze_timely_issued_matured_prediction_qualifies():
    r = PR.assess(chron())
    assert r.status == "PROSPECTIVE" and r.reasons == () and r.version == PR.CONTRACT_VERSION == "forward-evidence/1"


def test_a_late_backfill_of_an_old_session_is_not_forward_evidence():
    # frozen on 8 Oct; the 6 Oct bar is first recorded on 9 Oct. Under the old wording ("sessions first recorded after the
    # campaign was frozen are genuinely fresh") it would have counted. It does not: the outcome happened before the freeze
    late = chron(prediction_issued_at=t(8, 20), prediction_stored_at=t(8, 20), outcome_at=t(6, 14, 30),
                 outcome_observed_at=t(9, 10), matures_at=t(6, 14, 30), scored_at=t(9, 11))
    assert late.outcome_observed_at > late.campaign_created_at and late.outcome_observed_at > late.process_frozen_at
    r = PR.assess(late)
    assert r.status == "NOT_PROSPECTIVE"
    assert {"OUTCOME_NOT_AFTER_FREEZE", "ISSUED_AFTER_OUTCOME"} <= codes(r)


def test_campaign_creation_before_the_outcome_with_final_selection_after_it_cannot_qualify():
    # campaign created 1 Oct; a candidate's prediction for 6 Oct stored on 3 Oct; the candidate finally chosen on 8 Oct,
    # after the outcome was known. Campaign creation is not the freeze of the strategy that is being confirmed.
    r = PR.assess(chron(prediction_issued_at=t(3, 20), prediction_stored_at=t(3, 20), inputs_recorded_by=t(3, 16),
                        outcome_at=t(6, 14, 30), outcome_observed_at=t(6, 16), matures_at=t(6, 14, 30), scored_at=t(9, 9)))
    assert r.status == "NOT_PROSPECTIVE" and {"ISSUED_BEFORE_FREEZE", "OUTCOME_NOT_AFTER_FREEZE"} <= codes(r)
    # with only a campaign creation time there is no final freeze at all
    r = PR.assess(chron(process_frozen_at=None))
    assert r.status == "WITHHELD" and "NO_FINAL_FREEZE" in codes(r)


@pytest.mark.parametrize("field", ["prediction_issued_at", "prediction_stored_at", "inputs_recorded_by", "outcome_at",
                                   "outcome_observed_at", "matures_at", "scored_at"])
def test_missing_chronology_withholds_eligibility(field):
    r = PR.assess(chron(**{field: None}))
    assert r.status == "WITHHELD" and f"MISSING_{field.upper()}" in codes(r)


def test_ambiguous_naive_times_withhold_eligibility():
    r = PR.assess(chron(outcome_at=datetime(2026, 10, 11, 14, 30)))
    assert r.status == "WITHHELD" and "AMBIGUOUS_OUTCOME_AT" in codes(r)


def test_a_backdated_prediction_stored_after_its_outcome_does_not_count():
    r = PR.assess(chron(prediction_issued_at=t(8, 20), prediction_stored_at=t(11, 15)))
    assert r.status == "NOT_PROSPECTIVE" and "STORED_AFTER_OUTCOME" in codes(r)


def test_inputs_must_have_been_held_when_the_prediction_was_issued():
    r = PR.assess(chron(inputs_recorded_by=t(9, 10)))
    assert r.status == "NOT_PROSPECTIVE" and "INPUT_NOT_HELD_AT_ISSUE" in codes(r)


def test_scoring_waits_for_the_observed_matured_outcome():
    r = PR.assess(chron(scored_at=t(11, 15)))                    # before the outcome was observed at 16:00
    assert r.status == "NOT_PROSPECTIVE" and "SCORED_BEFORE_OBSERVATION" in codes(r)
    r = PR.assess(chron(matures_at=t(12, 14, 30), scored_at=t(11, 17)))
    assert r.status == "NOT_PROSPECTIVE" and "SCORED_BEFORE_MATURITY" in codes(r)


def test_fitted_artifacts_must_precede_predictions_and_unscheduled_refits_are_new_selection():
    assert PR.assess(chron(artifact_fitted_at=t(8, 19), artifact_in_frozen_schedule=True)).status == "PROSPECTIVE"
    r = PR.assess(chron(artifact_fitted_at=t(8, 21), artifact_in_frozen_schedule=True))
    assert r.status == "NOT_PROSPECTIVE" and "ARTIFACT_AFTER_PREDICTION" in codes(r)
    r = PR.assess(chron(artifact_fitted_at=t(8, 19), artifact_in_frozen_schedule=False))
    assert r.status == "NOT_PROSPECTIVE" and "UNSCHEDULED_REFIT_AFTER_FREEZE" in codes(r)
    assert PR.assess(chron(artifact_fitted_at=t(7, 9), artifact_in_frozen_schedule=False)).status == "PROSPECTIVE"


def test_a_recommendation_fills_only_at_a_session_after_its_issue_never_at_the_known_anchor_close():
    assert PR.fill_session_allowed(t(8, 20), date(2026, 10, 8), date(2026, 10, 11)) == (True, None)
    ok, why = PR.fill_session_allowed(t(8, 20), date(2026, 10, 8), date(2026, 10, 8))
    assert not ok and why.startswith("FILL_NOT_AFTER_ANCHOR")
    # issued during the 11 Oct session: an 11 Oct fill would precede or overlap the issue, so the next session is the first
    ok, why = PR.fill_session_allowed(t(11, 11), date(2026, 10, 8), date(2026, 10, 11))
    assert not ok and why.startswith("FILL_NOT_AFTER_ISSUE_SESSION")
    assert PR.fill_session_allowed(t(11, 11), date(2026, 10, 8), date(2026, 10, 12)) == (True, None)
    ok, why = PR.fill_session_allowed(datetime(2026, 10, 11, 11), date(2026, 10, 8), date(2026, 10, 12))
    assert not ok and why.startswith("AMBIGUOUS_ISSUE_TIME")


# ------------------------------------------------------------------ the same contract on stored records
def _bar(sec: str, d: date, px: str) -> Bar:
    p = Decimal(px)
    return Bar(sec, d, p, p, p, p, Decimal(1000), Decimal(1000) * p)


def _forecast(fid: str, anchor: date, target: date | None, issued: datetime) -> C.ForecastDistribution:
    return C.ForecastDistribution(forecast_id=fid, security_id="FX-A", issued_at=issued, info_cutoff=issued,
                                  anchor_session=anchor, anchor_price=Decimal("10"), target=C.ForecastTarget.PRICE,
                                  horizon_sessions=1, model_id="baseline_no_change", model_config_hash="h",
                                  quantiles={"q50": 10.0}, evidence_status=C.EvidenceStatus.BASELINE,
                                  origin=C.Origin.FIXTURE, target_session=target)


def test_chronology_is_read_from_stored_forecasts_and_first_recorded_bars(store, monkeypatch):
    import egxlab.db.store as store_mod
    import egxlab.marketdata as md

    clock = {"now": t(8, 16)}
    monkeypatch.setattr(md, "utcnow", lambda: clock["now"])
    monkeypatch.setattr(store_mod, "utcnow", lambda: clock["now"])
    # a synthetic VERIFIED calendar: the real 2026 calendar is CONFLICT, which must withhold (checked at the end)
    cal = EgxCalendar(holidays=frozenset(), covered_from=date(2026, 1, 1), covered_to=date(2026, 12, 31), verification="VERIFIED")
    put_bars(store, [_bar("FX-A", date(2026, 10, 8), "10")], fixture_obs("obs_a"), available_at=t(8, 16))
    clock["now"] = t(8, 20)
    with store.tx():
        store.put(_forecast("fc_ok", date(2026, 10, 8), date(2026, 10, 11), t(8, 20)), id_field="forecast_id")
        store.put(_forecast("fc_old", date(2026, 10, 1), date(2026, 10, 6), t(8, 20)), id_field="forecast_id")
        store.put(_forecast("fc_nocal", date(2026, 10, 8), None, t(8, 20)), id_field="forecast_id")
    clock["now"] = t(9, 10)                       # the old 6 Oct bar arrives late, after the freeze
    put_bars(store, [_bar("FX-A", date(2026, 10, 6), "9")], fixture_obs("obs_late"), available_at=t(6, 15, 30))
    clock["now"] = t(11, 16)
    put_bars(store, [_bar("FX-A", date(2026, 10, 11), "11")], fixture_obs("obs_b"), available_at=t(11, 15, 30))

    ok = PR.chronology_for_forecast(store, "fc_ok", process_frozen_at=t(8, 12), scored_at=t(11, 17), calendar=cal)
    assert ok.prediction_stored_at == t(8, 20) and ok.outcome_observed_at == t(11, 16)
    # no per-session open/close times are sourced: the outcome is taken to begin when the target date begins (conservative)
    # and the label matures at the calendar close plus its publication lag (review M2)
    assert ok.outcome_at == t(11, 0) and ok.matures_at == t(11, 15, 30) and ok.inputs_recorded_by == t(8, 16)
    assert PR.assess(ok).status == "PROSPECTIVE"
    old = PR.assess(PR.chronology_for_forecast(store, "fc_old", process_frozen_at=t(8, 12), scored_at=t(9, 11), calendar=cal))
    assert old.status in ("NOT_PROSPECTIVE", "WITHHELD") and "OUTCOME_NOT_AFTER_FREEZE" in codes(old)
    # the input it claims (the 1 Oct anchor) was never held: no bar for that session is stored at all
    assert "MISSING_INPUTS_RECORDED_BY" in codes(old)
    nocal = PR.assess(PR.chronology_for_forecast(store, "fc_nocal", process_frozen_at=t(8, 12), scored_at=t(11, 17), calendar=cal))
    assert nocal.status == "WITHHELD" and "MISSING_OUTCOME_AT" in codes(nocal)
    # the lab's own 2026 calendar is not VERIFIED: whether 11 Oct is a session is not established, so eligibility waits
    real_cal = EgxCalendar.load()
    assert real_cal.verification != "VERIFIED"
    unv = PR.assess(PR.chronology_for_forecast(store, "fc_ok", process_frozen_at=t(8, 12), scored_at=t(11, 17), calendar=real_cal))
    assert unv.status == "WITHHELD" and "CALENDAR_UNVERIFIED" in codes(unv)


def test_campaign_status_wording_no_longer_calls_late_records_fresh():
    from egxlab.research import campaign as CP

    doc = (CP.__doc__ or "") + (CP.EvaluationPolicy.__doc__ or "")
    assert "genuinely fresh" not in doc and "first recorded after" not in doc
    text = CP.confirmation_text(datetime(2026, 10, 1, tzinfo=CAIRO))
    assert PR.CONTRACT_VERSION in text and "first recorded" not in text


# ------------------------------------------------------------------ independent review of the controls (2026-10-08)
def test_times_are_compared_as_instants_across_the_cairo_dst_fold():
    """H3: on 2026-10-29 Cairo's 23:00-23:59 occurs twice. Same-zone datetimes compare by wall clock in Python, so a
    prediction stored 30 minutes after its outcome looked earlier. Times are compared as UTC instants."""
    outcome = datetime(2026, 10, 29, 23, 40, tzinfo=CAIRO)                 # first 23:40 (UTC+3) = 20:40Z
    stored = datetime(2026, 10, 29, 23, 10, tzinfo=CAIRO, fold=1)         # second 23:10 (UTC+2) = 21:10Z
    assert stored.utcoffset() != outcome.utcoffset()
    r = PR.assess(chron(process_frozen_at=t(28, 12), prediction_issued_at=stored, prediction_stored_at=stored,
                        inputs_recorded_by=t(28, 16), outcome_at=outcome, outcome_observed_at=t(30, 9),
                        matures_at=outcome, scored_at=t(30, 10)))
    assert r.status == "NOT_PROSPECTIVE" and "ISSUED_AFTER_OUTCOME" in codes(r)
    frozen = datetime(2026, 10, 29, 23, 40, tzinfo=CAIRO)                 # 20:40Z
    r = PR.assess(chron(process_frozen_at=frozen, prediction_issued_at=stored.replace(fold=0),  # 23:10 UTC+3 = 20:10Z
                        prediction_stored_at=stored.replace(fold=0), inputs_recorded_by=t(28, 16)))
    assert "ISSUED_BEFORE_FREEZE" in codes(r)


def test_the_input_version_actually_used_must_have_been_held_at_issue(store, monkeypatch):
    """M1: a forecast built on a revision recorded after its issue time did not use an input the system held then."""
    import egxlab.db.store as store_mod
    import egxlab.marketdata as md

    clock = {"now": t(8, 16)}
    monkeypatch.setattr(md, "utcnow", lambda: clock["now"])
    monkeypatch.setattr(store_mod, "utcnow", lambda: clock["now"])
    cal = EgxCalendar(holidays=frozenset(), covered_from=date(2026, 1, 1), covered_to=date(2026, 12, 31), verification="VERIFIED")
    put_bars(store, [_bar("FX-A", date(2026, 10, 8), "10")], fixture_obs("obs_v1"), available_at=t(8, 16))
    clock["now"] = t(8, 21)                                                # a revision arrives after the issue time
    put_bars(store, [_bar("FX-A", date(2026, 10, 8), "12")], fixture_obs("obs_v2"), available_at=t(8, 16))
    clock["now"] = t(8, 20)
    revised = _forecast("fc_rev", date(2026, 10, 8), date(2026, 10, 11), t(8, 20)).model_copy(update={"anchor_price": Decimal("12")})
    held = _forecast("fc_held", date(2026, 10, 8), date(2026, 10, 11), t(8, 20)).model_copy(update={"anchor_price": Decimal("10")})
    with store.tx():
        store.put(revised, id_field="forecast_id")
        store.put(held, id_field="forecast_id")
    clock["now"] = t(11, 16)
    put_bars(store, [_bar("FX-A", date(2026, 10, 11), "11")], fixture_obs("obs_t"), available_at=t(11, 15, 30))
    r = PR.assess(PR.chronology_for_forecast(store, "fc_rev", process_frozen_at=t(8, 12), scored_at=t(11, 17), calendar=cal))
    assert r.status == "NOT_PROSPECTIVE" and "INPUT_NOT_HELD_AT_ISSUE" in codes(r)
    assert PR.assess(PR.chronology_for_forecast(store, "fc_held", process_frozen_at=t(8, 12), scored_at=t(11, 17),
                                                calendar=cal)).status == "PROSPECTIVE"


def test_a_prediction_stored_during_its_target_session_is_not_prospective():
    """M2 (conservative timing): with no sourced session times, a prediction must be stored before its target date."""
    r = PR.assess(chron(prediction_issued_at=t(11, 10), prediction_stored_at=t(11, 10), outcome_at=t(11, 0),
                        matures_at=t(11, 15, 30), outcome_observed_at=t(11, 16), scored_at=t(11, 17)))
    assert r.status == "NOT_PROSPECTIVE" and "ISSUED_AFTER_OUTCOME" in codes(r)


def test_the_daily_forward_record_excludes_forecasts_issued_after_their_target(tmp_path):
    """M3 (pre-existing): `daily --as-of <past>` stored forecasts whose targets had already happened, and the next report's
    confidence (which gates BUY) counted them as a matured forward record."""
    from datetime import time, timedelta

    from egxlab import pipeline
    from egxlab.config import load_settings
    from egxlab.db.store import Store
    from egxlab.ingest.demo import build_demo
    from egxlab.marketdata import sessions as market_sessions

    st = load_settings(home=tmp_path / "demo", mode="demo")
    with Store.open(st.db_path) as s:
        build_demo(s, sessions=200)
        cal = market_sessions(s)
        pipeline.run_daily(s, st, as_of=cal[-40])                         # a backfill: issued now for an old anchor
        r = pipeline.run_daily(s, st)
        assert r.report.body["coverage"]["confidence_basis"].get("n_scored", 0) == 0
        # issued on the (demo) evening of its anchor session, before its targets: these may count
        for k in (60, 59, 58):
            at = datetime.combine(cal[-k], time(20, 0), CAIRO)
            pipeline.run_daily(s, st, as_of=cal[-k], issued_at=at, knowledge="available")
        r = pipeline.run_daily(s, st, issued_at=datetime.combine(cal[-1], time(20, 0), CAIRO) + timedelta(days=1),
                               knowledge="available")                # the demo calendar is in the past
        assert r.report.body["coverage"]["confidence_basis"].get("n_scored", 0) > 0


# ------------------------------------------------------------------ independent audit of df22f11 (F2)
def test_a_prediction_issued_before_the_final_freeze_cannot_qualify_by_being_stored_later():
    """F2: issued 7 Oct, frozen 8 Oct 12:00, stored 8 Oct 20:01 for an 11 Oct outcome was PROSPECTIVE (max(issued,
    stored) was compared with the freeze). Issuance itself must follow the freeze; a later save cannot rehabilitate it."""
    r = PR.assess(chron(prediction_issued_at=t(7, 20), prediction_stored_at=t(8, 20, 1), inputs_recorded_by=t(7, 16)))
    assert r.status == "NOT_PROSPECTIVE" and "ISSUED_BEFORE_FREEZE" in codes(r)


def test_storage_cannot_precede_issuance():
    r = PR.assess(chron(prediction_issued_at=t(8, 20), prediction_stored_at=t(8, 19)))
    assert r.status != "PROSPECTIVE" and "STORED_BEFORE_ISSUED" in codes(r)


@pytest.mark.parametrize("field", ["process_frozen_at", "prediction_issued_at", "prediction_stored_at", "inputs_recorded_by",
                                   "outcome_at", "outcome_observed_at", "matures_at", "scored_at"])
def test_malformed_required_times_are_withheld_never_prospective(field):
    """F2: assess skipped non-datetime values, so every timestamp replaced by a string gave PROSPECTIVE with no reasons."""
    r = PR.assess(chron(**{field: "not-a-timestamp"}))
    assert r.status == "WITHHELD" and f"INVALID_{field.upper()}" in codes(r)
    everything = PR.assess(PR.Chronology(*(["not-a-timestamp"] * 8)))
    assert everything.status == "WITHHELD" and len(everything.reasons) >= 8


def test_malformed_flags_are_withheld():
    assert "INVALID_ARTIFACT_IN_FROZEN_SCHEDULE" in codes(PR.assess(chron(artifact_in_frozen_schedule="yes")))
    assert "INVALID_OUTCOME_SESSION_VERIFIED" in codes(PR.assess(chron(outcome_session_verified="true")))


def test_an_unestablished_target_session_withholds():
    """Review (INFO): outcome_session_verified=None, the default, did not withhold, so a directly constructed chronology
    could be PROSPECTIVE without the calendar ever establishing the target as a session."""
    r = PR.assess(chron(outcome_session_verified=None))
    assert r.status == "WITHHELD" and "CALENDAR_UNKNOWN" in codes(r)
    assert PR.assess(chron(outcome_session_verified=False)).status == "WITHHELD"
    assert PR.assess(chron()).status == "PROSPECTIVE"


def test_equality_boundaries_are_explicit():
    """Strict: issued after the freeze, outcome after the freeze, issued and stored before the outcome. Inclusive: inputs
    held at (<=) issue, artifact fitted at (<=) issue, outcome observed at (>=) the outcome, scored at (>=) maturity and
    observation."""
    assert "ISSUED_BEFORE_FREEZE" in codes(PR.assess(chron(prediction_issued_at=t(8, 12), prediction_stored_at=t(8, 12))))
    assert "OUTCOME_NOT_AFTER_FREEZE" in codes(PR.assess(chron(process_frozen_at=t(11, 14, 30), prediction_issued_at=t(11, 15),
                                                                prediction_stored_at=t(11, 15))))
    assert "STORED_AFTER_OUTCOME" in codes(PR.assess(chron(prediction_stored_at=t(11, 14, 30))))
    assert "ISSUED_AFTER_OUTCOME" in codes(PR.assess(chron(prediction_issued_at=t(11, 14, 30), prediction_stored_at=t(11, 14, 30))))
    assert PR.assess(chron(inputs_recorded_by=t(8, 20), artifact_fitted_at=t(8, 20), artifact_in_frozen_schedule=True,
                           outcome_observed_at=t(11, 14, 30), scored_at=t(11, 14, 30))).status == "PROSPECTIVE"
