# Stub for scripts/windows_verify.ps1 in pilot tests. STUB_VERIFY_EXIT (default 0); STUB_EVIDENCE_DIR receives the evidence JSON.
# Echoes its arguments so the test can see whether -TestScheduler was passed.
$code = if ($env:STUB_VERIFY_EXIT) { [int]$env:STUB_VERIFY_EXIT } else { 0 }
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
