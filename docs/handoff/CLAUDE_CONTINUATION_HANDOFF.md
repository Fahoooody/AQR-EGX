# EGX Quant Lab: continuation handover (current state)

This describes the state **now**. The 2026-10-05 handover (decisions, sources, component map, Drive mirroring notes) is kept
unchanged as a separate record in `docs/handoff/history/CLAUDE_CONTINUATION_HANDOFF_2026-10-05.md`, with the interrupted-work
note `docs/handoff/history/WIP_2026-10-06.md`. Where they disagree with this file, this file wins.

## 0##. 2026-10-25: DR-013A stage T2 (ratio forms) integrated and committed (resume here for notices)
- **What:** T2 of the owner-approved DR-013A revision 2. It was built in an isolated copy of `c01f06b` and independently
  reviewed, then integrated at the owner's instruction "integrate the reviewed T2 patch into AQR-EGX: apply it, run the full
  suite once, update the handoff and READINESS, and commit". The commit's message begins "DR-013A T2".
- **Files:**
  - new `config/ratio_templates.json` and `config/number_words.json`;
  - `src/egxlab/ops/ca_notice.py` and `src/egxlab/staging/notice_events.py`;
  - new `tests/unit/test_ca_ratio_forms.py` (102 tests);
  - the READINESS row "Corporate-action notices";
  - evidence in `docs/evidence/dr013a_t2_2026-10-25/`.
- **Behaviour:**
  - `bonus-words/1` (EN one to twenty) and `bonus-decimal-per-share/1` (EN, AR) are matched against closed, hash-frozen
    templates;
  - decoys are judged in the text basis around the quote. A template that matches but fails a check refuses the quote. A words
    quote has no digits; a decimal quote states exactly one number;
  - `parallel_versions`: one record per action. Each version has its own capture, text basis, `linkage_quote`, terms and
    dates, and `all_captured_versions_included` is required;
  - TERMS_CONFLICT is recorded and withheld; DATE_NOT_COMPARABLE is disclosed;
  - `cross_version_discrepancies` are kept verbatim and never used.
- **Lead ruling:** every record using a T2 convention evaluates `NOT_TESTED: FRACTIONAL_HANDLING_NOT_RECORDED` until T3 exists.
  DR-013 D7 forbids testing while a fractional clause is unhandled.
- **Unchanged:** v1 and T1 behaviour; `test_ca_notice.py` and `test_ca_transcript.py` are unchanged.
- **Review:** Opus `general-purpose`, read only.
  - **Round 1:** 2 HIGH (compound-guard bypass; decoys hidden by trimming a quote), 2 MEDIUM, 4 LOW. All fixed except one
    false LOW (L4), which the reviewer withdrew.
  - **Round 2:** commit-ready after MEDIUM A (unit or currency across separators and diacritics). It and LOWs 1–5 are fixed
    and tested.
  - **Open:** LOW 6. A parallel is linked to the security, not to this action. For the owner, with T4.
  - Details: `docs/evidence/dr013a_t2_2026-10-25/review/DISPOSITION.md`.
- **Delegation (actual):**
  - Opus lead at medium effort: spec, config, rulings, review-fix code, mutants;
  - Haiku `general-purpose`: the first implementation and the r1 test updates;
  - Opus `general-purpose`: review.
  - No setting changed.
- **Checks:**
  - focused 7-file run in the copy: 347 passed, 1 failed;
  - **full suite on the integrated checkout: 2187 passed, 4 skipped, 1 failed** (23:05);
  - the one failure is `test_collection_adapter.py::test_real_collector_state_imports_idempotently_and_reconciles`, which
    fails identically on unchanged `c01f06b`. It reads the owner's live collector state: 258 row mismatches on the newer
    capture `20261023T173017779980Z_314`. It is unrelated to notices and is an open follow-up.
- **State of the notice work:**
  - no real notice, transcript, verification or registry entry exists; the COMI pilot was not run;
  - coverage is NOT_EVALUATED, eligibility is unchanged, and P0's zero eligible series stands.
- **Next:**
  - T3, fractional handling (approved, not started);
  - T4, the linkage artifact (owner). It must also decide how the Arabic version, which names neither the ISIN nor the
    English legal name, can satisfy the parallel `linkage_quote`, and LOW 6;
  - the DR-013A header still reads "PROPOSED"; that is a stale label;
  - the full delivery folder, including probes, mutants and the manifest, is
    `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/dr013a_t2_ratio_forms_20261025`.

## 0#. DEPLOYED 2026-10-19 (evening): live site serves `ebf3592` (readiness fixes `69e9e43` + test repair `8617ce6`)
- **URL:** http://127.0.0.1:8765/
- **Bundle:** `assets/index-D7WeKJ1c.js` (sha256 `1d458952…`), `index-CPhdD_Sp.css` and `index.html` (`ddbc78e9…`). Served
  equals the build.
- **Rollback:** the `9318629` build in `%LOCALAPPDATA%\Temp\aqr_dist_rollback_9318629_20261019212131`.
- **Launch:** the server was found stopped, probably after a reboot. It was started with the recorded configuration,
  unchanged: REAL, home v14, staging v11, `collector_bridge_v1`, the collector root, port 8765, `--no-browser`. Launcher PID
  30820, detached and minimised.
- **Live checks.** Visual checks are screenshots; structural checks use the DOM and a scroll spy; the rest is automated
  only.
  - Simple 1440x900, dark and light: a keyboard focus ring and coloured decision rules are visible (visual).
  - Superseded COMI/INFI: the explanation appears once (visual and structural).
  - Desktop and mobile picks: the heading scrolls to the top once, after loading; a re-pick scrolls again; Find, resize
    and Back do not re-scroll the detail (structural).
  - Terminal at 375x812 (visual and structural).
  - Navigation, REAL labels and Cash are available; nothing was submitted.
  - No console errors; GET only; no layout writes.
  - Automated only: a data-refresh re-scroll, unknown codes, CONTRADICTED, and the error state.
- **Preference writes:** the browser-local theme was toggled and restored to dark.
- **Detail:** `docs/evidence/ui_2026-10-19/deployment_20261019_live_fixes.md`.

## 0+++. 2026-10-19: readiness fixes verified, test reliability repaired (`8617ce6`) (deployed, see 0#)
- **Readiness fixes `69e9e43`** (evidence `436247e`): complete in code and tests; not deployed.
- **Frontend test reliability `8617ce6`:**
  - **Problem:** `usability.test.tsx` timed out intermittently at the 5 s default.
  - **Cause:** CPU contention from about 15 parallel jsdom workers on a 16-thread machine, confirmed by an independent
    Opus review (medium). It was not cleanup, leaks, shared state or hidden waits. The baseline and final trees behave
    alike.
  - **Repair:**
    - `vite.config.ts` gets `test.maxWorkers: "50%"`;
    - the 5 full-App usability tests get a measured `FULL_APP_TIMEOUT_MS = 15_000`;
    - no assertions changed and nothing was skipped; each `findBy`/`waitFor` keeps its 1 s wait.
  - **Routing:** Sonnet implemented; Opus reviewed, and its F1 is addressed.
- **Committed-tree checks (`git archive 8617ce6`, local binaries, no npx):**
  - targeted 3 files, 89 passed; tsc 0; vite build 0;
  - ONE full suite: 25 files, 308 passed in 20.4 s, with the slowest usability test at 2.7 s.
  - Reproduce from a `web/` copy with `./node_modules/.bin/vitest run --reporter=verbose`.
- **Still needed on the live site, after an owner-authorized deploy:**
  - the Simple view at 1440x900 in dark and light: the focus ring, the coloured answer rules, and the "Current" chip, which
    is blue in Simple dark;
  - the superseded COMI.CA/INFI.CA copies, where "not decided" should be stated once;
  - wide- and narrow-screen picks landing on the detail heading;
  - Terminal `?panel=candidates` at 375x812;
  - all requests GET.
- **Evidence:** `docs/evidence/ui_2026-10-19/test_reliability/`.

## 0++. LATEST 2026-10-19: readiness live fixes committed as `69e9e43` (frontend only; NOT deployed)
- **What:** Qwen's three fixes for the defects found in the 19 Oct live check, in 5 `web/` files:
  - the Simple-view mount gets the terminal tokens via a scoped `.rd-context`, so the focus ring and answer rules show;
  - the Detail heading scrolls into view once per pick, after the data loads, with `block:start` at every width;
  - "Not decided on this copy" no longer repeats itself.
  Integrated from patches 01 and 02. `all-in-one` and the verification-only patch 03 were NOT applied.
- **Review and routing:**
  - an Opus `egx-reviewer` at medium effort: commit-ready, no HIGH or MEDIUM findings;
  - its LOW finding F1, an untested scroll-once guard, was closed by a Sonnet `egx-implementer` test, mutation-checked;
  - mutations of the guard, `nearest`, the data wait and `.rd-context` are all caught.
- **Committed-tree checks (`git archive 69e9e43`, autocrlf=false):**
  - tsc 0; focused 6 files, 160 passed; build OK, and `.rd-context` is present in the CSS;
  - full suite: 2 failed / 306 passed, then 1 failed / 307 passed of 308.
  - The failures are only `usability.test.tsx` timeouts at about 5.2-5.7 s under full-suite load; the file passes 11/11
    alone. The reviewer saw the same flakiness on the unpatched baseline. Follow-up: raise those tests' timeout, or
    reduce their cost.
