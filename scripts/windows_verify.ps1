# EGX Quant Lab — Windows verification. Run from the repository root in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_verify.ps1 [-TestScheduler]
# Produces data\verification\selfcheck_windows_<timestamp>.json (send it back to update READINESS.md).
param([switch]$TestScheduler)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$stamp = Get-Date -Format "yyyyMMddTHHmmss"
$work = Join-Path $env:TEMP "egxlab_selfcheck_$stamp"
$out = Join-Path $repo "data\verification\selfcheck_windows_$stamp.json"

Write-Host "1/3 locked install (uv sync --frozen)"
uv sync --frozen --extra research
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

Write-Host "2/3 self-check: tests, demo daily, real-mode empty report, dashboard, kill+recover, backup/restore"
uv run egxlab selfcheck --work $work --out $out
$selfcheckExit = $LASTEXITCODE

if ($TestScheduler) {
    Write-Host "3/3 Task Scheduler: register a one-off task 1 minute ahead, wait, read its result, unregister"
    $uv = (Get-Command uv).Source
    $schedHome = Join-Path $work "sched"
    $action = New-ScheduledTaskAction -Execute $uv -Argument "run egxlab --mode demo --home `"$schedHome`" demo --replay 5" -WorkingDirectory $repo
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)
    Register-ScheduledTask -TaskName "EGXQuantLabSelfTest" -Action $action -Trigger $trigger -Force | Out-Null
    Start-Sleep -Seconds 150
    $info = Get-ScheduledTaskInfo -TaskName "EGXQuantLabSelfTest"
    $report = Get-ChildItem -Recurse -Filter "rep_*.json" -Path (Join-Path $schedHome "reports") -ErrorAction SilentlyContinue | Select-Object -First 1
    Unregister-ScheduledTask -TaskName "EGXQuantLabSelfTest" -Confirm:$false
    $sched = @{ last_run_time = "$($info.LastRunTime)"; last_task_result = $info.LastTaskResult; report_written = [bool]$report }
    $ev = Get-Content $out -Raw | ConvertFrom-Json
    $ev | Add-Member -NotePropertyName scheduler -NotePropertyValue $sched -Force
    $ev | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $out
    Write-Host "scheduler: result=$($info.LastTaskResult) report_written=$([bool]$report)"
} else {
    Write-Host "3/3 Task Scheduler test skipped (re-run with -TestScheduler)"
}
Write-Host "evidence: $out"
exit $selfcheckExit
