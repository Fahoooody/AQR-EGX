"""Extracted numbers stay candidates until a review says otherwise, and the export obeys that boundary.

Three properties hold this slice together.

* **A candidate is never a fact.** ``FactCandidate`` rows are immutable evidence about what a document
  *said*; the decision is a separate append-only ``FactReview`` row. A correction adds a review, it does not
  edit the number, so the same candidate can be CANDIDATE at one instant and CONFIRMED at a later one, and an
  as-of view reports what was true then rather than what is known now.
* **Confirmation can be automatic, but never cheap.** An arithmetic footing or an independent second engine
  may confirm a value, and each refusal names the reason. "Every number needs a human forever" is not a
  policy anyone can operate, so the automatic paths exist — they just cannot be satisfied by agreement with
  nothing.
* **The quantitative export is the policy gate.** Only a fact confirmed *as of that instant* is exported.
  Candidates stay visible in the review view, in every state, because a hidden candidate is a silent gap.

Attribution comes from the printed row label, matched after the same Arabic letter folding the security
master and the event tags use. A number whose label maps to no known metric is reported as unmapped with its
line — counted, visible, and not turned into a financial fact by wishful thinking.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.newsdoc import numbers as N
from egxlab.newsdoc import records
from egxlab.newsdoc.events import fold
from egxlab.newsdoc.records import FactCandidate, FactReview, FactStatus, ReportScope, usable_from

POLICY_VERSION = "newsdoc.facts/1"
UNMAPPED = "UNMAPPED"
LABEL_MAX = 90

# The confirmation this system may reach without a human. Both are agreements between independent readings,
# so neither can be satisfied by restating the same number twice.
AUTO_CONFIRM_METHODS = frozenset({"ARITHMETIC_IDENTITY", "SECOND_ENGINE_AGREEMENT"})
REVIEW_METHODS = frozenset({"OWNER_TYPED", "HUMAN_REVIEW", "AUTO_RULE", "SECOND_ENGINE_AGREEMENT",
                            "ARITHMETIC_IDENTITY"})


class FactPolicyError(ValueError):
    """A confirmation this system is not allowed to make. Refusals raise; they never quietly downgrade."""


# Patterns are matched against ``fold``ed text, so they are written with the folded letter forms
# (ا for أ/إ/آ, ه for ة, ي for ى). A lone hamza (ء) survives folding, so the capital row lists both spellings.
_METRICS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"ربح[ييه]*\s*(?:ال)?سهم|العائد\s*للسهم|نصيب\s*السهم|earnings\s*per\s*share|\beps\b", re.I),
     "earnings_per_share"),
    (re.compile(r"توزيع[يه]?\s*(نقدي|الكوبون)|الكوبون|ارباح\s*نقدي|dividend\s*per\s*share|\bdps\b|"
                r"distribution\s*per\s*share", re.I), "dividend_per_share"),
    (re.compile(r"صافي\s*(?:ال)?ربح|صافي\s*(?:ال)?خساره|اجمالي\s*الربح|ربح\s*الفتره|net\s*(?:profit|loss)|"
                r"profit\s*for\s*the\s*period", re.I), "net_profit_or_loss"),
    (re.compile(r"يرادات|revenue|turnover", re.I), "revenue"),
    (re.compile(r"ر[ء]?س\s*المال|راس\s*المال|paid[-\s]?up\s*capital|share\s*capital|capital\s*increase", re.I),
     "paid_up_capital"),
    (re.compile(r"حقوق\s*(المساهمين|الملكيه|المسهمين)|equity|shareholder", re.I), "total_equity"),
    (re.compile(r"اجمالي\s*الاصول|total\s*assets|اجمالي\s*الموجودات", re.I), "total_assets"),
    (re.compile(r"عدد\s*الاسهم|الاسهم\s*المتداوله|shares?\s*outstanding|number\s*of\s*shares", re.I),
     "shares_outstanding"),
)

_WS = re.compile(r"\s+")


def metric_for(label: str) -> str:
    """The metric a printed row label names, or ``UNMAPPED``. Never a guess about what was meant."""
    text = fold(label or "")
    if not text:
        return UNMAPPED
    for rx, metric in _METRICS:
        if rx.search(text):
            return metric
    return UNMAPPED


def _slim(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def _line_at(text: str, start: int) -> str:
    lo = text.rfind("\n", 0, start) + 1
    hi = text.find("\n", start)
    return text[lo:len(text) if hi < 0 else hi]


def _row_label(line: str, raw: str) -> str | None:
    """The printed label beside the figure — the line with the number itself removed."""
    without = line.replace(raw, " ", 1) if raw in line else line
    label = _slim(re.sub(r"[|;\t]+", " ", without))
    return (label[:LABEL_MAX] or None) if label else None


def _period_and_scope(line: str, text: str) -> tuple[str | None, ReportScope, str]:
    """Bind period and scope from the row when the row states them, otherwise from the document.

    Where each one came from is returned in words, because a document-wide "consolidated" heading binding a
    row that says "non-consolidated" would misstate the scope of a number while passing every arithmetic
    check — and a reader has to be able to tell the two cases apart afterwards.
    """
    period = N.detect_period(line)[0]
    period_from = "line"
    if period is None:
        period = N.detect_period(text)[0]
        period_from = "document"
    scope = N.detect_scope(line)
    scope_from = "line"
    if scope is ReportScope.UNKNOWN:
        doc_scope = N.detect_scope(text)
        if doc_scope is not ReportScope.UNKNOWN:
            scope, scope_from = doc_scope, "document"
    if period is None:
        period_from = "nowhere"
    if scope is ReportScope.UNKNOWN:
        scope_from = "nowhere"
    return period, scope, f"period from the {period_from}, scope from the {scope_from}"


@dataclass(frozen=True)
class TableCell:
    """One cell as a table structure reports it. The labels come from the parser, not from a guess."""

    row_label: str
    column_label: str | None
    raw: str
    page: int | None = None
    bbox: str | None = None


@dataclass(frozen=True)
class ProposalResult:
    candidates: tuple[FactCandidate, ...]
    unreadable: tuple[tuple[str, str], ...]      # (raw as printed, why it had no value)
    unmapped: tuple[tuple[str, str], ...]       # (raw as printed, the line it sits on)
    conflicts: tuple[tuple[str, ...], ...]       # fact ids sharing an anchor and metric with different values
    scanned: int
    reason: str


@dataclass(frozen=True)
class FactView:
    candidate: FactCandidate
    status: FactStatus
    review: FactReview | None

    @property
    def value(self) -> Decimal:
        """The value the review left in force: a corrected value replaces the reading, it never edits it."""
        if self.review is not None and self.review.corrected_value is not None:
            return self.review.corrected_value
        return self.candidate.value


def _anchor_cell(row: str | None, col: str | None) -> str:
    return f"cell:row={_slim(row or '')}|col={_slim(col or '')}"


def _read(raw: str, context: str) -> N.NumberReading:
    """Re-read the token with its own line as context, so the unit cue nearest the figure wins."""
    return N.parse_number(raw, context=context)


def propose(store: Store, *, observation_id: str, text: str, available_at: datetime, recorded_at: datetime,
            doc_key: str | None = None, page: int | None = None, security_id: str | None = None,
            origin: C.Origin = C.Origin.FIXTURE, cells: tuple[TableCell, ...] | None = None,
            max_numbers: int | None = None, extraction_method: str = "native_text_line",
            method_prefix: str | None = None) -> ProposalResult:
    """Read one document's numbers into candidates. Idempotent: the same reading gives the same ids.

    Text intake proposes only figures whose printed row label maps to a known metric; the rest are returned
    as ``unmapped`` with their line, so the count is on the record instead of quietly lost. Cell intake
    proposes every cell it is handed, because there the caller — not this module — asserted what the row is.

    The write clock is taken here, from :func:`records.write_clock`, at one instant for the whole run: an
    extractor re-run over an old page declares the old ``recorded_at`` and is right to, but a view at an
    earlier instant must not gain rows this system had not yet written, so the reads bound on the later of the
    two (``review_view``). A caller cannot supply that instant — it is a fact about us, not about the page —
    and the declared clock stays in the row alongside it, because the two answers are different facts and
    neither overwrites the other.
    """
    persisted = records.write_clock()
    items: list[tuple[str, str | None, str | None, int | None, str, str, str]] = []
    readings = N.first_numbers(text, limit=None) if text else []
    unmapped: list[tuple[str, str]] = []
    if cells is None:
        for r in readings:
            lo, hi = r.span or (0, 0)
            line = _line_at(text, lo)
            raw = r.raw
            label = _row_label(line, raw)
            metric = metric_for(label or line)
            if metric == UNMAPPED:
                unmapped.append((raw, _slim(line)[:LABEL_MAX]))
                continue
            items.append((raw, label, None, page, line, metric, f"char:{lo}-{hi}"))
        scanned, kind = len(readings), "text"
    else:
        for cell in cells:
            context = _slim(f"{cell.row_label} {cell.column_label or ''}")
            anchor = f"bbox:{cell.bbox}" if cell.bbox else _anchor_cell(cell.row_label, cell.column_label)
            items.append((cell.raw, cell.row_label, cell.column_label,
                          cell.page if cell.page is not None else page, context,
                          metric_for(cell.row_label), anchor))
        scanned, kind = len(cells), "table cells"
    if max_numbers is not None and len(items) > max_numbers:
        dropped = len(items) - max_numbers
        items = items[:max_numbers]
    else:
        dropped = 0

    candidates: list[FactCandidate] = []
    unreadable: list[tuple[str, str]] = []
    method_label = extraction_method if cells is None or extraction_method != "native_text_line" else "table_cell"
    for raw, row_label, column_label, item_page, context, metric, anchor in items:
        reading = _read(raw, context)
        if reading.value is None:
            unreadable.append((raw, reading.note or "no numeric value"))
            continue
        period, scope, bound = _period_and_scope(context, text)
        detail = (f"{POLICY_VERSION}; {kind}; {bound}; digit script "
                  f"{reading.digit_script.value}; raw kept as printed"
                  + (f"; {method_prefix}" if method_prefix else ""))
        cand = FactCandidate(
            fact_id=FactCandidate.make_id(observation_id=observation_id, metric=metric, period=period,
                                          scope=scope, page=item_page, anchor=anchor, value=reading.value),
            origin=origin, observation_id=observation_id, doc_key=doc_key, page=item_page, anchor=anchor,
            row_label=row_label, column_label=column_label, security_id=security_id, metric=metric,
            value=reading.value, unit=reading.unit, currency=reading.currency, period=period, scope=scope,
            sign=reading.sign, digit_script=reading.digit_script, raw_text=raw,
            extraction_method=method_label, method_detail=detail,
            available_at=available_at, recorded_at=recorded_at, persisted_at=persisted)
        candidates.append(records.put_clocked(store, cand, id_field="fact_id", as_of=available_at.date()))

    conflicts = _conflicts(store, observation_id)
    reason = (f"{scanned} numeric token(s) scanned from {kind}, {len(candidates)} candidate(s) recorded, "
              f"{len(unmapped)} left unmapped with their line shown, {len(unreadable)} had no readable value, "
              f"{len(conflicts)} anchor(s) carry more than one reading"
              + (f"; {dropped} truncated by max_numbers={max_numbers}" if dropped else ""))
    return ProposalResult(tuple(candidates), tuple(unreadable), tuple(unmapped), conflicts, scanned, reason)


def _conflicts(store: Store, observation_id: str) -> tuple[tuple[str, ...], ...]:
    """Fact ids sharing one anchor and metric but disagreeing on the value — reported, never resolved here."""
    groups: dict[tuple[str, str], set[Decimal]] = {}
    ids: dict[tuple[str, str], list[str]] = {}
    for cand in store.query(FactCandidate, where="json_extract(payload,'$.observation_id') = ?",
                           params=(observation_id,)):
        key = (cand.anchor or "", cand.metric)
        groups.setdefault(key, set()).add(cand.value)
        ids.setdefault(key, []).append(cand.fact_id)
    return tuple(tuple(sorted(ids[key])) for key, values in groups.items() if len(values) > 1)


# ------------------------------------------------------------------ state and review
def reviews_for(store: Store, fact_id: str) -> tuple[FactReview, ...]:
    rows = store.query(FactReview, where="json_extract(payload,'$.fact_id') = ?", params=(fact_id,))
    return tuple(sorted(rows, key=lambda r: (r.at, r.review_id)))


def state_of(store: Store, fact_id: str, *, as_of: datetime) -> tuple[FactStatus, FactReview | None]:
    """What this system thought of the candidate at ``as_of``. No review yet means CANDIDATE.

    A decision written after the instant is not a decision that had been made, whatever date the reviewer
    declared, so the row's own write clock bounds it — the same rule ``review_view`` applies to candidates.
    """
    latest = None
    for r in reviews_for(store, fact_id):
        if usable_from(r.at, r.persisted_at) <= as_of and (latest is None or (r.at, r.review_id) >= (latest.at,
                                                                                                     latest.review_id)):
            latest = r
    return (latest.decision if latest else FactStatus.CANDIDATE), latest


def _candidate(store: Store, fact_id: str) -> FactCandidate:
    rows = store.query(FactCandidate, where="json_extract(payload,'$.fact_id') = ?", params=(fact_id,))
    if not rows:
        raise FactPolicyError(f"{fact_id} is not a recorded candidate; a review cannot invent a fact to review")
    return rows[0]


def review(store: Store, *, fact_id: str, decision: FactStatus, method: str, by: str, at: datetime,
           corrected_value: Decimal | None = None, note: str | None = None) -> FactReview:
    """Append one review decision. The candidate row is never touched.

    The write clock is stamped here, from :func:`records.write_clock`, and kept separate from ``at`` rather than
    folded into it: a decision re-entered late about an earlier review keeps the earlier date as the fact it
    records, and the write clock is what bounds a view of the instant before it landed. A caller cannot supply
    that instant — ``at`` is the decision's own date, and letting a caller also state when we wrote it is the
    leak this closes (a backdated review arriving today would otherwise read as though it had been on the
    record for weeks).
    """
    cand = _candidate(store, fact_id)
    if method not in REVIEW_METHODS:
        raise FactPolicyError(f"unknown review method {method!r}")
    if decision is not FactStatus.CANDIDATE and cand.available_at > at:
        raise FactPolicyError(f"{fact_id} became available {cand.available_at.isoformat()}, after the review time "
                              f"{at.isoformat()}; a decision cannot predate the evidence it decides on")
    row = FactReview(review_id=FactReview.make_id(fact_id=fact_id, at=at, decision=decision, by=by),
                     fact_id=fact_id, decision=decision, method=method, by=by, at=at,
                     corrected_value=corrected_value, note=note, persisted_at=records.write_clock())
    return records.put_clocked(store, row, id_field="review_id", as_of=at.date())


def confirm_by_owner(store: Store, *, fact_id: str, by: str, at: datetime, typed_value: str | None = None,
                     note: str | None = None) -> FactReview:
    """A human types the value. Typed digits in either script are read the same way as printed ones.

    A typed figure that disagrees with the extraction is stored as ``corrected_value`` on the review, so both
    readings survive; a typed figure that cannot be read at all is refused rather than defaulted.
    """
    cand = _candidate(store, fact_id)
    corrected: Decimal | None = None
    basis = f"{POLICY_VERSION}; owner confirmed the extracted value as read"
    if typed_value is not None:
        reading = N.parse_number(typed_value)
        if reading.value is None:
            raise FactPolicyError(f"the typed value {typed_value!r} has no unambiguous numeric value "
                                  f"({reading.note}); nothing was confirmed")
        if reading.value != cand.value:
            corrected = reading.value
            basis = (f"{POLICY_VERSION}; owner typed {typed_value!r} -> {corrected}, which replaces the extracted "
                     f"{cand.value} without editing the candidate row")
    return review(store, fact_id=fact_id, decision=FactStatus.CONFIRMED, method="OWNER_TYPED", by=by, at=at,
                  corrected_value=corrected, note="; ".join(x for x in (basis, note) if x))


def reject(store: Store, *, fact_id: str, by: str, at: datetime, note: str) -> FactReview:
    if not (note or "").strip():
        raise FactPolicyError("a rejection needs a reason on the record")
    return review(store, fact_id=fact_id, decision=FactStatus.REJECTED, method="HUMAN_REVIEW", by=by, at=at,
                  note=f"{POLICY_VERSION}; {note}")


def quarantine(store: Store, *, fact_id: str, by: str, at: datetime, note: str) -> FactReview:
    if not (note or "").strip():
        raise FactPolicyError("a quarantine needs a reason on the record")
    return review(store, fact_id=fact_id, decision=FactStatus.QUARANTINED, method="HUMAN_REVIEW", by=by, at=at,
                  note=f"{POLICY_VERSION}; {note}")


def confirm_by_identity(store: Store, *, total_fact_id: str, component_fact_ids: tuple[str, ...], by: str,
                        at: datetime) -> FactReview:
    """Confirm a printed total because already-confirmed components add up to it exactly.

    Exact ``Decimal`` equality, no tolerance: a footing that only approximately closes is a reading that
    disagrees, and confirming it would launder the disagreement into a fact.
    """
    if not component_fact_ids:
        raise FactPolicyError("an arithmetic identity needs components; nothing was confirmed")
    total = _candidate(store, total_fact_id)
    status, _r = state_of(store, total_fact_id, as_of=at)
    if status is FactStatus.CONFIRMED:
        raise FactPolicyError(f"{total_fact_id} is already confirmed at {at.isoformat()}; nothing was re-confirmed")
    parts: list[Decimal] = []
    for cid in component_fact_ids:
        cand = _candidate(store, cid)
        cstatus, creview = state_of(store, cid, as_of=at)
        if cstatus is not FactStatus.CONFIRMED:
            raise FactPolicyError(f"component {cid} is {cstatus.value} at {at.isoformat()}; an identity may only "
                                  "rest on components already confirmed, not on other unverified readings")
        if cand.period != total.period:
            raise FactPolicyError(f"component {cid} carries period {cand.period!r} while the total carries "
                                  f"{total.period!r}; a footing across two periods proves nothing")
        parts.append(creview.corrected_value if creview and creview.corrected_value is not None else cand.value)
    summed = sum(parts, Decimal(0))
    if summed != total.value:
        raise FactPolicyError(f"components sum to {summed}, the printed total reads {total.value}; the row does not "
                              "foot, so the disagreement stays unresolved instead of being confirmed")
    return review(store, fact_id=total_fact_id, decision=FactStatus.CONFIRMED, method="ARITHMETIC_IDENTITY", by=by,
                  at=at, note=f"{POLICY_VERSION}; {len(parts)} confirmed component(s) sum exactly to {summed} "
                              f"({', '.join(sorted(component_fact_ids))})")


def confirm_by_second_engine(store: Store, *, fact_id: str, other_raw: str, other_method: str, by: str,
                             at: datetime) -> FactReview:
    """Confirm a value that an independent reading of the same cell reproduced exactly."""
    cand = _candidate(store, fact_id)
    other = N.parse_number(other_raw, context=cand.row_label or "")
    if other.value is None:
        raise FactPolicyError(f"the second reading {other_raw!r} has no value ({other.note}); nothing was confirmed")
    if other.value != cand.value:
        raise FactPolicyError(f"the second reading gives {other.value} where the first gave {cand.value}; "
                              "disagreement is not confirmation")
    if not (other_method or "").strip():
        raise FactPolicyError("the second engine must be named for its agreement to mean anything")
    return review(store, fact_id=fact_id, decision=FactStatus.CONFIRMED, method="SECOND_ENGINE_AGREEMENT", by=by,
                  at=at, note=f"{POLICY_VERSION}; {other_method} read {other_raw!r} -> {other.value}, the same value")


# ------------------------------------------------------------------ views
def review_view(store: Store, as_of: datetime, *, security_id: str | None = None) -> tuple[FactView, ...]:
    """Every candidate this system had written and made usable by ``as_of``, with the state it held then —
    including the unconfirmed ones. Both clocks are filtered, as ``library.eligible`` filters them
    (``library.py:575``): a candidate extracted after the cutoff is absent from an earlier view whatever
    its ``available_at`` claims, because the review state and the open count would otherwise be edited by
    a run that had not happened yet. ``usable_at`` is the write clock's side of that rule — an extraction
    re-run today over an old page is absent from yesterday's counts, not merely from yesterday's facts."""
    out = []
    for cand in store.query(FactCandidate, security_id=security_id):
        if cand.available_at > as_of or cand.usable_at > as_of:
            continue
        status, row = state_of(store, cand.fact_id, as_of=as_of)
        out.append(FactView(cand, status, row))
    return tuple(sorted(out, key=lambda v: (v.candidate.available_at, v.candidate.fact_id)))


def confirmed(store: Store, as_of: datetime, *, security_id: str | None = None) -> tuple[FactView, ...]:
    return tuple(v for v in review_view(store, as_of, security_id=security_id)
                 if v.status is FactStatus.CONFIRMED)


def export_rows(store: Store, as_of: datetime, *, security_id: str | None = None) -> list[dict]:
    """The quantitative feed: confirmed facts only, each carrying the review that put it in force.

    Candidates, rejections and quarantines are absent here and visible in ``review_view``. A fact confirmed
    after ``as_of`` does not appear, and one rejected after ``as_of`` still appears where it was confirmed —
    the export is what this system knew, not what it knows now.
    """
    rows = []
    for view in confirmed(store, as_of, security_id=security_id):
        cand, row = view.candidate, view.review
        rows.append({
            "fact_id": cand.fact_id, "security_id": cand.security_id, "metric": cand.metric,
            "value": str(view.value), "candidate_value": str(cand.value), "unit": cand.unit,
            "currency": cand.currency, "period": cand.period, "scope": cand.scope.value,
            "sign": cand.sign, "digit_script": cand.digit_script.value, "raw_text": cand.raw_text,
            "observation_id": cand.observation_id, "doc_key": cand.doc_key, "page": cand.page,
            "anchor": cand.anchor, "row_label": cand.row_label, "column_label": cand.column_label,
            "extraction_method": cand.extraction_method, "available_at": cand.available_at.isoformat(),
            "confirmed_at": row.at.isoformat(), "confirmed_by": row.by, "confirmation_method": row.method,
            "policy": POLICY_VERSION})
    return sorted(rows, key=lambda r: (r["available_at"], r["security_id"] or "", r["metric"], r["period"] or "",
                                       r["fact_id"]))


__all__ = ["POLICY_VERSION", "UNMAPPED", "AUTO_CONFIRM_METHODS", "FactPolicyError", "TableCell", "ProposalResult",
           "FactView", "metric_for", "propose", "reviews_for", "state_of", "review", "confirm_by_owner", "reject",
           "quarantine", "confirm_by_identity", "confirm_by_second_engine", "review_view", "confirmed", "export_rows"]
