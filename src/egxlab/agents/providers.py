"""AI providers for the optional analyst roles.

* ``NoneProvider``: the default. Every call raises ``ProviderUnavailable``, the numerical
  report is still produced, and interpretation is marked missing.
* ``MockProvider``: fixture-backed responses for tests and demo. Its outputs are labelled
  ``mock`` and must never be presented as real analysis.
* ``AnthropicProvider``: owner opt-in only. It needs the ``ai`` extra (``anthropic`` SDK),
  an explicitly configured model and an API key in the named environment variable. The
  app never selects a paid model on its own.

Every physical request goes through ``RunBudget.reserve`` *before* it is sent and ``RunBudget.settle`` as soon as a
response or failure is in hand (see ``agents.attempts``). The reservation is the unit the call ceilings count, so an
attempt whose response was lost still counts. Settlement stores the provider-reported usage before the content is
validated; unknown usage stays unknown.

Ceilings, and what they can and cannot guarantee:

* calls, and output tokens (the request's own ``max_tokens``), are checked before sending against the worst case;
* input tokens are checked before sending against an estimate (~3 characters per token), so the actual count can be
  higher, by the estimation error only;
* cost is checked before sending against the worst case at the recorded list prices (estimated input plus the full
  output limit). Actual cost can exceed the ceiling only through that input-estimate error; it is then flagged
  ``AI_BUDGET_EXCEEDED_AFTER_RESPONSE`` and every later request is refused. For a model with no recorded price the cost
  ceiling cannot be enforced before sending; such calls are flagged and counted as cost unknown;
* a request whose usage stays unknown (transport failure, interruption, a provider that reports none) keeps its
  worst-case reservation in the ceilings, so it can never make room for later requests.

The SDK's own automatic retries are disabled: each physical request must be reserved and counted, and a request whose
outcome is unknown is never repeated without a recorded decision.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from egxlab.config import AIConfig
from egxlab.contracts import content_hash

# USD per 1M tokens (input, output), first-party API list prices captured 2026-09-25.
# Used only for budget enforcement and estimates; unknown models -> cost unknown.
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-4-5": (Decimal("1"), Decimal("5")),
}
PRICE_BASIS = "estimate from list prices captured 2026-09-25, not a provider bill"


class ProviderUnavailable(Exception):
    pass


class BudgetExhausted(Exception):
    """A ceiling refused the request *before* it was sent. Nothing was sent and no attempt was recorded."""


class ProviderRefused(Exception):
    """The model answered with a refusal (an attempted, possibly billed request)."""


class ResponseInvalid(ProviderUnavailable):
    """The model answered but the answer is unusable: truncated at the output limit, not JSON, or no text."""


class OutcomeUnknown(ProviderUnavailable):
    """The request failed in transport after it may have reached the provider: it may have been processed."""


class HttpError(ProviderUnavailable):
    """The request was sent and the provider answered with an error status (no usable answer, usage not reported)."""


@dataclass
class ProviderResult:
    data: dict[str, Any]
    provider: str
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    is_mock: bool
    flags: list[str] = field(default_factory=list)
    attempt_id: str | None = None


@dataclass
class Attempt:
    """An in-flight physical request, between ``reserve`` and ``settle``."""

    attempt_id: str
    role: str
    provider: str
    model: str | None
    is_mock: bool
    price: tuple[Decimal, Decimal] | None
    est_input_tokens: int = 0
    max_output_tokens: int = 0
    worst_cost: Decimal | None = None
    settled: bool = False


def request_digest(role: str, system: str, user: str) -> str:
    return content_hash([role, system, user])


def estimate_tokens(text: str) -> int:
    """Conservative rough estimate (~3 chars/token; Arabic tokenises worse)."""
    return max(1, len(text) // 3)


def _cost(price: tuple[Decimal, Decimal] | None, tin: int | None, tout: int | None) -> Decimal | None:
    if price is None or tin is None or tout is None:
        return None
    return (Decimal(tin) * price[0] + Decimal(tout) * price[1]) / Decimal(1_000_000)


@dataclass
class RunBudget:
    max_calls: int
    max_input_tokens: int
    max_output_tokens: int
    max_cost_usd: Decimal
    calls: int = 0                            # physical attempts reserved in this process (sent or about to be)
    input_tokens: int = 0                     # provider-reported, known values only
    output_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    held_input_tokens: int = 0                # worst-case reservations of in-flight or unknown-usage attempts
    held_output_tokens: int = 0
    held_cost_usd: Decimal = Decimal("0")
    cost_unknown_calls: int = 0               # non-mock attempts whose cost is unknown
    usage_unknown_calls: int = 0              # non-mock attempts whose token usage is unknown
    exceeded_after_response: bool = False
    log: list[dict[str, Any]] = field(default_factory=list)
    journal: Any = None                       # agents.attempts.StoreJournal while bound; None = in memory only

    @classmethod
    def from_config(cls, ai: AIConfig) -> "RunBudget":
        return cls(ai.max_calls_per_run, ai.max_input_tokens_per_run, ai.max_output_tokens_per_run, Decimal(str(ai.max_cost_usd_per_run)))

    def check(self, est_input_tokens: int, max_output_tokens: int, worst_cost: Decimal | None = None) -> None:
        """Pre-send check. Raises ``BudgetExhausted``; nothing has been sent when it does."""
        if self.exceeded_after_response:
            raise BudgetExhausted("an earlier response went over a ceiling; no further requests in this run")
        if self.calls + 1 > self.max_calls:
            raise BudgetExhausted(f"call ceiling {self.max_calls} reached")
        if self.input_tokens + self.held_input_tokens + est_input_tokens > self.max_input_tokens:
            raise BudgetExhausted(f"input-token ceiling {self.max_input_tokens} would be exceeded")
        if self.output_tokens + self.held_output_tokens + max_output_tokens > self.max_output_tokens:
            raise BudgetExhausted(f"output-token ceiling {self.max_output_tokens} would be exceeded")
        spent = self.cost_usd + self.held_cost_usd
        if worst_cost is not None and spent + worst_cost > self.max_cost_usd:
            raise BudgetExhausted(f"cost ceiling ${self.max_cost_usd} would be exceeded in the worst case "
                                  f"(${spent} used or held, up to ${worst_cost} for this request)")

    def reserve(self, *, role: str, provider: str, model: str | None, system: str, user: str, max_output_tokens: int,
                price: tuple[Decimal, Decimal] | None = None, is_mock: bool = False,
                est_input_tokens: int | None = None) -> Attempt:
        """Check every ceiling, then durably record the attempt. Only after this returns may the request be sent."""
        est = estimate_tokens(system + user) if est_input_tokens is None else est_input_tokens
        worst = _cost(price, est, max_output_tokens)
        self.check(est, max_output_tokens, worst)
        if self.journal is not None:
            aid = self.journal.reserve(role=role, provider=provider, model=model, is_mock=is_mock,
                                       request_digest=request_digest(role, system, user), est_input_tokens=est,
                                       max_output_tokens=max_output_tokens, reserved_cost_usd=worst)
        else:
            aid = "mat_mem_" + content_hash([role, system, user, self.calls, len(self.log)])[:16]
        self.calls += 1
        self.held_input_tokens += est
        self.held_output_tokens += max_output_tokens
        self.held_cost_usd += worst or Decimal(0)
        return Attempt(aid, role, provider, model, is_mock, price, est, max_output_tokens, worst)

    def settle(self, att: Attempt, *, outcome: str, input_tokens: int | None = None, output_tokens: int | None = None,
               data: dict[str, Any] | None = None, detail: str = "", model: str | None = None,
               cost_usd: Decimal | None = None) -> ProviderResult:
        """Record what happened, with any reported usage, before the caller acts on the content."""
        if att.settled:
            raise RuntimeError(f"attempt {att.attempt_id} already settled")
        att.settled = True
        known = input_tokens is not None and output_tokens is not None
        cost = cost_usd if cost_usd is not None else _cost(att.price, input_tokens, output_tokens)
        basis = ("mock or fixture: not billed" if att.is_mock else "reported by the provider" if cost_usd is not None
                 else PRICE_BASIS if cost is not None else "unknown")
        if known or att.is_mock:
            # replace the worst-case hold with the reported usage (a mock or fixture bills nothing)
            self.held_input_tokens -= att.est_input_tokens
            self.held_output_tokens -= att.max_output_tokens
            self.held_cost_usd -= att.worst_cost or Decimal(0)
        self.input_tokens += input_tokens or 0
        self.output_tokens += output_tokens or 0
        if not att.is_mock:
            self.usage_unknown_calls += 0 if known else 1
            if cost is None:
                self.cost_unknown_calls += 1
        if cost is not None:
            self.cost_usd += cost
        flags: list[str] = []
        if not att.is_mock and att.price is None and cost_usd is None and outcome != "HTTP_ERROR":
            flags.append(f"AI_COST_UNKNOWN: no recorded price for {model or att.model}; the cost ceiling could not be "
                         f"checked before sending")
        spent, used_in = self.cost_usd + self.held_cost_usd, self.input_tokens + self.held_input_tokens
        over = [f"cost ${spent} > ${self.max_cost_usd}" if spent > self.max_cost_usd else "",
                f"input tokens {used_in} > {self.max_input_tokens}" if used_in > self.max_input_tokens else ""]
        over = [o for o in over if o]
        if over:
            self.exceeded_after_response = True
            flags.append("AI_BUDGET_EXCEEDED_AFTER_RESPONSE: " + "; ".join(over)
                         + " (the pre-send input estimate was low); later requests are refused")
        self.log.append({"attempt_id": att.attempt_id, "role": att.role, "provider": att.provider,
                         "model": model or att.model, "outcome": outcome, "in": input_tokens, "out": output_tokens,
                         "cost_usd": None if cost is None else str(cost), "flags": flags})
        if self.journal is not None and not att.attempt_id.startswith("mat_mem_"):
            self.journal.settle(att.attempt_id, outcome=outcome, model=model or att.model, input_tokens=input_tokens,
                                output_tokens=output_tokens, cost_usd=cost, cost_basis=basis,
                                data=data if outcome == "RESPONSE_OK" else None, flags=flags, detail=detail)
        return ProviderResult(data=data or {}, provider=att.provider, model=model or att.model,
                              input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=cost, is_mock=att.is_mock,
                              flags=flags, attempt_id=att.attempt_id)

    def summary(self) -> dict[str, Any]:
        return {"calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cost_usd": str(self.cost_usd), "cost_unknown_calls": self.cost_unknown_calls,
                "held_for_unknown_usage": {"input_tokens": self.held_input_tokens, "output_tokens": self.held_output_tokens,
                                           "cost_usd": str(self.held_cost_usd)},
                "usage_unknown_calls": self.usage_unknown_calls, "exceeded_after_response": self.exceeded_after_response,
                "outcomes": _tally(e["outcome"] for e in self.log),
                "ceilings": {"calls": self.max_calls, "input_tokens": self.max_input_tokens,
                             "output_tokens": self.max_output_tokens, "cost_usd": str(self.max_cost_usd)},
                "ceiling_basis": "calls and output tokens checked before sending; input tokens and cost checked "
                                 "before sending against an estimate (actual can exceed by the estimation error)"}


def _tally(xs) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def classify_text(stop_reason: Any, text: str | None) -> tuple[str, dict[str, Any] | None, str]:
    """Total classification of a received response: (outcome, parsed data or None, detail). Never raises."""
    try:
        if stop_reason == "refusal":
            return "RESPONSE_REFUSED", None, "model declined"
        if stop_reason == "max_tokens":
            return "RESPONSE_TRUNCATED", None, "output truncated at max_tokens"
        if not text:
            return "RESPONSE_INVALID", None, "response contained no text"
        data = json.loads(text)
        if not isinstance(data, dict):
            return "RESPONSE_INVALID", None, f"response JSON is a {type(data).__name__}, not an object"
        return "RESPONSE_OK", data, ""
    except Exception as e:  # noqa: BLE001 - classification must not raise
        return "RESPONSE_INVALID", None, f"{type(e).__name__}: {str(e)[:200]}"


def raise_for(outcome: str, detail: str, res: ProviderResult) -> ProviderResult:
    if outcome == "RESPONSE_OK":
        return res
    if outcome == "RESPONSE_REFUSED":
        raise ProviderRefused(f"{detail} (attempt {res.attempt_id})")
    if outcome in ("RESPONSE_TRUNCATED", "RESPONSE_INVALID"):
        raise ResponseInvalid(f"{detail} (attempt {res.attempt_id})")
    if outcome == "OUTCOME_UNKNOWN":
        raise OutcomeUnknown(f"{detail} (attempt {res.attempt_id})")
    if outcome == "HTTP_ERROR":
        raise HttpError(f"{detail} (attempt {res.attempt_id})")
    raise ProviderUnavailable(f"{detail} (attempt {res.attempt_id})")


class Provider(Protocol):
    name: str

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult: ...


class NoneProvider:
    name = "none"

    def complete(self, **_: Any) -> ProviderResult:
        raise ProviderUnavailable("AI provider disabled (config ai.provider = 'none')")


class MockProvider:
    """Returns canned JSON keyed by (role, sha256(user)) or a per-role default. Labelled mock; never billed."""

    name = "mock"
    model = "mock-fixture"

    def __init__(self, responses: dict[str, dict[str, Any]] | None = None, fail_roles: set[str] | None = None):
        self.responses = responses or {}
        self.fail_roles = fail_roles or set()
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult:
        budget.check(estimate_tokens(system + user), max_output_tokens)
        data = self.responses.get(f"{role}:{content_hash(user)}") or self.responses.get(role)
        if data is None and role not in self.fail_roles:
            raise ProviderUnavailable(f"no mock fixture for role {role}")       # nothing would be sent
        att = budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                             max_output_tokens=max_output_tokens, is_mock=True)
        self.calls.append({"role": role, "user_hash": content_hash(user)})
        if role in self.fail_roles:
            res = budget.settle(att, outcome="HTTP_ERROR", detail=f"mock outage for role {role}")
            return raise_for("HTTP_ERROR", f"mock outage for role {role}", res)
        # Mock token counts would only be estimates, not usage: recorded as unknown.
        return budget.settle(att, outcome="RESPONSE_OK", data=data)


class AnthropicProvider:
    """Owner-enabled Claude API calls with structured JSON output."""

    name = "anthropic"

    def __init__(self, ai: AIConfig):
        if not ai.model:
            raise ProviderUnavailable("ai.model is not set; the owner must choose a model explicitly")
        key = os.environ.get(ai.api_key_env)
        if not key:
            raise ProviderUnavailable(f"environment variable {ai.api_key_env} is not set")
        try:
            import anthropic  # optional extra: uv sync --extra ai
        except ImportError as e:  # pragma: no cover - depends on install
            raise ProviderUnavailable("anthropic SDK not installed (uv sync --extra ai)") from e
        self._anthropic = anthropic
        # max_retries=0: the SDK must not resend on its own; every physical request is reserved and counted here.
        self.client = anthropic.Anthropic(api_key=key, timeout=ai.timeout_s, max_retries=0)
        self.model = ai.model

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult:
        att = budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                             max_output_tokens=max_output_tokens, price=PRICES_PER_MTOK.get(self.model))
        a = self._anthropic
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=max_output_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except a.APIStatusError as e:      # the provider answered with an error status: failed, usage not reported
            code = getattr(e, "status_code", "?")
            res = budget.settle(att, outcome="HTTP_ERROR", detail=f"HTTP {code}: {type(e).__name__}")
            return raise_for("HTTP_ERROR", f"provider rejected request: {code}", res)
        except Exception as e:             # connection error, timeout, anything else: it may have been processed
            res = budget.settle(att, outcome="OUTCOME_UNKNOWN", detail=f"{type(e).__name__}: {str(e)[:200]}")
            return raise_for("OUTCOME_UNKNOWN", f"provider error: {type(e).__name__}", res)
        usage = getattr(resp, "usage", None)
        tin, tout = getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None)
        try:
            text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        except Exception:  # noqa: BLE001
            text = None
        outcome, data, detail = classify_text(getattr(resp, "stop_reason", None), text)
        if outcome == "RESPONSE_REFUSED":
            detail = f"model declined ({getattr(getattr(resp, 'stop_details', None), 'category', None)})"
        res = budget.settle(att, outcome=outcome, input_tokens=tin, output_tokens=tout, data=data, detail=detail,
                            model=getattr(resp, "model", None))
        return raise_for(outcome, detail, res)


def make_provider(ai: AIConfig, mock: MockProvider | None = None) -> Provider:
    if ai.provider == "none":
        return NoneProvider()
    if ai.provider == "mock":
        return mock or MockProvider()
    if ai.provider == "anthropic":
        try:
            return AnthropicProvider(ai)
        except ProviderUnavailable:
            raise
    raise ValueError(f"unknown ai.provider {ai.provider!r}")
