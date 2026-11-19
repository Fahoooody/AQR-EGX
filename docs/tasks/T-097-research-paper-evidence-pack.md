# T-097 — Research-paper preparation evidence pack for AQR Lab

Status: IN_PROGRESS
Writer: Antigravity / Orchestrator (Argon) + Execution model, since 2026-11-19 19:04 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-097   Branch: task/T-097   Base: 6ea1b607c000154710bfa05f3af4151b6a1fd670
Resources: test-home (read-only inspection of `outputs\` and `knowledge\AQR-Lab\`; zero writes to `data\`, `outputs\egx_collection_v1`, or active worktrees)
Frontend checks: not needed (documentation and external research-paper evidence pack only; no `src/` or `web/` change)

## Goal
Assemble a verified, citation-complete research-paper evidence pack under `outputs\tasks\T-097\paper_evidence\` covering recovered research purpose and scope recommendation, implemented methods map, claim-to-evidence matrix with numerical traceability, reproducibility inventory, retained-experiment catalogue (including null/negative/defect results), verified bibliography and license attributions, section-by-section paper outline with draft table/figure specs, and prioritized publication-gap list reconciled with `Completion Checklist.md`.

## Scope
Editable:
- `docs/tasks/T-097-research-paper-evidence-pack.md` (this file)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-097\paper_evidence\**` (external evidence pack & `verify_evidence_pack.py`)

Read only:
- `C:\Users\mofah\Desktop\AQR-EGX-wt\T-097\**` (code, tests, configs, task records, docs)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\**` (excluding `outputs\egx_collection_v1`, which is never directly read)
- `C:\Users\mofah\Documents\ChatGPT\AQR\knowledge\AQR-Lab\**`

Out of scope:
- Editing `C:\Users\mofah\Desktop\AQR-EGX`, `src/`, `tests/`, `web/`, `fixtures/`, `data/`, or any other worker's worktree (`T-037`, `T-094`, `T-095`, `T-096`, `T-098`, `T-099`, `T-100`, `T-101`, `T-102`–`T-104`).
- Modifying shared campaign records (`Completion Checklist.md`, `Active Work and Next Steps.md`, `CHECKPOINT.md`) directly (supply a proposed update snippet instead).
- Running live market collection, admitting real data, purchasing historical data, or pushing git branches.

## Acceptance
- [x] Entry-point `README.md` recovers the project's research purpose, compares plausible paper scopes, recommends the best-supported scope, documents exact baseline commits/hashes and concurrent in-flight work (`T-094`–`T-096`, `T-098`–`T-104`), and states verification limits.
- [x] `METHODS_AND_REPRODUCIBILITY_INVENTORY.md` maps all implemented methods (code-established only), documents the full reproducibility inventory (datasets, permissions, environments, lockfiles, seeds, CA/survivorship/execution assumptions, missing inputs), and catalogues retained experiments (including null, negative, and defect findings with methodological bias/leakage flags).
- [x] `CLAIM_TO_EVIDENCE_MATRIX.md` links every substantive claim (Categories A–F) to exact code paths, stamps, commits/versions/SHA-256 digests, data identities, limitations, and readiness, with a complete Numerical Traceability Ledger.
- [x] `BIBLIOGRAPHY.md` and `references.bib` inventory verified primary academic/regulatory citations (applying all 2026-10-28 quality-review and 2026-10-31 source-availability corrections) and complete software/license attributions (`T-089` / `REUSE_AND_LICENCES.md` §9).
- [x] `PAPER_OUTLINE.md` provides an 8-section evidence-backed manuscript outline with `[ESTABLISHED BY RETAINED EVIDENCE]` vs `[PENDING ...]` labels and draft specifications for Tables 1–9 and Figures 1–3 tied to existing artifacts.
- [x] `PRIORITIZED_RESEARCH_GAPS.md` and `PROPOSED_CHECKLIST_AND_BOARD_UPDATE.md` enumerate `GAP-01`–`GAP-14` with research question, inputs, baseline, evaluation method, acceptance criterion, dependency, and reconciliation against `Completion Checklist.md`, plus a proposed update for shared campaign boards.
- [ ] `verify_evidence_pack.py` runs cleanly through `scripts\verify.ps1 -Task T-097` on a clean git tree (`0 changed paths`, `external_protected_changed_warning: []`), verifying all links, file existence, git commits, SHA-256 hashes, and traced numerical values.
- [ ] Independent read-only review (`research` subagent, `Model: pro`) completed and recorded under `## Review`.

## Owner decisions
- 2026-10-19 "Numbers versus Narrative" (owner research direction) — `knowledge\AQR-Lab\5 Strategies and Research\Research Planning\Numbers versus Narrative.md` & `Owner Decisions and Memory Policy.md`.
- 2026-10-28 "yes do that" (paper-based independent engine verification) — `knowledge\AQR-Lab\5 Strategies and Research\Research Planning\Paper-Based Method Verification.md`.
- 2026-11-03 / 2026-11-07 / 2026-11-10 (return-ranked competition objective, historical data deferred until near completion, competition shorting permitted behind Rule 7 gate, editable Engine Settings, competition quality bar & installable apps) — `knowledge\AQR-Lab\6 Decisions and Reviews\Owner Decisions and Memory Policy.md`.
- 2026-11-19 Task ownership confirmation: `T-096` was claimed concurrently (`T-096-egx-disclosure-pdf-resolution-and-filing-verification.md` in `AQR-EGX-wt\T-096`); `T-097` verified unused across git branches, worktrees, `docs\tasks\`, `outputs\tasks\`, and vault.

## Bookkeeping-only paths
This file (`docs/tasks/T-097-research-paper-evidence-pack.md`) and external evidence pack files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-097\paper_evidence\`.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-20 01:12 Cairo Antigravity / Director + Execution model: applied all 12 Round 1 Pro review fixes (`CHANGES_REQUIRED` -> fixing failed/dir-only stamp IDs in `T-019`/`T-044`/`T-045`/`T-046` & `T-085`/`T-086`, separating `T-095` HAR feed replay vs Nov 18 HTML collector check, fixing `PAPER_OUTLINE` Table 7 to `18` native + `gsquant` [`19` `ENGINE_MODULES`], adding `T-096` `DONE` & `T-099`/`T-100`/`T-101` unmerged branches, replacing fragile raw checklist line numbers with section+title citations, fixing 3-column `Active Work` board template, harmonizing all `17` SQLite stores under `AQR-EGX/data/`, adding `year = {n.d.}` on `AQR_Duemig_LSTM` + mandatory BibTeX checks, syncing `AQR_P054` `2018`, fixing `16 HTTP(S)`, `arm4` `NOT_ENCOUNTERED`, `K`-window mean draws, and `c09508` denominators, plus `.bak` provenance note). Ready to commit and re-run `scripts\verify.ps1 -Task T-097`.
- 2026-11-19 19:04 Cairo Antigravity / Orchestrator (Argon) + Execution model: claimed unused `T-097` (`T-096` observed claimed concurrently in `AQR-EGX-wt\T-096`), created worktree `AQR-EGX-wt\T-097` on `task/T-097` from `6ea1b607c000154710bfa05f3af4151b6a1fd670`, initialized task record.

## Next action
Commit Round 1 review fixes on `task/T-097`, run `scripts\verify.ps1 -Task T-097` on a clean tree, and submit to the independent read-only `research` (`Model: pro`) reviewer for Round 2 audit.
