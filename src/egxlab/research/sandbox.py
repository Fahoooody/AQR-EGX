"""Candidate-code execution boundary.

The handoff requires candidate code to have no secrets, no canonical write access and no network,
and it notes that a normal subprocess plus a working directory is not sufficient isolation. No
enforceable sandbox with resource limits and tested boundaries exists on the owner's Windows PC
yet, so arbitrary generated-code execution stays **disabled**. Research candidates are restricted
to the declarative factor interface (``egxlab.features.spec``), which has no I/O, imports or
attribute access, and they receive a read-only store handle.

To enable a sandbox later, implement ``SandboxBackend`` and pass the boundary tests in
``tests/invariants/test_candidate_isolation.py`` (secrets unreadable, canonical store unwritable,
network unreachable, CPU/memory/time limits). Until then ``ENABLED`` stays False.
"""
from __future__ import annotations

from typing import Any, Protocol

ENABLED = False


class CandidateExecutionDisabled(RuntimeError):
    pass


class SandboxBackend(Protocol):
    def run(self, code: str, inputs: dict[str, Any], *, timeout_s: float, memory_mb: int) -> dict[str, Any]: ...


def run_candidate_code(code: str, inputs: dict[str, Any] | None = None, **_: Any) -> dict[str, Any]:
    raise CandidateExecutionDisabled(
        "arbitrary candidate code execution is disabled: no enforceable sandbox is configured. "
        "Express the candidate as a declarative factor spec (egxlab.features.spec) instead.")
