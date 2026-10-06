# EGX Quant Lab - Windows verification. From the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_verify.ps1 -TestScheduler
# Writes data\verification\selfcheck_windows_<timestamp>.json. Exit code 0 only when every required check passed.
# -OwnershipFile: where the scheduler test persists its ownership record (task name, owner tag, process marker) BEFORE
# registering, so a parent (scripts\windows_pilot.ps1) can recover and clean up this run's task even if this script is killed.
param([switch]$TestScheduler, [int]$SchedulerTimeoutSec = 600, [string]$OwnershipFile = "")
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
. (Join-Path $PSScriptRoot "lib\EgxScheduler.ps1")
$stamp = Get-Date -Format "yyyyMMddTHHmmss"
$work = Join-Path ([System.IO.Path]::GetTempPath()) "egxlab_selfcheck_$stamp"
$out = Join-Path $repo "data\verification\selfcheck_windows_$stamp.json"
$uv = (Get-Command uv -ErrorAction Stop).Source
$failures = @()

Write-Host "1/3 locked install (uv sync --frozen)"
& $uv sync --frozen --extra research
if ($LASTEXITCODE -ne 0) { throw "uv sync failed (exit $LASTEXITCODE)" }

Write-Host "2/3 self-check (throwaway homes): tests, demo daily, real-mode empty report, dashboard, kill+recover, backup/restore, scheduled command"
& $uv run egxlab selfcheck --work $work --out $out
$selfcheckExit = $LASTEXITCODE
if ($selfcheckExit -eq 2) { $failures += "self-check PARTIAL (required checks skipped)" }
elseif ($selfcheckExit -ne 0) { $failures += "self-check FAILED (exit $selfcheckExit)" }
if (-not (Test-Path $out)) { throw "self-check wrote no evidence file" }

$ev = Get-Content $out -Raw -Encoding UTF8 | ConvertFrom-Json
if ($TestScheduler) {
    Write-Host "3/3 Task Scheduler: unique temporary task -> 2 explicitly started, individually identified invocations of the real 'scheduled' command -> verify report -> idempotent rerun -> stop if hung -> remove task"
    if (-not $OwnershipFile) { $OwnershipFile = Join-Path $work "scheduler_ownership.json" }
    Write-Host "ownership: $OwnershipFile"
    $sched = Invoke-EgxSchedulerTest -Repo $repo -Work $work -UvPath $uv -TimeoutSec $SchedulerTimeoutSec -OwnershipPath $OwnershipFile
    if ($sched.status -ne "PASS") { $failures += "scheduler: " + ($sched.problems -join "; ") }
} else {
    $sched = [ordered]@{ status = "SKIPPED"; problems = @("re-run with -TestScheduler") }
    $failures += "scheduler test SKIPPED (required for Windows verification)"
}
$ev | Add-Member -NotePropertyName scheduler -NotePropertyValue $sched -Force
$overall = if ($failures.Count -eq 0) { "PASS" } elseif ($failures -match "FAILED|scheduler:") { "FAIL" } else { "PARTIAL" }
$ev | Add-Member -NotePropertyName windows_verdict -NotePropertyValue $overall -Force
$ev | Add-Member -NotePropertyName windows_failures -NotePropertyValue $failures -Force
$ev | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 $out
Write-Host "windows verdict: $overall"
foreach ($f in $failures) { Write-Host "  - $f" }
Write-Host "evidence: $out"
if ($overall -eq "PASS") { exit 0 } elseif ($overall -eq "PARTIAL") { exit 2 } else { exit 1 }
