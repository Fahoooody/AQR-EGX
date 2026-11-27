# T-112 — Private one-click Windows app (WebView2 window, installer, collection catch-up on Home)

Status: DONE ON BRANCH (verified on copies; not installed on the owner's profile, not integrated, not pushed)
Writer: Claude Code (desktop app, Code tab). Lead: Opus 5.5 (`claude-opus-5-5`). Implementation workers named in Checks.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-112
Branch: task/T-112
Base: fbe47add50be4067f0930f1e81b9df4272f1df22
Resources: test-home for unit/frontend checks; the installer and update test use a scratch install root, a scratch
settings folder and a scratch project copy under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-112\`. Read-only
inspection of the collector captures and the market home (no writes).

## Owner decision (2026-11-27 Cairo, verbatim)
> Build a private, one-click Windows app for AQR Lab in `C:\Users\mofah\Desktop\AQR-EGX`. Read the project rules and use
> an isolated task branch. Build on the existing Windows launcher and reuse the React UI and Python backend. Open the
> existing widget-style home in its own Windows window, ideally with WebView2.
>
> Keep market data, research, portfolio, settings, and backups in their existing local locations so app updates preserve
> them. Show the last successful collection, missed days, and catch-up status on Home. Keep collection independent of the
> window and reuse the existing collector and catch-up logic. If catch-up is still pending, show that honestly.
>
> Produce a private installer and verify one-click launch and data preservation across an update. Save the evidence and
> update the completion checklist. Keep everything local and leave the scheduler settings as they are.

- 2026-11-27: owner approved downloading `Microsoft.Web.WebView2` 1.0.4370.26 (nuget.org, 9,829,410 bytes). Verified
  against NuGet's published SHA-512; SHA-256 `1C0DACAC84B70109B3FD42F90C53A0BA942ABC3A87590D7A4E0CCD86E4A06CF4`. Kept
  outside the repository in `%LOCALAPPDATA%\AQR Lab\build-cache\webview2\1.0.4370.26\`.

## Findings that shape the design (verified 2026-11-27)
- The app reads and writes `ROOT\data\verification\...` and reads `ROOT\config\*` (`ROOT` = the code's own folder). An
  installed copy therefore links `data` and `config` (directory junctions) to the project folder, so every existing
  location stays where it is and an update replaces only code.
- `scripts\egx_app.ps1` only prepends `src` when `EGXLAB_PYTHONPATH` is set. With `config\launcher.local.env` (Python
  only) an installed copy would import the main checkout through the shared interpreter's editable install. Fixed: `src`
  always first, and the launcher refuses a Python whose `egxlab` is outside its own folder.
- The collector never backdates a closing snapshot (collector README). End-of-day prices for a missed session can only
  arrive through later EGX history captures (`daily` 30-day window, `refresh`, `backfill`). News/notice catch-up is an
  open checklist item and is not built.
- Scheduled task `EGX-Research-Collector-v1`: StartWhenAvailable=False, last result 0x800710E0 at 2026-11-27 10:32 local.
  Not changed by this task.
- No Inno Setup, NSIS or PyInstaller on this PC; IExpress and .NET Framework 4.8 `csc.exe` are built in. The WebView2
  Runtime 158.0.4370.45 is installed.

## Scope
- Collection catch-up (backend): new `src/egxlab/api/catch_up.py`; `src/egxlab/api/contracts.py` (new models appended
  at the end only); `src/egxlab/api/app.py` (one route); `docs/API.md`; new `tests/unit/test_collection_catch_up_t112.py`.
- Home (frontend): `web/src/shell/Home.tsx`, `web/src/api.ts`, `web/src/schemas.ts` (append only), new
  `web/src/collectionCatchUp.test.tsx`, `web/src/styles.css` only if needed.
- Desktop window: new `desktop/AqrLab.cs`, new `desktop/app.ico` only if needed.
- Launcher: `scripts/egx_app.ps1` (`-MarketHome`, `src` first, own-code guard).
- Installer: new `scripts/build_desktop_installer.ps1`, new `scripts/desktop_install.ps1`, new
  `scripts/desktop_update_test.ps1`, `docs/APP.md` (new section), `.gitignore` only if needed.
- This task file. Vault: Completion Checklist (dated append only) at the milestone.
- Out of scope: the scheduled task and its settings, the collector, provider budgets, real homes (copies only in tests),
  live market requests, pushing, integration into the main checkout.

## Overlap
T-110 (unmerged) edits `api/status.py`, `api/contracts.py`, `web/src/schemas.ts`, `web/src/pages/System.tsx`. T-112 only
appends new models to `contracts.py` and `schemas.ts` and does not touch `status.py` or `System.tsx`.

## Acceptance
- [x] `GET /api/v1/collection/catch-up` reports, from collector captures read only: last successful whole-market
      collection (session and time), last attempt, missed sessions (calendar sessions before today Cairo with no
      successful snapshot, in a bounded look-back), today's session as due rather than missed, calendar verification and
      coverage end, and per missed session the end-of-day history catch-up (distinct securities with a successful EGX
      history capture fetched after that session's close) with the closing snapshot always marked not recoverable.
      Overall state UP_TO_DATE / PENDING / HISTORY_CAUGHT_UP / UNAVAILABLE. Fail-first tests: one missed day, a
      multi-day shutdown, a partial catch-up, beyond calendar coverage, no collector configured.
- [x] Home shows a Collection widget with those facts; pending catch-up reads as pending; loading/error/empty states;
      vitest.
- [x] `AQR Lab.exe` (WinForms + WebView2) starts the server through `scripts\egx_app.ps1` (hidden, stdin redirected so
      it never waits), shows the widget home at `http://127.0.0.1:<port>/`, reuses a running server only when the
      launcher accepts it, focuses an existing window on a second click, stops only a server it started, shows launcher
      errors in a dialog, and keeps its WebView2 profile in `%LOCALAPPDATA%\AQR Lab\webview2`.
- [x] Installer `AQR-Lab-<version>.exe` (IExpress, per user, no admin): versioned code under
      `%LOCALAPPDATA%\Programs\AQR Lab\versions\<version>`, `data` and `config` junctions to the project folder, launch
      settings written on first install only and never overwritten, Desktop and Start-menu shortcuts, earlier versions
      kept for rollback, never deletes anything.
- [x] Update test on copies, port 8801: install A, one-click launch, real writes (layout, backup, settings), hash
      manifest, install B, one-click launch: data and settings hashes identical, B's bundle served, code guard reports the
      B folder. Scheduled task XML hash identical before and after.
- [x] verify.ps1 PASS stamps for the Python and frontend checks; independent read-only review; evidence saved under
      `outputs\tasks\T-112\`; vault Completion Checklist updated.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-112\runs\<stamp>\stamp.json`.

**Final (2026-11-27, code commit `0f6ff72`).** Independent tester (plan-build:tester, Sonnet; did not build):
VERDICT PASS. Pytest 4 files 168 passed `20261127T091607991Z_178c5e_0f6ff721`; vitest `collectionCatchUp` +
`reviewFixes` 22 passed `20261127T091854422Z_c25f8b_0f6ff721`; update test A `2026.11.27.0912-c9674af6` → B
`2026.11.27.0914-0f6ff721` on copies, port 8801: 26/26 checks PASS, evidence
`outputs\tasks\T-112\update-test\final-A-to-B\evidence\` (result.json, install logs, four window screenshots). Tester
notes, accepted: A and B ship the same `index.html`, so "serves its own build" cannot tell them apart (B is proven by
the code-folder and window-exe checks); the launch.env check compares a hash (the installer's skip is in code).
Installers and manifests: `outputs\tasks\T-112\installers\`. Full Python suite: first run INVALID (the lead edited
this task file during the run; it proves nothing, though pytest itself reported 4942 tests, 0 failures, 0 errors, 19
skipped, 6042 s, stamp `20261127T092145097Z_e30bfe_0f6ff721`). Clean rerun on `09663ba` (code identical to
`0f6ff72`; that commit changed only this file): PASS, 4942 tests, 0 failures, 0 errors, 19 skipped, 5026 s,
`python -m pytest tests -q -x --timeout=600`, stamp `20261127T132215177Z_8d8b65_09663ba5`.

| When (UTC) | Verdict | Tested | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-27T09:04Z | PASS | working tree on `9984d6f` | `npm --prefix web run typecheck` | `20261127T090417021Z_7fc70f_9984d6f7` |
| 2026-11-27T09:03Z | PASS (724 passed, 48 files) | working tree on `9984d6f` | `npm --prefix web run test` | `20261127T090314924Z_da36de_9984d6f7` |
| 2026-11-27T09:00Z | PASS | working tree on `9984d6f` (lead edits: `attempted`, warm-up) | `python -m pytest tests/unit/test_collection_catch_up_t112.py tests/unit/test_market_api.py tests/unit/test_app_launcher_script.py tests/unit/test_app_shortcut_installer.py -q` | `20261127T090054140Z_884c14_9984d6f7` |
| 2026-11-27T08:51Z | FAIL-first (`ModuleNotFoundError: egxlab.api.catch_up`) | builder, before the backend existed | `python -m pytest tests/unit/test_collection_catch_up_t112.py` | `20261127T085150127Z_bf203a_9984d6f7` |

Builder runs (Sonnet, reported): catch-up 13 passed `20261127T085206458Z_1a1540_9984d6f7`; vitest focused 7 passed
`20261127T085357133Z_ca6489_9984d6f7`; full vitest first run 1 failed (Home heading order) `20261127T085409660Z_16e1d3_9984d6f7`.

Launcher guard (lead, manual): `egx_app.ps1 -CheckOnly` from the worktree printed `Code: ...\AQR-EGX-wt\T-112\src\egxlab`
(exit 0); from a folder without `src` it refused: "it would run EGX Quant Lab code from another folder
(C:\Users\mofah\Desktop\AQR-EGX\src\egxlab)" (exit 1).

Real collector, read only (lead, 2026-11-27 ~11:00 Cairo): last success 2026-11-25 19:30 Cairo; 11 missed sessions in 30
days (3 attempted and failed, 8 with no attempt); state PENDING; 26 Nov: 0 of 222 securities re-captured. First scan
9.8 s, cached 0.12 s (hence the start-up warm-up).

Update-test shakedowns (same package twice, so "B is a different version" fails by design):
`outputs\tasks\T-112\update-test\shakedown1` (test harness bug), `shakedown2` (package lacked `third_party\`; the window
showed the launcher's error as designed), `shakedown3` (every other check PASS).

## Owner install (2026-11-27 16:50 Cairo, owner approved "Yes, install it")
`AQR-Lab-2026.11.27.0914-0f6ff721.exe` (SHA-256 `81F3A1FF…C2D1`, verified) run with `/Q` on this profile. Before: nothing
listening on 8765/8799, no AQR Lab shortcuts, no install. After: version folder
`%LOCALAPPDATA%\Programs\AQR Lab\versions\2026.11.27.0914-0f6ff721`, `launch.env` written with the defaults (REAL, port
8765, home v14, staging v11, collector_bridge_v1, collector root, market home), Desktop and Start-menu shortcuts. Window
"AQR Lab: EGX Quant Lab" open; `GET /api/v1/collection/catch-up` answered mode real: last success 2026-11-25, 11 missed
sessions (3 attempted), state PENDING. Scheduled task not touched.

## Review (2026-11-27)
Reviewed commit `b296ac7` (code `0f6ff72`). Requested: egx-reviewer (Opus); a hook rewrote the call to Haiku, which the
rules do not allow as the only check, so it was not sent. FreeLLMAPI (a different model) was down. Done instead:
`egx-code-reviewer` (Sonnet, read only). Sonnet also built and tested, so the different-model review the rules ask for
is STILL OPEN. Report: `outputs\tasks\T-112\review\egx-code-reviewer-b296ac7.md`, verdict CHANGES REQUIRED, no blocking.

Dispositions (lead):
- R1 fixed: a snapshot counts as its session's collection only when fetched after close + publish lag.
- R2 fixed: no successful snapshot at all → PENDING "No successful collection yet." (the calendar fields stay empty).
- R4 fixed: the window never adopts a launcher when the port already answered before it started; it waits for the
  launcher's verdict.
- R5 fixed: NavigationStarting keeps external origins out of the window (allows the app origin, about:blank, and the
  app's own blob: exports; the lead added blob: in `8c0622e`).
- R7 fixed: a failed install removes its junctions (link only) from the `.partial-*` folder.
- Accepted as limitations, open for the owner:
  - R3: HISTORY_CAUGHT_UP compares a count of distinct ISINs with the snapshot's row_count, not set membership, and does
    not read bars. It can overstate; it is not reached today (0 of 222).
  - R6: launch.env cannot gain new keys on update.
  - R8: no guard against rolling back onto data migrated by newer code.
  - R9: an orphaned old server can be reused after an update.
  - R10: the mutex name uses GetHashCode (deterministic on .NET Framework).
  - R11: the package scan checks folder names only.
  - R12: the UTC day_key fallback (no effect at the 17:30Z schedule).

Fix commits `5a11234` (egx-implementer, Sonnet) and `8c0622e` (lead). FAIL-first `20261127T150232471Z_9c96cb_b296ac7e`;
the implementer's PASS `20261127T150305363Z_bddf10_b296ac7e`.

Independent tester (plan-build:tester, Haiku; did not build): VERDICT PASS, 45 passed (catch-up + market API) at
`20261127T150521405Z_6f3ac5_8c0622e6`; desktop_install.ps1 parses with 0 errors. Notes accepted:
- `Answers(port)` runs once on the UI thread before start, so the window may pause for up to 1.5 s;
- R4, R5 and R7 have no automated test (C# window; the installer's failure path).

Installer C `AQR-Lab-2026.11.27.1504-8c0622e6.exe` (SHA-256 `B44C12EC…D6D9`) was built. The update test B→C has not run
yet: it refuses while an AQR Lab window is open, and the owner's window is open.
Update: the owner said to run it. The lead closed the owner's window gracefully (CloseMainWindow; its server stopped,
8765 free). The B→C update test on copies, port 8801, passed 27/27; evidence in
`outputs\tasks\T-112\update-test\fixes-B-to-C-2\evidence\`. The B→C pair holds the same index.html. Port reuse and
external navigation are proven by the tester's code reading only, not by a running test.
2026-11-27 18:13 Cairo, owner approved "Yes, update to C": installer C (hash verified) run with `/Q` on this profile.
- Version `2026.11.27.1504-8c0622e6` is installed and current; B is kept for rollback.
- launch.env is unchanged (hash equal); the shortcuts point at C.
- Window "AQR Lab: EGX Quant Lab" is running from C's folder.
- The API reports mode real, state PENDING, last success 2026-11-25, 11 missed sessions.

## Blurry window fix (2026-11-27, owner: "The app feels like it's running in low quality")
Cause, verified: the display is at 150% (AppliedDPI 144), and the running C window reported DPI awareness 0 (unaware),
so Windows drew it at 100% and stretched it.

Fix `f125a7a` (lead):
- per-monitor v2 DPI awareness at start (fallback: SetProcessDPIAware);
- the window size comes from the screen's working area;
- the update test checks the page's devicePixelRatio against the display scale.

Installer D `AQR-Lab-2026.11.27.1616-f125a7a1.exe` (SHA-256 `D0529C4D…BB46`). Update test C→D on copies, port 8801:
28/28 PASS, including "B renders at the display's scale (sharp)" (devicePixelRatio 1.5 = 1.5); evidence
`outputs\tasks\T-112\update-test\dpi-C-to-D\evidence\`.

Owner approved ("Yes, close it" to test D and then install it). At 18:20 Cairo:
- the owner's window was closed gracefully and D was installed with `/Q`;
- launch.env unchanged; C and B kept for rollback;
- the running window is from D's folder, with DPI awareness 2 (per-monitor), and the server answers.

## Next action
Owner: decide whether to install `AQR-Lab-2026.11.27.0914-0f6ff721.exe` on this profile (defaults: REAL, home v14,
staging v11, collector_bridge_v1, collector root, market home, port 8765), and whether to queue `task/T-112` for an
egx-reviewer review and local integration. Reconcile the Home tile with T-113's recovery ledger after T-113 integrates.