- **Not deployed.** The live site still serves `9318629` (bundle `index-DM-tknDE.js`). After an owner-authorized deploy,
  these live checks are still owed:
  - the Simple view at 1440x900 in dark and light (the "Current" chip is now blue in Simple dark: `--real` versus the
    terminal's purple);
  - the superseded COMI.CA/INFI.CA copies;
  - GET-only requests;
  - Terminal `?panel=candidates` at 375x812.
- **Evidence:** `docs/evidence/ui_2026-10-19/readiness_live_fixes/`.

## 0+. DEPLOYED 2026-10-19: local website serves the readiness UI (`9318629`) at http://127.0.0.1:8765/
- **Deployed:** the frontend of `9318629` (evidence and handoff in `4b4d6ad`). Bundle `assets/index-DM-tknDE.js` (sha256
  `7dcbef87…a847b513`), `index-CVAronKq.css` and `index.html` (`1223a11e…`). Served equals the build.
- **Launch:** the configuration of section 0 is unchanged: REAL, home v14, staging v11, bridge `collector_bridge_v1`, the
  collector root, `--no-browser`, port 8765. Launcher PID 55172, detached and minimised.
- **Rollback:** `%LOCALAPPDATA%\Tempqr_dist_rollback_26b5c95_20261019000338`. Copy it over `web/dist`.
- **Live checks (desktop Simple inline and mobile Terminal):**
  - The two decisions are separate.
  - The unresolved wording is not shown as a contradiction.
  - UNKNOWN basis is a separate field.
  - Keyboard selection works.
  - Picking the same candidate again scrolls (mobile, `block:start`).
  - Loading states show.
  - Cash entry is available and was not submitted.
  - No console errors; GET only.
  - Unknown codes, a CONTRADICTED outcome and the error state are covered by tests only, because the live data lacks them.
- **New limitations:**
  - In the Simple-view inline mount, the terminal tokens (`--t-focus`, `--t-accent`) are undefined, so there is no row focus
    ring and no coloured answer rule.
  - The "Not decided on this copy" answer repeats one explanation three times.
  - On wide screens, a pick lands near the detail's bottom (`nearest`).
- **Detail:** `docs/evidence/ui_2026-10-18/deployment_20261019_readiness.md`.

## 0-. 2026-10-18 (late night): data-readiness UI integrated as `9318629` (deployed 2026-10-19, see 0+)
- **What:** the DeepSeek data-readiness UI with Qwen's polish and R1/R2 repairs, reconciled onto `9952934`, in 13 `web/`
  files. Candidate histories now gives readiness answers. Readiness answers are presented as two separate answers,
  research suitability and recommendation admission, with blockers, provenance and an UNKNOWN basis kept apart.
  - Applied from `COMBINED_UI.patch` in an isolated copy. Only `registry.tsx` overlapped, and only through the hint text.
  - The usability starters, quick-open, deep links and saved layouts are unchanged.
  - The demo entry (`web/readiness-demo.html`, `src/demo/*`) is not in the build.
- **Routing:**
  - implementation by `egx-implementer` (Sonnet, two rounds);
  - independent review by `egx-reviewer` (Opus, medium effort): commit-ready, no HIGH or MEDIUM findings, and its LOW
    finding (unmapped decision status shown verbatim) was fixed;
  - the lead at medium effort; routing settings and tooling WIP untouched.
- **Fixes during integration:** unmapped recommendation codes and decision statuses are now verbatim, and a raw-check
  detail test was added.
- **Checks on the committed tree (`git archive 9318629`):** tsc 0; focused 8 files, 150 passed; full vitest 25 files,
  294 passed; build OK, with no demo in `dist`.
- **Remaining (INFO):**
  - with real backend codes the "shared reason" path never fires (correct but repetitive);
  - two unscoped `table.dt` rules restyle every table (visual only);
  - a wide-screen first pick scrolls before the detail loads;
  - the Simple-view intro text in `pages/System.tsx` still describes the old candidate columns;
  - the vocabulary check found `NO_STAGED_DATA` and `NO_DATA` mapped but never emitted for candidates (harmless).
- **NOT deployed.** The live site still serves `26b5c95` (bundle `index-BEtKEWGo.js`). Deploying needs an owner instruction:
  rebuild `web/dist`, then restart with the recorded launch configuration in section 0.
- **Evidence:** `docs/evidence/ui_2026-10-18/readiness/`.

## 0. DEPLOYED 2026-10-18 (night): local website runs commit `26b5c95` at http://127.0.0.1:8765/
- **Deployed commit and bundle:** `26b5c95` (pilot `03ad9a7` + usability `971335b` + LOW fixes `26b5c95`). Bundle
  `assets/index-BEtKEWGo.js`, sha256 `4d495ebc…aabdefe`. The served bundle equals the build (sha256 compared over HTTP).
- **Launch:** restarted with the same configuration:
  - REAL mode, `--home data/research_home_v14_eventsource_20261018`, `--staging-home data/research_home_v11_candidate_20261016`,
    `--bridge-home data/collector_bridge_v1`, `--collector-root ...\outputs\egx_collection_v1\data`, `--no-browser`;
  - port 8765, a detached minimised window (launcher PID 40916).
- **Checks:**
  - focused 33 tests plus tsc on `26b5c95`;
  - live desktop and mobile checks of Simple/Terminal navigation, zero-report states, Add panel, Candidate histories,
    the Quant/ML workbenches (ML restricted in REAL), the Cash entry (not submitted), REAL labels and keyboard focus;
  - no console errors.
- **Side effect:** the deep-link checks autosaved two Terminal layouts (`term-research`, `term-portfolio`, starter panels)
  in the real home's `ui/layouts-real.json`. These are UI preferences only; "Reset layout" restores the starter layout.
- **Limitation:** Overview history keeps the selected report's own point, but earlier points can come from later
  re-issued reports. It is not fully point-in-time.
- **Detail:** `docs/evidence/ui_2026-10-18/deployment_20261018.md`.

## 0b. 2026-10-18 (night): Simple-view pilot and website usability committed (deployed later, see section 0)
- **Commits** on `claude/egx-quant-lab-build-xrej1s`, after T1 `7e94cc4`:
  - `03ad9a7`: the owner's Simple-view pilot, as is. `docs/APP.md`, 8 `web/src` files and `web/src/simple/*`.
  - `971335b`: the Antigravity usability milestone 1 (v2, accepted), unchanged. 14 `web/src` files.
  - A docs commit with this note and the committed-tree checks.
  - The owner instructed the order: independent pilot review, pilot commit, then usability commit, then checks on the
    committed tree; no deploy.
- **Reviews:**
  - Pilot: `egx-reviewer` (Opus), commit-ready with no HIGH or MEDIUM findings.
  - Usability: independent v2 acceptance plus the lead's integration check.
  - Evidence: `docs/evidence/ui_2026-10-18/`.
- **Checks on the committed trees (`git archive`):**
  - `03ad9a7`: tsc 0; vitest 20 files, 168 passed.
  - `971335b`: tsc 0; focused 27 passed; vitest 21 files, 179 passed; build OK (pre-existing chunk and dynamic-import warnings).
  - Log: `docs/evidence/ui_2026-10-18/committed_tree_checks.log`.
- **NOT deployed.** The live site (`egxlab app`, port 8765) still serves the old `web/dist` from 17 Oct. Rebuilding `web/dist`
  and restarting it needs an explicit owner instruction.
- **Open LOW follow-ups (frontend):**
  - Overview coverage % rounds up (`Overview.tsx:67`; use `Math.floor`).
  - Overview's earlier history points are not as of the selected report's `issued_at` (`Overview.tsx:59`; document it, or
    filter by `issued_at`).
  - The sidebar chip never says "Real mode" (`App.tsx:148`).
  - Portfolio `kept` securities can show the previous report's list during a report switch (`pages/Portfolio.tsx`; reset
    on `rid` change). PLAUSIBLE, not reproduced.
- **Qwen readiness UI:** not bundled; it needs its own acceptance and overlap reconciliation against `971335b`.
- **Remaining uncommitted tooling WIP (owner):** `CLAUDE.md`, `.claude/hooks/`, `.claude/settings.json` and
  `.claude/skills/{caveman,session-checkpoint}/`.

## 0a. CHECKPOINT 2026-10-18 (evening): DR-013A stage T1 DONE, independently reviewed, committed (resume here)

**Repository and code state.**
- **Repository:** `C:\Users\mofah\Desktop\AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`.
- **Base:** `9584990` (DR-013A revision 2, owner-APPROVED 2026-10-18: "approve DR-013A revision 2 as proposed (T1-T3 as
  recommended); for T4 I will supply a further linkage artifact. Implement stage T1 first with an independent review").
- **Stage T1 commit:** the commit after `9584990` whose message begins "DR-013A T1"; `git log -1 -- src/egxlab/ops/ca_transcript.py`
  finds it.
- **The commit contains only:**
  - `src/egxlab/ops/ca_transcript.py` (new) and `tests/unit/test_ca_transcript.py` (new, 40 tests);
  - `src/egxlab/ops/ca_notice.py` and `src/egxlab/staging/notice_events.py` (edited);
  - one appended rule line each in `docs/WORKER_RULES.md` and `.claude/agents/egx-{implementer,reviewer,code-reviewer,scout}.md`;
  - the evidence folder `docs/evidence/quant_platform_2026-10-16/review_dr013a_t1/`;
  - this section.
- **Preserved owner WIP at T1 time** (the Simple-view part was later committed as `03ad9a7`, see section 0): `CLAUDE.md`, `docs/APP.md`, `web/src/*`, `web/src/simple/`,
  `.claude/hooks/`, `.claude/settings.json` and `.claude/skills/{caveman,session-checkpoint}/`.

**What T1 does.** The owner can attach a transcript to a PDF capture that has no text layer.
- **The transcript:** owner-verified, of one page, with an append-only sidecar, a content-hashed text and a re-hashed
  render.
- **Verification** is interactive, owner-only and OWNER_ASSERTED.
- **Quotes:** with `--transcript`, every quote must occur in a current, verified transcript of the same capture.
  `quote_basis` records which one.
- **Evaluation:** `evaluate` adds `NOT_TESTED: TEXT_BASIS_SUPERSEDED` and `REGISTRY_SUPERSEDED`.
- **Unchanged:** v1 records and CAPTURE_BYTES paths.

**Review and disposition.** Full detail is in `docs/evidence/quant_platform_2026-10-16/review_dr013a_t1/DISPOSITION.md`, with
the checks in `lead/checks.md`.
- **Round 1** (Opus `egx-reviewer`, pre-fix): 2 MEDIUM, 3 LOW, 2 INFO, and 3 genuine mutant gaps. The probes reproduced every
  finding before the fixes.
- **Fixes by finding:**
  - F1, a truncated, wrapped or scheme-less footer URL: now refused.
  - F2, Windows NUL, piped or redirected stdin:
    - verify and revoke refuse with exit 2 and write nothing;
    - `GetConsoleMode` is required;
    - revoke needs `I REVOKE <12>`;
    - EOF and Ctrl-C become refusals.
  - F3 and L3, an ISSUER_REGISTERED record on a stale, tampered or ambiguous registry transcript basis: refused at write
    time.
  - F4, an exact retry of a superseding transcribe: now a no-op.
  - F5, the in-process hooks: documented; the barrier is the worker rule.
  - F6: a BOM gets its own message.
  - The M05, M15 and M18 gaps are closed by tests.
- **Rounds 2 and 3** (same reviewer, Opus):
  - L1, a wrapped footer: fixed.
  - L3: fixed.
  - R2-1, a false refusal of `host / Hotline`: fixed by the lead with the one line the reviewer prescribed, then confirmed.
  - S1: test gap closed.
  - **Verdict: commit-ready.**
- **Open, for an owner decision (not a blocker):**
  - **L2 (LOW).** A hidden console (`< CONIN$` from an agent shell) passes the gate, then blocks on the phrase without
    writing. The proposed fix is to also require `GetConsoleWindow() != 0` on Windows. It is untested in the owner's
    Windows Terminal and could lock the owner out. Needs a one-off owner test before it is adopted.
  - **INFO.** A notice body that contains a URL with a scheme on the capture's own host is refused by design (fail-closed).
    It can be raised as a DR-013A clarification if a real notice hits it.

**Checks (lead, final code).**
- Focused 6-file run: **246 passed**. `test_ca_notice.py` is unchanged (62).
- Full suite, `python -m pytest -q -o addopts="" -rs -p no:cacheprovider`: **2086 passed, 4 skipped** (the same
  POSIX and symlink skips as before), 1 warning, in 24:26.
- `egxlab` imports from this checkout.

**Delegation as actually used.** The project agents were not registered at session start, so their definitions were passed
verbatim:
- implementation: `general-purpose` with `model: sonnet`, two rounds;
- review: `general-purpose` with `model: opus`, three rounds, read only;
- lead: Opus at medium effort; automatic model switching stayed off.

**Next (each needs an owner instruction; nothing was started).**
- T2 (ratio templates) and T3 (fractional handling) are approved but not started.
- T4 (COMI linkage artifact) waits on the owner.
- The COMI pilot captures in `data/pilot_dr013_comi_20261018/` stay isolated, with no record.
- v2 (eligibility) is unapproved.
- The L2 owner test is optional.

**Usage policy (owner, 2026-10-18).** Stop implementation at about 96% weekly or 90% five-hour usage.
`mcp__ccd_session_mgmt__get_usage` reads it; it showed 3% and 3% at this session's start.

## 0. Latest: loader integration and the quant platform (2026-10-16, evening)

Branch `claude/egx-quant-lab-build-xrej1s`, pushed: `336719b` (loader repairs and integration), `83e9f70` (its review
repairs), `ac3f16f` (quant platform DR-011: contracts, momentum, pairs, Monte Carlo, workbench UI), `6efed4a` (frontier,
options, fixed income, factors, valuation, LightGBM, and repairs of the `ac3f16f` review). Uncommitted and not ours:
the Simple-view pilot (`docs/APP.md`, `web/src/{App.tsx,ui.tsx,app.test.tsx,pages/*,simple/}`) and tooling
(`CLAUDE.md`, `.claude/*`). Details: `docs/evidence/loader_integration_2026-10-16/README.md`,
`docs/decisions/DR-011-quant-platform.md` (capability matrix), `docs/IMPLEMENTATION_LOG.md`.

**Loader (price candidate v4, COMI/INFI).** One-transaction batches (`Store.tx()` nests as savepoints), one mask policy
shared with the matrix, application raw re-hash and re-parse through `collector_bridge.snapshot` + `verify_blob`,
cross-source reconciliation, an appended provenance clarification (base `6952d8c` vs reviewed `7c2f830`), and the
"Candidate histories" panel. Real run on the new home `data/research_home_v11_candidate_20261016`: both VERIFIED, 13/13
pairs IDENTICAL to the collector's own captures, collector and v4 unchanged. Blocker found: an ISIN-wide BLOCKING
`DATE_CONFLICT` (7 Oct quote vs history close) in that home blocks COMI/INFI close-only research there. Gates unchanged:
basis UNKNOWN, close-only, calendar UNVERIFIED, staleness, identity, permission UNDECIDED, survivorship.
Commands: `egxlab staging price-candidate import|verify-raw|reconcile|provenance|status --review-home <home>`.

**Quant platform.** Engines `momentum` (drives the research runner: replay, trial register, walk-forward, holdout,
DSR), `pairs` (hypothetical shorts), `montecarlo`, `frontier`, `options`, `fixed_income`, `factors`, `valuation`, plus
LightGBM in the DR-010 ML workbench. Every engine is synthetic-verified; none is production-eligible or investment-
validated. Experiments are reproducible records in `<home>/quant_workbench` (demo) or `<home>_quant_workbench`
(real: beside the home, never inside; owner to confirm). Dependencies pinned in the `quant` extra.
- Browser: start the app (`egxlab --mode demo --home <demo home> app`), Research workspace, "Quant workbench" panel:
  pick an engine, fill the generated form, choose synthetic / DEMO / staged data (staged only in real mode with
  `--staging-home`, and only matrix-SUITABLE_LIMITED series), state cost assumptions, Run (confirm). Results show the
  label, limitations, capability chips, summary, charts and tables, CSV/JSON exports and a compare view.
- CLI: `egxlab --mode demo --home <home> quant engines|run|list|show|export|compare|verify` (verify re-hashes every
  saved artifact). Example: `quant run --engine montecarlo --panel '{"kind":"demo"}' --params '{"n_paths":500}' --seed 1`.

