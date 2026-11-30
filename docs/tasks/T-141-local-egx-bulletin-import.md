# T-141 — Local EGX bulletin import

Status: IN_PROGRESS
Writer: Codex Desktop / GPT-6, since 2026-11-30 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-141
Branch: task/T-141
Base: 5b20fcc60c2ac43a56ae3c91e219ce6208936a83
Resources: test-home
Frontend checks: not needed (local staging command).

## Goal

Import the owner's market report and insider bulletin as locally staged observations with evidence locations, reported session dates and unknown public-availability clocks.

## Scope

Editable: this record, src/egxlab/ops/egx_bulletins.py, tests/unit/test_egx_bulletins.py, task output folder. Read-only: the two owner-downloaded PDFs in Downloads. Evidence staging only, without changing the canonical app data, collector, network or publication settings. No copies of the source PDFs.

## Acceptance

- [ ] Stage the observed index, market-flow, equity and insider table rows, preserving units and page/row evidence and excluding unsupported sections.
- [ ] Reject unknown templates and make exact reimports idempotent.
- [ ] Verify the tests and inspect the import output against the original samples.

## Owner decisions

- 2026-11-30, chat: "do the import"

## Bookkeeping-only paths

This file.

## Checks

| When (UTC) | Verdict | Tested identity | Command | Stamp |
| --- | --- | --- | --- | --- |

## Observations

## Review

## Next action

Implement and verify the local staging command.
