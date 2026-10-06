# Stub for `uv` in pilot tests. Logs every argument list to STUB_PILOT_LOG. Behaviour chosen by environment variables:
#   STUB_REPORT_EXIT (default 0), STUB_RULES_MODE = ok | http403 | http429 | fail
if ($env:STUB_PILOT_LOG) { Add-Content -Path $env:STUB_PILOT_LOG -Value ($args -join ' ') }
if ($args -contains '--version') { Write-Output 'uv 0.9.99 (stub)'; exit 0 }
if ($args | Where-Object { "$_" -like '*run_pilot_report.py' }) {
    $i = [array]::IndexOf($args, '--out'); $out = $args[$i + 1]
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    Set-Content -Path (Join-Path $out 'report.md') -Value 'stub report (no vendor data)'
    Write-Output 'throwaway home: /tmp/stub-home'
    $code = if ($env:STUB_REPORT_EXIT) { [int]$env:STUB_REPORT_EXIT } else { 0 }
    if ($code -ne 0) { [Console]::Error.WriteLine('report stub failure') }
    exit $code }
if ($args -contains 'verify-public') {
    $i = [array]::IndexOf($args, '--evidence-dir'); $dir = $args[$i + 1]
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $mode = if ($env:STUB_RULES_MODE) { $env:STUB_RULES_MODE } else { 'ok' }
    if ($mode -eq 'fail') { [Console]::Error.WriteLine('verify-public crashed'); exit 3 }
    $http = if ($mode -eq 'http403') { 403 } elseif ($mode -eq 'http429') { 429 } else { 200 }
    $status = if ($http -eq 200) { 'CANDIDATE' } else { 'BLOCKED' }
    Write-Output ('{"rule_id":"r1","status":"' + $status + '","http_status":' + $http + '}')
    Write-Output ('{"rule_id":"r2","status":"NO_PRIMARY_URL","http_status":null}')
    Write-Output '1 of 2 rules have CANDIDATE passages; none is verified.'
    exit 0 }
exit 0
