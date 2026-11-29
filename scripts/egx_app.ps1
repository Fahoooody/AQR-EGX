# EGX Quant Lab: start the browser interface on this PC only (http://127.0.0.1:8765) and open it in your browser.
#
# * Nothing is installed, no setting is changed and nothing listens beyond 127.0.0.1.
# * Closing the browser window does not stop the program; close this console window (or press Ctrl+C) to stop it.
# * Scheduled daily jobs are separate Windows tasks: they run whether or not this interface is open, but only while
#   the PC is switched on and awake at the scheduled time.
#
# Python is chosen in this order: EGXLAB_PYTHON (with optional EGXLAB_PYTHONPATH), the values in
# config\launcher.local.env (same two names), then the project's .venv. Each is tested before use; if Windows blocks a
# Python component (for example Smart App Control blocking sqlite), the launcher says so instead of failing silently.
# See docs\APP.md, "If Windows blocks Python".
#
# Data folders (real mode, all optional, each shown read-only): -StagingHome <review home with the research-only staged
# histories>, -BridgeHome <offline collector-bridge home>, -CollectorRoot <the research collector's data folder>. An
# interface already running on the port is reused only when it serves the same home AND the same folders; otherwise the
# launcher says so and leaves it running. -MarketHome <folder> names the built market snapshots (read only). The folder's
# own src is always imported first, and a Python that would import egxlab from any other folder is refused. Unknown options (for example Unix-style --staging-home) are refused.
[CmdletBinding()]
param(
    [ValidateSet("demo", "real")][string]$Mode,
    [string]$HomeDir,
    [int]$Port = 8765,
    [string]$StagingHome,
    [string]$BridgeHome,
    [string]$CollectorRoot,
    [string]$MarketHome,
    [string]$MacroHome,
    [string]$DisclosureHome,
    [string]$EnrichmentHome,
    [switch]$NoBrowser,
    [switch]$Rebuild,
    [switch]$CheckOnly
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Say([string]$text) { Write-Host $text }
# waits only when a person is at the console (a double-clicked window); never when input is redirected (scripts, tests)
function Pause-If([bool]$interactive) {
    if ($interactive -and -not [Console]::IsInputRedirected) { Read-Host "Press Enter to close" | Out-Null }
}
$interactive = -not $CheckOnly

# --------------------------------------------------------------------------------------------- interface files
$dist = Join-Path $Root "web\dist\index.html"
if ($Rebuild -or -not (Test-Path $dist)) {
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $npm) {
        Say "The interface has not been built and Node.js (npm) was not found. Install Node.js LTS, then run this again."
        Say "The program's data and scheduled jobs are not affected."
        Pause-If $interactive
        exit 1
    }
    Say "Building the interface once (the first build needs the internet to fetch the pinned packages)..."
    Push-Location (Join-Path $Root "web")
    try {
        if (-not (Test-Path "node_modules")) { npm ci --no-audit --no-fund; if ($LASTEXITCODE) { throw "npm ci failed" } }
        npm run build; if ($LASTEXITCODE) { throw "npm run build failed" }
    } finally { Pop-Location }
}

# --------------------------------------------------------------------------------------------- python
$candidates = @()
if ($env:EGXLAB_PYTHON) { $candidates += , @($env:EGXLAB_PYTHON, $env:EGXLAB_PYTHONPATH, "EGXLAB_PYTHON") }
$local = Join-Path $Root "config\launcher.local.env"
if (Test-Path $local) {
    $vals = @{}
    foreach ($line in Get-Content $local) {
        if ($line -match '^\s*(EGXLAB_PYTHON|EGXLAB_PYTHONPATH)\s*=\s*(.*?)\s*$') { $vals[$Matches[1]] = $Matches[2] }
    }
    if ($vals["EGXLAB_PYTHON"]) { $candidates += , @($vals["EGXLAB_PYTHON"], $vals["EGXLAB_PYTHONPATH"], "config\launcher.local.env") }
}
$candidates += , @((Join-Path $Root ".venv\Scripts\python.exe"), $null, ".venv")