**Reviews.** `336719b`: 1 HIGH, 2 LOW, repaired in `83e9f70`. `ac3f16f`: 6 MEDIUM, 4 LOW, repaired in `6efed4a`. `6efed4a`:
3 MEDIUM, 4 LOW, repaired in `1e4c9e7`. `55b7a5f` (`derivatives_lab`, theoretical, hypothetical inputs; reviewed
2026-10-17): 1 MEDIUM, 3 LOW, 5 INFO, 17 of 32 mutants surviving the 53 tests. Repaired, each reproduced first
(`tests/unit/test_quant_review_55b7a5f.py`): D1 stated curve flat in the zero rate beyond its last node; D2 the
expiry-dependent "4/T" SVI bound removed (Lee's `<= 2` stays); D3 zero year fraction refused; D4 numeric choices
normalised and bools refused (shared `ParamSpec.check`); D5/D6 exercise, compounding, swap-rate, exposure and CDS
conventions stated in results. The 16 applicable surviving mutants are now killed. Reported only: D7 seed handling,
D9 WORKER_RULES rule 7 vs DR-011 scope (owner). Record: `docs/evidence/quant_platform_2026-10-16/review_55b7a5f/REVIEW.md`.
**Full Python suite on the final state (`26dc9c7` + these fixes): 1810 passed, 4 skipped, 0 failed** (25 min 34 s).

**2026-10-17 (continuation of the master prompt).** `e58ee79`: quant workbench seeds validated (review D7:
`workbench.check_seed`, [0, 2^63 - 1], refused before anything is recorded) and DR-011's scope of the derivatives
restriction (owner: it applies to trade proposals and execution; theoretical pricing, Greeks, simulations and research
are permitted, without implying instrument availability or trading approval). Reconciliation of the master prompt with
the code, per system, software status kept apart from real-data status:
`docs/research/quant_platform_reconciliation_2026-10-17.md` (no engine is a validated real-data workflow). Next
milestone done in the commit after `e58ee79`: **bounded training-only ML tuning with recorded trials** (master prompt
system 6; DR-010 section 11): `research/ml/tuning.py`, `POST /api/v1/actions/ml-tune`, `GET /api/v1/ml/tunings/{id}`,
"Bounded tuning" in the ML workbench panel. DEMO only; every candidate is an ordinary research run (never the holdout);
the selection-bias note states the trials, the cumulative research runs and tunings on the dataset, and examined
holdouts of overlapping datasets. Implemented by `egx-implementer` (sonnet), reviewed by `egx-reviewer` (opus): 0 HIGH,
2 MEDIUM, 4 LOW, all repaired (record `docs/evidence/quant_platform_2026-10-16/review_ml_tuning/REVIEW.md`).
Broad checks on the final state: full Python suite 1844 passed, 4 skipped, 0 failed; web vitest 168 passed (20 files,
run on the working tree, which includes the uncommitted Simple-view pilot); `tsc --noEmit` clean.
Use: Research workspace > ML workbench > build a dataset > "Bounded tuning": model, comma-separated values per
parameter, objective, Run; then evaluate the selected parameters once with an explicit holdout run (counts as a look).

**Open items.** (1) The v11 DATE_CONFLICT (collection adapter) decides whether COMI/INFI research is possible in the
newest home. (2) Restricted historical runs of the engines need SUITABLE_LIMITED staged series. (3) Owner decisions:
the real-mode quant register location; source permissions; calendar verification. (4) Real calibration of options,
curves or credit stays blocked without admitted quotes. (5) The QuantLib reuse trial stays under correction: not
integrated.

**Verification milestone (2026-10-17, commit after `0d05878`).** `tests/unit/test_quant_verification.py` (43 cases,
SYNTHETIC EVIDENCE ONLY) checks max Sharpe against the closed-form tangency portfolio and a brute-force grid, the
momentum liquidity screen and walk-forward chronology, the pairs thresholds, fills and costs by hand, Monte Carlo
dependence (correlation; block-bootstrap lag-1 = phi(1 - 1/L); no block across a gap) and `egxlab quant verify` damage
detection. No engine defect found, no engine code changed. Worker `egx-implementer` (sonnet), review `egx-reviewer`
(opus): 0 HIGH, 0 MEDIUM, 7 LOW, 2 INFO. The three test LOWs are fixed. Four LOWs are recorded as limitations: frontier
summary figures are the risky sleeve; pairs exit/max-hold wording; `quant verify` detects damage, not a consistent
rewrite. Record: `docs/evidence/quant_platform_2026-10-16/review_verification/REVIEW.md`; reconciliation updated.
Checks: the file 43 passed; former surviving mutants killed (lead re-run). Full suite not repeated (tests only; the
last full run, on `0d05878`: 1844 passed, 4 skipped).

**COMI/INFI blockers.** Evidence-backed plan: `docs/research/comi_infi_blockers_plan_2026-10-17.md`. It covers the
DATE_CONFLICT (no resolution path exists; the failing condition needs a read-only look at the v11 issue; 8 Oct is a
CONFLICT calendar row), the price basis (the candidate series has no event-consistency determination), the calendar
(primary EGX notices missing), identity (REAL versions start 4 Oct) and source permission (UNDECIDED). Each blocker has
its missing evidence, possible source and next action; all next actions are owner decisions first.

**COMI/INFI evidence (2026-10-17, commit after `9c1be12`).** `docs/research/comi_infi_evidence_2026-10-17.md`.
- **Method.** A read-only `immutable=1` snapshot of the v11 home (original unchanged) plus public research; nothing in
  records, `config/`, homes or code changed.
- **Findings.**
  - 122.7 (COMI) is the **11 Oct** close and 124.65 the 7 Oct close: same security, field and basis. The
    market-watch quote's date label lags one session.
  - All 49 DATE_CONFLICTs say "write date 2026-10-11 is not the next session 2026-10-08".
  - EGX's own data and a secondary report of an EGX statement show 8 Oct closed and 6 Oct open.
  - The adapter's unchanged rule, run on the snapshot with 8 Oct closed, explains all 49: 12 shown to MATCH the
    11 Oct close, 37 pending that bar.
  - CIB's 1-for-10 bonus on 17 Dec 2025 is confirmed by the issuer, and EGX's series is unadjusted there.
  - INFI's events are corroborated only indirectly.
  - No dated identity evidence exists (no `security_versions` in v11).
  - EGX's terms could not be read (EGX refuses automated access).
  - Yahoo's general terms prohibit automated collection without permission.
- **Review.** `egx-reviewer` (opus): 1 HIGH, 2 MEDIUM, 3 LOW, 1 INFO, all corrected in the document. The HIGH:
  `calendar-confirm` accepts only LIVE evidence and rewrites the shared calendar. Record:
  `docs/evidence/quant_platform_2026-10-16/review_comi_infi_evidence/REVIEW.md`.

**Live fetch (owner-authorised, 2026-10-17 17:55 UTC): refused.** One `rules verify-public --live` run of the check `cal-egx-trading-calendar-2026` only (new archive folder `data/verification/rule_evidence_live_20261017/`) was BLOCKED: EGX's server dropped the robots.txt request (robots_unavailable), so the page was not requested and nothing was archived. Stopped as instructed.

**Owner decision needed (the only blocker to the next step):** how EGX's 8 Oct notice or 2026 calendar may enter as
primary evidence. Option (a), one live fetch, was tried and refused; what remains is (b) approve a separately reviewed owner-capture route, never labelled LIVE. Either path rewrites the shared calendar.

**Calendar follow-up (2026-10-17, documentation only):** `docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md`. It contains three parts:
- **(1) An OWNER_CAPTURE outline (not implemented).** The owner saves EGX's own notice in a browser. The lab hashes it into a new append-only folder with a sidecar `transport: OWNER_CAPTURE`, never LIVE. A confirmation needs a verbatim, date-naming quote from an EGX host. This needs a DR (DR-012) and an independent review, and it changes the shared calendar only for homes imported afterwards.
- **(2) The eight 2026 discrepancies, from 69 ISINs' EGX histories.**
  - 17 Jun, 30 Jun and 26 Aug are listed holidays, yet all 69 ISINs have bars with volume > 0.
  - 7 May, 31 May, 18 Jun, 2 Jul and 27 Aug are normal sessions in the calendar, yet 0 of 69 ISINs have a bar.
  - No explicit notice was found for any of them; these are absence in price data only.
- **(3) A proposed, separately reviewed calendar-refresh milestone.** Holidays need explicit EGX notices. Absence of bars never confirms a holiday. Positive-volume trading may evidence a session if the DR allows it. No row is changed.

**DR-012 implemented (owner-approved 2026-10-17):** `docs/decisions/DR-012-owner-captured-evidence.md`.
- **What it does.** Owner-saved EGX pages are archived by `egxlab rules owner-capture` into git-ignored
  `data/verification/owner_captures/`, with an append-only sidecar `transport: OWNER_CAPTURE`, never LIVE.
  `egxlab staging calendar-confirm --owner-capture` confirms one holiday or session row as `VERIFIED_OWNER_CAPTURE`
  (EGX hosts only, a verbatim date-naming quote, re-hashed). Coverage is refused, and so is any row that would
  contradict a LIVE-VERIFIED one. LIVE supersedes owner rows, with one row per date.
- **Gates.** `calendar_status` never counts owner rows as VERIFIED, so admission and ABSTAIN are unchanged.
- **Implementation and review.** `egx-implementer` (sonnet). `egx-reviewer` (opus) found 2 MEDIUM and 4 LOW,
  all repaired after failing tests; A-7 (quote meaning vs kind) is reported as the operator's judgement.
- **Checks.** Focused tests 106 passed; full suite 1937 passed, 4 skipped.
- **Not yet used.** No owner capture has been made and no calendar row has changed.

**Calendar correction APPLIED (owner-approved, 2026-10-18).** `config/egx_calendar.csv`, all rows UNVERIFIED.
- **Rows.** Added holidays: 7 May, 31 May, 18 Jun, 2 Jul and 27 Aug. 8 Oct is now a holiday. 17 Jun, 30 Jun,
  26 Aug and 6 Oct are sessions again.
- **Status.** The calendar is UNVERIFIED, no longer CONFLICT; admission and ABSTAIN are unchanged.
- **Evidence.** `data/verification/calendar_research_20261017/` (git-ignored).
- **Review and checks.** `egx-reviewer` (opus) found no HIGH or MEDIUM. The full suite passes: 1942 passed,
  4 skipped.
- **Record.** `docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md` section 6.

**Research home v12 (owner-approved, 2026-10-18):** `data/research_home_v12_calendar_20261018`, a collection import
only under the corrected calendar. The collector fingerprint is unchanged, and no existing home was touched.
- DATE_CONFLICT: **0** (v11 had 49). All 69 quotes labelled 7 Oct are explained (32 MATCH the 11 Oct close;
  37 NOT_YET_PUBLISHED), all PROVISIONAL.
- Close-only research SUITABLE_LIMITED for 21 ISINs, including COMI, INFI and ARAB.
- Recommendation: still NOT_ADMITTED.
- Record: `docs/evidence/research_home_v12_2026-10-18/README.md`.
- The v4 price-candidate series were not imported into v12.

**DR-013 PROPOSED, revision 2 (2026-10-18), independently reviewed: corporate-action events from issuer and EGX
notices.**
- **What changed since revision 1.** Revision 2 takes in the owner's decisions on revision 1 (exact EGX/MCDR and
  registered issuer hosts, republishers corroborating only, labelled derived sessions, COMI first) and Qwen's design
  review.
- **Four separate layers:** documented action, local consistency, coverage, and series suitability.
  - v1 is the notice records plus a read-only consistency report. It changes **no eligibility**.
  - Eligibility (v2) needs a coverage mechanism, which is owner decision 9.2.
- **Review:** `egx-reviewer` (Opus) found 1 HIGH and 6 MEDIUM, all resolved in the text; see
  `docs/evidence/quant_platform_2026-10-16/review_dr013_notice_events/`.
- **v1 IMPLEMENTED (owner-approved scope only).**
  - **Code:** `ops/ca_notice.py` (append-only notice versions and issuer registry, frozen tiers, refusals, CLI
    `egxlab staging ca-notice ...`), `staging/notice_events.py` (a pure local-consistency evaluator that calls
    `event_drop_tests` unchanged) and `config/ca_notice_sources.json` (empty).
  - **Tests:** `tests/unit/test_ca_notice.py`, 62 tests, synthetic fixtures only.
  - **Review:** `egx-reviewer` (Opus) found 1 HIGH (overlap ignored untestable duplicates) and 1 MEDIUM (issuer name
    not checked), both fixed; see `review_dr013_v1_impl/`.
  - **Limits:** DROP_SEEN and NO_DROP are heuristic outcomes, not proof. Coverage and eligibility (v2) are unapproved.
    No real notice is recorded and no home has been read.
