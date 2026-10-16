# Windows: continuation and verification (status: **PENDING**, not yet run on the owner's PC)

All development and verification so far ran in a Linux cloud container. The Windows-specific pieces have not been run on
Windows: the PowerShell scripts, Task Scheduler, and the `_pid_alive` Windows branch used for stale-lock recovery.
(2026-10-16: the writer lock is now an OS lock released by the OS on a crash, tested on Windows 11; `_pid_alive` only
guards lock files left by older versions. See `docs/evidence/writer_lock_ownership_2026-10-16/`.)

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
   The task runs a small wrapper (`scripts\lib\egx_scheduled_invocation.ps1`) that appends a `start` and an `end` line (fresh
   GUID, exit code) to `scheduled_invocations.jsonl` in the work folder. Before each start the script notes the log position
   and time; a run only counts once a **new** `start` line appears and `LastRunTime` has advanced, so the previous run's
   `LastTaskResult` of 0 can never be mistaken for the new one. It then waits (bounded by `-SchedulerTimeoutSec`, default
   600 s) for the matching `end` line plus a finished task state, requires exit 0 and `LastTaskResult` 0, and runs
   `egxlab verify-scheduled --expect-reports 1`. The task is started a second time to verify the idempotent rerun (still one
   report, and a different invocation GUID). On a timeout the task is stopped and confirmed no longer running, then
   unregistered in a `finally` block, with removal checked. Any registration, start, run, timeout, stop or verification
   failure makes the scheduler status `FAIL`; the evidence lists both invocation GUIDs and their timings.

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
uv run egxlab rules verify-public --live    # from your network: archives primary pages as CANDIDATE evidence (never VERIFIED)
# then, per rule, after reading the archived page: uv run egxlab rules confirm --rule-id <id> --evidence <sha256> --value-quote "..." --units-quote "..." --scope-quote "..." --effective-date-quote "..."
```
Expect every card to abstain with `NOT_ADMITTED` reasons (see `docs/evidence/pilot_real_report/README.md`).

## After verification: real operation
See README "REAL mode", then `scripts\schedule_daily.ps1 -Time 17:30 -Mode real`.
