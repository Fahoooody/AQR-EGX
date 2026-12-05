"""Forward-evidence contract (``forward-evidence/1``): when a result may count as prospective confirmation.

A session first *recorded* after a campaign was created is not prospective evidence. An old outcome downloaded late was
already known when it arrived, and a candidate chosen after an outcome cannot use that outcome as confirmation. This
module separates the times involved and checks their order; it never shifts, fills or backdates any of them:

* **campaign creation** (informational only: it never starts prospective evaluation);
* **final strategy / registered decision-process freeze** (``process_frozen_at``): prospective evaluation starts here;
* **prediction issuance** (the forecast's ``issued_at``) and **storage** (when the immutable record entered the store; a
  prediction counts from the later of the two, so a backdated ``issued_at`` gains nothing);
* **input possession** (``recorded_at`` of the inputs: when this system first held them. A retrospective
  ``available_at`` publication claim does not show the system held the input then);
* **outcome** (the target session's close), **observation** (first recorded outcome bar), **maturity** and **scoring**.

Required order (strict unless stated): freeze < issue <= storage < outcome, issue < outcome; inputs held at issue; fitted artifacts before the prediction (a refit
after the freeze counts only when the frozen process scheduled it; any other new selection needs fresh confirmation);
score after the outcome was observed and matured. Missing or naive (timezone-less) times withhold eligibility. A definite
violation makes a record NOT_PROSPECTIVE whatever else is missing.

Forecast scoring and portfolio returns are separate: ``fill_session_allowed`` keeps recommendations on next-eligible
sessions, never at an anchor close that was already known when they were issued.

No prospective workflow (scheduled issuance, live collection, forward book) exists in this version: this is the
eligibility boundary only, tested on synthetic records. Passing it is not investment validation.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Literal, Sequence
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab.db.store import Store

CONTRACT_VERSION = "forward-evidence/1"
CAIRO = ZoneInfo("Africa/Cairo")
Status = Literal["PROSPECTIVE", "NOT_PROSPECTIVE", "WITHHELD"]
FLAG_FIELDS = ("artifact_in_frozen_schedule", "outcome_session_verified")
REQUIRED = ("prediction_issued_at", "prediction_stored_at", "inputs_recorded_by", "outcome_at", "outcome_observed_at",
            "matures_at", "scored_at")


@dataclass(frozen=True)
class Chronology:
    """Every time a prospective claim depends on. All must be timezone-aware."""
    process_frozen_at: datetime | None          # final strategy / registered decision-process freeze
    prediction_issued_at: datetime | None       # the prediction's own issue time
    prediction_stored_at: datetime | None       # when the immutable prediction record was first stored
    inputs_recorded_by: datetime | None         # latest first-held (recorded_at) time among the inputs it used
    outcome_at: datetime | None                 # when the predicted outcome happened (target session close)
    outcome_observed_at: datetime | None        # when this system first recorded the outcome
    matures_at: datetime | None                 # when every observation the label needs has occurred
    scored_at: datetime | None
    campaign_created_at: datetime | None = None  # informational; never a freeze
    artifact_fitted_at: datetime | None = None   # fitted model/parameter artifact used by the prediction, if any
    artifact_in_frozen_schedule: bool = False    # the refit was part of the frozen process
    outcome_session_verified: bool | None = None  # True only when the calendar establishes the target as a session;
                                                   # False (it does not) and None (not established) both withhold


@dataclass(frozen=True)
class ForwardEligibility:
    status: Status
    reasons: tuple[str, ...]
    version: str = CONTRACT_VERSION


def _aware(v: datetime | None) -> bool:
    return v is not None and v.tzinfo is not None and v.utcoffset() is not None


def assess(ch: Chronology) -> ForwardEligibility:
    withheld: list[str] = []
    bad: list[str] = []
    ok: dict[str, datetime] = {}
    for f in fields(ch):
        v = getattr(ch, f.name)
        if f.name in FLAG_FIELDS:
            if not (isinstance(v, bool) or (v is None and f.name == "outcome_session_verified")):
                withheld.append(f"INVALID_{f.name.upper()}: {v!r} is not a boolean")
            continue
        if v is None:
            continue
        if not isinstance(v, datetime):
            withheld.append(f"INVALID_{f.name.upper()}: {type(v).__name__} {v!r} is not a datetime")
            continue
        if _aware(v):
            ok[f.name] = v.astimezone(timezone.utc)   # instants: same-zone wall clocks mis-order the DST fold hour
        else:
            withheld.append(f"AMBIGUOUS_{f.name.upper()}: {v.isoformat()} has no timezone")
    if ch.process_frozen_at is None:
        withheld.append("NO_FINAL_FREEZE: no final strategy or registered decision-process freeze is recorded "
                        "(campaign creation is not one)")
    for name in REQUIRED:
        if getattr(ch, name) is None:
            withheld.append(f"MISSING_{name.upper()}: not recorded, so the order of events cannot be shown")
    if ch.outcome_session_verified is False:
        withheld.append("CALENDAR_UNVERIFIED: the calendar does not establish the target date as an EGX session")
    elif ch.outcome_session_verified is None:
        withheld.append("CALENDAR_UNKNOWN: whether the target date is an EGX session was not established")

    def has(*names: str) -> bool:
        return all(n in ok for n in names)

    frozen, issued, stored = ok.get("process_frozen_at"), ok.get("prediction_issued_at"), ok.get("prediction_stored_at")
    # issuance itself must follow the final freeze (strictly); a later save never rehabilitates a pre-freeze prediction
    if frozen and issued and issued <= frozen:
        bad.append(f"ISSUED_BEFORE_FREEZE: the prediction was issued ({issued.isoformat()}) at or before the final freeze "
                   f"({frozen.isoformat()}); a candidate chosen later cannot claim it, whenever it was stored")
    if issued and stored and stored < issued:
        withheld.append("STORED_BEFORE_ISSUED: the record was stored before its claimed issue time (inconsistent times)")
    if has("process_frozen_at", "outcome_at") and ok["outcome_at"] <= frozen:
        bad.append(f"OUTCOME_NOT_AFTER_FREEZE: the outcome ({ok['outcome_at'].isoformat()}) happened before the final "
                   f"freeze; recording it later does not make it new")
    if has("prediction_issued_at", "outcome_at") and issued >= ok["outcome_at"]:
        bad.append("ISSUED_AFTER_OUTCOME: the prediction was issued after its outcome")
    elif has("prediction_stored_at", "outcome_at") and stored >= ok["outcome_at"]:
        bad.append("STORED_AFTER_OUTCOME: the prediction record was stored only after its outcome (no backdating)")
    if has("inputs_recorded_by", "prediction_issued_at") and ok["inputs_recorded_by"] > issued:
        bad.append("INPUT_NOT_HELD_AT_ISSUE: an input was first recorded by this system after the prediction was issued")
    if has("outcome_observed_at", "outcome_at") and ok["outcome_observed_at"] < ok["outcome_at"]:
        withheld.append("OBSERVED_BEFORE_OUTCOME: the outcome observation predates the outcome (inconsistent times)")
    if has("matures_at", "outcome_at") and ok["matures_at"] < ok["outcome_at"]:
        withheld.append("MATURES_BEFORE_OUTCOME: the label matures before its outcome (inconsistent times)")
    if has("scored_at", "outcome_observed_at") and ok["scored_at"] < ok["outcome_observed_at"]:
        bad.append("SCORED_BEFORE_OBSERVATION: scored before the outcome was observed")
    if has("scored_at", "matures_at") and ok["scored_at"] < ok["matures_at"]:
        bad.append("SCORED_BEFORE_MATURITY: scored before the label matured")
    fitted = ok.get("artifact_fitted_at")
    if fitted is not None:
        if issued and fitted > issued:
            bad.append("ARTIFACT_AFTER_PREDICTION: the fitted artifact did not exist when the prediction was issued")
        if frozen and fitted > frozen and not ch.artifact_in_frozen_schedule:
            bad.append("UNSCHEDULED_REFIT_AFTER_FREEZE: a refit outside the frozen schedule is a new selection and needs "
                       "fresh confirmation")
    status: Status = "NOT_PROSPECTIVE" if bad else ("WITHHELD" if withheld else "PROSPECTIVE")
    return ForwardEligibility(status, tuple(bad + withheld))


def fill_session_allowed(issued_at: datetime, anchor_session: date, fill_session: date) -> tuple[bool, str | None]:
    """A recommendation issued at ``issued_at`` from the ``anchor_session`` close may fill only at a session after the
    anchor AND after the Cairo date of issue (no sourced open time is used, so a same-day fill is never assumed)."""
    if not _aware(issued_at):
        return False, "AMBIGUOUS_ISSUE_TIME: the issue time has no timezone"
    if fill_session <= anchor_session:
        return False, f"FILL_NOT_AFTER_ANCHOR: {fill_session} is not after the anchor session {anchor_session}"
    issue_day = issued_at.astimezone(CAIRO).date()
    if fill_session <= issue_day:
        return False, f"FILL_NOT_AFTER_ISSUE_SESSION: {fill_session} is not after the issue date {issue_day} (Cairo)"
    return True, None


def issued_before_target(issued_at: datetime, anchor_session: date, horizon: int, sessions: Sequence[date]) -> bool:
    """The forward-record rule for a stored forecast: issued (Cairo date) before its target session began, the target
    being ``horizon`` sessions after the anchor in ``sessions``. Unknown target or issue time: False (not counted)."""
    if not _aware(issued_at) or anchor_session not in sessions:
        return False
    i = list(sessions).index(anchor_session) + horizon
    return i < len(sessions) and issued_at.astimezone(CAIRO).date() < list(sessions)[i]


def _first_recorded_bar(store: Store, security_id: str, session: date) -> datetime | None:
    rows = store.conn.execute("SELECT recorded_at FROM price_bars WHERE security_id=? AND session=?",
                              (security_id, session.isoformat())).fetchall()
    times = [datetime.fromisoformat(r[0]) for r in rows]
    return min(times) if times else None


def _input_recorded(store: Store, security_id: str, session: date, issued_at: datetime, price: Decimal | None) -> datetime | None:
    """When the anchor input the forecast used was first held. The version current at issue counts when its close is the
    forecast's anchor price (or no price is given); a forecast matching only a later revision used an input recorded after
    its issue; a price matching no stored version cannot be shown to have been held (None)."""
    rows = store.conn.execute("SELECT version, close, recorded_at FROM price_bars WHERE security_id=? AND session=? "
                              "ORDER BY version", (security_id, session.isoformat())).fetchall()
    vs = [(int(v), Decimal(str(c)) if c is not None else None, datetime.fromisoformat(r)) for v, c, r in rows]
    if not vs:
        return None
    at_issue = [x for x in vs if _aware(issued_at) and x[2] <= issued_at]
    cur = at_issue[-1] if at_issue else None
    if price is None:
        return cur[2] if cur else min(x[2] for x in vs)
    if cur is not None and cur[1] == price:
        return cur[2]
    later = [x[2] for x in vs if x[1] == price and (cur is None or x[0] > cur[0])]
    return min(later) if later else None


def chronology_for_forecast(store: Store, forecast_id: str, *, process_frozen_at: datetime | None, scored_at: datetime | None,
                            calendar, campaign_created_at: datetime | None = None,
                            artifact_fitted_at: datetime | None = None, artifact_in_frozen_schedule: bool = False) -> Chronology:
    """The chronology of a stored ``ForecastDistribution``: its store time, the anchor input it used (the bar version it
    names, see ``_input_recorded``), the target session under ``calendar`` (an ``EgxCalendar``) and the first-recorded
    target bar. No per-session open or close time is sourced, so the outcome is taken to begin when the target date
    begins (conservative: a prediction stored during its target session does not count) and the label matures at the
    calendar close plus its publication lag. Nothing is inferred when a record is missing: the field stays None and
    eligibility is withheld. Limits: no record links a forecast to a frozen process (callers supply the freeze), and the
    daily lane does not set ``target_session`` yet, so today's real forecasts are withheld."""
    fc = store.get(C.ForecastDistribution, forecast_id)
    if fc is None:
        raise KeyError(f"unknown forecast {forecast_id}")
    row = store.conn.execute("SELECT recorded_at FROM docs WHERE kind='ForecastDistribution' AND id=?", (forecast_id,)).fetchone()
    target = fc.target_session
    outcome_at = datetime.combine(target, time(0, 0), CAIRO) if target is not None else None
    matures_at = (datetime.combine(target, calendar.session_hours(target).close_local, CAIRO) + timedelta(minutes=calendar.publish_lag_minutes)
                  if target is not None else None)
    verified = None if target is None else (calendar.verification == "VERIFIED" and target not in calendar.uncertain
                                            and calendar.covered_from <= target <= calendar.covered_to
                                            and calendar.is_session(target))
    return Chronology(process_frozen_at=process_frozen_at, prediction_issued_at=fc.issued_at,
                      prediction_stored_at=datetime.fromisoformat(row[0]) if row else None,
                      inputs_recorded_by=_input_recorded(store, fc.security_id, fc.anchor_session, fc.issued_at, fc.anchor_price),
                      outcome_at=outcome_at,
                      outcome_observed_at=_first_recorded_bar(store, fc.security_id, target) if target else None,
                      matures_at=matures_at, scored_at=scored_at, campaign_created_at=campaign_created_at,
                      artifact_fitted_at=artifact_fitted_at, artifact_in_frozen_schedule=artifact_in_frozen_schedule,
                      outcome_session_verified=verified)


__all__ = ["CONTRACT_VERSION", "Chronology", "ForwardEligibility", "assess", "fill_session_allowed", "chronology_for_forecast",
           "issued_before_target"]
