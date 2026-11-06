# T-048 — Bounded verification of the historical market-data acceptance pack

Status: REVIEW_REQUIRED (r2 repairs complete; bundle 4 re-closes the delivered chain after a late LF manifest correction. Focused checks PASS, focused re-review requested from Claude. Not DONE, not accepted, not integrated or pushed.)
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

- [x] Every finding F-01…F-12 has a disposition with evidence (r2 `REVIEW_DISPOSITIONS.md`).
- [x] Financial checks: close-vs-VWAP comparison and "x1000" diagnosis removed; S21 valid close≠VWAP → `PASS`;
      VWAP `[low, high]` band implemented; declared-unit evidence required or `UNKNOWN`; scale anomaly only `WARNING`.
- [x] Missing/malformed inputs explicit: all 15 E and 6 C reviewer cases produce `UNKNOWN`/`NOT_APPLICABLE`/
      `INVALID`/structured outcomes, no traceback and no silent pass.
- [x] PASS semantics: six-state vocabulary, full `RULES` registry, `EXTERNAL_REFERENCE` rules never unqualified
      `PASS`; identity keyed by `security_id`, session dating under the declared offset (D05a/D05b/D06/D10).
- [x] Scorer: 39 × 13 = 507 enforced cells, 51 anchors, 19 row/value reason pins; empty/incomplete keys,
      missing/duplicate cells and foreign metadata rejected; 24 sampled previously-unchecked cells caught.
- [x] Every new run identifies exact checker, scorer, fixtures, answer key and configuration via a preserved
      per-run declared-input manifest with before/after verification; no retroactive identity claims.
- [x] Documentation corrected; genuine initial behavioural failures separated from missing expectations and the
      T09 wording test; demo-resource overclaims removed; stale counts corrected.
- [x] Reviewer's reproducers (RED 65/65, GREEN E/C/D/G), 13/13 constant mutants and scorer mutations run
      through `verify.ps1`; RED evidence preserved.
- [x] Focused re-review request for Claude prepared (`<r2>\REREVIEW_REQUEST_CLAUDE.md`); status `REVIEW_REQUIRED`.
- [ ] Independent re-review completed and owner acceptance — **deliberately open**; this writer does not accept it.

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
| 2026-11-06 21:30 | PASS | `HEAD 029a4df4… (0 changed paths)` | `python <r2>\checker\run_bundle.py --packet-root <r2> --run-id r2_final_04` | `runs\20261106T213019352Z_9d4606_029a4df4\stamp.json` — **definitive** delivered chain (LF manifests), root identity `3c006a3e…`, 10/10, 551 cells, before/after identical, 23 declared inputs |
| 2026-11-06 13:56 | PASS | `HEAD 721f14fe… (0 changed paths)` | `python <r2>\checker\run_bundle.py --packet-root <r2> --run-id r2_final_03` | `runs\20261106T135621301Z_30a5d5_721f14fe\stamp.json` — superseded by bundle 4, root identity `8d989c74…`, 10/10, 551 cells |
| 2026-11-06 13:49 | **FAIL (expected)** | `HEAD 8758a1ea… (0 changed paths)` | `python <r2>\checker\run_bundle.py --packet-root <r2> --run-id r2_final_01` | `runs\20261106T134938747Z_c11e68_8758a1ea\stamp.json` — negative control: reuse of an existing run ID refused, nothing overwritten |
| 2026-11-06 13:48 | PASS | `HEAD 8758a1ea… (0 changed paths)` | `python <r2>\checker\run_bundle.py --packet-root <r2> --run-id r2_final_02` | `runs\20261106T134825552Z_17ae9d_8758a1ea\stamp.json` — bundle 2, 10/10, root identity `2b8b407a…` |
| 2026-11-06 13:47 | PASS | `HEAD 8758a1ea… (0 changed paths)` | `python <r2>\checker\run_bundle.py --packet-root <r2> --run-id r2_final_01` | `runs\20261106T134707017Z_955516_8758a1ea\stamp.json` — bundle 1, 10/10, 551 scored cells, root identity `2b8b407a…` |
| 2026-11-06 13:35 | PASS | `HEAD 8758a1ea… + dirty-digest e3b0c442… (0 changed paths)` | `python <r2>\checks\review_repro_GREEN.py --work <scratch>\green_work --out <r2>\evidence\green\REPRO_AFTER.json` | `runs\20261106T133527877Z_d09572_8758a1ea\stamp.json` — **GREEN**, E/C/D/G cases |
| 2026-11-06 12:51 | PASS | `HEAD 2ecfcf1… + dirty-digest 5a2baba3…` | `python <r2>\checks\review_repro_RED.py --work <scratch>\red_work --out <r2>\evidence\red\REPRO_BEFORE.json` | `runs\20261106T125118645Z_cd9c2f_2ecfcf10\stamp.json` — **RED**, 65 reviewer cases reproduced, 0 differences |
| 2026-11-06 12:09 | PASS | reviewer's own state | `python <review>\checks\review_checks.py …` | review folder `stamps\T-048\runs\20261106T120915631Z_40b225_2ecfcf10` |

