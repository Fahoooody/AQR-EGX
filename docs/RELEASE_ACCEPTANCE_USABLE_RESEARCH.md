# AQR Lab — Usable Research Release Acceptance & Unresolved Limitations

**Release Scope Statement:** This document records the software completion boundary for **AQR Lab as usable local quantitative research software**. It explicitly separates **software verification** (deterministic unit tests, invariants, frontend typecheck/vitest/axe/e2e, and synthetic/approved-copy trials) from **investment validation** and **live trading readiness** (**NOT VALIDATED**).

---

## 1. Software Capabilities Integrated Locally (`claude/egx-quant-lab-build-xrej1s` at `8866528`) & Open Review Queue

Batches 1–6 (**`T-071`–`T-086`**) are now integrated locally on `claude/egx-quant-lab-build-xrej1s` (`8866528`, **not pushed**) with combined batch acceptance checks and independent read-only Pro reviews recorded. Three additional tasks (**`T-087`–`T-089`**) are staged on isolated worktrees for separate owner local merge approval:

| Task | Status / Branch | Scope Delivered | Stamp / Review Evidence |
| --- | --- | --- | --- |
| **T-071** | Integrated (`claude/egx-quant-lab-build-xrej1s`) | Truthful market-data freshness / PARTIAL / STALE / MISSING visibility | Batch 2 Playwright + pytest integration acceptance (`445/445`) |
| **T-072** | Integrated | Isolated backup & restore verification (`COPY_DIRS`, SQLite integrity, traversal guard, `library.verify`) | `d5a7d2` (52p), `7a6e7f`, `1f30e1`; `REVIEW_e60ffc7.md` |
| **T-073** | Integrated | Same-session PARTIAL report reissue (`reissue_of`, deferred report/risk writes, `paper_step` collision guard) | `5614c9` (38p), `2d55a8`; `REVIEW_c2ae437.md` |
| **T-074** | Integrated | Engine Settings daily pipeline pinning (`rules_in_force`, `cost_profile`, `code_revision` + unknown-terms API) | `bc38d0` (101p); `REVIEW_6e2cc76.md`; combined T-073+T-074 pipeline checks |
| **T-075** | Integrated | Structured news/event intake pilot (`NEWS_INTAKE_EVENT_TYPES`, dual clocks, hash-chained store, non-causality refusal) | `806bc1` (18p); `REVIEW_7fe4b2e.md` |
| **T-076** | Integrated | Optional OpenFIGI identity corroboration wrapper (offline cache, unambiguous EC filter, `AQR` dated authority kept) | `4b23bd` (52p); `REVIEW_4ffa749.md` |
| **T-077** | Integrated | Section 5 quant fixes: pairs max-hold/signal timing docstring alignment + fixed-income clean/dirty accrued-interest contract | `9b6f3e` (118p); `REVIEW_8e48458.md` |
| **T-078** | Integrated | Mixed-horizon label-end disjointness guard, purged walk-forward / CPCV & skfolio comparator (`-m invariant` clean) | `c8b784` (28p), `1c65c4`; `REVIEW_abbfabf.md` |
| **T-079** | Integrated | Expose current collector histories (`EGX_PUBLIC_BETA`, `YAHOO_CHART`) in `StagingService` without quotes/superseded series | `f5e27c` (80p, 1 deselected); `REVIEW_022e0b5.md` |
| **T-080** | Integrated | Local D-Tale copied-export wrapper (SHA-256 tree manifest, loopback bind, anomaly checks, graceful absent fallback) | `868ea3` (24p); `REVIEW_dea8c5a.md` |
| **T-081** | Integrated | Bounded offline dual-clock PIT event replay (Point72 CSP probe + `native_monotonic_pit_engine`, restatement invariance) | `d9de9b` (8p); `REVIEW_3003ca6.md` |
| **T-082** | Integrated | Material financial numeric verification gate (`SECOND_CHECK_REQUIRED`, dash-zero/sign/scale/scope/clock rejections, PIT export) | `c284d2` (17p); `REVIEW_7eaa071.md` |
| **T-083** | Integrated | Frontend collector history lineage & candidate linked selection (`Staging.tsx`, `market.tsx`, `data.tsx`, `candidates.tsx`) | Batch 5 PASS `74048416` (30p e2e, 696p vitest) + `1feb1b`; `REVIEW_c03c2bf.md` |
| **T-084** | Integrated | Owner runbook, release acceptance boundary, and campaign licence inventory (`OWNER_GUIDE_AND_RUNBOOK.md`) | Batch 5 PASS (`58f478` / `0c77b3` 120p); `REVIEW_4481084.md` |
| **T-085** | Integrated (`85a248c`) | Forward scorecard read-only API & Engine Settings cost profile bridge (`src/egxlab/research/scorecard.py`, `GET /api/v1/research/scorecards`) | `6e741c` (81p); Batch 6 PASS `d4fc5d` (`309`p) & `cca972` (`COMBINED_T085_T086_ACCEPTANCE_PASS`); `REVIEW_31f2242.md` |
| **T-086** | Integrated (`8866528`) | Integrated outage/quota/staleness summary & `runs.detail` flows (`src/egxlab/api/status.py`, `test_integrated_outage_quota_stale_flows.py`) | `46d26b` (72p); Batch 6 PASS `d4fc5d` (`309`p) & `cca972`; `REVIEW_a4086c5.md` |
| **T-087** | Pending local merge (`task/T-087`, `bf1f894`) | Forward Scorecard UI panel (`#rs-scorecards` in Research) exposing evidence class, excluded origins, and cost-profile matching | Clean-SHA `b50ef096` PASS (`536884`, `c8769f` 699p, `592a70`, `93739f` 30p e2e); `REVIEW_b50ef09.md` (**APPROVED**) |
| **T-088** | Pending local merge (`task/T-088`, `2763825`) | DR-013A Stage T3 fractional-entitlement keyword scanner (`config/fractional_keywords.json`), recording fields & staging gate | Clean-SHA `07736a50` PASS (`bed6dc` 209p); `REVIEW_07736a5.md` (**APPROVED**) |
| **T-089** | Pending local merge (`task/T-089`) | Reconcile this release acceptance document and complete manifest dependency/licence inventory (`REUSE_AND_LICENCES.md` §9) | Clean-SHA release doc & inventory tests + Pro review |