- **COMI pilot (2026-10-18): BLOCKED at layer A** (`docs/evidence/dr013_comi_pilot_2026-10-18/`).
  - The owner's PDFs have no text; the words and decimal ratios and the fractional clause are unsupported in v1.
  - Linkage and the host are also open.
  - Nothing was recorded; home, collector and eligibility are unchanged.
- **DR-013A PROPOSED, revision 2, independently reviewed** (transcripts, ratio templates, fractional rule).
  - Owner decisions T1-T4 are pending; nothing is implemented.
  - `docs/decisions/DR-013A-notice-transcripts-ratio-forms-fractional.md`.
- **Next evidence step (needs the owner):**
  1. Save CIB's own bonus notice and an issuer-host linking page (e.g. EGX's company profile).
  2. Run `rules owner-capture` with rule id `ca-notice`, then `register-issuer` and `record`.
  3. Approve one read-only `report` on v14, with `--out` pointing to a new folder.
- `docs/decisions/DR-013-notice-corporate-action-events.md`.

**Deterministic, recorded staged-research inputs (2026-10-18, owner-approved milestone).**
- **Owner's decision:** "quarantined captures must not supply corporate-action events used to establish research
  eligibility... Missing acceptable evidence must produce an unresolved result".
- **Step 1, `70c8f77` (`event-source/1`, `collection-adapter/4`).** Event sources are selected over every Yahoo
  capture of the ISIN, ordered by UTC fetch time, never by folder order.
  - A capture is acceptable only if its raw file is verified and re-parsed, its quality is recognised and not
    quarantined, and it has no `instrument_type_mismatch` (errors or flags).
  - The outcome is SELECTED, AMBIGUOUS, NO_ACCEPTABLE_SOURCE or NO_EVENTS_LISTED. Only SELECTED can make a series
    EVENT_CONSISTENT; every other outcome gives EVENT_EVIDENCE_UNRESOLVED (NOT_SUITABLE).
  - The selection is recorded and hashed into the series identity. Masks are as conservative as before
    (`mask_event_dates`).
  - **v12 comparison:** new home `research_home_v14_eventsource_20261018`. Same 2,353 raw inputs, corrected
    calendar, collector unchanged. **All 21 previously eligible ISINs are now NO_ACCEPTABLE_SOURCE**, because each
    one's only event source is a QUARANTINED Yahoo capture (instrument_type_mismatch). That is a policy change, with
    no data differences, and **0 stocks are now eligible for close-only research**.
  - Record: `docs/evidence/event_source_selection_2026-10-18/`. v13 was built before the review repairs and is
    superseded.
- **Step 2 (`staged-selection/1`, commit after `70c8f77`).**
  - `staged_panel(series_ids=...)` and `build_panel` accept exact series pins, which must belong to the ISIN and be
    SUITABLE_LIMITED, else REFUSED.
  - Unpinned choices use a deterministic tie-break: last_session, EGX route, n_rows, UTC fetch time, series_id.
  - Incompatible currency, price_basis or basis_status is never combined; the panel is refused.
  - Panel provenance records capture_id, raw_sha256, fetched_at_utc, event_selection, pinned and
    `selection_policy`. `pinned` is excluded from the digest, so the identity is the actual inputs.
  - Synthetic and demo digests are unchanged. Staged experiment ids change through the new recorded fields; stored
    records are untouched.
  - `workbench.replay_panel_spec(record)` reproduces a run on an unchanged store; a changed store gives a visibly
    different run.
- **Reviews.** Each step had an independent `egx-reviewer` (opus) review. Step 1: 2 MEDIUM and 2 LOW, fixed.
  Step 2: 4 LOW, fixed. Implementers were `egx-implementer` (sonnet).
- **Remaining blockers.** No staged history is eligible, because no acceptable corporate-action event source exists.
  The next step needs an owner choice between:
  - a Yahoo capture whose identity and quality resolve (Yahoo calls these stocks MUTUALFUND);
  - a separately reviewed event source, such as issuer or EGX notices.

  Admission is unchanged. The COMI/INFI loader histories (v4) are not imported, and no strategy evaluation has
  started.

**Corporate-action evidence intake (2026-10-18, documentation only):** `docs/research/corporate_action_evidence_intake_2026-10-18.md`.
- **Accepted, with limits:**
  - the two ARAB EGX vintages: 706 rows each, 698 identical shared keys, 8 unique to each;
  - the affected window arithmetic is identical under both;
  - 6.0000, 1.4547 and 1.2954 are rounded descriptions, not factors;
  - `parsed_row_count` counts only `PARSED_RESEARCH_ONLY` rows, and that status is not admission;
  - register links can postdate actions (ARAB 223317 / announcement 4154382): a look-ahead hazard, not a current
    defect, as no register is ingested.
- **Code map.**
  - The external "latest folder" selection does not exist in this repo's import.
  - Observed: the provider-event source is chosen by folder order without checking Yahoo capture quality
    (`collection.py:748-753`). It decides EVENT_CONSISTENT, and therefore close-only research eligibility
    (`matrix.py:134`); this is not fail-closed (review F1).
  - Observed: the tie between vintages in `staged_panel` is unspecified.
- **Open questions:** U1-U8 in the note.
- **Recommended next milestone (not started):** deterministic, recorded selection of staged-research inputs.
  - First, an explicit, recorded event-source rule (one owner decision: may a QUARANTINED Yahoo capture supply event
    leads?).
  - Then, pinned series and capture lineage in staged panels.
  - It makes v12-style eligibility independent of folder order, and engine runs reproducible.

Earlier text — **Next step (owner):** approve a NEW research home import under the corrected calendar. That is the step that
clears the 49 7-Oct DATE_CONFLICTs; existing homes are not edited. Optional: save EGX's own notices for
`--owner-capture`, and approve the two small config-note follow-ups.

Earlier proposal text, kept for the record — **Calendar correction (proposal, not applied):** `docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md`,
sections 4-5a.
- **Findings.** Observed-versus-nominal holidays explain all eight 2026 discrepancies and 6/8 Oct, each dated
  individually:
  - closed: 7 May (Labour Day observed), 31 May (Eid span), 18 Jun, 2 Jul, 27 Aug and 8 Oct (observed Thursdays);
  - traded: 17 Jun, 30 Jun, 26 Aug and 6 Oct;
  - wrong date in the calendar: 26 Aug (the nominal date was 25 Aug).
- **Evidence.** Government decrees (PRIMARY), EGX closure reports (SECONDARY) and EGX's own bars. No
  EGX-hosted notice was captured.
- **Proposal.** A content correction with every row kept UNVERIFIED. It changes the calendar's reason text from
  CONFLICT to UNVERIFIED (2 tests to update) and needs the full regression list, which is in the document.
- **Owner decisions needed, in order:**
  1. approve that correction diff (to be applied in one reviewed commit, with the captures copied into a lab
     evidence folder first);
  2. optionally, save EGX's own notices and confirm rows with `--owner-capture`.

