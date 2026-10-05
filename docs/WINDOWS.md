# Windows: continuation and verification (status: **PENDING**, not yet run on the owner's PC)

All development and verification so far ran in a Linux cloud container. The Windows-specific pieces have not been run on
Windows: the PowerShell scripts, Task Scheduler, and the `_pid_alive` Windows branch used for stale-lock recovery.

## Steps on the PC (PowerShell, from a folder of your choice)

```powershell
git clone https://github.com/Fahoooody/AQR-EGX.git
cd AQR-EGX
git checkout claude/egx-quant-lab-build-xrej1s
# install uv if missing: https://docs.astral.sh/uv/getting-started/installation/ (read the installer first)
powershell -ExecutionPolicy Bypass -File scripts\windows_verify.ps1 -TestScheduler
```

`windows_verify.ps1` runs these steps:
1. `uv sync --frozen --extra research` (exact locked versions; uv fetches Python 3.11 if needed).
2. `uv run egxlab selfcheck --work %TEMP%\egxlab_selfcheck_<ts>`, using throwaway homes only. Your data folder is not touched.
   - environment probe (CPU, RAM, disk, GPU; no user or host names)
   - full test suite and invariant suite
   - demo daily lane plus report reproduction
   - real-mode empty-database report (must flag `NO_REAL_PRICE_DATA`; no synthetic fallback)
   - dashboard: starts Streamlit on 127.0.0.1, checks `/_stcore/health`, stops it
   - **kill-and-recover**: starts `egxlab daily` with a test-only pause after the run starts, waits until the run is
     `STARTED`, kills the process (`TerminateProcess`), and requires: the process was alive at the kill, the stale lock
     existed, the rerun completed under the **same run id**, exactly one run row and one report, and no lock left
   - backup → restore into an empty folder → saved report reproduced → ledger chain verified
   - **scheduled command**: runs the real `egxlab scheduled` twice in an isolated demo home; the first run must create one
     report, backup and checkpoint, the second must be reused with the same report id and unchanged run/report counts
   - verdict: `PASS` only when every required check passed; `PARTIAL` if a required check was skipped; `FAIL` otherwise
3. With `-TestScheduler`: registers a **uniquely named** temporary task (`EGXQuantLabSelfTest-<12 hex>`; it refuses to
   touch an existing task of that name) whose action is the real `egxlab --mode demo --home <isolated home> scheduled`.
   It starts the task, polls `LastTaskResult` with a deadline (`-SchedulerTimeoutSec`, default 600 s) instead of a fixed
   sleep, runs `egxlab verify-scheduled --expect-reports 1` on the stored report/backup/checkpoint, starts the task again
   and verifies the idempotent rerun (still one report). The task is unregistered in a `finally` block and its removal is
   checked. Any registration, run, timeout or verification failure makes the scheduler status `FAIL`.

Exit codes: `0` = PASS, `2` = PARTIAL (e.g. `-TestScheduler` omitted, which counts as a missing required check),
`1` = FAIL. The evidence JSON carries `verdict`, `skipped`, `scheduler`, `windows_verdict` and `windows_failures`.

Output: `data\verification\selfcheck_windows_<timestamp>.json`. Commit it, or send it back, and READINESS.md will be updated from
it. The Linux reference run is `docs/evidence/selfcheck_linux_container_2026-10-05.json`.

## Expected Windows-specific risks to watch
- Execution policy may block scripts. The command above uses `-ExecutionPolicy Bypass` for this one run only.
- Antivirus may slow the first `uv sync` or the Streamlit start. The dashboard check allows 90 s.
- Sleep or hibernate: the daily task uses `-WakeToRun` and `StartWhenAvailable`, and runs are idempotent, so a missed run catches up.
- Paths containing non-ASCII characters (for example Arabic folder names) are untested. Prefer an ASCII path such as `C:\EGXLab`.
- Locale and timezone: sessions use `Africa/Cairo` explicitly. Windows' own timezone does not change report dates.

## Data pilot on the PC (research only; no holdings, cash or AI key needed)
```powershell
uv run egxlab --mode real --home C:\EGXLab\pilot staging import-pilot --pilot-dir C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_pilot --register-securities
uv run egxlab --mode real --home C:\EGXLab\pilot staging coverage --out-json coverage.json --out-csv coverage.csv
uv run egxlab --mode real --home C:\EGXLab\pilot daily
uv run egxlab rules verify-public --live    # from your network: tries to VERIFY the public rule rows against their primary pages
```
Expect every card to abstain with `NOT_ADMITTED` reasons (see `docs/evidence/pilot_real_report/README.md`).

## After verification: real operation
See README "REAL mode", then `scripts\schedule_daily.ps1 -Time 17:30 -Mode real`.