**Owner walkthrough readiness:** Local integration of `T-071`–`T-086` on `claude/egx-quant-lab-build-xrej1s` (`8866528`) is complete; the owner can perform the manual release walkthrough on this integrated checkout at any time (no longer blocked on waiting for `T-071`–`T-084`), while optional merges for `T-087`–`T-089` sit in isolated review branches.

---

## 2. Explicit Scope Boundaries & Unresolved Owner Approval Gates

### Investment & Data Validity Limits (`NOT VALIDATED`)
- **Statistical & financial edge:** Software correctness does NOT imply profitable alpha, valid out-of-sample live performance, or full EGX history validation. Real-investment readiness stays **`NOT VALIDATED`** until full historical EGX data is purchased/admitted, source permissions are documented per feed, trading calendar dates beyond verified rows are confirmed, and elapsed forward evidence is scored.
- **Cash-inclusive frontier reporting:** Quant `frontier.py` keeps risky-sleeve vs cash-sleeve (`risky_*` / `total_*`) semantics explicit; full-portfolio frontier curve summary extension remains optional follow-up if needed.
- **Younit:** Remains explicitly **parked** until documented rights, read-only access or permitted export, and representative sample exist.
- **Arelle XBRL:** Offline synthetic feasibility trial (`outputs/aqr_open_source_trials_20261108/arelle.json`) complete; remains **deferred** unless a confirmed real Egyptian issuer XBRL filing source emerges.

### Owner Approval Gates Blocking Direct Execution
1. **Remote push, worktree cleanup, and `T-087`–`T-089` local merge:** Local integration for `T-071`–`T-086` is complete on `claude/egx-quant-lab-build-xrej1s` (`8866528`); pushing, removing campaign worktrees (`T-071`–`T-089`), and landing `T-087`–`T-089` require separate owner approval.
2. **Scheduler recovery (`\EGX-Research-Collector-v1`) & failed-day backup policy:** Missed runs on 30 Oct and 8/11/12 Nov traced to `StartWhenAvailable = False` and `WakeToRun = False`; live scheduler settings edits and failed-day backup policy choice require owner approval.
3. **`N-01` / `T-037` active writer handover:** Assigned to `Qoder Desktop` (`AQR-EGX-wt\T-037` at `04aded8`, Gate 4 `CHANGES REQUIRED`); awaits owner writer reassignment/disposition.
4. **Short selling policy (`docs/WORKER_RULES.md` Rule 7 amendment):** Requires explicit written owner amendment authorizing opt-in hypothetical short research for competition evaluation while keeping long-only production defaults.
5. **Shared environment installs (`C:\Users\mofah\AppData\Local\egx-py312`):** Enabling optional extras (`gs-quant==2.2.5`, `dtale`, Point72 `csp`, `skfolio`) in the everyday Python environment requires explicit owner approval.
6. **Historical EGX data purchase, broker terms, and live collection:** Excluded from synthetic/bounded campaign scope; broker fee schedules and live trading execution remain strictly manual and outside the app.
7. **Installable native apps (Windows / Android / iOS):** No standalone bundler (`pyinstaller`, `iscc`, `makensis`, `flutter`, `android`/`adb`, or macOS Xcode signing toolchain) is provisioned on this host; desktop delivery currently uses local `egx_app.cmd` + Desktop shortcut.
8. **Human-only attestations & real-site owner walkthrough:** Owner must verify live PDF/Arabic transcripts, reconcile real personal ledger/cash records if supplied, and sign off final integrated release walkthrough after integration.
