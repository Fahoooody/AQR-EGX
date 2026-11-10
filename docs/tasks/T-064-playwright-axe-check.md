# T-064 — Repeatable Playwright + axe frontend check

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-064   Branch: task/T-064   Base: 405b9db
Resources: test-home (the check seeds a fresh DEMO home inside verify.ps1's run home; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, the full vitest suite and the new
e2e check through verify.ps1.

## Goal
Turn the 2026-11-08 one-off browser baseline (`outputs\aqr_open_source_trials_20261108\bench_ui.py`, `ui_axe.json`)
into a repeatable check in the repository: pinned tool versions, an isolated DEMO home, every one of the nine views at
desktop (1440x900) and phone (390x844) widths, the destination route and level-1 heading asserted, results retained
outside the worktree, new accessibility findings failing the check and known findings tracked in a ledger until they
are repaired (and failing the check once repaired, so the ledger is kept honest).

## Scope
Editable:
- docs/tasks/T-064-playwright-axe-check.md (this file)
- web/package.json, web/package-lock.json (exact dev pins: @playwright/test 1.63.0, playwright-core 1.63.0,
  @axe-core/playwright 4.13.0; one playwright-core version resolves)
- web/e2e/** (Playwright config, global setup, the check, the known-findings ledger)
Read only: everything else. The four accessibility findings themselves are repaired in later slices, each removing its
ledger entries.
Out of scope: fixing findings, screen-reader, touch, light theme, RTL, non-default app states, manual contrast over
gradients, browser downloads (the installed Microsoft Edge is used through Playwright's `msedge` channel).

## Acceptance
- [x] `npm --prefix web run e2e` through verify.ps1 seeds a DEMO home under the run's EGXLAB_HOME, serves this
  worktree's build on a free local port (refusing unless PYTHONPATH is this worktree's src), and scans 18 view/width
  pairs with axe WCAG 2.x A/AA tags.
- [x] Each scan asserts the address names the view and the main level-1 heading is the view's name; no document
  horizontal overflow; no uncaught page error.
- [x] Results (one JSON per scan, a summary, screenshots) are written under the run folder, never into the worktree.
- [x] A violation not in `web/e2e/known-a11y.json` fails; a known entry with more nodes fails; a known entry no longer
  found fails with "repaired: remove it from the ledger".
- [x] The ledger is seeded from a run at the base commit and its entries are compared with the 2026-11-08 baseline's
  four finding classes; differences (axe 4.10.3 there, 4.13.0 here) are recorded.
- [x] Typecheck, build and vitest still pass (vitest does not pick up e2e files).

## Owner decisions
- 2026-11-10 "Yes, integrate T-064" (owner, Claude Code session): names Claude Code / Opus 5.5 integrator of 5fdda62
  (records a7c1889 and this one) into claude/egx-quant-lab-build-xrej1s. Local integration only, no push.
- 2026-11-10 "Playwright+axe check" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: T-062 and T-063 are another writer's (branches and worktrees exist); no T-064 on any
  branch, worktree, outputs folder or vault note (writer's check).
- Dependencies: packages came from the public npm registry (tarballs from the local npm cache where present); no
  browser download, no shared-install change.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 06:14-06:17 | PASS DETACHED ACCEPTANCE: typecheck; test (39 files, 663 passed); build; e2e (25 passed, 1.1 min) | d6e1bbf (integration merge, code identical to 5fdda62), detached worktree AQR-EGX-wt\T-064-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | d10d00, ddead0, a988ed, e0fed7 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-064\runs\20261110T061609407Z_e0fed7_d6e1bbf1`) |
| 2026-11-10 05:52-05:54 | PASS FINAL: typecheck; test (39 files, 663 passed); build; e2e (25 passed: 18 scans, 6 ledger cases, ledger validation; 59.6 s); no app server left running | 5fdda62, clean | npm --prefix web run typecheck / test / build / e2e | 0c3809, 14c2e5, 93ec9d, 0b0a92 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-064\runs\20261110T055310832Z_0b0a92_5fdda62a`) |
| 2026-11-10 05:46-05:49 | PASS: typecheck; test (39 files, 663 passed); build; e2e (23 passed: 18 scans + 5 ledger cases, 58.2 s) | 220f496, clean | npm --prefix web run typecheck / test / build / e2e | d75c8d, afc9ac, e261e6, 8422d9 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-064\runs\20261110T054746874Z_8422d9_220f4966\e2e\summary.json`) |
| 2026-11-10 05:44 | PASS: e2e, 18 passed with the seeded ledger | 405b9db + uncommitted web/e2e, package pins | npm --prefix web run e2e | 269784 |
| 2026-11-10 05:42 | FAIL as intended: empty ledger, 12 of 18 scans failed on their findings (the real "new finding fails" path); the ledger was seeded from this run | 405b9db + uncommitted | npm --prefix web run e2e | dd4497 |
| 2026-11-10 05:41 | FAIL: setup read the session mode outside the API envelope (`data.mode`); fixed | 405b9db + uncommitted | npm --prefix web run e2e | 6a057d |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 | Ledger vs the 2026-11-08 baseline (axe 4.10.3): the same 20 view/width/rule entries and node counts, except the phone Advanced workspace color-contrast node (dockview tab `#dv-tab-3`), which axe 4.13.0 reports as incomplete (29 incomplete contrast nodes on that view) rather than a violation. Undecided, not repaired: the manual contrast item stays open. Not covered: screen reader, touch, light theme, RTL, other app states; the e2e TypeScript is transpiled by Playwright but not typechecked by tsc (no @types/node in the project) | Claude Code / Opus 5.5 | `outputs\tasks\T-064\runs\20261110T054202846Z_dd4497_405b9db0\e2e\scans` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 5fdda62 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT, no remaining findings (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-064\REVIEW_220f496.md`, "Confirmation on 5fdda62") | Reviewed commit equals the last code-changing commit. |
| 220f496 | same reviewer | ACCEPT_WITH_MINOR, 7 minors: (1) kill stops only the launcher; (2) home view and a single h1 not asserted; (3) networkidle without reduced motion; (4) ledger entries not validated; (5) axe incomplete not gated; (6) hardcoded interpreter, fetch without timeout; (7) e2e not typechecked | (1)-(4) and the fetch timeouts fixed in 5fdda62. Recorded: (5) deliberate, undecided results stay a manual item; (6) the interpreter is verify.ps1's -Python default; (7) no @types/node in the project; networkidle kept; an orphan server remains possible only if verify.ps1 or Node is killed before teardown. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: integrated locally, merge d6e1bbf (code identical to 5fdda62); detached acceptance PASS; DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: 220f496 check and ledger; 5fdda62 review minors. Final stamps PASS on 5fdda62; status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: task created at base 405b9db; worktree task/T-064; dev dependencies pinned.

## Next action
Owner: agree to remove the worktrees AQR-EGX-wt\T-064 and AQR-EGX-wt\T-064-check (branch task/T-064 stays); push awaits the owner's approval.
