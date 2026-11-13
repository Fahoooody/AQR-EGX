# AQR Lab — Usable Research Release Acceptance & Unresolved Limitations

**Release Scope Statement:** This document records the software completion boundary for **AQR Lab as usable local quantitative research software**. It explicitly separates **software verification** (deterministic unit tests, invariants, frontend typecheck/vitest/axe/e2e, and synthetic/approved-copy trials) from **investment validation** and **live trading readiness** (**NOT VALIDATED**).

---

## 1. Software Capabilities Ready Across Reviewed Task Branches (Awaiting Owner Integration Approval)

All tasks below completed isolated implementation on dedicated task branches from `ac91a2b`, carry clean-SHA `scripts\verify.ps1` PASS stamps (`0 changed paths`, zero protected-data warnings), and passed independent read-only Pro reviews (`APPROVED`):

| Task | Branch / Last Code SHA | Scope Delivered | Clean-SHA Stamp / Review |
| --- | --- | --- | --- |
| **T-071** | `task/T-071` (`00f39a2` / `5ed2ec6`) | Truthful market-data freshness / PARTIAL / STALE / MISSING visibility (prior active writer) | Prior REVIEW-READY (`tests/unit -m "not slow"` partition 4194 passed) |
| **T-072** | `task/T-072` (`e60ffc76`) | Isolated backup & restore verification (`COPY_DIRS`, SQLite integrity, traversal guard, `library.verify`) | `d5a7d2` (52p), `7a6e7f` (-m invariant), `1f30e1` (--live-data 6p); `REVIEW_e60ffc7.md` |
| **T-073** | `task/T-073` (`c2ae4376`) | Same-session PARTIAL report reissue (`reissue_of`, deferred report/risk writes, `paper_step` collision guard) | `5614c9` (38p), `2d55a8` (-m invariant); `REVIEW_c2ae437.md` |
| **T-074** | `task/T-074` (`6e2cc76f`) | Engine Settings daily pipeline pinning (`rules_in_force`, `cost_profile`, `code_revision` + unknown-terms API) | `bc38d0` (101p); `REVIEW_6e2cc76.md` |
| **T-075** | `task/T-075` (`7fe4b2ec`) | Structured news/event intake pilot (`NEWS_INTAKE_EVENT_TYPES`, dual clocks, hash-chained store, non-causality refusal) | `806bc1` (18p); `REVIEW_7fe4b2e.md` |
| **T-076** | `task/T-076` (`4ffa7497`) | Optional OpenFIGI identity corroboration wrapper (offline cache, unambiguous EC filter, `AQR` dated authority kept) | `4b23bd` (52p); `REVIEW_4ffa749.md` |
| **T-077** | `task/T-077` (`8e48458a`) | Section 5 quant fixes: pairs max-hold/signal timing docstring alignment + fixed-income clean/dirty accrued-interest contract | `9b6f3e` (118p); `REVIEW_8e48458.md` |
| **T-078** | `task/T-078` (`abbfabf0`) | Mixed-horizon label-end disjointness guard, purged walk-forward / CPCV & skfolio comparator (`-m invariant` clean) | `c8b784` (28p), `1c65c4` (`-m invariant` pass); `REVIEW_abbfabf.md` |
| **T-079** | `task/T-079` (`022e0b5d`) | Expose current collector histories (`EGX_PUBLIC_BETA`, `YAHOO_CHART`) in `StagingService` without quotes/superseded series | `f5e27c` (80p, 1 deselected); `REVIEW_022e0b5.md` |
| **T-080** | `task/T-080` (`dea8c5a2`) | Local D-Tale copied-export wrapper (SHA-256 tree manifest, loopback bind, anomaly checks, graceful absent fallback) | `868ea3` (24p); `REVIEW_dea8c5a.md` |
| **T-081** | `task/T-081` (`3003ca6f`) | Bounded offline dual-clock PIT event replay (Point72 CSP probe + `native_monotonic_pit_engine`, restatement invariance) | `d9de9b` (8p); `REVIEW_3003ca6.md` |
| **T-082** | `task/T-082` (`7eaa0717`) | Material financial numeric verification gate (`SECOND_CHECK_REQUIRED`, dash-zero/sign/scale/scope/clock rejections, PIT export) | `c284d2` (17p); `REVIEW_7eaa071.md` |

---

## 2. Explicit Scope Boundaries & Unresolved Owner Approval Gates

### Investment & Data Validity Limits (`NOT VALIDATED`)
- **Statistical & financial edge:** Software correctness does NOT imply profitable alpha, valid out-of-sample live performance, or full EGX history validation. Real-investment readiness stays **`NOT VALIDATED`** until full historical EGX data is purchased/admitted, source permissions are documented per feed, trading calendar dates beyond verified rows are confirmed, and elapsed forward evidence is scored.
- **Cash-inclusive frontier reporting:** Quant `frontier.py` keeps risky-sleeve vs cash-sleeve (`risky_*` / `total_*`) semantics explicit; full-portfolio frontier curve summary extension remains optional follow-up if needed.
- **Younit:** Remains explicitly **parked** until documented rights, read-only access or permitted export, and representative sample exist.
- **Arelle XBRL:** Offline synthetic feasibility trial (`outputs/aqr_open_source_trials_20261108/arelle.json`) complete; remains **deferred** unless a confirmed real Egyptian issuer XBRL filing source emerges.

### Owner Approval Gates Blocking Direct Execution
1. **Local Git integration (`AQR-EGX` at `ac91a2b`), remote push, and worktree cleanup:** All campaign branches await owner authorization for sequential integration and detached acceptance runs on `claude/egx-quant-lab-build-xrej1s`.
2. **Scheduler recovery (`\EGX-Research-Collector-v1`) & failed-day backup policy:** Missed runs on 30 Oct and 8/11/12 Nov traced to `StartWhenAvailable = False` and `WakeToRun = False`; live scheduler settings edits and failed-day backup policy choice require owner approval.
3. **`N-01` / `T-037` active writer handover:** Assigned to `Qoder Desktop` (`AQR-EGX-wt\T-037` at `04aded8`, Gate 4 `CHANGES REQUIRED`); awaits owner writer reassignment/disposition.
4. **Short selling policy (`docs/WORKER_RULES.md` Rule 7 amendment):** Requires explicit written owner amendment authorizing opt-in hypothetical short research for competition evaluation while keeping long-only production defaults.
5. **Shared environment installs (`C:\Users\mofah\AppData\Local\egx-py312`):** Enabling optional extras (`gs-quant==2.2.5`, `dtale`, Point72 `csp`, `skfolio`) in the everyday Python environment requires explicit owner approval.
6. **Historical EGX data purchase, broker terms, and live collection:** Excluded from synthetic/bounded campaign scope; broker fee schedules and live trading execution remain strictly manual and outside the app.
7. **Installable native apps (Windows / Android / iOS):** No standalone bundler (`pyinstaller`, `iscc`, `makensis`, `flutter`, `android`/`adb`, or macOS Xcode signing toolchain) is provisioned on this host; desktop delivery currently uses local `egx_app.cmd` + Desktop shortcut.
8. **Human-only attestations & real-site owner walkthrough:** Owner must verify live PDF/Arabic transcripts, reconcile real personal ledger/cash records if supplied, and sign off final integrated release walkthrough after integration.
