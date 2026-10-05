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
   - **kill-and-recover**: starts `egxlab daily`, kills the process once the run is `STARTED`
     (`TerminateProcess`), reruns, and expects one COMPLETE run with the same run id and one report
   - backup → restore into an empty folder → saved report reproduced → ledger chain verified
3. With `-TestScheduler`: registers a one-off Task Scheduler job (`EGXQuantLabSelfTest`) one minute ahead. It runs a 5-session
   demo, then reads `LastTaskResult` and whether a report was written, and unregisters the task.

Output: `data\verification\selfcheck_windows_<timestamp>.json`. Commit it, or send it back, and READINESS.md will be updated from
it. The Linux reference run is `docs/evidence/selfcheck_linux_container_2026-10-05.json`.

## Expected Windows-specific risks to watch
- Execution policy may block scripts. The command above uses `-ExecutionPolicy Bypass` for this one run only.
- Antivirus may slow the first `uv sync` or the Streamlit start. The dashboard check allows 90 s.
- Sleep or hibernate: the daily task uses `-WakeToRun` and `StartWhenAvailable`, and runs are idempotent, so a missed run catches up.
- Paths containing non-ASCII characters (for example Arabic folder names) are untested. Prefer an ASCII path such as `C:\EGXLab`.
- Locale and timezone: sessions use `Africa/Cairo` explicitly. Windows' own timezone does not change report dates.

## After verification: real operation
See README "REAL mode", then `scripts\schedule_daily.ps1 -Time 17:30 -Mode real`.
