"""AI providers for the optional analyst roles.

* ``NoneProvider``: the default. Every call raises ``ProviderUnavailable``, the numerical
  report is still produced, and interpretation is marked missing.
* ``MockProvider``: fixture-backed responses for tests and demo. Its outputs are labelled
  ``mock`` and must never be presented as real analysis.
* ``AnthropicProvider``: owner opt-in only. It needs the ``ai`` extra (``anthropic`` SDK),
  an explicitly configured model and an API key in the named environment variable. The
  app never selects a paid model on its own.

Every call passes through a ``RunBudget`` (calls, tokens, cost ceilings, timeout, bounded
retries). Usage is recorded, and an unknown cost stays unknown, never invented.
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


class ProviderUnavailable(Exception):
    pass


class BudgetExhausted(Exception):
    pass


class ProviderRefused(Exception):
    pass


@dataclass
class ProviderResult:
    data: dict[str, Any]
    provider: str
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: Decimal | None
    is_mock: bool


@dataclass
class RunBudget:
    max_calls: int
    max_input_tokens: int
    max_output_tokens: int
    max_cost_usd: Decimal
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    cost_unknown_calls: int = 0
    log: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_config(cls, ai: AIConfig) -> "RunBudget":
        return cls(ai.max_calls_per_run, ai.max_input_tokens_per_run, ai.max_output_tokens_per_run, Decimal(str(ai.max_cost_usd_per_run)))

    def check(self, est_input_tokens: int, max_output_tokens: int) -> None:
        if self.calls + 1 > self.max_calls:
            raise BudgetExhausted(f"call ceiling {self.max_calls} reached")
        if self.input_tokens + est_input_tokens > self.max_input_tokens:
            raise BudgetExhausted(f"input-token ceiling {self.max_input_tokens} would be exceeded")
        if self.output_tokens + max_output_tokens > self.max_output_tokens:
            raise BudgetExhausted(f"output-token ceiling {self.max_output_tokens} would be exceeded")

    def charge(self, r: ProviderResult, role: str) -> None:
        self.calls += 1
        self.input_tokens += r.input_tokens or 0
        self.output_tokens += r.output_tokens or 0
        if r.cost_usd is None:
            self.cost_unknown_calls += 1 if not r.is_mock else 0
        else:
            self.cost_usd += r.cost_usd
        self.log.append({"role": role, "provider": r.provider, "model": r.model, "in": r.input_tokens, "out": r.output_tokens,
                         "cost_usd": None if r.cost_usd is None else str(r.cost_usd)})
        if self.cost_usd > self.max_cost_usd:
            raise BudgetExhausted(f"cost ceiling ${self.max_cost_usd} exceeded (${self.cost_usd})")

    def summary(self) -> dict[str, Any]:
        return {"calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cost_usd": str(self.cost_usd), "cost_unknown_calls": self.cost_unknown_calls,
                "ceilings": {"calls": self.max_calls, "input_tokens": self.max_input_tokens,
                             "output_tokens": self.max_output_tokens, "cost_usd": str(self.max_cost_usd)}}


def estimate_tokens(text: str) -> int:
    """Conservative rough estimate (~3 chars/token; Arabic tokenises worse)."""
    return max(1, len(text) // 3)


class Provider(Protocol):
    name: str

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult: ...


class NoneProvider:
    name = "none"

    def complete(self, **_: Any) -> ProviderResult:
        raise ProviderUnavailable("AI provider disabled (config ai.provider = 'none')")


class MockProvider:
    """Returns canned JSON keyed by (role, sha256(user)) or a per-role default. Labelled mock."""

    name = "mock"

    def __init__(self, responses: dict[str, dict[str, Any]] | None = None, fail_roles: set[str] | None = None):
        self.responses = responses or {}
        self.fail_roles = fail_roles or set()
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult:
        est = estimate_tokens(system + user)
        budget.check(est, max_output_tokens)
        self.calls.append({"role": role, "user_hash": content_hash(user)})
        if role in self.fail_roles:
            raise ProviderUnavailable(f"mock outage for role {role}")
        data = self.responses.get(f"{role}:{content_hash(user)}") or self.responses.get(role)
        if data is None:
            raise ProviderUnavailable(f"no mock fixture for role {role}")
        r = ProviderResult(data=data, provider="mock", model="mock-fixture", input_tokens=est,
                           output_tokens=estimate_tokens(json.dumps(data)), cost_usd=None, is_mock=True)
        budget.charge(r, role)
        return r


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
        self.client = anthropic.Anthropic(api_key=key, timeout=ai.timeout_s, max_retries=ai.max_retries)
        self.model = ai.model

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult:  # pragma: no cover - network
        budget.check(estimate_tokens(system + user), max_output_tokens)
        a = self._anthropic
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=max_output_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except (a.RateLimitError, a.APIConnectionError, a.InternalServerError) as e:
            raise ProviderUnavailable(f"provider error: {type(e).__name__}") from e
        except a.APIStatusError as e:
            raise ProviderUnavailable(f"provider rejected request: {e.status_code}") from e
        if resp.stop_reason == "refusal":
            raise ProviderRefused(f"model declined ({getattr(resp.stop_details, 'category', None)})")
        if resp.stop_reason == "max_tokens":
            raise ProviderUnavailable("output truncated at max_tokens")
        text = "".join(b.text for b in resp.content if b.type == "text")
        data = json.loads(text)
        pin, pout = PRICES_PER_MTOK.get(self.model, (None, None))
        cost = None if pin is None else (Decimal(resp.usage.input_tokens) * pin + Decimal(resp.usage.output_tokens) * pout) / Decimal(1_000_000)
        r = ProviderResult(data=data, provider="anthropic", model=resp.model, input_tokens=resp.usage.input_tokens,
                           output_tokens=resp.usage.output_tokens, cost_usd=cost, is_mock=False)
        budget.charge(r, role)
        return r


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
