# T-088 — DR-013A Stage T3 fractional-entitlement handling for bonuses & splits

Status: DONE (merged locally onto `claude/egx-quant-lab-build-xrej1s` in Batch 7 at `04bb0416`, not pushed)
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-088`   Branch: `task/T-088`   Base: `8866528` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home (100% synthetic tmp fixtures; zero live notices, zero network)
Frontend checks: not needed (ops CLI/notice recording & staging event gating only; no `web/` changes)

## Goal
Implement Stage T3 of `docs/decisions/DR-013A-notice-transcripts-ratio-forms-fractional.md` so notice recording (`src/egxlab/ops/ca_notice.py`), configuration (`config/fractional_keywords.json`), and staged event testing (`src/egxlab/staging/notice_events.py`) explicitly record and gate fractional-share handling instead of leaving T2 ratio conventions permanently blocked at `FRACTIONAL_HANDLING_NOT_RECORDED`.

## Scope
Editable:
- `docs/tasks/T-088-dr013a-stage-t3-fractional-entitlement-handling.md` (this file)
- `config/fractional_keywords.json` (new)
- `src/egxlab/ops/ca_notice.py`
- `src/egxlab/staging/notice_events.py`
- `tests/unit/test_ca_fractional_handling.py` (new)

Read-only / Untouched:
- Integration branch `claude/egx-quant-lab-build-xrej1s` (candidate will stay at `Status: REVIEW` awaiting separate owner merge approval)
- `tests/unit/test_ca_ratio_forms.py`, `tests/unit/test_ca_notice.py`, `tests/unit/test_ca_transcript.py` (preserve all existing T1/T2 tests green!)
- `newsdoc/*`, `N-01` (`T-037`), `web/`, `data/`, live collector outputs

## Acceptance
- [x] `config/fractional_keywords.json` (`version: "fractional-keywords/1"`) defines English and Arabic fractional-entitlement cue words and hashable config versioning.
- [x] `ca_notice.py` supports `FRACTIONAL_HANDLINGS` (`NONE_STATED`, `ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED`, `ROUNDED_PER_HOLDER`, `CASH_IN_LIEU`, `SOLD_PROCEEDS_DISTRIBUTED`, `OTHER_STATED`, and `NOT_RECORDED`), verbatim `fractional_quote` checked against captured text basis, pooled small-holder exhaustion flag (`pooled_exhaustion_stated`), refusal when fractional wording appears in captured text without recording `fractional_handling`, parallel-version comparison flagging `FRACTIONAL_HANDLING_DISAGREE`, CLI flags on `record`, `correct`, and `withdraw`, and full backward compatibility with v1 (`V1_KEYS`) and T2 (`ratio_config_sha256`) tests when omitted on clean non-fractional notices.
- [x] `notice_events.py` gates Stage T3 cleanly: `NOT_RECORDED` / omitted on T2 -> `NOT_TESTED` (`FRACTIONAL_HANDLING_NOT_RECORDED`); `NONE_STATED` -> `EXACT (no fractional clause stated)` tested when dates present; `ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED` with `n <= 20` and `pooled_exhaustion_stated=True` -> `NOMINAL (pooled residual allocation not modelled)` tested; `n > 20`, missing `pooled_exhaustion_stated`, or `ROUNDED_PER_HOLDER` / `CASH_IN_LIEU` / `SOLD_PROCEEDS_DISTRIBUTED` / `OTHER_STATED` -> `NOT_TESTED` (`UNSUPPORTED_TERMS`).
- [x] Clean-SHA `scripts\verify.ps1` pytest passes (`test_ca_fractional_handling.py`, `test_ca_ratio_forms.py`, `test_ca_notice.py`, `test_ca_transcript.py`), followed by independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-088\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T07:57:02Z | PASS (248 passed py combined, Batch 7 detached) | `04bb0416` (`T-089-check`) | `python -m pytest tests/unit/test_api_scorecards.py tests/unit/test_research_scorecard.py tests/unit/test_ca_fractional_handling.py tests/unit/test_ca_ratio_forms.py tests/unit/test_ca_notice.py tests/unit/test_ca_transcript.py tests/unit/test_release_runbook_and_licence_inventory.py tests/unit/test_integrated_outage_quota_stale_flows.py -q` | `20261115T075702478Z_6b31d1_04bb0416` |
| 2026-11-14T12:48:42Z | PASS (209 passed: 5+62+102+40 per junit.xml) | `07736a50` (0 changed paths) | `python -m pytest tests/unit/test_ca_fractional_handling.py tests/unit/test_ca_ratio_forms.py tests/unit/test_ca_notice.py tests/unit/test_ca_transcript.py -q` | `20261114T124842344Z_bed6dc_07736a50` |
| 2026-11-14T12:37:47Z | FAIL (RED baseline) | `88665287` + test file | `python -m pytest tests/unit/test_ca_fractional_handling.py -q` | `20261114T123747987Z_53274c_88665287` |

## Review & Integration
Independent read-only `research` (`Model: pro`, conversation `582fd91b-252c-4644-abdb-0f47525ff973`) review of `07736a50ef6de3a4fde2420e87900b466a284c1d`: **APPROVED** (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-088\REVIEW_07736a5.md`, preserved untouched). Passed count corrected from 211 to 209 from the saved JUnit report (`20261114T124842344Z_bed6dc_07736a50\junit.xml`). Merged locally into `claude/egx-quant-lab-build-xrej1s` at `04bb0416` with Batch 7 detached acceptance checks passing on `T-089-check` (not pushed).
