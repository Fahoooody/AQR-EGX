# Stub for scripts/windows_verify.ps1 in pilot tests. STUB_VERIFY_EXIT (default 0); STUB_EVIDENCE_DIR receives the evidence JSON.
# Echoes its arguments so the test can see whether -TestScheduler was passed.
# STUB_VERIFY_HANG=1: behave like a verifier killed mid scheduler test. It writes the ownership record (real library format) to
# -OwnershipFile, "registers" a Running task carrying the owner tag plus a leftover process in $env:STUB_SCHED_STATE, then
# hangs until the pilot's outer timeout kills it. STUB_PROC_UNKILLABLE=1 makes that process refuse to stop;
# STUB_FOREIGN_TASK=1 registers a same-named task WITHOUT this run's owner tag (someone else's task: must never be touched).
$code = if ($env:STUB_VERIFY_EXIT) { [int]$env:STUB_VERIFY_EXIT } else { 0 }
if ($env:STUB_VERIFY_HANG -eq "1") {
    . (Join-Path $PSScriptRoot "..\..\scripts\lib\EgxScheduler.ps1")
    $i = [array]::IndexOf($args, '-OwnershipFile'); $own = $args[$i + 1]
    $marker = Join-Path $env:STUB_EVIDENCE_DIR "scheduled_task_home"
    $rec = New-EgxOwnershipRecord -TaskName "EGXQuantLabSelfTest-stubhang0001" -ProcessMarker $marker
    Save-EgxOwnershipRecord -Path $own -Record $rec
    $desc = if ($env:STUB_FOREIGN_TASK -eq "1") { "someone else's task" } else { $rec['description'] }
    $state = @{ tasks = @{ "EGXQuantLabSelfTest-stubhang0001" = @{ State = "Running"; Description = $desc; IgnoreStop = $false } }
                procs = @(@{ pid = 4001; name = "python.exe"; command_line = "python -m egxlab --home $marker scheduled"; unkillable = ($env:STUB_PROC_UNKILLABLE -eq "1") })
                calls = @() }
    $state | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $env:STUB_SCHED_STATE -Encoding UTF8
    $rec['state'] = "registered"; Save-EgxOwnershipRecord -Path $own -Record $rec
    Write-Output "verify args: $($args -join ' ')"
    Start-Sleep -Seconds 600                                   # killed by the pilot's outer timeout; no finally gets to clean up
    exit 0
}
$sched = if ($args -contains '-TestScheduler') { 'PASS' } else { 'SKIPPED' }
if ($code -ne 0 -and $code -ne 2) { $sched = 'FAIL' }
$verdict = if ($code -eq 0) { 'PASS' } elseif ($code -eq 2) { 'PARTIAL' } else { 'FAIL' }
$ev = Join-Path $env:STUB_EVIDENCE_DIR 'selfcheck_windows_stub.json'
New-Item -ItemType Directory -Force -Path $env:STUB_EVIDENCE_DIR | Out-Null
@{ scheduler = @{ status = $sched }; windows_verdict = $verdict } | ConvertTo-Json | Set-Content -Encoding UTF8 $ev
Write-Output "verify args: $($args -join ' ')"
Write-Output "windows verdict: $verdict"
Write-Output "evidence: $ev"
exit $code