**Recommended next milestone** (after that decision): a new home re-imports the current collector state with the
confirmed calendar, and the matrix decides research eligibility. Then a small reviewed change carries the identical
collector series' event drop-test results (not their quarantine) over to the candidate series. Independent of these:
a reviewed calendar refresh (EGX's data contradict 8 other 2026 rows), and the engine wording and frontier key fixes
as one versioned engine change.

## 1. Purpose and constraints

- **Scope.** A local, single-owner research and decision-support lab for EGX equities. It is recommendation-only: execution is
  manual, and the lab holds no broker credentials. Data is RESEARCH_ONLY and recommendations ABSTAIN until data admission
  passes. Software readiness (READINESS part A) is kept separate from investment validation (part B: **NOT VALIDATED**).
- **Cost model (owner instruction of 2026-10-05, `docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md`).**
  - The default is `owner-flat-egp2`: EGP 2 once per executed order ID, buy or sell. Other fees are excluded by the owner's
    choice, which is not evidence that they are zero.
  - Status is OWNER_MODEL, never VERIFIED. Results are labelled "after modeled fees".
  - It is used in research, replay, sizing, the paper lane and reports. Keep it the default.
- **Standing rules.**
  - Never ask for broker passwords or tokens. Vendor data stays git-ignored. Never execute Kaggle code.
  - Stop on HTTP 401/403/429. No paid services. No pull request unless the owner asks.
  - Commit trailers: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` plus a `Claude-Session:` line.

## 2. Where things are

- **Repo and branch.** `https://github.com/Fahoooody/AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`.
- **Checkout.** The owner's Windows checkout is `C:\Users\mofah\Desktop\AQR-EGX`. Its git identity is set repo-locally to
  `Claude <noreply@anthropic.com>`. `.gitattributes` keeps `fixtures/` byte-exact.
- **Owner's local pilot package.** `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_pilot`, 46 files matching
  `docs/evidence/pilot_mirror_manifest.json`. Drive copies exist but are not needed on this PC.
- **Status by capability.** `docs/READINESS.md`. Per-session worker models, review findings and commands are in
  `docs/IMPLEMENTATION_LOG.md`.

## 3. What is done (all tested)

| Area | State | Where |
|---|---|---|
| Browser interface (2026-10-07, DR-008) | `egxlab app` on 127.0.0.1: React interface over the local API `egx-api/1`; read-only browsing; writes only through the existing actions with Origin + per-launch token + JSON; demo and real never mixed; independent review (16 findings) addressed. Streamlit stays as the fallback | `src/egxlab/api/`, `web/`, `docs/APP.md`, `docs/API.md`, section 9 |
| Document library (2026-10-07) | Immutable originals, versions with reasons, permission records; restrictions before retrieval; cited passages; abstention; assistant unavailable (no model) | `src/egxlab/library.py`, `egxlab library ...` |
| Expansion staging view (2026-10-07) | Offline read-only bridge into the separate review home `data/review_expansion_v1`: 184 close-only histories, 7 refused; 0 admitted for any decision use | `src/egxlab/staging/expansion.py`, `egxlab staging import-expansion` / `review-expansion` |
| Launcher (2026-10-07) | `scripts\egx_app.cmd` (tests each Python; never changes a Windows setting) and `scripts\install_app_shortcut.ps1` | `docs/APP.md` |
| Validation controls (2026-10-08) | `forward-evidence/1` (prospective eligibility; workflow NOT IMPLEMENTED); `selection-provenance/1` (REAL final periods need a clean selection record); `evidence-binding/1` (approval only for a FIXED_CANDIDATE bound to its stored trial; the daily lane refuses what it cannot run exactly as evaluated) | `research/{prospective,provenance,strategy_binding}.py`, tests `test_forward_evidence_contract.py`, `test_selection_provenance.py`, `test_strategy_evidence_binding.py`; evidence `docs/evidence/validation_controls_2026-10-08/` |
| Audit repairs of `df22f11` (2026-10-09) | F1 quote identity per capture (`quote-derivation/1`; repeated raw pages kept and noted); F2 issuance checked against the freeze, malformed times/flags withheld; F3/F4 corrections cannot erase a model exposure, inverted intervals rejected or UNKNOWN; F5 `confirmation/1`: a REAL selection is PROMOTION_CANDIDATE only with ESTABLISHED selection provenance, including the proposing campaign's own statement, data access and model knowledge (`workflow.repromote` after the owner records it, for a RESEARCH_CANDIDATE whose packet is the family's latest); F6 `net_mean_2x_cost` means exactly 2x; F7 exact supporting variant trials; an unestablished target session withholds forward evidence | `staging/{collection,core}.py`, `research/{prospective,provenance,strategy_binding,workflow,runner,registry}.py`; evidence `docs/evidence/audit_repairs_df22f11/` |
| Follow-up repairs of the audit of `d31b812` (2026-10-09, later) | R1 `search-freshness/1`: a later family trial makes a packet stale on every route (approval, re-promotion, API listing, result recording, daily use); R2 a result is recorded only for its own current evaluation, and a decided hypothesis (status, or an approval in force or retired) is re-evaluated only with an explicit requeue (`--requeue-reason`); R3 supporting trials share rule ids, universe and `context-manifest/1`; R4 integral fold indices only; R5 correction previews join the stored chain | `research/{strategy_binding,workflow,runner,provenance}.py`, `cli.py`, `ui/views/research.py`; evidence `docs/evidence/audit_repairs_d31b812/` |
| Research workbench pilot (2026-10-10, latest, DR-010) | TESTED on DEMO data only: versioned causal datasets, Random Forest vs the training base rate on purged chronological folds with a counted holdout, immutable runs and artifacts, four API routes (real mode refused), the "ML workbench" panel in the Research workspace. No real-data fitting, no daily use, nothing feeds reports | `research/ml/`, `api/{app,contracts}.py`, `web/src/terminal/panels/ml.tsx`; docs DR-010, `docs/research/reuse_matrix_2026-10-10.md`, `macro_import_contract.md`, `backtrader_comparison_plan.md`; evidence `docs/evidence/ml_workbench_pilot/` |
| Repairs of the independent audit of `2423501` (2026-10-10) | F1: any withheld paper interval stops the whole `daily-lane/2` account before a new write; F2 `comparison-context/1`: only candidates evaluated in the same context supply the comparable Sharpe spread (one selector for runner and approval; legacy continuous trials `COMPARISON_CONTEXT_MISSING`; only actions dated in the window; `config_hash` re-checked); F3: the owner proposal keeps value targets but makes executable only what one settled-cash budget pays for (FUNDED / PARTLY_FUNDED / UNFUNDED, FUNDING condition; the reserve is left by the targets, not subtracted again), shown in the API, browser and Streamlit. DR-009 section 14 | `pipeline.py`, `research/{runner,strategy_binding}.py`, `contracts.py`, `api/{contracts,service}.py`, `ui/`, `web/src/`; tests `test_dr009_audit_repairs.py` (16), `portfolioFunding.test.tsx`; evidence `docs/evidence/dr009_audit_repairs_2423501/` |
| Continuous portfolio replay and `daily-lane/2` (2026-10-09) | IMPLEMENTED and TESTED on synthetic data:<br>• the shared execution definition, the continuous replay with point-in-time selection, base and 2x stress, and corporate-action boundaries;<br>• the runner's opt-in `continuous: true` stage and the continuous evidence unit (ADAPTIVE_POLICY is never approvable);<br>• `daily-lane/2`, the paper account and proposal for a continuous FIXED_CANDIDATE, with the scoped deployment check and no risk overlay.<br>No approval exists and nothing ran on REAL data. DR-009 section 13 lists the resolved contradictions and the limits | `execution/definition.py`, `research/continuous.py`, `research/{runner,strategy_binding,workflow}.py`, `pipeline.py`; evidence `docs/evidence/dr009_continuous_replay/` |
| Owner fee profile | Default everywhere. Per-security round trip at the proposed or held size; no size, no net. A USD-quoted line gets `FEES_NOT_MODELED` | `execution/fees.py`, `config/fee_profiles.json`, `tests/invariants/test_fee_profiles.py` |
| Optional broker-schedule profile | Mandatory-component gate. IPF = risk_insurance alias. Broker and plan come from settings. The report check uses the settings-derived per-security contexts, so a complete VERIFIED schedule with broker and plan set shows fees as known | `execution/rules.py`, `tests/unit/test_fee_schedule_gates.py`, `test_broker_schedule_profile_uses_owner_settings_in_the_report_check` |
| Admission tooling | Permissions registry (all UNDECIDED); calendar status derived from every row; LIVE-only `calendar-confirm` | `staging/admission_evidence.py` |
| Windows self-check | PASS 8/8 at `6e49d29` on the owner's PC | `docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json` |
| Windows pilot runner | See below | `scripts/windows_pilot.ps1`, `tests/unit/test_windows_pilot_script.py` |
| Scheduler ownership and recovery | See below | `scripts/lib/EgxScheduler.ps1`, `tests/unit/test_windows_scheduler_script.py` |
| Research collector integration | Read-only adapter (`collection-adapter/3`) from the owner's collector (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data`) into staging. Independent raw re-parse (`egxlab-reparse/2`) reconciled in both directions: every usable raw record staged exactly once, every rejection shown by the raw record itself, every field equal with strict null semantics, no field the source lacks. Capture-level and row-level quality read together (quarantine, contradictions and unrecognised states block). Series id = raw source (source, symbol, raw sha256, price field) + hash of every derivation input (versions, full determination, calendar fingerprint, provenance, quality, collector events, rows.csv, tested events); market-watch quotes carry `quote-derivation/1` (capture, page fetch time, raw sha256, provenance/row/calendar/quality hashes, repeated capture), so a byte-identical page in a later capture is a second observation noted `REPEATED_RAW_PAGE`; an existing id must carry identical content (`StagedSeriesConflict`); current derivative selected explicitly, per capture for quotes (migration 003); folder location is an occurrence record (migration 004); idempotent | `staging/collection.py`, `staging/core.py`, `egxlab staging import-collection`, `tests/unit/test_collection_adapter.py` (52 cases) |
| Basis determination | Event-specific evidence only (5/5 events fit as-traded under a residual-bounded heuristic; 10/10 at 6 names in v9; 12/12 at 8 names in v10, 9 Oct); every series price_basis UNKNOWN; basis_status EVENT_CONSISTENT (COMI, INFI, ARAB; in v9 also IFAP, LUTS, MPCO; in v10 also GGCC, ZMID) / ROUTE_INFERRED / CONTRADICTED; Yahoo INCONSISTENT | `config/basis_determinations.json` (v2026-10-06.3) |
| Usage matrix | Capture, parse, close-only research, OHLC, execution and recommendation per security and series | `staging/matrix.py`, `egxlab staging matrix` |
| Research profile | Descriptive only. Dated returns (anchor, end, sessions spanned). Both endpoints are checked against the calendar first: OFF_CALENDAR / CALENDAR_UNCERTAIN returns are flagged (`calendar_flags`) and kept out of segments and annualisation; masks are a separate flag; segments only over consecutive unmasked DAILY returns. Gaps are unresolved; `calendar_status` is derived from the verification and coverage of the period; full-period figures are withheld when masked; close × volume is labelled a proxy | `scripts/research/close_only_profile.py`, profile tests in `tests/unit/test_collection_adapter.py` |
| Research memory and bounded exploratory loop (2026-10-07, DR-007) | Frozen campaigns (research end by date, final period, gates, budgets). Typed, allowlisted evidence packets built by software: no holdout runs, nothing past the research end, no unknown provenance, no judge, approval or status text; exposure tracked by session dates across campaigns and names. Hash-chained, versioned memory: observation, untested interpretation and next step kept apart; corrections append. Loop: retrieve → propose → validate and freeze (restricted interface, data coverage, duplicates and replications, trial budget) → existing runner and gates → critique (allowlisted view, cannot override) → memory → stop/continue. Local steps are restart-idempotent and budgets are counted from records. Model requests go through the attempt journal (`agents/attempts.py`, review F1/F2 of 78180c3): reserved durably before sending, usage stored before content is used, never repeated after an unknown outcome without an owner decision (`explore resolve-call`); exactly-once remote execution is not claimed. Never approves, reads a final period or trades. Fixture provider for offline use; "Research findings" on the Research page | `src/egxlab/research/{campaign,evidence,memory,loop,regimes,findings}.py`, `agents/research_fixtures.py`, `egxlab explore`, `tests/invariants/test_research_memory_loop.py` |
| Dashboard (redesigned 2026-10-07) | Five pages for a non-specialist (Overview, Stock details, Portfolio, Research, Data & system); stored values only; unavailable shown as unavailable; plain-language reasons; recording is not ordering (same idempotent actions); risk profiles read-only; light/dark; desktop and phone; screenshots `docs/screenshots/ui_*.png` | `src/egxlab/ui/`, `docs/DASHBOARD.md`, `tests/unit/test_ui_*.py` |
| Session evidence | Two market-watch snapshots of one Cairo day, read from re-hashed raw pages (rows.csv cross-checked both ways). Schema `/2`: prerequisites (valid writeTimes, a positive price chain, a trade count) or INSUFFICIENT_EVIDENCE; METADATA_ONLY for a timestamp or label refresh; fresh activity needs a changed activity field; `changed_fields` recorded. The verdict answers session activity, with anomalies listed apart; membership is an observed source set, and absence is never a delisting. Schema `/3` adds numerical domains (only changes between valid values count as `activity_changes`) and the full writer chronology against each record's raw-page observation time (ASSUMED Cairo timezone recorded, no clock tolerance; CHRONOLOGY_CONTRADICTED or unverifiable withholds the claim). Always PROVISIONAL. The public summary has counts and ISINs only | `scripts/research/snapshot_session_evidence.py`, `tests/unit/test_snapshot_session_evidence.py` (10) |

**Data state (2026-10-09, research home v10).** Full analysis: `docs/research/collection_integration_2026-10-06.md` section 20
(collector run `20261008T173003687Z` inspected offline after the quote-import repair).
- Captured: 222 registered securities (224 ISINs in the matrix, as in v9).
- Close-only research: 8 (ARAB, COMI, IFAP, INFI, LUTS, MPCO, plus GGCC and ZMID from 8 Oct EGX backfills, through the
  unchanged gates; each of the two rests on one tested event).
- OHLC research 0; execution backtest 0; recommendation 0 (222/222 ABSTAIN).
- Price basis UNKNOWN everywhere; the event-specific evidence is now 12/12 tested events at 8 names.
- 8 Oct: the refreshed histories end on 7 Oct; the 8 Oct snapshot shows no fresh activity against 7 Oct (PROVISIONAL). No
  label for 5, 6 or 8 Oct is forced; the calendar is unchanged.

**Data state (2026-10-08, research home v9; superseded by v10).** Full analysis: `docs/research/collection_integration_2026-10-06.md` section 19
(the first scheduled history refresh, collector run `20261007T173002490Z`, inspected offline).
- Captured: 222 registered securities; the matrix also lists 2 new snapshot ISINs (DEIN, NDRL) that have no registered identity
  and are blocked.
- Close-only research: 6 (ARAB, COMI, INFI, plus IFAP, LUTS and MPCO from new 7 Oct backfills, through the unchanged gates).
  History: 13 at first integration, 8 after review 1, 3 from review 2 through v8.
- OHLC research: 0.
- Execution backtest: 0.
- Recommendation: 0 (222/222 ABSTAIN).
- Price basis UNKNOWN everywhere; the event-specific evidence is now 10/10 tested events at 6 names.

**Data state (2026-10-06, evening; superseded by v9).** v8: close-only research 3 (COMI, INFI, ARAB); OHLC 0; execution 0;
recommendation 0 (222/222 ABSTAIN). Section 15 of the integration doc covers the collector's first scheduled run.

Local research homes are git-ignored. Rebuild one with:
1. `staging import-pilot --register-securities`;
2. `staging import-collection`;
3. `staging matrix`.

The latest home is `data/research_home_v10` (9 Oct), built after the collector's run of 8 Oct (20:30 Cairo; run
`20261008T173003687Z`) with the quote-import repair: 93 capture folders, 961 series, 71 of 72 history series reconcile two-way
(NCCW's Yahoo backfill: event-list mismatch, blocked), a re-import inserted 0 series and 0 issues and added no selection row.
The 511 series shared with v9 are identical in record and bars, and v9's 666 collector quote series are re-derived under new
ids with identical content (`docs/evidence/research_home_v10_vs_v9.json`). Earlier homes (v1–v9) are kept; v9 (8 Oct, run
`20261007T173002490Z`: 69 capture folders, 716 series) was left unchanged (sha256) and compared on an isolated copy.

Re-run the snapshot comparison with:

```
uv run python scripts/research/snapshot_session_evidence.py --collector-root <collector>/data --before <probe capture> --after <evening capture> --day YYYY-MM-DD --out-json data/research_out/<full>.json --out-summary-json docs/evidence/<summary>.json
```

The capture names are in each run's `egx-market-observation.stdout.txt`.

**Collection refresh gap (integration doc section 16).**
- **The gap.** The collector fills pending backfills (207 EGX, about 21 runs at 10 per run) and does not re-fetch completed
  histories meanwhile. The next runs are therefore not guaranteed to update the 12 held EGX histories, including COMI, INFI and
  ARAB.
- **What closes it.** A bounded refresh phase: a full re-capture of the research names, 3 EGX calls per run, within the existing
  caps.
- **Status (6 Oct, late evening).** Implemented in the collector at the owner's request, as a dedicated `--refresh` mode, not the
  originally proposed `--force` (integration doc section 18). It is offline-tested: 47/47 collector checks plus an app-side
  regression. The task, data, limits and cooldowns are unchanged.
- **First operational check (run of 7 Oct, inspected offline on 8 Oct; integration doc section 19).** 3 attempted, 3 succeeded,
  0 reused, 0 skipped, 0 failed; EGX 18 of 25 calls; no denial or cooldown. Each refreshed history appends only new dates
  (through 5 Oct) with 0 changed values. Later runs remain conditional (see item 6).

**Future runs.** Inspect a run only after its folder holds `run.json`. Do not keep a session waiting or polling for one.

**Windows pilot runner.** One evidence bundle plus a zip; PASS/PARTIAL/FAIL map to exit 0/2/1. The outer verifier deadline is
`6 × TimeoutSec + 300` s. A `scheduler_cleanup` step always runs after `verify`. Stub-tested under pwsh 7 and Windows
PowerShell 5.1, including an outer timeout after task registration.

**Scheduler ownership and recovery.** Before registering, the verifier writes an ownership record to the bundle:
- the task name;
- an owner tag, which is also written into the task Description;
- a process marker, the run's unique isolated home path.

Cleanup is shared by the verifier's `finally` and the pilot parent. It only touches a task carrying the tag. It runs in this
order: stop the task → stop the processes whose command line contains the marker → confirm that no such process is alive and
the task is not Running/Queued → unregister → confirm the task is gone. Anything unconfirmed is FAIL, with recovery commands.

## 4. Latest verification

- **`bars_asof` instant comparison (2026-10-10, latest; branch `claude/bars-asof-instants`, merged with `4dc2211`).**
  - 74 regressions (44 failed before the repair). Invariants plus the caller unit tests: 523 passed, 0 failed (1 pre-existing Starlette deprecation warning). The other UI and
    staging unit tests that reach the changed path: 131 passed. The full suite was not run (only `marketdata.py`
    changed).
  - Before/after evidence on synthetic DEMO data, with the explained snapshot and coverage-flag change:
    `docs/evidence/bars_asof_instants_2026-10-10/`.
  - After the merge with the workbench commit `4dc2211`: invariants, the ML workbench and API tests, and the
    caller, UI and staging unit tests: 687 passed, 0 failed.
- **Research workbench pilot (2026-10-10; final tree).**
  - Full backend suite (CPython 3.12.14, JUnit-recounted): 1190 collected, 1188 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege).
  - Workbench and API tests 33 passed; web 17 files / 134 tests, typecheck and build pass; reversal checks 22 of 22; browser demo check passed on a scratch DEMO home.
  - One read-only review (Sonnet, per the owner's model routing): 2 MEDIUM, 4 LOW repaired; leakage findings decided by the Opus lead. The shared `marketdata.bars_asof` text comparison it found was repaired afterwards (entry above).
  - Evidence: `docs/evidence/ml_workbench_pilot/`. DEMO software checks only; investment validation NOT VALIDATED.
- **Repairs of the independent audit of `2423501` (2026-10-10; repair commit).**
  - Repair regressions: 16 passed. The invariant suite plus the API and UI unit tests (JUnit-recounted): 529 collected,
    529 passed, 0 skipped. Reversal checks: 13 of 13 caught (the unmutated copy passes).
  - Web: 16 test files and 127 tests passed (2 of them the new funding test). The typecheck and production build pass.
  - One read-only review (requested as Opus; harness-reported 185,710 tokens, 33 tool uses, about 22 minutes): F1 and
    F2 confirmed, F3 partly confirmed. Repaired: F3-1 MEDIUM, F2-1 and F2-2 LOW, F2-3 INFO.
  - The full backend suite was not run for this commit. It runs once, at the end of the session, on the tree that
    includes the workbench (see that entry). Evidence: `docs/evidence/dr009_audit_repairs_2423501/`. Software checks
    only.
- **DR-009 continuous portfolio replay and `daily-lane/2` (2026-10-09; final tree).**
  - Full backend suite (CPython 3.12.14, JUnit-recounted): 1141 collected, 1139 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege).
  - DR-009 tests: 52 passed. Legacy research path identical to the committed runner: 13 of 13. Reversal checks: 29 of 29 caught (the unmutated copy passes).
  - One read-only review (requested as Opus; harness-reported 361,703 tokens, 68 tool uses, about 25 minutes): 1 HIGH, 4 MEDIUM, 8 LOW, 3 INFO. All are repaired except L5 and I1, which are documented.
  - Evidence: `docs/evidence/dr009_continuous_replay/`. Software checks only.