$chosen = $null
$problems = @()
$savedPath = $env:PYTHONPATH
foreach ($c in $candidates) {
    $exe, $pp, $label = $c
    if (-not (Test-Path $exe)) { $problems += "${label}: $exe not found"; continue }
    # this folder's src always comes first: the shared Python has an editable install of another checkout, and an installed
    # copy of the app (T-112) must run its own code, never that one
    $env:PYTHONPATH = (@("$Root\src", $pp, $savedPath) | Where-Object { $_ }) -join ";"
    $ErrorActionPreference = "Continue"
    $out = ""
    $code = 1
    try {
        $probe = "import sys, pathlib, sqlite3, egxlab, egxlab.cli, starlette, uvicorn; f = pathlib.Path(egxlab.__file__).resolve(); " +
                 "r = pathlib.Path(sys.argv[1]).resolve(); print('python-ok' if r in f.parents else 'egxlab-outside'); print('Code: ' + str(f.parent))"
        $out = & $exe -c $probe "$Root" 2>&1 | Out-String
        $code = $LASTEXITCODE
    } catch {
        # the program itself could not start (for example Windows blocked python.exe): record it and try the next one
        $out = "$($_.Exception.Message)"
    }
    $ErrorActionPreference = "Stop"
    if ($code -eq 0 -and $out -match "python-ok") { $chosen = $c; break }
    $env:PYTHONPATH = $savedPath
    $last = ("$out".Trim() -split "`n" | Select-Object -Last 1)
    $why = if ($out -match "egxlab-outside") { "it would run EGX Quant Lab code from another folder ($((($out -split "`r?`n") -match '^Code: ') -replace '^Code: ')), not from $Root\src" }
           elseif ($out -match "Application Control policy|blocked") { "Windows blocked a Python file (Application Control / Smart App Control)" }
           elseif ($out -match "failed to run: ([^.]+)") { "it could not be started ($($Matches[1].Trim()))" }
           elseif ($last) { $last } else { "it did not run" }
    $problems += "${label}: $why"
}
if (-not $chosen) {
    Say "EGX Quant Lab could not start because no usable Python was found:"
    $problems | ForEach-Object { Say "  - $_" }
    Say "Nothing was changed. See docs\APP.md, section 'If Windows blocks Python', for the safe options."
    Pause-If $interactive
    exit 1
}
foreach ($p in $problems) { Say "Skipped $p" }
Say "Using Python from $($chosen[2])."
Say ((($out -split "`r?`n") -match '^Code: ') | Select-Object -First 1)
if ($CheckOnly) { exit 0 }

# --------------------------------------------------------------------------------------------- start
$cliArgs = @("-m", "egxlab.cli")
if ($Mode) { $cliArgs += @("--mode", $Mode) }
if ($HomeDir) { $cliArgs += @("--home", $HomeDir) }
$cliArgs += @("app", "--port", "$Port")
if ($StagingHome) { $cliArgs += @("--staging-home", $StagingHome) }
if ($BridgeHome) { $cliArgs += @("--bridge-home", $BridgeHome) }
if ($CollectorRoot) { $cliArgs += @("--collector-root", $CollectorRoot) }
if ($MarketHome) { $cliArgs += @("--market-home", $MarketHome) }
if ($MacroHome) { $cliArgs += @("--macro-home", $MacroHome) }
if ($DisclosureHome) { $cliArgs += @("--disclosure-home", $DisclosureHome) }
if ($EnrichmentHome) { $cliArgs += @("--enrichment-home", $EnrichmentHome) }
if ($NoBrowser) { $cliArgs += "--no-browser" }
Say "Starting EGX Quant Lab on http://127.0.0.1:$Port/ (this PC only). Close this window to stop the interface."
Say "Scheduled daily jobs keep running separately while the PC is awake."
& $chosen[0] @cliArgs
$code = $LASTEXITCODE
if ($code) {
    # a refused start (port in use, another home or other data folders) must stay readable in a double-clicked window
    Say "EGX Quant Lab stopped (exit code $code); the message above says why."
    Pause-If $interactive
}
exit $code
