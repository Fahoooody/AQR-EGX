"""Durable accounting of external model requests: one journal for every provider attempt.

A provider request is an external side effect that may be billed. Accounting written only after a response arrives
loses the attempt when the process stops in between, and lets a restart send the same request again (review F1 of
78180c3). Usage charged only after content checks is lost when a response is refused, truncated or malformed (F2).

So every physical request is recorded in append-only steps under one ``attempt_id``:

1. ``ModelAttempt``, a reservation committed *before* the request is sent. Budgets count reservations, so a request
   whose outcome never reached storage is still counted (conservatively).
2. ``ModelAttemptOutcome``, written as soon as a response or failure is in hand and before the content is used. It
   holds the provider-reported usage; unknown usage stays ``None`` and is never written as zero. Usage and the outcome
   class are written together by a classification step that cannot raise, so no refusal, truncation or parse failure
   can prevent the usage from being stored.
3. ``AttemptDecision``, only for an attempt whose outcome is unknown: an owner either authorises one new, separately
   budgeted attempt or abandons the call.

An attempt without an outcome record is *unresolved*. ``OUTCOME_UNKNOWN`` means the request failed in transport after
it may have reached the provider. Neither is repeated automatically: the same role in the same scope is refused (not
sent) until a decision exists. A definitive outcome is replayed rather than requested again. Exactly-once remote
execution is not promised: these provider requests carry no idempotency key, so an unresolved attempt may or may not
have been processed and billed.

Durability: the reservation is committed in its own ``BEGIN IMMEDIATE`` transaction before the request is sent (SQLite
WAL with the default ``synchronous=FULL``). If the store already has a transaction open the reservation fails and
nothing is sent.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable, Literal

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import utcnow
from egxlab.db.store import Store

Outcome = Literal["RESPONSE_OK", "RESPONSE_REFUSED", "RESPONSE_TRUNCATED", "RESPONSE_INVALID", "HTTP_ERROR",
                  "OUTCOME_UNKNOWN"]
# The provider answered (or definitively failed): the result is known and can be replayed instead of re-requested.
DEFINITIVE: frozenset[str] = frozenset({"RESPONSE_OK", "RESPONSE_REFUSED", "RESPONSE_TRUNCATED", "RESPONSE_INVALID",
                                        "HTTP_ERROR"})


class AttemptBlocked(Exception):
    """Raised before sending: an earlier request for the same role and scope has an unknown outcome and no decision."""


class ModelAttempt(C.Record):
    """Reservation for one physical provider request, committed before the request is sent."""

    attempt_id: str
    scope: str                                # "campaign:<id>/iteration:<n>", "run:<run_id>", "judge:<packet>/<n>"
    campaign_id: str | None = None
    iteration: int | None = None
    run_id: str | None = None
    role: str
    provider: str                             # the provider that was asked, never relabelled afterwards
    model: str | None
    is_mock: bool                             # fixture or mock stand-in: not billed, no external request
    request_digest: str                       # sha256 over (role, system prompt, user prompt)
    est_input_tokens: int                     # pre-send estimate used by the ceilings (~3 characters per token)
    max_output_tokens: int                    # the hard output limit sent with the request
    reserved_cost_usd: str | None = None      # worst case at the recorded list prices; None = no price known
    retry_of: str | None = None               # earlier attempt whose unknown outcome an owner decision covered
    reserved_at: datetime
    origin: C.Origin
    seq: int = 0                              # 1, 2, ... per scope and role, assigned by the single writer; order never
                                              # depends on clocks


class ModelAttemptOutcome(C.Record):
    """What happened to one attempt. At most one per attempt (same id, different payload = conflict)."""

    outcome_id: str
    attempt_id: str
    scope: str
    campaign_id: str | None = None
    outcome: Outcome
    model: str | None = None                  # model named by the response, when there was one
    input_tokens: int | None = None           # provider-reported; None = unknown, never zero by default
    output_tokens: int | None = None
    usage_known: bool = False
    cost_usd: str | None = None
    cost_basis: str = "unknown"
    data: dict[str, Any] | None = None        # parsed JSON for RESPONSE_OK, kept so a restart replays it
    flags: list[str] = Field(default_factory=list)
    detail: str = ""
    at: datetime
    origin: C.Origin


class AttemptDecision(C.Record):
    """An owner decision about an attempt whose outcome is unknown."""

    decision_id: str
    attempt_id: str
    scope: str
    campaign_id: str | None = None
    decision: Literal["retry", "abandon"]
    by: str
    reason: str
    at: datetime
    origin: C.Origin


@dataclass(frozen=True)
class PriorState:
    """What the journal already holds for one role in one scope.

    ``kind``: NONE (nothing yet, send), REPLAY (definitive outcome: reuse it), MISMATCH (a definitive outcome exists for
    a *different* request in this scope: neither reuse it nor send), PENDING (unknown outcome, no decision: do not
    send), RETRY (unknown outcome, retry authorised and not yet used: send one new attempt) or ABANDONED (unknown
    outcome, given up: do not send)."""

    kind: Literal["NONE", "REPLAY", "MISMATCH", "PENDING", "RETRY", "ABANDONED"]
    attempt: ModelAttempt | None = None
    outcome: ModelAttemptOutcome | None = None


def attempts_where(store: Store, where: str, params: tuple) -> list[ModelAttempt]:
    return sorted(store.query(ModelAttempt, where=where, params=params), key=lambda a: (a.seq, a.reserved_at, a.attempt_id))


def head(atts: list[ModelAttempt]) -> ModelAttempt | None:
    """The latest attempt of one scope and role: the one no later retry points back to, highest sequence number.
    Wall-clock time is only a last tie-breaker for records written before sequence numbers existed."""
    if not atts:
        return None
    retried = {a.retry_of for a in atts if a.retry_of}
    heads = [a for a in atts if a.attempt_id not in retried] or atts
    return max(heads, key=lambda a: (a.seq, a.reserved_at, a.attempt_id))


def outcome_of(store: Store, attempt_id: str) -> ModelAttemptOutcome | None:
    return store.get(ModelAttemptOutcome, "mao_" + attempt_id[4:])


def decision_of(store: Store, attempt_id: str) -> AttemptDecision | None:
    ds = store.query(AttemptDecision, where="json_extract(payload,'$.attempt_id')=?", params=(attempt_id,))
    return max(ds, key=lambda d: (d.at, d.decision_id)) if ds else None


def is_open(store: Store, a: ModelAttempt) -> bool:
    """Unresolved, or failed with an unknown outcome."""
    o = outcome_of(store, a.attempt_id)
    return o is None or o.outcome not in DEFINITIVE


class StoreJournal:
    """Append-only attempt journal for one scope, bound to a ``RunBudget`` while a provider is called.

    ``max_attempts`` with ``used`` is a persistent cap (counted from stored records, so a restart cannot reset it),
    checked in the same writer session immediately before the reservation is written."""

    def __init__(self, store: Store, *, scope: str, origin: C.Origin, campaign_id: str | None = None,
                 iteration: int | None = None, run_id: str | None = None, max_attempts: int | None = None,
                 used: Callable[[], int] | None = None, clock: Callable[[], datetime] = utcnow):
        if not store.writable:
            raise PermissionError("the attempt journal needs the controlled writer")
        self.store, self.scope, self.origin = store, scope, origin
        self.campaign_id, self.iteration, self.run_id = campaign_id, iteration, run_id
        self.max_attempts, self.used, self.clock = max_attempts, used, clock
        self.reserved_here: list[str] = []

    # ------------------------------------------------------------------ reading
    def attempts(self, role: str | None = None) -> list[ModelAttempt]:
        if role is None:
            return attempts_where(self.store, "json_extract(payload,'$.scope')=?", (self.scope,))
        return attempts_where(self.store, "json_extract(payload,'$.scope')=? AND json_extract(payload,'$.role')=?",
                              (self.scope, role))

    def state(self, role: str, request_digest: str | None = None) -> PriorState:
        last = head(self.attempts(role))
        if last is None:
            return PriorState("NONE")
        out = outcome_of(self.store, last.attempt_id)
        if out is not None and out.outcome in DEFINITIVE:
            if request_digest is not None and request_digest != last.request_digest:
                return PriorState("MISMATCH", last, out)
            return PriorState("REPLAY", last, out)
        d = decision_of(self.store, last.attempt_id)
        if d is None:
            return PriorState("PENDING", last, out)
        return PriorState("RETRY" if d.decision == "retry" else "ABANDONED", last, out)

    # ------------------------------------------------------------------ writing
    def reserve(self, *, role: str, provider: str, model: str | None, is_mock: bool, request_digest: str,
                est_input_tokens: int, max_output_tokens: int, reserved_cost_usd: Decimal | None) -> str:
        """Write and commit the reservation; only then may the caller send. Raises before writing anything when the
        persistent cap is reached or an earlier unknown outcome for this role has no retry decision."""
        from egxlab.agents.providers import BudgetExhausted

        st = self.state(role, request_digest)
        if st.kind in ("PENDING", "ABANDONED"):
            raise AttemptBlocked(f"attempt {st.attempt.attempt_id} for {role} has an unknown outcome"
                                 + (" and was abandoned" if st.kind == "ABANDONED" else " and no recorded decision"))
        if st.kind in ("REPLAY", "MISMATCH"):
            raise AttemptBlocked(f"attempt {st.attempt.attempt_id} for {role} already has a recorded outcome in this scope")
        if self.max_attempts is not None and self.used is not None and self.used() >= self.max_attempts:
            raise BudgetExhausted(f"persistent request budget: {self.max_attempts} of {self.max_attempts} attempts used")
        if self.store.conn.in_transaction:
            raise RuntimeError("cannot reserve a model attempt inside an open transaction (it would not be durable)")
        a = ModelAttempt(attempt_id="mat_" + uuid.uuid4().hex[:20], scope=self.scope, campaign_id=self.campaign_id,
                         iteration=self.iteration, run_id=self.run_id, role=role, provider=provider, model=model,
                         is_mock=is_mock, request_digest=request_digest, est_input_tokens=int(est_input_tokens),
                         max_output_tokens=int(max_output_tokens),
                         reserved_cost_usd=None if reserved_cost_usd is None else str(reserved_cost_usd),
                         retry_of=st.attempt.attempt_id if st.kind == "RETRY" else None, reserved_at=self.clock(),
                         origin=self.origin, seq=max((x.seq for x in self.attempts(role)), default=0) + 1)
        with self.store.tx():
            self.store.put(a, id_field="attempt_id")
        self.reserved_here.append(a.attempt_id)
        return a.attempt_id

    def settle(self, attempt_id: str, *, outcome: str, model: str | None, input_tokens: int | None,
               output_tokens: int | None, cost_usd: Decimal | None, cost_basis: str, data: dict[str, Any] | None,
               flags: list[str], detail: str) -> None:
        known = input_tokens is not None and output_tokens is not None
        o = ModelAttemptOutcome(outcome_id="mao_" + attempt_id[4:], attempt_id=attempt_id, scope=self.scope,
                                campaign_id=self.campaign_id, outcome=outcome, model=model, input_tokens=input_tokens,
                                output_tokens=output_tokens, usage_known=known,
                                cost_usd=None if cost_usd is None else str(cost_usd), cost_basis=cost_basis,
                                data=data, flags=list(flags), detail=detail[:2000], at=self.clock(), origin=self.origin)
        with self.store.tx():
            self.store.put(o, id_field="outcome_id")

    def settle_unresolved(self, detail: str) -> list[str]:
        """Mark this session's reservations that never got an outcome as OUTCOME_UNKNOWN (an exception escaped the
        provider after it reserved). Returns their ids."""
        done = []
        for aid in self.reserved_here:
            if outcome_of(self.store, aid) is None:
                self.settle(aid, outcome="OUTCOME_UNKNOWN", model=None, input_tokens=None, output_tokens=None,
                            cost_usd=None, cost_basis="unknown", data=None, flags=[], detail=detail)
                done.append(aid)
        return done


def usage_summary(store: Store, atts: list[ModelAttempt]) -> dict[str, Any]:
    """Usage of the given attempts, from the journal alone. Unknown usage is reported as unknown (counts and ``None``),
    never as zero."""
    outs = [outcome_of(store, a.attempt_id) for a in atts]
    real = [(a, o) for a, o in zip(atts, outs) if not a.is_mock]
    known = [o for _, o in real if o is not None and o.usage_known]
    costs = [None if o is None else o.cost_usd for _, o in real]
    by: dict[str, int] = {}
    for o in outs:
        k = "UNRESOLVED" if o is None else o.outcome
        by[k] = by.get(k, 0) + 1
    return {"requests": len(atts), "mock_or_fixture": len(atts) - len(real), "by_outcome": by,
            "usage_known_requests": len(known), "usage_unknown_requests": len(real) - len(known),
            "input_tokens": sum(o.input_tokens for o in known) if real and len(known) == len(real) else None,
            "output_tokens": sum(o.output_tokens for o in known) if real and len(known) == len(real) else None,
            "input_tokens_known": sum(o.input_tokens for o in known),
            "output_tokens_known": sum(o.output_tokens for o in known),
            "cost_usd": (str(sum((Decimal(c) for c in costs), Decimal(0))) if real and all(c is not None for c in costs)
                         else None),
            "authority": "attempt journal (agents.attempts)"}


def decide(store: Store, attempt: ModelAttempt, *, decision: Literal["retry", "abandon"], by: str, reason: str,
           now: datetime | None = None) -> AttemptDecision:
    if not by.strip() or not reason.strip():
        raise ValueError("a decision needs who and why")
    if not is_open(store, attempt):
        raise ValueError(f"attempt {attempt.attempt_id} has a recorded outcome; there is nothing to decide")
    if decision_of(store, attempt.attempt_id) is not None:
        raise ValueError(f"attempt {attempt.attempt_id} already has a decision")
    d = AttemptDecision(decision_id="mad_" + attempt.attempt_id[4:], attempt_id=attempt.attempt_id, scope=attempt.scope,
                        campaign_id=attempt.campaign_id, decision=decision, by=by, reason=reason, at=now or utcnow(),
                        origin=attempt.origin)
    with store.tx():
        store.put(d, id_field="decision_id")
    return d


__all__ = ["ModelAttempt", "ModelAttemptOutcome", "AttemptDecision", "AttemptBlocked", "PriorState", "StoreJournal",
           "DEFINITIVE", "attempts_where", "head", "outcome_of", "decision_of", "is_open", "decide", "usage_summary"]