Exact per-run identities, preserved manifests and stamp/log copies: `<r2>\evidence\runs\INDEX.md`,
`<r2>\evidence\runs\<run-id>\RUN_IDENTITY.json`. All r2 runs: `resources.ok=true`, `runtime_ok=true`,
`state_differences=[]`, `environment.unexpected=[]`, CPython 3.12.14.
Bundles 1–2 precede a documentation count correction; bundle 3 precedes a late portability correction
(`Path.write_text()` emitted CRLF into `INPUTS_FINAL.sha256` and per-run ledgers, so plain
`sha256sum -c` failed although `identity.verify_ledger()` was unaffected). `run_bundle.py` now writes
ledger bytes, the root manifest was regenerated with LF, and **bundle 4 is the definitive identity for
the delivered static chain**: `MANIFEST.sha256` `23722e26…`, `INPUTS_FINAL.sha256` `f655dec0…`,
`FINAL_EVIDENCE.sha256` `43230202…`, root identity `3c006a3e8c55f313c…`. All four delivered manifests
verify with plain `sha256sum -c`; bundles 1–3 per-run ledgers are preserved unchanged (CRLF). Full
disposition in `<r2>\RESULTS.md` "Post-bundle-3 correction" and `<r2>\evidence\runs\INDEX.md`. HEAD
changed `8758a1ea` → `721f14fe` → `029a4df4` only through bookkeeping commits of this task record;
no code or fixture lives in git. No expectation, verdict or matrix cell was weakened.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-06 | ID union T-001…T-046 across refs, task files, worktrees and stamps; T-048 unused | WorkBuddy AI | original task record §ID discovery |
| 2026-11-06 | Reviewer's 144-file ledger verified byte-identical before and after the RED reproduction | WorkBuddy AI | `<r2>\evidence\red\REPRO_BEFORE.json` (`pins`, `pins_after`) |
| 2026-11-06 | Original packet and reviewed candidate re-verified unchanged before AND after r2 repairs | WorkBuddy AI | `<r2>\PROVENANCE.md` |
| 2026-11-06 | RED → GREEN: all E/C/D/G reviewer cases repaired; 0 harness errors; pins OK before and after | WorkBuddy AI | `<r2>\evidence\red\REPRO_BEFORE.json`, `<r2>\evidence\green\REPRO_AFTER.json` |
| 2026-11-06 | Focused regression 10/10 on both bundles; 13/13 constant mutants killed; 24/24 sampled previously-unchecked matrix cells enforced; 507 cells scored | WorkBuddy AI | `<r2>\evidence\runs\r2_final_01\regression.json`, `score.json` |
| 2026-11-06 | Both bundles have identical declared-input ledger sha256 `0d5898bd…` and root identity `2b8b407a…`; before/after verification identical; reuse of a run ID is refused | WorkBuddy AI | `<r2>\evidence\runs\INDEX.md`, `RUN_IDENTITY.json`, `VERIFICATION.json` |
| 2026-11-06 | Corrections to mistaken expectations are all strengthenings (`PASS → UNKNOWN/WARNING`, 43 → 507 cells, 4 → 6 verdicts); S04 `FAIL` retained, x1000 reason removed | WorkBuddy AI | `<r2>\REVIEW_DISPOSITIONS.md`, `fixtures\expected\EXPECTED_OUTCOMES.json` → `corrections` |
| 2026-11-06 | Late integrity sweep: `sha256sum -c INPUTS_FINAL.sha256` failed on CRLF trailing bytes; bundles 1–3 ledgers had 25 CR bytes each and were left immutable; bundle 4 ledger has 0 CR bytes and passes plain `sha256sum -c` | WorkBuddy AI | `<r2>\RESULTS.md` "Post-bundle-3 correction", `<r2>\checker\CHECKER_README.md` "Hash manifest line endings", `<r2>\evidence\runs\INDEX.md` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| r1 candidate (hash-pinned, outside git) | Claude Code / claude-opus-5-5 | **CHANGES_REQUIRED**, F-01…F-12 | All 12 addressed with evidence in `<r2>\REVIEW_DISPOSITIONS.md`; RED and GREEN reproductions preserved. |
| r2 candidate (hash-pinned, outside git) | Claude (focused re-review requested) | **not yet reviewed** | `<r2>\REREVIEW_REQUEST_CLAUDE.md`. This writer does not accept its own repairs or mark the task DONE. |

