# Runs scripts/windows_pilot.ps1 (a child pwsh per scenario) against stub git/uv/verify scripts. Prints one JSON line per scenario.
param([string]$Work)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).ProviderPath
$pilot = Join-Path $root "scripts\windows_pilot.ps1"
$pwsh = (Get-Process -Id $PID).Path
$pilotDir = Join-Path $Work "egx_data_pilot"
New-Item -ItemType Directory -Force -Path (Join-Path $pilotDir "captures\sub") | Out-Null
Set-Content -Path (Join-Path $pilotDir "CLAUDE_DATA_HANDOFF.md") -Value "handoff VENDOR-SECRET-MARKER"
Set-Content -Path (Join-Path $pilotDir "captures\prices.csv") -Value "isin,close`nEGS1,10.5 VENDOR-SECRET-MARKER"
Set-Content -Path (Join-Path $pilotDir "captures\sub\deep.json") -Value '{"a": 1}'

$scenarios = [ordered]@{
    pass            = @{ args = @("-CollectRuleEvidence") }
    pass_no_rules   = @{ args = @() }                                  # optional step not requested: still PASS
    skip_scheduler  = @{ args = @("-SkipScheduler"); env = @{ STUB_VERIFY_EXIT = "2" } }
    verify_fails    = @{ args = @("-CollectRuleEvidence"); env = @{ STUB_VERIFY_EXIT = "1" } }
    missing_dir     = @{ args = @(); pilot_dir = (Join-Path $Work "does_not_exist") }
    rules_403       = @{ args = @("-CollectRuleEvidence"); env = @{ STUB_RULES_MODE = "http403" } }
    rules_429       = @{ args = @("-CollectRuleEvidence"); env = @{ STUB_RULES_MODE = "http429" } }
    report_fails    = @{ args = @(); env = @{ STUB_REPORT_EXIT = "5" } }
    dirty_tree      = @{ args = @(); env = @{ STUB_GIT_DIRTY = "1" } }
    # outer timeout AFTER task registration: the verifier is killed, so only the pilot's scheduler_cleanup can recover
    outer_timeout            = @{ args = @(); env = @{ STUB_VERIFY_HANG = "1" }; verify_timeout = 8 }
    outer_timeout_unkillable = @{ args = @(); env = @{ STUB_VERIFY_HANG = "1"; STUB_PROC_UNKILLABLE = "1" }; verify_timeout = 8 }
    outer_timeout_foreign    = @{ args = @(); env = @{ STUB_VERIFY_HANG = "1"; STUB_FOREIGN_TASK = "1" }; verify_timeout = 8 }
}
foreach ($k in $scenarios.Keys) {
    $sc = $scenarios[$k]
    $scDir = Join-Path $Work $k; New-Item -ItemType Directory -Force -Path $scDir | Out-Null
    $outRoot = Join-Path $scDir "out"
    $uvLog = Join-Path $scDir "uv.log"
    foreach ($n in "STUB_VERIFY_EXIT", "STUB_RULES_MODE", "STUB_REPORT_EXIT", "STUB_GIT_DIRTY", "STUB_VERIFY_HANG", "STUB_PROC_UNKILLABLE", "STUB_FOREIGN_TASK") {
        Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
    $env:STUB_SCHED_STATE = Join-Path $scDir "sched_state.json"
    $env:STUB_PILOT_LOG = $uvLog; $env:STUB_EVIDENCE_DIR = Join-Path $scDir "evidence"
    if ($sc.env) { foreach ($n in $sc.env.Keys) { Set-Item "Env:$n" $sc.env[$n] } }
    $pd = if ($sc.pilot_dir) { $sc.pilot_dir } else { $pilotDir }
    $extra = @(); if ($sc.verify_timeout) { $extra += @("-VerifyTimeoutSec", "$($sc.verify_timeout)") }
    $out = & $pwsh -NoProfile -File $pilot -PilotDir $pd @($sc.args) -UvPath (Join-Path $PSScriptRoot "stub_pilot_uv.ps1") `
        -GitPath (Join-Path $PSScriptRoot "stub_pilot_git.ps1") -VerifyScript (Join-Path $PSScriptRoot "stub_pilot_verify.ps1") -OutRoot $outRoot `
        -SchedulerLib (Join-Path $PSScriptRoot "stub_scheduler_lib.ps1") @extra 2>&1 | Out-String
    $code = $LASTEXITCODE
    $bundle = $null; $zip = $null
    if (Test-Path $outRoot) {
        $b = Get-ChildItem $outRoot -Directory | Select-Object -First 1; if ($b) { $bundle = $b.FullName }
        $z = Get-ChildItem $outRoot -Filter *.zip | Select-Object -First 1; if ($z) { $zip = $z.FullName } }
    [pscustomobject]@{ scenario = $k; exit = $code; stdout = $out; bundle = $bundle; zip = $zip; pilot_dir = $pd; out_root = $outRoot
                       uv_log = $(if (Test-Path $uvLog) { @(Get-Content $uvLog | ForEach-Object { "$_" }) } else { @() })   # plain strings: 5.1 serializes provider metadata
                       sched_state = $(if (Test-Path $env:STUB_SCHED_STATE) { Get-Content -Raw $env:STUB_SCHED_STATE | ConvertFrom-Json } else { $null }) } | ConvertTo-Json -Compress -Depth 8
}