- **Follow-up repairs of the audit of `d31b812` (2026-10-09, later; final tree).** Full backend suite (CPython 3.12.14,
  JUnit-recounted): 1089 collected, 1087 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege). The audit's own
  7 checks, from unchanged copies: 6 failed / 1 passed on a `git archive` of `d31b812`, 7 passed on the final tree; the
  audit folder stayed byte-identical. Reversal checks 20 of 20. One read-only review of the shared approval and
  lifecycle routes (requested as Opus; harness-reported 210,532 tokens, 36 tool uses, about 12 minutes): 1 MEDIUM
  (a failed requeued run let the old packet close the new evaluation) and LOW items repaired; the rest documented.
  Evidence: `docs/evidence/audit_repairs_d31b812/`. Software checks only.
- **Repairs of the audit of `df22f11`, the 8 Oct run and research home v10 (2026-10-09; final tree).** Full backend suite
  (CPython 3.12.14, JUnit-recounted): 1079 collected, 1077 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege);
  the real-collector import test passes again. The audit's own 8 regressions: 8 failed on a `git archive` of `df22f11`,
  8 passed on the final tree, run from unchanged copies (the audit folder stayed byte-identical). Reversal checks: 35 of 35
  caught. One independent read-only review (requested as Opus; harness-reported 257,705 tokens, 48 tool uses, about 16
  minutes): 1 HIGH (repromote), 2 MEDIUM (campaign-proposed confirmation; DR-009 replacement lifetime) and the INFO
  calendar default, all repaired with regressions; LOW items repaired or documented. No frontend change, so the interface
  checks were not rerun. Data: run `20261008T173003687Z` inspected offline (collector files hash-identical before and
  after); v10 built and re-imported once (0 inserted); v9 unchanged (sha256) and compared on a copy. Evidence:
  `docs/evidence/audit_repairs_df22f11/`, `collector_run_2026-10-08.json`, `session_evidence_2026-10-08.json`,
  `research_home_v10_vs_v9.json`, `collection_e2e_2026-10-08_evening_v10.json`. Software and data checks only, not
  investment validation.
- **Validation controls and DR-009 (2026-10-08, later; final tree).** Full backend suite (CPython 3.12.14, JUnit-recounted):
  1028 collected: 1025 passed, 1 failed, 2 skipped. The failure is the pre-existing real-collector import conflict (`test_real_collector_state_imports_idempotently_and_reconciles`), which reproduces on the 9fc87f3 source; the skips are the missing `arch` package and the Windows symlink privilege. Web: typecheck exit 0, Vitest 15 files / 125 passed, build exit 0. New tests: 22 + 17 + 19. Reversal checks:
  24 of 24 caught. Before/after on a `git archive` of `9fc87f3`: `docs/evidence/validation_controls_2026-10-08/`. Independent
  review (read-only, requested as Opus): 3 HIGH and 12 MEDIUM, all HIGH and the material MEDIUM repaired with regressions
  (IMPLEMENTATION_LOG). Software checks only.
- **First scheduled history refresh and research home v9 (2026-10-08, data only; no code change).** Run `20261007T173002490Z`
  read offline (manifest through `collector_bridge.snapshot`; collector files hash-identical before and after). v9 built with the
  existing commands; v8 left unchanged (sha256) and re-evaluated only on an isolated copy at the same `now`. Close-only research
  3 → 6 through the unchanged gates; OHLC, execution and recommendation 0; 222/222 ABSTAIN. Focused tests on this PC (CPython
  3.12.14): 95 passed (collection adapter, collector bridge, session evidence, admission evidence, fee profiles); the full suite
  was not rerun (no code change). Evidence: `docs/evidence/history_refresh_2026-10-07.json`,
  `collection_e2e_2026-10-07_evening_v9.json`, `session_evidence_2026-10-07.json`; integration doc section 19. Data evidence
  only, not investment validation.
- **C1-M3 repair after Codex's review of `794cbec` (2026-10-08, frontend only).** Vitest 125/125 (15 files), typecheck and
  build pass. The C1-M3 regression (a programmatic submit inside the clear transaction) failed before the fix and passes
  after it; reversal checks confirm both the guard and its placement. The Python suite was not rerun (no Python change); its
  latest count is 970 collected, 968 passed, 2 skipped at `794cbec`. Evidence: `docs/evidence/repairs_794cbec/`.
- **Repairs after Codex's review of `63183a8` (C1-M1, C1-M2, D1; 2026-10-08).** Full suite (uv CPython 3.12.14,
  JUnit-recounted): 970 collected, 968 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege). SPA wrapper in
  `.venv`: 1 passed. Interface: Vitest 15 files, 123 passed; typecheck and build pass. Each finding reproduced first and covered by regressions;
  committed-purchase lost-response case shown in Chromium: `docs/evidence/repairs_63183a8/`. Software checks only.
- **C1 repair after Codex's review of `411a8ff` (2026-10-08).** Full suite (uv CPython 3.12.14, JUnit-recounted): 958 collected,
  956 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege). SPA wrapper in `.venv`: 1 passed. Interface: Vitest 13 files, 116 passed;
  typecheck and build pass. Forced interleavings, mutation checks and a two-tab Chromium run against real IndexedDB:
  `docs/evidence/repairs_411a8ff/`. Software checks only.
- **R1/R2 repairs after Codex's review of `be88ed6` (2026-10-08).** Full suite (uv CPython 3.12.14, JUnit-recounted): 958
  collected, 956 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege). SPA wrapper passes in `.venv`
  (3.11.16, arch 8.0.0). Interface: Vitest 12 files, 99 passed; typecheck and build pass. An actual page reload on an isolated synthetic home
  recovered a committed, lost-response purchase as 1 event and 10 shares. Evidence and counts: `docs/evidence/repairs_be88ed6/`.
  Software checks only.
- **Repairs of Codex's audit of `ad23e9f` and of the independent review's residuals (2026-10-08).** Full suite (uv CPython
  3.12.14, JUnit-recounted): 838 collected, 836 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege). The SPA-wrapper
  test passes in `.venv` (3.11.16, arch 8.0.0). Interface: Vitest 76/76 (10 files), typecheck and build pass. Before/after
  evidence, review residuals and counts: `docs/evidence/repairs_ad23e9f/` (`verification.json`), IMPLEMENTATION_LOG entry
  of 8 October. Software checks only.
- **Self-check.** Full self-check PASS 8/8 at `6e49d29` (Windows).
- **Focused regressions after the ownership and recovery change:**
  - pwsh tests: 40 passed (`test_windows_pilot_script.py`, `test_windows_scheduler_script.py`; includes Windows PowerShell 5.1);
  - Python fee, pipeline, replay and runner tests: 60 passed.
- **Controlled Windows pilot.** The result, bundle and cleanup outcome are recorded in `docs/READINESS.md` and
  `docs/IMPLEMENTATION_LOG.md` (entry "2026-10-06: controlled Windows pilot").
- **Milestone 5 (collector integration).** Three independent reviews; every reproduced failure is fixed and covered by
  regressions (sections 12-14 of the integration doc):
  - Opus, read-only: 2 HIGH and 4 MEDIUM findings fixed, 1 LOW accepted;
  - Codex, reproducers in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_20261006` (5 failures at `1458296`);
  - Codex, reproducers in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_af99da3` (4 findings and a handoff
    contradiction at `af99da3`).

  The collector-adapter module has 33 test cases. Full-suite counts are in `docs/READINESS.md`. The Windows pilot was not
  repeated.
- **Collector's first scheduled run (2026-10-06 20:30 Cairo).** It was observed read-only, compared with the 06:53 probe, and
  re-imported into research home v8. The full suite is 525 passed and 1 skipped. The figures are unchanged: close-only research 3, OHLC 0,
  execution 0, recommendation 0, and 222/222 ABSTAIN. Evidence: `docs/evidence/session_evidence_2026-10-06.json` and
  `docs/evidence/collection_e2e_2026-10-06_evening.json`.
- **Reviews of 41f5784 and 00b2dd3** (`collector_review_41f5784`, `collector_review_00b2dd3`, integration doc section 16).
  - **Profile:** the calendar endpoint fix and the derived calendar status.
  - **Session evidence:** the snapshot-evidence guards (schema `/2`).
  - **Tests:** every counterexample is a regression, and each new guard was mutation-checked.
  - **Diagnostics:** regenerated against v8 with no new home. Earlier outputs are kept.
  - **Full suite and eligibility:** the counts are in `docs/READINESS.md`. Eligibility and abstention are unchanged.
- **Review of 99f5183** (`collector_review_99f5183`, integration doc section 17).
  - **Findings:** numerical domains and the full writer chronology in the snapshot evidence (schema `/3`). The reviewer's five
    counterexamples are regressions, the genuine-change control is kept, and each new guard was mutation-checked.
  - **Real replay:** unchanged at 220 of 221, with 0 invalid values and 0 contradicted chronologies
    (`docs/evidence/session_evidence_2026-10-06_v3.json`). The `/1` and `/2` outputs are kept.

- **Research memory and exploratory loop (2026-10-07, DR-007).** The full suite is 681 passed and 1 skipped.
  - **New tests:** 64 (loop 21, review regressions 10, runner boundary 4, CLI 2, Research findings UI 27).
  - **Mutation checks:** every boundary guard and review fix was undone in turn and caught.
  - **Independent review:** a read-only Opus review found 12 defects (3 HIGH); all are fixed with regressions.
  - **Demo, on an isolated demo home copy:** three connected experiments, all failing their checks; then a trend
    filter the interface cannot express, recorded as blocked; then "no defensible experiment". Memory verify is
    clean.
  - **Screenshots:** `docs/screenshots/ui_research_findings_*.png`.
  - **Validation:** this is software verification only. "Self-improvement" and part B stay NOT VALIDATED.

## 5. Open items, in order

