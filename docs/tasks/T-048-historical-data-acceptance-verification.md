# T-048 — Bounded verification of the historical market-data acceptance pack

Status: CHANGES_REQUIRED (independent review verdict; repairs in progress. Not DONE, not accepted.)
Writer: WorkBuddy AI / claude-opus-6, since 2026-11-06 12:45 Cairo   (sole active writer; no handover)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-048   Branch: task/T-048   Base: 2ecfcf10f8366e6c503df0762f87285ac9081a07
Resources: declared — config `<r2>\resources\egxlab.toml`, home `<r2>\resources\home`, mode `demo`.
Both are copies/empty scratch outside the main checkout, its `data\` and the collector output. No production data is read.
The checker imports no `egxlab` code and reads neither config nor home: `resources.ok=true` proves only that the
**harness** resolved its declared demo resources, nothing about the checker (review F-11).
Frontend checks: not needed (no `web/` change; standalone stdlib research tool).

## Ownership confirmation (2026-11-06 14:18)

Before editing, the writer re-read `AGENTS.md` §Start of every session and confirmed:
- this is the single file matching `docs/tasks/T-048-*.md`;
- `git rev-parse --show-toplevel` = `C:\Users\mofah\Desktop\AQR-EGX-wt\T-048`, `git branch --show-current` = `task/T-048`;
- the Writer line above names this client alone, with no handover; the independent reviewer (Claude Code /
  claude-opus-5-5) wrote **only** to its own review folder and explicitly did not edit this record;
- `git status --short` showed exactly one untracked path (this file), whose SHA-256 was
  `45e086dfa7da8a7ec41bf66a9090e41b62efde58bd99565d147aaf3f5f0ed135`, matching the reviewer's §1 pin;
- `docs/WORKER_RULES.md` read. No other worktree was inspected or changed.

## Independent review (linked)

`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_hist_data_acceptance_review_T048_20261106\REVIEW.md`
(sha256 `ec4cf6d43883084286638614b34a4e17ef15cfcbc877539629ad5c83c57b30a0`), reviewer Claude Code /
claude-opus-5-5, 2026-11-06, verdict **CHANGES_REQUIRED**, findings F-01…F-12 (F-01…F-06 blocking).
Reproduction evidence: that folder's `checks/review_checks.py`, `checks/review_checks_results.json`,
`CANDIDATE_FILES.sha256` and the three stamps under `stamps/`. Its stamped check
`20261106T120915631Z_40b225_2ecfcf10` used `-OutRoot` into the review folder and `-Resources test-home`;
those deviations are the reviewer's, not this writer's, and are preserved as historical.

**Reviewer replay distinctions are preserved and NOT reclaimed:** runs 1, 3, 7, 8, 9 were reproduced by hash;
run 2 was inferred (standalone scoring NOT_RUN); runs 4–6 cannot be established by hash because the interim
manifest was overwritten. This revision does **not** retroactively claim exact identities for those runs.

## Goal

Repair the standalone historical market-data acceptance tool against every review finding, without weakening
expectations, then prepare a focused re-review by Claude. No data is admitted.

## Scope

Editable:
- `docs/tasks/T-048-historical-data-acceptance-verification.md` (this file, bookkeeping only).
- **New revision only**: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_hist_data_acceptance_candidate_T048_r2_20261106\`
  (`checker/`, `checks/`, `fixtures/`, `evidence/`, docs, manifests).
- Scratch space outside the candidate: `outputs\aqr_hist_data_acceptance_r2_scratch_20261106\`.

Read only / preserved unchanged:
- Original packet `outputs\aqr_hist_market_data_acceptance_20261106_1145\` (20/20 hashes `OK`).
- Reviewed candidate `outputs\aqr_hist_data_acceptance_candidate_T048_20261106\` (34/34 + 26/26 + reviewer's
  144-file ledger, all `OK`).
- The review folder and all nine existing stamps in `outputs\tasks\T-048\runs\`; the reviewer's three stamps.
- `AGENTS.md`, `CLAUDE.md`, `docs/WORKER_RULES.md`, `scripts/verify.ps1`, `src/egxlab/config.py`,
  `config/egxlab.example.toml` (copied, not edited), `docs/tasks/README.md`.

Out of scope:
- No change to `src/`, `tests/`, `web/`, `config/` in the repository, no integration, no push, no merge,
  no `docs/evidence/` edit.
- No full repository suite, no install, no live market collection, no purchase, no production/real data.
- No engine, news, shared-tooling or active-worker file; worktrees `T-045`, `T-046`, `T-037`, `T-028` untouched.
- No admission, quarantine override, permission decision, calendar confirmation or investment validation.
- This writer does **not** mark the task DONE or accepted. Final status is `REVIEW_REQUIRED`.

## Acceptance

- [ ] Every finding F-01…F-12 has a disposition with evidence (r2 `REVIEW_DISPOSITIONS.md`).
- [ ] Financial checks: close-vs-VWAP contradiction and "x1000-style" diagnosis removed; valid close≠VWAP
      counterexamples pass; VWAP band implemented; unit claims need declared-unit evidence or `UNKNOWN`.
- [ ] Missing/malformed inputs explicit: NaN/infinity, invalid values, missing columns, empty tables, zero-byte
      registers; invalid input, legitimate empty populations, not-applicable and missing evidence distinguished.
- [ ] PASS semantics: `INTERNAL` vs `EXTERNAL_REFERENCE` vs `NOT_AUTOMATIC`; no externally dependent rule returns
      an unqualified `PASS`; session dating and identity keyed as implemented.
- [ ] Scorer: full sample-by-rule matrix including applicability; empty/incomplete keys, missing/duplicate cells
      rejected; wrong outcomes in previously unchecked cells caught; answer key separate from checker inputs.
- [ ] Every new run identifies exact checker, scorer, fixtures and configuration, with a preserved per-run declared
      input manifest and before/after verification; no retroactive identity claims.
- [ ] Documentation corrected: genuine initial behavioural failures separated from missing expectations and wording
      tests; demo-resource overclaims removed; stale counts corrected.
- [ ] Reviewer's reproducers and appropriate mutations run through `verify.ps1`; RED evidence preserved.
- [ ] Focused re-review request for Claude prepared; stop at `REVIEW_REQUIRED`.

## Owner decisions

- 2026-11-06 "Repair T-048 using the independent review at …\REVIEW.md. Read AGENTS.md, the task record, the
  complete review and its reproduction evidence. Confirm exclusive ownership of T-048 before editing. Status remains
  CHANGES_REQUIRED. Do not integrate, push or use this tool to admit data." — owner request.
- 2026-11-06 "Preserve the original packet, reviewed candidate and all existing evidence unchanged. Create a new
  candidate revision." — owner request.
- 2026-11-06 "Do not weaken expectations to make results pass; explain any correction to a mistaken expectation."
  — owner request.
- 2026-11-06 "Record the review link, finding dispositions, exact final identities, measured outcomes and remaining
  blind spots. Prepare a focused re-review request for Claude. … Stop at REVIEW_REQUIRED." — owner request.

## Bookkeeping-only paths

This file is the only repository path edited. All tool, fixture and evidence changes live in the r2 candidate
outside the repository. This file was committed as a bookkeeping commit before the r2 stamped runs, so those
stamps record a clean `HEAD` with no dirty digest; the final status/measurement edit is a second bookkeeping commit
and changes no code.

## Checks (stamps only, newest first)

Historical r1 runs (identity `HEAD 2ecfcf10f8366e6c503df0762f87285ac9081a07 + dirty-digest 9237902f…`):
nine stamps `20261106T104637119Z_24662f_2ecfcf10` … `20261106T110755467Z_93a02e_2ecfcf10` under
`outputs\tasks\T-048\runs\`; run 3 `…105248995Z_fd5c4c_2ecfcf10` is the preserved 4/9 FAIL.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-06 12:51 | PASS | `HEAD 2ecfcf1… + dirty-digest 5a2baba3…` | `python <r2>\checks\review_repro_RED.py --work <scratch>\red_work --out <r2>\evidence\red\REPRO_BEFORE.json` | `runs\20261106T125118645Z_cd9c2f_2ecfcf10\stamp.json` — **RED**, 65 reviewer cases reproduced, 0 differences |
| 2026-11-06 12:09 | PASS | reviewer's own state | `python <review>\checks\review_checks.py …` | review folder `stamps\T-048\runs\20261106T120915631Z_40b225_2ecfcf10` |

r2 verification stamps are recorded in `<r2>\evidence\final\RUN_LOG.md` and appended here at handover.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-06 | ID union T-001…T-046 across refs, task files, worktrees and stamps; T-048 unused | WorkBuddy AI | original task record §ID discovery |
| 2026-11-06 | Reviewer's 144-file ledger verified byte-identical before and after the RED reproduction | WorkBuddy AI | `<r2>\evidence\red\REPRO_BEFORE.json` (`pins`, `pins_after`) |
| 2026-11-06 | Original packet and reviewed candidate re-verified unchanged before r2 repairs | WorkBuddy AI | this file, §Scope |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| r1 candidate (hash-pinned, outside git) | Claude Code / claude-opus-5-5 | **CHANGES_REQUIRED**, F-01…F-12 | Linked above; dispositions in `<r2>\REVIEW_DISPOSITIONS.md`. Repair in progress; re-review to be requested. |
| — | Claude (focused re-review) | not yet reviewed | This writer does not accept its own repairs. |

## Log (newest first)

- 2026-11-06 14:55 WorkBuddy AI: RED evidence captured (stamped PASS, 65/65 cases identical to the reviewer's results)
  before any repair; task record set to CHANGES_REQUIRED with the review link and ownership confirmation; bookkeeping commit.
- 2026-11-06 14:50 WorkBuddy AI: r2 revision created as a byte-exact 144-file copy; recursive scratch (work dir placed
  inside the candidate by mistake) moved out to a quarantined scratch folder and left there — safe-delete declined.
- 2026-11-06 12:52 WorkBuddy AI: r1 work completed; nine stamps, status REVIEW, re-review requested.

## Next action

Complete the r2 repairs and focused stamped verification, append the r2 stamps here, set Status to
`REVIEW_REQUIRED`, and hand `<r2>\REREVIEW_REQUEST_CLAUDE.md` to Claude for a focused read-only re-review.
