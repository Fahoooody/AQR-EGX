# EGX Quant Lab - action wrapper for the temporary Task Scheduler self-test task (Windows PowerShell 5.1 and pwsh).
# Appends one JSON line when it starts and one when it ends, so the verifier can tell THIS invocation apart from a
# previous one, then exits with egxlab's own exit code:
#   {"event":"start","invocation":"<guid>","at":"<utc iso8601>"}
#   {"event":"end","invocation":"<guid>","exit":<code>,"at":"<utc iso8601>"}
param(
    [Parameter(Mandatory)][string]$UvPath,
    [Parameter(Mandatory)][string]$SchedHome,
    [Parameter(Mandatory)][string]$LogPath
)
$ErrorActionPreference = "Stop"
$invocation = [guid]::NewGuid().ToString()
$utf8 = New-Object System.Text.UTF8Encoding($false)   # no BOM, identical bytes on 5.1 and 7

function Add-EgxInvocationEvent {
    param([System.Collections.IDictionary]$Entry)
    $line = ($Entry | ConvertTo-Json -Compress) + "`n"
    [System.IO.File]::AppendAllText($LogPath, $line, $utf8)
}

$exitCode = 1
Add-EgxInvocationEvent ([ordered]@{ event = "start"; invocation = $invocation; at = (Get-Date).ToUniversalTime().ToString("o") })
try {
    & $UvPath run egxlab --mode demo --home $SchedHome scheduled
    $exitCode = [int]$LASTEXITCODE
}
catch {
    $exitCode = 1
}
finally {
    Add-EgxInvocationEvent ([ordered]@{ event = "end"; invocation = $invocation; exit = $exitCode; at = (Get-Date).ToUniversalTime().ToString("o") })
}
exit $exitCode