000. **`bars_asof` point-in-time comparison (2026-10-10).** DR-010 section 9a, finding 1 is repaired on branch
   `claude/bars-asof-instants`.
   - **What changed.** Knowledge times are compared as instants, at their declared precision, before the latest
     version is chosen. Ambiguous times fail closed. Evidence: `docs/evidence/bars_asof_instants_2026-10-10/`.
   - **Open.**
     - The branch already contains the workbench commit `4dc2211`, and DR-010 section 9a now records the repair.
       `claude/egx-quant-lab-build-xrej1s` can fast-forward to it.
     - The workbench keeps its own cutoff workaround; whether to simplify it is the workbench's decision.
     - Any available-clock research already run on real CSV data, whose `available_at` keeps the source's offset,
       may change when re-run. It was not re-run here, and real homes were not opened.
     - The recorded clock is UTC on both sides, so it is expected to be unaffected.
     - **Correction (2026-10-10, audit of `4c66e54`).** Converting a cutoff to UTC does not resolve the repeated-hour
       policy; it only avoids the ambiguity error. `decision_cutoff` took the first 23:59:59 on a fall-back day.
       Now `execution-definition/2` (final occurrence; a nonexistent day end fails closed), plus offset-minute
       validation and an exact UTC-first cutoff split. Old `/1` evaluations are refused for deployment and need a
       re-run. Other time helpers were not changed. Evidence: `docs/evidence/bars_asof_residuals_2026-10-10/`.
00. **Validation controls follow-ups (2026-10-08; updated 2026-10-09 after the repairs of the audit of `df22f11`).**
   - **D4, writer-lock ownership and crash recovery (2026-10-16; awaiting independent review).**
     - **Reproduced.** The old O_EXCL PID file let two processes own one store during stale-PID recovery (0.674 s
       intersection on the review's probe). `close()` removed a replacement owner's lock. A failed initialization
       leaked the lock, empty or malformed text blocked every writer, and Windows treated an unqueryable PID as dead.
     - **Now.** Ownership is an OS exclusive lock on an open descriptor of the persistent `<db>.writer.lock`
       (Windows `msvcrt.locking` on one byte past the text; elsewhere `fcntl.flock`). egxlab never removes the file
       and never trusts its text (`egxlab-writer/2 pid=N`). `close()` and a failed initialization release only their
       own descriptor, and a crash releases the lock through the OS.
     - **Compatibility.** Legacy bare-PID text is refused while its process is alive or uncertain, and adopted once
       provably dead. Older versions refuse the store after the first new open; rolling back needs the file removed
       by hand while no writer runs.
     - **Selfcheck.** `kill_and_recover` now records `writer_lock_held_at_kill` and `writer_lock_held_after_recovery`.
     - **Tests.** `tests/invariants/test_writer_lock_ownership.py`: 31 tests, 19 failed before; after, 28 passed and
       3 POSIX skips. The real CLI kill-and-recover passed on a synthetic demo home.
     - **Evidence.** `docs/evidence/writer_lock_ownership_2026-10-16/`.
     - **Open.** The POSIX branch was not executed. Network or cloud-synced homes are unsupported. Mixed-version
       concurrent writers are unsupported. Next after review: the Simple-view pilot's build provenance (D2), the
       scheduler launch path, and an append-only restatement design for D13-type corrections.
   - **D13 (2026-10-11):** an owner entry (correction or backdated fill, owner API or CSV) that would leave a recorded
     dividend entitlement stale is refused atomically (`CORRECTION_CONFLICTS_WITH_RECORDED_ENTITLEMENT`);
     `ops.entry.entitlement_inconsistencies` reports histories that are already inconsistent. Append-only restatement is
     not implemented. Split/bonus adjustments are not gated (applied to the holding at that time).
   - **D3 (2026-10-11, `variant-replay/2`):** the legacy research variant replay now decides (ranking and sizing) on what
     was known at each decision cutoff and fills/marks each interval on the bars known at the next decision's cutoff (the
     continuous replay's rule, shared `runner.interval_bars`). Only current-version variant trials supply Sharpes to the
     deflated-Sharpe spread (counts still include all); older supporting trials are refused (`VARIANT_REPLAY_STALE`) until
     rerun. Existing research results must be rerun to count. Next: writer-lock ownership and recovery (D4; never
     auto-delete an unreadable lock), the Simple-view pilot's build provenance (D2), the scheduler launch path, and an
     append-only restatement design for D13-type corrections.
   - **Audit repairs D1, D5, D6 (2026-10-11):** a held security without a price gives a PARTIAL report (valuation
     unavailable, owner proposals withheld); unexpected run failures are recorded FAILED; `egxlab import` works through the
     owner-entry boundary; exports no longer claim certified data. **Next financial milestone: D3** (research variant
     replay must use decision, fill and valuation clocks) **and D13** (a purchase correction must not leave dividend income
     at the old quantity: atomic refusal first), as separately reviewable changes. Then writer-lock ownership and recovery
     (D4; never auto-delete an unreadable lock), the Simple-view pilot's build provenance (D2) and the scheduler launch
     path. Known limits: a failed scheduled run takes no backup that day; a same-session re-issue after a PARTIAL report
     hits the pre-existing report/risk id conflict; the Streamlit/UI banners still say "certified". Follow-up (audit of
     `44f9134`, R1/R2): failure state is keyed on a finalized status (an export failure after the report is stored is
     recorded FAILED with its `report_id`), logging is separate from the database update, and `egxlab scheduled` states
     the real recording outcome; if the database itself cannot be updated the run can still show STARTED.
   - **Research workbench pilot (2026-10-10, DR-010): DEMO only.** Next, per DR-010 section 10: before any real-data run,
     define an eligible real dataset contract, an artifact/policy binding and prospective validation; until then real
     mode stays refused. The shared `marketdata.bars_asof` text timestamp comparison is repaired (item 000). Antigravity macro exports stay unintegrated (audit of `375bc15`, 13 residual
     failures); the application-side contract is documented only (`docs/research/macro_import_contract.md`).
   - **DR-009 is implemented (2026-10-09).**
     - A continuous FIXED_CANDIDATE can now be evaluated (`continuous: true`) and, after an owner approval, run by
       `daily-lane/2`. Every legacy runner-evaluated strategy stays refused by `daily-lane/1`.
     - **Next single milestone:** a first REAL continuous evaluation of one pre-registered fixed candidate on the
       admitted close-only data, run as a research result (no approval).
     - Before that evaluation can mean anything, the corporate actions it would cross must be VERIFIED (unverified
       ones withhold the book), and at least one other candidate must exist on the same basis (D1).
     - **Since the repairs of 2026-10-10 (DR-009 section 14):**
       - comparable Sharpes must share `comparison-context/1`. A continuous evaluation recorded before then carries no
         context, so it must be re-run before approval or daily use;
       - one withheld interval stops the whole paper account;
       - the owner proposal shows funded quantities apart from conditional value targets.
     - Known limits are in DR-009 section 13:
       - decision windows use the evaluation calendar (L5);
       - a daily run issued before 23:59:59 Cairo decides on less data (I1);
       - a paper account stopped by `PAPER_HISTORY_CHANGED` is restarted only through a new approval.
     - The Codebase Memory MCP download (v0.11.0, 39,858,881 bytes, sha256 recorded in `docs/DEVTOOLS.md`) waits for
       the owner's confirmation.
   - **Prospective workflow NOT IMPLEMENTED.** Nothing links a stored forecast to a frozen process, and the daily lane
     does not set `target_session`, so real forecasts are WITHHELD under `forward-evidence/1`.
   - **REAL selections need a selection-provenance record** (`research.provenance.record`) before a final period can be
     UNTOUCHED and, since 2026-10-09 (`confirmation/1`), before a REAL selection can become PROMOTION_CANDIDATE or be
     approved. After recording one for a RESEARCH_CANDIDATE, `workflow.repromote(store, packet_id, by=...)` re-runs every
     approval check (it refuses any other status, and a packet older than the family's latest trial). No CLI or UI
     writes a record yet. Legacy campaigns stay CANNOT_ESTABLISH. A hypothesis a REAL campaign's loop proposed also needs
     that campaign's own clean statement, its data access and model knowledge clear, and a statement naming a loop or AI
     idea source. Bound packets and approvals made before 2026-10-09 carry no confirmation decision and are refused.
   - **Limits documented by the 2026-10-09 review (LOW):** re-importing into a home built before `quote-derivation/1`
     leaves its legacy quote series current beside the re-derived ones (build a fresh home); a later quote's id depends
     on which earlier captures are present at import (append-only; a temporarily missing folder adds rows when it
     returns); `cost_stress: "2.0"` as a string is refused; the confirmation window is the research period, not the
     holdout.
   - **Closed 2026-10-09:** the quote-series import conflict (audit F1) is repaired; the 8 Oct run is inspected and staged
     into research home v10 (section 3).
   - **Search freshness and lifecycle (audit of `d31b812`, 2026-10-09).** Declared scope: any later trial in a family
     makes its packets stale for new promotion and approval, and switches an approval in force off for daily use until
     the strategy is re-evaluated and approved again (also DEMO trials sharing the family name; the exploratory loop only
     writes `sfam_*` families). No frozen-deployment scope is defined. A decided hypothesis is re-run only with
     `research run --requeue-reason`. Limits documented by the review (LOW/INFO): a trial landing in the family between
     packaging and recording leaves the hypothesis EVALUATING (fails safe; a re-run recovers); `approve` verifies before
     its writer transaction (the daily lane re-checks); a retired approval's packet can be approved again if still
     fresh; `repromote` has no CLI/API caller; the context manifest is compared within a run, not recomputed at
     approval, and selections recorded before it compare declared identities only.
   - The binding re-derives from stored records but is not a signature (a writer could forge consistent records). For
     legacy selections `search_accounting.trial_sharpes` can still satisfy D1 with caller-supplied Sharpes (DR-009
     section 12); continuous evidence uses only stored candidate trials, and approval recomputes their spread.

0. **Browser interface and terminal follow-ups (updated 2026-10-08).**
   - Closed: a SELL beyond the recorded holding is refused (`e4ca2c7`); the seven findings of Codex's audit of `ad23e9f`
     (legacy retry duplication, correction recovery, entry dates, selection fallback, identity-conflict charts, launch
     folders, forecast wording) are repaired with regressions (`docs/evidence/repairs_ad23e9f/`), and so are the two MEDIUM
     and the LOW residuals of the independent review of those repairs (IMPLEMENTATION_LOG, 2026-10-08).
   - Still open (limits, not defects found):
     - an entry whose outcome is unknown is kept in this browser's IndexedDB for the production home (audit R1; updates
       atomic across windows since C1, closed 2026-10-08): another browser, or the program opened at another port or host
       name (another origin), does not see it; a private window or clearing site data loses it; a browser that blocks
       site storage cannot send entries at all (it says so); only Chromium was exercised in a real browser;
     - an untouched default entry date is fixed when the form opens, so a page left open past midnight keeps yesterday's
       default until "Record another entry"; while an outcome is unknown the form is locked and only the original values
       can be resent (intended);
     - the terminal's resize/drag/persistence paths and mobile gestures are not exhaustively tested;
     - the 184 staged histories and the bridge totals were not recounted by an independent full import;
     - the real staged set has no identity conflicts today, so the conflict path is exercised by synthetic fixtures only;
     - `install_app_shortcut.ps1` now carries the launch options (audit R2, closed 2026-10-08); an Explorer double-click
       on a generated shortcut, and the launcher's wait-for-Enter after a refused start, are not covered by automated
       tests (the tests start the same command line with redirected input).
   - Two local test conditions remain unverified in the default environment: the SPA-wrapper test needs the `research`
     extra (`arch`; it passes in the project `.venv`, Python 3.11.16, arch 8.0.0), and `test_symlinked_home_is_refused`
     needs the Windows symlink privilege, which this PC does not grant (no setting was changed to obtain it).
   - Generated (AI) library answers are not part of this version; any future one must go through the attempt journal and
     an explicit owner action, never a page load.
   - Retire the Streamlit fallback only after the owner has used the browser interface for real work.
   - Smart App Control blocked `.venv`'s sqlite on 7 Oct and then stopped; if it returns, use the CPython 3.12.14
     environment (`docs/APP.md`). The daily task created by `scripts\schedule_daily.ps1` uses `uv run` (that is, `.venv`).

1. **Data admission.** All 222 ISINs are blocked for recommendations.
   - **Remaining blockers:**
     - Calendar CONFLICT, 6 vs 8 Oct. Official EGX pages are unreachable from this PC (TCP reset; WAF page). The owner can
       open the EGX calendar or notice in a browser and record the passage, then run `staging calendar-confirm`.
     - Permitted use is UNDECIDED for every source. The owner decides, using `docs/research/source_use_evidence_2026-10-06.md`.
     - No dated historical identity versions; the universe is the current listing only.
     - EGX history is close-only (no OHLC).
     - Basis is untested for series without a discriminating event.
   - **Evidence gathered this milestone (nothing here is resolved):**
     - **Event-specific consistency, not a price basis.** At 5/5 provider-reported split/bonus events (COMI, INFI ×3, ARAB) the EGX
       history close falls by the event ratio (v9, 8 Oct: 10/10 at 6 names, adding MPCO ×2, IFAP ×2 and LUTS ×1). That is consistent with as-traded prices at those events only, under a heuristic
       whose error rates are not validated. Every series' price_basis stays UNKNOWN; dividend treatment and the convention between
       events are not established.
     - **Provisional label inference.** For 9 instruments, a quote labelled 4 Oct matches the session after the label (its
       prevClose equals the history close at the label, and it was written on the next calendar session). The finding is
       PROVISIONAL while the calendar is unverified; the label is kept as the source gave it.
       - Yahoo corroborates it for 8/8 instruments captured that evening: Yahoo's 5 Oct close and volume equal the quote
         labelled 4 Oct.
       - The evening snapshot shows the same one-session lag (labelled 5 Oct, written 6 Oct).
     - **Calendar pattern.** EGX history bars exist on three mid-week dates the aggregator lists as 2026 holidays, and each
       following Thursday is missing. That is consistent with holidays moved to Thursday. It is circumstantial; the calendar
       file is unchanged.
2. **6 and 8 October session status.**
   - **Done: the 6 Oct snapshot comparison** (integration doc sections 15-16). Under the stricter `/2` classifier the result is
     FRESH_ACTIVITY_OBSERVED (PROVISIONAL); the first `/1` run called it MIXED.
     - 220 of the 221 compared instruments show fresh activity written on 6 Oct, with a positive previous close chaining to
       the probe and changed activity fields. That is consistent with 6 Oct being a session.
     - Listed apart, not as refutations: EGX30ETF's previous close does not chain, and EGSA (US$) is absent from the evening
       response. That response is an observed source set of unverified completeness, and absence is not a delisting.
     - The calendar file is unchanged.
   - **Done: 7 Oct (8 Oct, integration doc section 19).**
     - The refreshed EGX histories of COMI, INFI and ARAB (captured 7 Oct 20:30) carry 5 Oct but no 6 or 7 Oct bar. Their new
       5 Oct bars equal the probe's quotes labelled 4 Oct (close and volume): the market-watch label lag is now corroborated by the
       history route too (12 match, 7 not yet published, 0 unexplained). Still PROVISIONAL; nothing relabelled.
     - The 6 Oct and 7 Oct evening snapshots give FRESH_ACTIVITY_OBSERVED (PROVISIONAL), 217 of 220. Listed apart: chain breaks
       EXPA, EGX30ETF and ORHD; EGSA back (labelled 5 Oct); DEIN and NDRL new with old labels; GTEX absent.
   - **Next.**
     - The EGX history's first publication of 6 Oct (and its label): the next completed refresh run, read after its `run.json`.
     - The 8 Oct evening snapshot against the 7 Oct evening snapshot (the moved-holiday test).
     - EGSA, EGX30ETF, EXPA, ORHD, DEIN and NDRL go to the identity review, with LUTS's EGX history start (2024-07-22, on a
       Yahoo event date, with 224 earlier Yahoo closes).
     - Known limits from the independent review (integration doc section 19): history bars can be published late, so
       point-in-time availability of history bars is not established; matrix rows contain one SUITABLE_LIMITED vintage per
       refresh (count by ISIN).
   - Treat all of this as evidence, not proof.
