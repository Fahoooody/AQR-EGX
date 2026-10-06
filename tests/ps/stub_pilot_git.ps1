# Stub for `git` in pilot tests: fixed commit, clean/dirty tree chosen by STUB_GIT_DIRTY.
if ($args -contains 'rev-parse') { Write-Output '0123456789abcdef0123456789abcdef01234567'; exit 0 }
if ($args -contains 'status') { if ($env:STUB_GIT_DIRTY -eq '1') { Write-Output ' M src/example.py'; Write-Output '?? scratch.txt' }; exit 0 }
exit 0
