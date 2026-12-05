"""Forward scorecard (``scorecard/1``): freeze a dated selection, then evaluate it as of a stated time.

A **selection** says, for one scorecard and one anchor session, which securities are held LONG, kept FLAT (cash) or
abstained on, by which model (id, config hash, engine version), against which baseline, under which round-trip cost
assumption, and from which input bar versions. It is an append-only record keyed by its slot
(``<scorecard>@<anchor>#r<revision>``): writing different content to an existing slot raises ``IdempotencyConflict``,
so a prior selection cannot be quietly rewritten. A correction is a new revision that names the one it supersedes and a
reason; the original stays stored and stays scoreable, and the correction is judged from its own issue time.

**Evaluation** as of a time ``as_of`` reads only rows recorded at or before ``as_of`` (the selection itself, and the
price-bar version current then), so replaying the same ``as_of`` after later data or revisions arrive gives the same
report. Entry is the close of the first session after the anchor and after the Cairo issue date
(``prospective.fill_session_allowed``); exit is ``horizon_sessions`` sessions later. Each entry is PENDING (not matured),
MATURED, ABSTAINED or UNAVAILABLE (matured but a needed bar is not held); only MATURED entries have returns, and
abstentions are never scored as zero. Each matured entry carries its ``forward-evidence/1`` eligibility.

Labelling: FIXTURE/DEMO selections are software verification only. A REAL selection is forward evidence only when it
has matured entries and every one of them is PROSPECTIVE. This module never evaluates history (historical evaluation is
a different workflow) and is not investment validation. Directions are LONG/FLAT/ABSTAIN: shorting stays out while
WORKER_RULES rule 7 is unamended. Costs are a caller-supplied, labelled scenario assumption, not a verified fee schedule.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, Mapping, Sequence, Union
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.research import prospective as PR

CONTRACT_VERSION = "scorecard/1"
CAIRO = ZoneInfo("Africa/Cairo")
Direction = Literal["LONG", "FLAT", "ABSTAIN"]
Status = Literal["PENDING", "MATURED", "ABSTAINED", "UNAVAILABLE"]
DirectionSpec = Union[str, tuple[str, str]]          # "LONG" | "FLAT" | ("ABSTAIN", reason)
BPS = Decimal("10000")
LIMITATIONS = (
    "daily close-to-close at the next eligible session; daily OHLCV cannot prove intraday fills",
    "price return only; distributions are not included",
    "no volume participation, lot, tick or suspension model is applied in this scorecard",
)


def _aware(name: str, v: datetime | None) -> datetime | None:
    if v is not None and (v.tzinfo is None or v.utcoffset() is None):
        raise ValueError(f"{name} must be timezone-aware")
    return v


class CostAssumption(C.Record):
    """Round-trip cost applied to each LONG entry. ``basis`` says what the number is (e.g. a scenario assumption); an
    Engine Settings profile can be referenced by id and version."""
    round_trip_bps: Decimal
    basis: str
    profile_id: str | None = None
    profile_version: str | None = None

    @model_validator(mode="after")
    def _v(self) -> "CostAssumption":
        if self.round_trip_bps < 0:
            raise ValueError("round_trip_bps must be >= 0")
        if not self.basis.strip():
            raise ValueError("a cost assumption needs a stated basis")
        return self


class SelectionEntry(C.Record):
    security_id: str
    direction: Direction
    abstain_reason: str | None = None
    input_bar_version: int | None = None       # anchor bar version current at issue
    input_recorded_at: datetime | None = None  # when this system first held that version

    @model_validator(mode="after")
    def _v(self) -> "SelectionEntry":
        if (self.direction == "ABSTAIN") != bool(self.abstain_reason):
            raise ValueError("an abstention needs a reason, and only an abstention has one")
        _aware("input_recorded_at", self.input_recorded_at)
        return self


class ScorecardSelection(C.Record):
    selection_id: str
    scorecard_id: str
    revision: int
    supersedes: str | None = None
    correction_reason: str | None = None
    origin: C.Origin
    process_frozen_at: datetime                # final strategy / decision-process freeze
    issued_at: datetime                        # when this selection was issued
    anchor_session: date
    horizon_sessions: int
    model_id: str
    model_config_hash: str
    engine_version: str
    baseline_model_id: str
    cost: CostAssumption
    entries: tuple[SelectionEntry, ...]
    baseline_entries: tuple[SelectionEntry, ...]
    contract_version: str = CONTRACT_VERSION

    @field_validator("process_frozen_at", "issued_at")
    @classmethod
    def _tz(cls, v: datetime, info) -> datetime:
        return _aware(info.field_name, v)

    @model_validator(mode="after")
    def _v(self) -> "ScorecardSelection":
        if "@" in self.scorecard_id or "#" in self.scorecard_id or not self.scorecard_id.strip():
            raise ValueError("scorecard_id must be non-empty and contain neither '@' nor '#'")
        if self.selection_id != slot_id(self.scorecard_id, self.anchor_session, self.revision):
            raise ValueError("selection_id must equal its slot id <scorecard>@<anchor>#r<revision>")
        if self.horizon_sessions < 1:
            raise ValueError("horizon_sessions must be >= 1")
        if self.issued_at <= self.process_frozen_at:
            raise ValueError("a selection must be issued after the process freeze")
        if [e.security_id for e in self.entries] != [e.security_id for e in self.baseline_entries]:
            raise ValueError("the baseline must cover exactly the selection's securities")
        if (self.revision == 0) != (self.supersedes is None) or (self.supersedes is None) != (self.correction_reason is None):
            raise ValueError("a correction (revision > 0) must name the selection it supersedes and a reason")
        return self


def slot_id(scorecard_id: str, anchor_session: date, revision: int) -> str:
    return f"{scorecard_id}@{anchor_session.isoformat()}#r{revision}"


BarRow = tuple[int, "Decimal | None", datetime, str, str]   # version, close, recorded_at, origin, verification


def _bar_versions(store: Store, security_id: str, session: date) -> list[BarRow]:
    rows = store.conn.execute("SELECT version, close, recorded_at, origin, verification FROM price_bars "
                              "WHERE security_id=? AND session=? ORDER BY version",
                              (security_id, session.isoformat())).fetchall()
    return [(int(v), Decimal(str(c)) if c is not None else None, datetime.fromisoformat(r), o, vf)
            for v, c, r, o, vf in rows]


def _version(store: Store, security_id: str, session: date, version: int | None) -> BarRow | None:
    return next((x for x in _bar_versions(store, security_id, session) if x[0] == version), None)


def _held(store: Store, security_id: str, session: date, at: datetime) -> BarRow | None:
    """The bar version current at ``at`` (instants compared, not ISO text), or None if none was recorded by then."""
    vs = [x for x in _bar_versions(store, security_id, session) if x[2] <= at]
    return vs[-1] if vs else None


def _first_recorded(store: Store, security_id: str, session: date, at: datetime) -> datetime | None:
    vs = [x[2] for x in _bar_versions(store, security_id, session) if x[2] <= at]
    return min(vs) if vs else None


def _entry(store: Store, sec: str, spec: DirectionSpec, anchor: date, issued_at: datetime) -> SelectionEntry:
    if isinstance(spec, tuple):
        d, reason = spec
        if d != "ABSTAIN":
            raise ValueError(f"{sec}: only an abstention takes a reason")
        return SelectionEntry(security_id=sec, direction="ABSTAIN", abstain_reason=reason)
    if spec not in ("LONG", "FLAT"):
        raise ValueError(f"{sec}: direction {spec!r} is not LONG, FLAT or (ABSTAIN, reason)")
    held = _held(store, sec, anchor, issued_at)
    if held is None:
        raise ValueError(f"NO_INPUT_HELD: {sec} has no {anchor} bar recorded by the issue time; abstain explicitly")
    return SelectionEntry(security_id=sec, direction=spec, input_bar_version=held[0], input_recorded_at=held[2])


def freeze_selection(store: Store, *, scorecard_id: str, process_frozen_at: datetime, issued_at: datetime,
                     origin: C.Origin, anchor_session: date, horizon_sessions: int, model_id: str,
                     model_config_hash: str, engine_version: str, baseline_model_id: str, cost: CostAssumption,
                     directions: Mapping[str, DirectionSpec], baseline_directions: Mapping[str, DirectionSpec],
                     supersedes: str | None = None, correction_reason: str | None = None) -> ScorecardSelection:
    """Build and append a selection. Identical re-freezes are no-ops; different content for an existing slot raises
    ``IdempotencyConflict``. Inputs are the anchor bar versions current at ``issued_at``."""
    _aware("issued_at", issued_at)
    _aware("process_frozen_at", process_frozen_at)
    if sorted(directions) != sorted(baseline_directions):
        raise ValueError("the baseline must cover exactly the selection's securities")
    revision = 0
    if supersedes is not None:
        prior = store.get(ScorecardSelection, supersedes)
        if prior is None:
            raise KeyError(f"unknown selection {supersedes}")
        if (prior.scorecard_id, prior.anchor_session) != (scorecard_id, anchor_session):
            raise ValueError("a correction must keep the scorecard and anchor session of the selection it supersedes")
        if not correction_reason:
            raise ValueError("a correction needs a reason")
        if issued_at <= prior.issued_at:
            raise ValueError("a correction must be issued after the selection it supersedes")
        latest = selection_history(store, scorecard_id, anchor_session)[-1]
        revision = prior.revision + 1
    elif correction_reason is not None:
        raise ValueError("a correction reason needs the selection it supersedes")
    secs = sorted(directions)
    sel = ScorecardSelection(
        selection_id=slot_id(scorecard_id, anchor_session, revision), scorecard_id=scorecard_id, revision=revision,
        supersedes=supersedes, correction_reason=correction_reason, origin=origin, process_frozen_at=process_frozen_at,
        issued_at=issued_at, anchor_session=anchor_session, horizon_sessions=horizon_sessions, model_id=model_id,
        model_config_hash=model_config_hash, engine_version=engine_version, baseline_model_id=baseline_model_id,
        cost=cost, entries=tuple(_entry(store, s, directions[s], anchor_session, issued_at) for s in secs),
        baseline_entries=tuple(_entry(store, s, baseline_directions[s], anchor_session, issued_at) for s in secs))
    if supersedes is not None and latest.selection_id != supersedes:
        if store.get(ScorecardSelection, sel.selection_id) == sel:
            return sel                                     # identical re-freeze of an existing correction: no-op
        raise ValueError(f"STALE_CORRECTION: {supersedes} is already superseded; the latest revision is "
                         f"{latest.selection_id}")
    with store.tx():
        store.put(sel, id_field="selection_id")
    return sel


def selection_history(store: Store, scorecard_id: str, anchor_session: date) -> list[ScorecardSelection]:
    """Every stored revision for one slot, oldest first."""
    out = [s for s in store.query(ScorecardSelection, as_of=anchor_session) if s.scorecard_id == scorecard_id]
    return sorted(out, key=lambda s: s.revision)


@dataclass(frozen=True)
class EntryOutcome:
    security_id: str
    direction: Direction
    status: Status
    reason: str | None
    entry_bar_version: int | None
    exit_bar_version: int | None
    gross_return: Decimal | None
    net_return: Decimal | None
    forward_status: str | None
    forward_reasons: tuple[str, ...]
    forward_version: str | None
    bar_origins: tuple[str, ...] = ()          # origins of the anchor/entry/exit bar versions used
    bars_verified: bool = False                # every bar used is VERIFIED


@dataclass(frozen=True)
class ScorecardReport:
    contract_version: str
    selection_id: str
    origin: str
    as_of: datetime
    entry_session: date
    exit_session: date
    matures_at: datetime
    counts: dict[str, int]
    entries: tuple[EntryOutcome, ...]
    baseline_entries: tuple[EntryOutcome, ...]
    mean_net_return: Decimal | None            # over MATURED selection entries
    baseline_mean_net_return: Decimal | None   # baseline over the same matured slots
    evidence_class: str        # SOFTWARE_VERIFICATION_ONLY | FORWARD_PENDING | FORWARD_WITHHELD | FORWARD_PROSPECTIVE
    evidence_reasons: tuple[str, ...]
    superseded_by: str | None  # a later revision of this slot stored by as_of, if any
    historical_evaluation: str
    limitations: tuple[str, ...]


def _entry_session(cal, anchor: date, issued_at: datetime) -> date:
    s = cal.next_session(anchor)
    while not PR.fill_session_allowed(issued_at, anchor, s)[0]:
        s = cal.next_session(s)
    return s


def _score(store: Store, sel: ScorecardSelection, e: SelectionEntry, *, as_of: datetime, stored_at: datetime,
           entry_s: date, exit_s: date, matures_at: datetime, verified: bool | None) -> EntryOutcome:
    entry = exit_ = None

    def out(status: Status, reason: str | None = None, ev=None, xv=None, g=None, n=None, fw=None):
        used = [b for b in (_version(store, e.security_id, sel.anchor_session, e.input_bar_version), entry, exit_)
                if b is not None]
        # FLAT (cash) has a zero return, but its forward status rests on the exit-bar observation, so it counts too
        return EntryOutcome(e.security_id, e.direction, status, reason, ev, xv, g, n,
                            fw.status if fw else None, fw.reasons if fw else (), fw.version if fw else None,
                            tuple(sorted({b[3] for b in used})),
                            bool(used) and all(b[4] == C.Verification.VERIFIED.value for b in used))

    if e.direction == "ABSTAIN":
        return out("ABSTAINED", e.abstain_reason)
    if as_of < matures_at:
        return out("PENDING", f"matures at {matures_at.isoformat()}")
    entry = _held(store, e.security_id, entry_s, as_of)
    exit_ = _held(store, e.security_id, exit_s, as_of)
    fw = PR.assess(PR.Chronology(
        process_frozen_at=sel.process_frozen_at, prediction_issued_at=sel.issued_at, prediction_stored_at=stored_at,
        inputs_recorded_by=e.input_recorded_at, outcome_at=datetime.combine(entry_s, time(0, 0), CAIRO),
        outcome_observed_at=_first_recorded(store, e.security_id, exit_s, as_of), matures_at=matures_at,
        scored_at=as_of, outcome_session_verified=verified))
    if e.direction == "FLAT":
        return out("MATURED", None, entry[0] if entry else None, exit_[0] if exit_ else None, Decimal(0), Decimal(0), fw)
    missing = [str(s) for s, b in ((entry_s, entry), (exit_s, exit_)) if b is None or b[1] is None]
    if missing:
        return out("UNAVAILABLE", "no usable close held by as_of for " + ", ".join(missing),
                   entry[0] if entry else None, exit_[0] if exit_ else None)
    for s, b in ((entry_s, entry), (exit_s, exit_)):
        if b[1] <= 0:      # put_bars quarantines these; kept so no other writer can score a -100% fill
            return out("UNAVAILABLE", f"non-positive close on {s}", entry[0], exit_[0])
    gross = exit_[1] / entry[1] - 1
    return out("MATURED", None, entry[0], exit_[0], gross, gross - sel.cost.round_trip_bps / BPS, fw)


def _mean(xs: Sequence[Decimal]) -> Decimal | None:
    return sum(xs, Decimal(0)) / len(xs) if xs else None


def evaluate(store: Store, selection_id: str, *, as_of: datetime, calendar) -> ScorecardReport:
    """Score a stored selection using only what was recorded by ``as_of`` (an ``EgxCalendar`` defines sessions)."""
    _aware("as_of", as_of)
    sel = store.get(ScorecardSelection, selection_id)
    if sel is None:
        raise KeyError(f"unknown selection {selection_id}")
    row = store.conn.execute("SELECT recorded_at FROM docs WHERE kind='ScorecardSelection' AND id=?",
                             (selection_id,)).fetchone()
    stored_at = datetime.fromisoformat(row[0])
    if stored_at > as_of:
        raise ValueError(f"NOT_YET_STORED: {selection_id} was stored at {stored_at.isoformat()}, after as_of")
    # a selection counts from the later of its issue and storage times: a backdated issue time gains no earlier fill
    entry_s = _entry_session(calendar, sel.anchor_session, max(sel.issued_at, stored_at))
    exit_s = entry_s
    for _ in range(sel.horizon_sessions):
        exit_s = calendar.next_session(exit_s)
    matures_at = datetime.combine(exit_s, calendar.session_hours(exit_s).close_local, CAIRO) + timedelta(minutes=calendar.publish_lag_minutes)
    verified = (calendar.verification == "VERIFIED" and all(
        calendar.covers(s) and calendar.is_session(s) and s not in calendar.uncertain for s in (entry_s, exit_s)))
    kw = dict(as_of=as_of, stored_at=stored_at, entry_s=entry_s, exit_s=exit_s, matures_at=matures_at, verified=verified)
    ents = tuple(_score(store, sel, e, **kw) for e in sel.entries)
    base = tuple(_score(store, sel, e, **kw) for e in sel.baseline_entries)
    matured = {e.security_id for e in ents if e.status == "MATURED"}
    counts = {k: sum(1 for e in ents if e.status == k) for k in ("PENDING", "MATURED", "ABSTAINED", "UNAVAILABLE")}
    base_on_slots = [b for b in base if b.security_id in matured]
    baseline_mean = (_mean([b.net_return for b in base_on_slots])
                     if base_on_slots and all(b.status == "MATURED" for b in base_on_slots) else None)
    synthetic = {C.Origin.FIXTURE.value, C.Origin.DEMO.value}
    used = [x for x in ents + base if x.status != "ABSTAINED"]
    why: list[str] = []
    if sel.origin.value in synthetic or any(set(x.bar_origins) & synthetic for x in used):
        evidence = "SOFTWARE_VERIFICATION_ONLY"
        why.append("the selection or a price bar it uses is FIXTURE/DEMO")
    elif not matured and not any(x.status == "UNAVAILABLE" for x in ents):
        evidence = "FORWARD_PENDING"
        if as_of >= matures_at:
            why.append("nothing scoreable: every entry abstained")
    else:
        if sel.origin != C.Origin.REAL:
            why.append(f"selection origin {sel.origin.value} is not REAL")
        if any(x.status == "UNAVAILABLE" for x in used):
            why.append("UNAVAILABLE entries or baseline slots: a mean over the survivors could overstate")
        if any(x.status == "MATURED" and x.forward_status != "PROSPECTIVE" for x in used):
            why.append("a matured entry or baseline slot is not PROSPECTIVE under forward-evidence/1")
        if any(x.status == "MATURED" and not x.bars_verified for x in used):
            why.append("a price bar used is not VERIFIED")
        evidence = "FORWARD_WITHHELD" if why else "FORWARD_PROSPECTIVE"
    later = [s for s in selection_history(store, sel.scorecard_id, sel.anchor_session)
             if s.supersedes == selection_id]
    superseded_by = None
    if later:
        r = store.conn.execute("SELECT recorded_at FROM docs WHERE kind='ScorecardSelection' AND id=?",
                               (later[0].selection_id,)).fetchone()
        if datetime.fromisoformat(r[0]) <= as_of:
            superseded_by = later[0].selection_id
    prov = calendar.provisional_reasons(entry_s, exit_s)
    limitations = LIMITATIONS + (f"cost: {sel.cost.round_trip_bps} bps round trip ({sel.cost.basis})",) + tuple(
        f"PROVISIONAL session count: {p}" for p in prov)
    return ScorecardReport(
        contract_version=CONTRACT_VERSION, selection_id=selection_id, origin=sel.origin.value, as_of=as_of,
        entry_session=entry_s, exit_session=exit_s, matures_at=matures_at, counts=counts, entries=ents,
        baseline_entries=base, mean_net_return=_mean([e.net_return for e in ents if e.status == "MATURED"]),
        baseline_mean_net_return=baseline_mean, evidence_class=evidence, evidence_reasons=tuple(why),
        superseded_by=superseded_by,
        historical_evaluation="NOT_APPLICABLE: a forward scorecard scores frozen selections forward; it does not "
                              "evaluate history",
        limitations=limitations)


def cost_from_fee_profile(
    profile_id: str | None = None,
    *,
    store: Store | None = None,
    reference_notional_egp: Decimal = Decimal("10000"),
    on_date: date | None = None,
    rulebook: object | None = None,
    ctx: object | None = None,
    basis: str | None = None,
) -> CostAssumption:
    """Turn an Engine Settings ``FeeProfile`` into a ``CostAssumption`` at ``reference_notional_egp``.

    Uses ``execution.fees.cost_model`` and ``execution.fees.round_trip`` directly so flat, scenario, and verified
    rule-schedule profiles keep their exact terms and ``execution.definition.cost_identity`` hash (no invented zeros).
    """
    from egxlab.execution import fees as F
    from egxlab.execution.definition import cost_identity
    from egxlab.execution.rules import RuleBook

    if not isinstance(reference_notional_egp, Decimal) or not reference_notional_egp.is_finite() or reference_notional_egp <= 0:
        raise ValueError("reference_notional_egp must be a finite positive Decimal")
    prof = F.get_profile(profile_id, store=store)
    rb = rulebook if rulebook is not None else RuleBook([])
    model = F.cost_model(prof, rb, store=store)
    day = on_date if on_date is not None else date.today()
    fees, notional = F.round_trip(model, reference_notional_egp, Decimal("1"), day, ctx)
    if not notional.is_finite() or notional <= 0:
        raise ValueError(f"invalid round-trip notional {notional!r} for profile {prof.profile_id}")
    round_trip_bps = (fees / notional) * BPS
    identity = cost_identity(prof.profile_id, store=store)
    sha16 = identity.split("@", 1)[1]
    prof_ver = f"{prof.version}@{sha16}" if prof.version is not None else sha16
    label = basis if basis is not None else f"{prof.status}: {prof.label} ({identity}; {reference_notional_egp} EGP reference notional)"
    return CostAssumption(round_trip_bps=round_trip_bps, basis=label, profile_id=prof.profile_id, profile_version=prof_ver)


def list_scorecards(store: Store, *, scorecard_id: str | None = None) -> list[ScorecardSelection]:
    """Every stored ``ScorecardSelection``, optionally filtered by ``scorecard_id``, newest session and issue first."""
    rows = store.query(ScorecardSelection)
    if scorecard_id is not None:
        rows = [s for s in rows if s.scorecard_id == scorecard_id]
    return sorted(rows, key=lambda s: (s.anchor_session, s.issued_at, s.scorecard_id, s.revision), reverse=True)


__all__ = ["CONTRACT_VERSION", "CostAssumption", "SelectionEntry", "ScorecardSelection", "EntryOutcome",
           "ScorecardReport", "freeze_selection", "selection_history", "list_scorecards", "evaluate", "slot_id",
           "cost_from_fee_profile"]