3. **Market rules.** Tick, lot and settlement rules are UNVERIFIED and block sizing in real mode. The official pages could not
   be reached from this PC (`docs/research/official_evidence_2026-10-06.md` has leads). Once a page is reachable, run
   `rules verify-public --live`, then `rules confirm` with verbatim quotes.
4. **Corporate actions.** Only unverified provider events exist. An official disclosure feed, or the owner's broker statements,
   would allow more series to be tested.
5. **Investment validation (part B).** A forward paper record and real-data research, only after admission passes.
   - **Exploratory loop on real data:** blocked until REAL execution-eligible price bars exist (`explore create` refuses
     without them; `run` stops at its prerequisites).
   - **No automated final confirmation:** the loop has no final-confirmation step. A candidate that passes its checks on
     reused validation data is a `RESEARCH_CANDIDATE` only; confirming it needs sessions first recorded after its
     campaign was frozen.
   - **Owner decision before AI:** any AI provider for the researcher or critic is the owner's choice (`--proposer ai`
     uses the configured provider and budgets).
6. **Bounded history refresh: implemented, offline-tested, and its first scheduled operational check done** (run of 7 Oct,
   inspected offline on 8 Oct: 3 of 3 succeeded; integration doc sections 18-19). For each later run, repeat the checks below
   only after its `run.json` exists, and build a new home (v10, …) only if the new evidence warrants it.
   - **What was built.** In the collector package, `collect --source egx --refresh --symbols COMI.CA INFI.CA ARAB.CA --limit 3`
     runs as the launcher step `egx-history-refresh`, right after the evening observation:
     - the full 1,095-day window;
     - at most one capture per name and Cairo day, reusing a same-day full capture;
     - the shared 25/day cap, cooldowns and the 401/403/429 stop, with skips recorded and resumed;
     - pending backfills untouched;
     - new captures with a `refresh` provenance block.
   - **Recoverable copy:** `egx_collection_v1/backups/20261006T184656Z_pre_history_refresh/` (with before and after SHA-256 hashes).
     The task is unchanged.
   - **What a scheduled run may do.** It makes *up to three* named refresh requests, subject to same-day reuse, available quota,
     cooldowns, failures and the scheduler actually executing. Three successful captures are not guaranteed, and neither is
     the 18-call total (5 snapshot pages + 3 new refresh requests + 10 backfills).
   - **Next checkpoint.** Do this only after a scheduled run has a completed `run.json`; do not wait or poll for it. Full steps
     are in integration doc section 18.
     1. Read the `egx-history-refresh` output: attempted, reused, skipped and failed names with their reasons. Then read the
        manifest's EGX request count and cooldown for that Cairo day.
     2. Inspect each new `kind: refresh` capture's provenance: the `refresh` block, the `date=1095` URL, the raw sha256 and the
        parser quality. Earlier captures must be unchanged.
     3. In successful refreshed histories only, check whether COMI, INFI and ARAB have 5 and 6 Oct bars. Do not force them to
        exist and do not change dates.
     4. Import accepted captures into a new research home (the next unused version; v9 is taken) under the existing gates, and
        compare with the previous home at the same `now` (evaluate the old home only on an isolated copy).
        Do not promote calendar, price basis, OHLC, execution or recommendation eligibility outside those gates.
   - **Coordination (corrected after the review of da60e98).**
     - **DeepSeek is not sending EGX traffic.** Its `collect.py reparse` reads saved raw artifacts offline, and its EGX source is
       disabled. It is no evidence of concurrent EGX traffic and no reason to hold the refresh.
     - **An empty refresh list pauses nothing else.** `-RefreshSymbols @()` disables only the refresh: the market snapshot and
       the EGX backfill steps still call EGX. If concurrent EGX traffic is ever demonstrated, coordinate the provider as a whole.
     - **Yahoo.** Future live Yahoo collection by the DeepSeek package would need shared-provider accounting.
     - **Not integrated.** That package is being repaired against a separate audit. Do not integrate it until its findings are
       repaired and rechecked.

## 6. Development agents

These are temporary build helpers. Keep each one bounded, give it exclusive files, cap spawn depth at 1, and set its model
explicitly:
- Opus for accounting and fee logic;
- Sonnet for PowerShell;
- Haiku for pure download chores.

The lead (Opus) reviews their work. Their live sessions do not transfer between chats.

## 7. Verify-state commands (owner's Windows checkout)

```
cd C:\Users\mofah\Desktop\AQR-EGX
git fetch origin claude/egx-quant-lab-build-xrej1s; git status; git log --oneline -5
uv sync --frozen --extra research
uv run pytest -o addopts="" -q tests/invariants/test_fee_profiles.py tests/unit/test_admission_evidence.py   # quick sanity
```

## 8. Exploratory research (DR-007): exact usage

Use a demo home, or any home with REAL execution-eligible price bars. Real mode refuses today.

```
uv run egxlab --mode demo --home <demo home> explore demo                 # new labelled DEMO campaign + 3 iterations
uv run egxlab --mode demo --home <demo home> explore status               # budgets, stop reasons, final-test status
uv run egxlab --mode demo --home <demo home> explore run --campaign <cmp_id> --iterations 2
uv run egxlab --mode demo --home <demo home> explore memory --campaign <cmp_id> [--json]
uv run egxlab --mode demo --home <demo home> explore select --campaign <cmp_id> --memory-id <mem_id> --by Owner --reason "..."
uv run egxlab --mode demo --home <demo home> explore correct --memory-id <mem_id> --by Owner --reason "..." --concern "..."
uv run egxlab --mode demo --home <demo home> explore verify               # memory chain; exit 1 on any problem
uv run egxlab --mode demo --home <demo home> explore resolve-call --campaign <cmp_id> --decision retry|abandon --by Owner --reason "..."
                                    # only when a run stopped with CALL_OUTCOME_UNKNOWN (a request whose result is unknown)
uv run egxlab explore create --title "..." --final-sessions 60 [--research-end YYYY-MM-DD] [--max-proposals N]
    [--max-trials N] [--max-model-calls N] [--max-runtime S] [--max-variants N] [--iterations-per-run N]
    [--source "id|citation|text"] [--base-config '{"n_folds":4,"min_train":60}']
```

**Defaults.**
- `--proposer fixture`: deterministic offline rules, labelled mock, usage recorded as unknown.
- `--critic checklist`: software only, no model calls.

**Options.**
- `--proposer ai` and `--critic ai`: use the configured provider under its ceilings.

**Model requests.** `--max-model-calls` counts physical requests, reserved before sending (failed, refused, invalid and
unresolved ones included). If the process stops after a request was sent but before its result was stored, or the
transport fails after sending, the request may have been processed and billed: the next run stops with
`CALL_OUTCOME_UNKNOWN` and sends nothing until `explore resolve-call` records `retry` (exactly one new, budgeted request)
or `abandon`. A stored answer is replayed instead of being requested again. Details: DR-007, *Model requests*.

**Recording.** Each campaign's records are `docs` rows of these kinds:
- `ResearchCampaign`, `CampaignEvent`, `EvidencePacket`, `ExposureRecord`;
- `ProposalRecord`, `ModelCallRecord` (logical role call), `ExperimentResult`, `CritiqueRecord`;
- `ModelAttempt`, `ModelAttemptOutcome`, `AttemptDecision` (the attempt journal; also used by the daily report);
- `ResearchMemoryEntry`;
- plus the usual `Hypothesis` and `TrialRecord` records.

`egxlab backup` checkpoints also record the memory chain head.

## 9. Browser interface, library and staging view (DR-008): exact usage

```text
scripts\egx_app.cmd [-Mode demo|real] [-HomeDir <home>] [-Port 8765] [-StagingHome <review home>] [-BridgeHome <bridge home>]
                    [-CollectorRoot <collector data folder>] [-NoBrowser] [-Rebuild] [-CheckOnly]
scripts\egx_app.cmd -Mode real -HomeDir <real home> -StagingHome C:\Users\mofah\Desktop\AQR-EGX\data\review_expansion_v1 -BridgeHome C:\Users\mofah\Desktop\AQR-EGX\data\collector_bridge_v1
egxlab --mode real app --staging-home data\review_expansion_v1 --bridge-home data\collector_bridge_v1 --collector-root <collector data folder>
egxlab --mode real staging import-expansion-master --package <egx_data_expansion> --review-home data\review_expansion_v1
egxlab --mode real staging collector-bridge import|status --collector-root <egx_collection_v1> --dest data\collector_bridge_v1
cd web; npm ci; npm run build; npx vitest run          # rebuild the interface after changing web/src
egxlab --mode real library add <file> --key <key> --source <source> --granted-by <who> --basis <basis> [--published <date>]
egxlab --mode real library permit <key> --granted-by <who> --basis <basis> [--use search] [--use assistant_context]
egxlab --mode real library list | verify | ask "<question>" [--as-of <date>] [--campaign <id>]
egxlab staging import-expansion --package <egx_data_expansion> --review-home <new folder>   # never the configured home
egxlab staging review-expansion --review-home <that folder>
```

**Rules the code enforces (do not weaken):** 127.0.0.1 only and Host checked; no CORS; writes need same Origin, the per-launch
token and JSON; reads never lock, write, connect out or call a model; a submission id is used for one set of values only;
approval is re-checked inside the writer; demo and real data never share a payload; library restrictions are applied before
the per-question index is built; staged closes are research-only and admitted for nothing by the import; the expansion
package is read, never changed. Tests: `tests/unit/test_api_app.py`, `test_library.py`, `test_expansion_bridge.py`,
`web/src/lib.test.ts`.

**Python on this PC.** If Windows blocks `.venv` again, the launcher uses `config\launcher.local.env`
(`C:\Users\mofah\AppData\Local\egx-py312`, CPython 3.12.14, same `uv.lock`). Run tests the same way:
`C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest -q`.
