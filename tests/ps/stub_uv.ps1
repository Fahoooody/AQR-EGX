# Stub for `uv` in scheduler tests: logs arguments, exits with codes chosen by environment variables.
Add-Content -Path $env:STUB_UV_LOG -Value ($args -join ' ')
if ($args -contains 'verify-scheduled') { exit [int]$env:STUB_VERIFY_EXIT }
if ($args -contains 'scheduled') { exit [int]$env:STUB_SCHEDULED_EXIT }   # unset env var -> 0
if ($args -contains 'demo') { exit [int]$env:STUB_DEMO_EXIT }
exit 0
