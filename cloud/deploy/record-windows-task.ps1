# Record the Windows task's state as evidence for the cutover gate (T-094).
#
# The cutover refuses to create the cloud schedule until this file says the Windows task is disabled, because two active
# schedulers would collect the same evening twice into two different state directories.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File cloud\deploy\record-windows-task.ps1
#
# It reads the task and writes a small evidence file. It changes nothing.
param(
    [string]$TaskName = 'EGX-Research-Collector-v1',
    [string]$EvidenceDir = ''
)

$ErrorActionPreference = 'Stop'

if (-not $EvidenceDir) {
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
    $EvidenceDir = Join-Path $repoRoot '.aqr-evidence'
}

$task = Get-ScheduledTask -TaskName $TaskName
$info = Get-ScheduledTaskInfo -TaskName $TaskName

$state = $task.State.ToString()
$nextRun = 'none'
if ($null -ne $info.NextRunTime) {
    $nextRun = ([datetime]$info.NextRunTime).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
}

New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$path = Join-Path $EvidenceDir "windows-task-evidence-$stamp.txt"

$lines = @(
    "# T-094 Windows scheduled task evidence, read from the machine",
    "task=$TaskName",
    "state=$state",
    "next_run=$nextRun",
    "last_run=$($info.LastRunTime)",
    "last_result=$($info.LastTaskResult)",
    "recorded_at_utc=$((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))"
)
Set-Content -Path $path -Value $lines -Encoding utf8

Write-Output "state      $state"
Write-Output "next run   $nextRun"
Write-Output "evidence   $path"
