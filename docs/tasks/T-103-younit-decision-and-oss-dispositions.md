# T-103 — Younit (DR-014), Complete OSS Dispositions, and Spectre CPU Factor Benchmark

Status: **IN_PROGRESS**
Writer: Antigravity / Orchestrator (Neon), 2026-11-20 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-103`   Branch: `task/T-103`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: existing local 2026-11-06 Younit research packet, existing 2026-11-08 OSS trial packet, 2026-11-19 public Younit PyPI check, and synthetic CPU factor benchmark (`bench_factors.py` / `bench_factors.json`).

## Scope

- Author `docs/decisions/DR-014-younit-efg-hermes-decision.md` (`DEFER` Younit by EFG Hermes ONE until server-side read-only credentials, written data license, frozen sample, and competition rules exist).
- Author `docs/research/open_source_evaluation_decisions_2026-11-19.md` recording explicit `Adopt` / `Defer` / `Decline` dispositions, evidence, and reopen gates across all 29 checklist OSS candidates, incorporating the empirical offline CPU factor benchmark for Heerozh / Spectre.
- Add `tests/unit/test_oss_decision_inventory.py` verifying `DR-014` and all 29 OSS inventory dispositions deterministically offline without touching shared environments or external hosts.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
