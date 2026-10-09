---
name: financial-boundary-verification
description: Use when changing approval, promotion, ledger, replay, fees, corporate actions, evidence binding, provenance or point-in-time code in the EGX lab, or when reviewing such a change. A short checklist of the boundaries that must hold and how to prove them.
---

# Financial boundary verification (EGX Quant Lab)

Authoritative rules: `docs/WORKER_RULES.md`; status: `docs/READINESS.md`; decisions: `docs/decisions/`. Read the rows
and sections the change touches, not whole documents.

## Before editing
1. Name every route the change reaches, not only the helper: `registry.approve`, `workflow.record_selection_status`,
   `workflow.repromote`, `workflow.evaluate_and_package`, `api/status`, `ui/views/research.py`, `pipeline.run_daily`
   (daily use), the CLI. Grep callers.
2. Reproduce the defect first with synthetic records in an isolated store (`tests/conftest.py` `store`,
   `tests/evidence_helpers.py`). Labelled REAL records are allowed in tests; real data never.

## Boundaries that must still hold after the change
- Approval re-derives everything from stored records (`strategy_binding.verify_for_approval`): evidence binding,
  confirmation (`confirmation/1`), search freshness (`search-freshness/1`), supporting trials, cost stress exactly 2x,
  status PROMOTION_CANDIDATE. A new route calls the shared check; it never re-implements part of it.
- Results are recorded only for their own current evaluation; old results never revive a decided hypothesis.
- Point-in-time: decisions use data recorded by their cutoff; later or revised records never change an earlier
  decision, fill or report. Unknown rules, actions or dates withhold the result; nothing is approximated.
- Money: Decimal ledger; settled cash funds buys; fees `owner-flat-egp2` once per executed order ID; entitlement,
  receivable and payment are separate; no double price adjustment.
- Append-only: no rewriting of trials, packets, approvals, evidence or history; new determinations are versioned.
- Simplification never removes validation, transaction boundaries, causality checks, exact retries or provenance.

## Proving it
- One failing-before / passing-after regression per defect; keep a qualifying positive path.
- Reversal check for each new guard: undo it in an isolated copy (pattern:
  `docs/evidence/audit_repairs_d31b812/reversal_checks.py`) and confirm a named test fails.
- Focused tests while editing; the full backend suite once at the end; frontend checks only if `web/` changed.