## Log (newest first, times from the stamps)

- 2026-11-06 21:30 WorkBuddy AI: post-handover integrity sweep found CRLF in Python-written hash ledgers.
  Fixed `run_bundle.py` to write bytes, regenerated `INPUTS_FINAL.sha256` and `MANIFEST.sha256` with LF,
  corrected `RESULTS.md` / `REREVIEW_REQUEST_CLAUDE.md` / `CHECKER_README.md`, and ran definitive bundle 4
  (PASS, root identity `3c006a3e…`, 10/10 regression, 551 cells, before/after identical). Historical
  bundles 1–3 ledgers untouched. Status remains `REVIEW_REQUIRED`; still not accepted.
- 2026-11-06 13:56 WorkBuddy AI: documentation count correction; `MANIFEST.sha256` regenerated and
  bundle 3 run (PASS, root identity `8d989c74…`). Bundles 1–2 preserved against their earlier manifest.
- 2026-11-06 13:50 WorkBuddy AI: r2 complete. Two identity-bound bundles PASS (10/10 regression, 551 scored cells,
  identical root identity `2b8b407a…`), GREEN reviewer reproducers PASS, negative-control FAIL preserved. Status
  `REVIEW_REQUIRED`; focused re-review requested from Claude; no integration, push or admission.
- 2026-11-06 13:35 WorkBuddy AI: all F-01…F-12 repairs complete; checker rebuilt with six verdicts and a full
  rule registry; 39 variants; 507-cell answer key; per-run declared-input manifests; documentation corrected.
- 2026-11-06 12:51 WorkBuddy AI: RED evidence captured (stamped PASS, 65/65 cases identical to the reviewer's results)
  **before any repair**; task record set to CHANGES_REQUIRED with the review link and ownership confirmation;
  bookkeeping commit C1 `8758a1ea…`.
- 2026-11-06 12:50 WorkBuddy AI: r2 revision created as a byte-exact 144-file copy; recursive scratch (work dir placed
  inside the candidate by mistake) moved out to a quarantined scratch folder and left there — safe-delete declined.
- 2026-11-06 12:52 (r1) WorkBuddy AI: r1 work completed; nine stamps, status REVIEW, re-review requested.

## Next action

Hand `<r2>\REREVIEW_REQUEST_CLAUDE.md` to Claude (or another independent read-only reviewer) for a focused
re-review of the eleven questions listed there, with findings recorded in the reviewer's own folder and linked
from the Review section above. The writer does not resolve its own findings or mark the task DONE.
