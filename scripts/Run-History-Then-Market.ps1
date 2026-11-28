# Scheduled after the existing collector steps. Original market publication runs even if the optional sweep fails.
[CmdletBinding()]
param(
    [string]$CollectorRoot = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data',
    [string]$CollectorPython = (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'),
    [string]$AppRoot = 'C:\Users\mofah\Desktop\AQR-EGX',
    [string]$AppPython = (Join-Path $env:LOCALAPPDATA 'egx-py312\Scripts\python.exe'),
    [string]$LogRoot,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
if (-not $LogRoot) { $LogRoot = Join-Path $PSScriptRoot 'runs' }
$pipeline = Join-Path $AppRoot 'scripts\Run-Market-Pipeline.ps1'
$history = Join-Path $PSScriptRoot 'egx_full_history.py'
if (-not (Test-Path -LiteralPath $pipeline -PathType Leaf)) { throw 'The existing market publisher is missing.' }
if ($DryRun) {
    [pscustomobject]@{mode='DRY_RUN_NO_REQUESTS'; collector_root=$CollectorRoot; extra_history=$history; market_pipeline=$pipeline; order=@('history','market'); history_daily_total_cap=25} | ConvertTo-Json
    exit 0
}
try {
    $stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
    $run = Join-Path $LogRoot $stamp
    New-Item -ItemType Directory -Path $run -ErrorAction Stop | Out-Null
    $originalPythonPath = $env:PYTHONPATH
    $historyExit = 1
    $failure = $null
    try {
        if (-not (Test-Path -LiteralPath $AppPython -PathType Leaf)) { throw 'The history planner Python runtime is missing.' }
        $env:PYTHONPATH = (Join-Path $AppRoot 'src')
        # Keep this output out of the enclosing launcher's verdict parser.
        $ErrorActionPreference = 'Continue'
        $LASTEXITCODE = $null
        & $AppPython -B -X utf8 $history --collector-root $CollectorRoot --collector-python $CollectorPython 1>(Join-Path $run 'history.stdout.txt') 2>(Join-Path $run 'history.stderr.txt')
        if ($null -eq $LASTEXITCODE) { throw 'The history planner did not start.' }
        $historyExit = $LASTEXITCODE
    } catch {
        $failure = $_.Exception.Message
    } finally {
        $env:PYTHONPATH = $originalPythonPath
        $ErrorActionPreference = 'Stop'
    }
    [pscustomobject]@{exit_code=$historyExit; error=$failure; finished_at_utc=[DateTime]::UtcNow.ToString('o'); admission='RESEARCH_ONLY'} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'history.json') -Encoding UTF8
} catch {
    [Console]::Error.WriteLine("Supplemental EGX histories: " + $_.Exception.Message)
}
& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File $pipeline -CollectorRoot $CollectorRoot
exit $LASTEXITCODE
