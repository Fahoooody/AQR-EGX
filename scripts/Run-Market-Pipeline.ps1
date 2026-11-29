# The downstream half of the daily pipeline: collect the Mubasher pages inside the information service's own budget,
# export one hash-verified capture from exactly those pages, and build/publish the market snapshot the application serves.
#
# Collection of EGX and Yahoo records stays with the collector's own task (EGX-Research-Collector-v1); this script never
# calls a provider itself and never duplicates that collection. It is invoked by Run-Collection.ps1 as its final step, so
# the build always runs after the day's collector run has finished and never concurrently with it.
#
# A Mubasher failure does not stop the snapshot: the build still runs with the newest capture that exists (or without one),
# and records the failure and the capture's age. Only a failed snapshot build makes this script exit non-zero.
param(
    [string]$CollectorRoot = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data',
    [string]$MarketHome = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home',
    [string]$ServiceRoot = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\antigravity_independent_data_service_20261008\package',
    [string]$AppRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$AppPython = (Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'),
    [string]$ServicePython = (Join-Path $ServiceRoot '.venv\Scripts\python.exe'),
    [string]$StateRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'data\pipeline'),
    [string]$DisclosureHome = '',
    [string[]]$RetireComponents = @(),
    [ValidateRange(1,1800)][int]$StepTimeoutSeconds = 900,
    [switch]$SkipMubasher,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$aqrCollectorRoot = (Get-Item -LiteralPath $CollectorRoot -ErrorAction Stop).FullName
if (-not (Test-Path -LiteralPath (Join-Path $aqrCollectorRoot 'captures'))) { throw "$aqrCollectorRoot is not the collector's data folder (no captures/)." }
$aqrMarketHome = [System.IO.Path]::GetFullPath($MarketHome)
$aqrService = (Get-Item -LiteralPath $ServiceRoot -ErrorAction Stop).FullName
$aqrApp = (Get-Item -LiteralPath $AppRoot -ErrorAction Stop).FullName
$aqrAppPythonPath = (Get-Item -LiteralPath $AppPython -ErrorAction Stop).FullName
$aqrServicePythonPath = (Get-Item -LiteralPath $ServicePython -ErrorAction Stop).FullName
$aqrState = [System.IO.Path]::GetFullPath($StateRoot)
$aqrCaptureDir = Join-Path $aqrService 'data\mubasher_captures'

$aqrSteps = @()
if (-not $SkipMubasher) {
    $aqrSteps += [pscustomobject]@{
        name = 'mubasher-collect'
        exe  = $aqrServicePythonPath
        args = @('-X', 'utf8', (Join-Path $aqrService 'scripts\collect_mubasher_pages.py'),
                 '--data-dir', (Join-Path $aqrService 'data'),
                 '--cache-dir', (Join-Path $aqrService 'data\mubasher_pages'),
                 '--out', $aqrCaptureDir,
                 '--max-age-hours', '20', '--max-network-requests', '9', '--retries', '1',
                 '--json')
        workdir = $aqrService
    }
}

$aqrDisclosureHome = $null
if (-not [string]::IsNullOrWhiteSpace($DisclosureHome)) {
    $aqrDiscTrim = $DisclosureHome.Trim().TrimEnd('\', '/')
    if ($aqrDiscTrim -match '^[A-Za-z]:$') { $aqrDiscTrim += '\' }
    $aqrDisclosureHome = $aqrDiscTrim
}
$aqrRetired = @($RetireComponents | ForEach-Object { "$($_)" -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

if ($DryRun) {
    $aqrPlanned = @($aqrSteps | ForEach-Object { [pscustomobject]@{ name = $_.name; exe = $_.exe; args = $_.args } })
    $aqrBuildDry = @('market', 'build', '--collector-root', $aqrCollectorRoot, '--market-home', $aqrMarketHome, '--allow-partial')
    if ($aqrDisclosureHome) { $aqrBuildDry += @('--disclosure-home', $aqrDisclosureHome) }
    if ($aqrRetired.Count -gt 0) { $aqrBuildDry += @('--retire-components', ($aqrRetired -join ',')) }
    [pscustomobject]@{
        mode = 'DRY_RUN_NO_REQUESTS'
        collector_root = $aqrCollectorRoot
        market_home = $aqrMarketHome
        capture_dir = $aqrCaptureDir
        app_python = $aqrAppPythonPath
        service_python = $aqrServicePythonPath
        skip_mubasher = [bool]$SkipMubasher
        disclosure_home = $aqrDisclosureHome
        retire_components = $aqrRetired
        steps = $aqrPlanned
        build_args = $aqrBuildDry
        admission = 'RESEARCH_ONLY'
    } | ConvertTo-Json -Depth 8
    exit 0
}

$aqrStamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$aqrLogRoot = Join-Path $aqrState ('runs\' + $aqrStamp)
New-Item -ItemType Directory -Path $aqrLogRoot -Force | Out-Null

function Invoke-AqrStep {
    param($Step)
    $stdout = Join-Path $aqrLogRoot ($Step.name + '.stdout.txt')
    $stderr = Join-Path $aqrLogRoot ($Step.name + '.stderr.txt')
    $argList = @($Step.args)
    if (@($argList | Where-Object { $_ -match '["\r\n]' -or $_.EndsWith('\') }).Count) { throw 'Unsupported command argument; paths must not end with a separator.' }
    $commandArgs = ($argList | ForEach-Object { '"' + $_ + '"' }) -join ' '
    $process = $null
    $timedOut = $false
    try {
        $process = Start-Process -FilePath $Step.exe -ArgumentList $commandArgs -WorkingDirectory $Step.workdir -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        $processHandle = $process.Handle                      # retained: Windows PowerShell can lose a fast child's exit code
        if (-not $process.WaitForExit($StepTimeoutSeconds * 1000)) {
            $timedOut = $true
            Stop-Process -Id $process.Id -Force -ErrorAction Stop
            $process.WaitForExit()
        }
        $process.WaitForExit()
        $process.Refresh()
        $code = if ($timedOut) { 124 } else { $process.ExitCode }
        if ($null -eq $code) { throw 'Child exit code was unavailable; refusing to report success.' }
        return [pscustomobject]@{ step = $Step.name; exit_code = $code; timed_out = $timedOut; stdout = $stdout; stderr = $stderr }
    } finally {
        if ($null -ne $process) {
            if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
            $process.Dispose()
        }
    }
}

$aqrResults = @()
$aqrMubasher = $null
foreach ($aqrStep in $aqrSteps) {
    $aqrResult = Invoke-AqrStep $aqrStep
    $aqrResults += $aqrResult
    if ($aqrStep.name -eq 'mubasher-collect') { $aqrMubasher = $aqrResult }
}

# Which capture does this build consume? The one this run exported when it was written; otherwise the newest complete
# capture on disk, whose age is then part of the record. A missing capture is not an error: the snapshot reports the
# Mubasher component as unavailable rather than inventing one.
$aqrCapturePath = $null
$aqrCaptureNote = $null
$aqrWritten = $null
if ($SkipMubasher) {
    $aqrCaptureNote = 'retired/skipped (-SkipMubasher); existing broken Mubasher captures are not attached'
} else {
    if ($null -ne $aqrMubasher -and (Test-Path -LiteralPath $aqrMubasher.stdout)) {
        try { $aqrWritten = (Get-Content -LiteralPath $aqrMubasher.stdout -Raw | ConvertFrom-Json).capture.path } catch { $aqrWritten = $null }
    }
    if ($aqrWritten -and (Test-Path -LiteralPath $aqrWritten)) {
        $aqrCapturePath = (Get-Item -LiteralPath $aqrWritten).FullName
        $aqrCaptureNote = 'exported by this run'
    } elseif (Test-Path -LiteralPath $aqrCaptureDir) {
        $aqrCandidates = @(Get-ChildItem -LiteralPath $aqrCaptureDir -Filter 'mubasher_capture_*.json' -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTimeUtc -Descending)
        if ($aqrCandidates.Count -gt 0) {
            $aqrCapturePath = $aqrCandidates[0].FullName
            $aqrAgeHours = [math]::Round(([DateTime]::UtcNow - $aqrCandidates[0].LastWriteTimeUtc).TotalHours, 1)
            $aqrCaptureNote = "newest capture on disk, $aqrAgeHours h old; this run did not export a new one"
        }
    }
    if ($null -eq $aqrCapturePath) { $aqrCaptureNote = 'no Mubasher capture exists; the component will be reported unavailable' }
}

$aqrBuildArgs = @('-X', 'utf8', '-m', 'egxlab.cli', 'market', 'build',
                  '--collector-root', $aqrCollectorRoot, '--market-home', $aqrMarketHome, '--allow-partial')
if ($aqrCapturePath) { $aqrBuildArgs += @('--mubasher-export', $aqrCapturePath) }
if ($aqrDisclosureHome) { $aqrBuildArgs += @('--disclosure-home', $aqrDisclosureHome) }
if ($aqrRetired.Count -gt 0) { $aqrBuildArgs += @('--retire-components', ($aqrRetired -join ',')) }
$aqrBuildStep = [pscustomobject]@{ name = 'market-build'; exe = $aqrAppPythonPath; args = $aqrBuildArgs; workdir = $aqrApp }
$aqrBuild = Invoke-AqrStep $aqrBuildStep
$aqrResults += $aqrBuild

$aqrSnapshot = $null
$aqrOutcome = $null
if (Test-Path -LiteralPath $aqrBuild.stdout) {
    $aqrText = Get-Content -LiteralPath $aqrBuild.stdout -Raw
    $aqrMatch = [regex]::Match($aqrText, '(?m)^Market snapshot .* -> (.+?)\s*$')
    if ($aqrMatch.Success) { $aqrSnapshot = $aqrMatch.Groups[1].Value }
    $aqrOutcomeMatch = [regex]::Match($aqrText, '(?m)^\s+outcome: (\w+) \(exit (\d+)\); (published|NOT published)')
    if ($aqrOutcomeMatch.Success) {
        $aqrOutcome = [pscustomobject]@{ state = $aqrOutcomeMatch.Groups[1].Value; exit_code = [int]$aqrOutcomeMatch.Groups[2].Value; published = ($aqrOutcomeMatch.Groups[3].Value -eq 'published') }
    }
}

$aqrFailed = @($aqrResults | Where-Object { $_.exit_code -ne 0 }).Count
$aqrRun = [pscustomobject]@{
    started_stamp_utc = $aqrStamp
    finished_at_utc = [DateTime]::UtcNow.ToString('o')
    collector_root = $aqrCollectorRoot
    market_home = $aqrMarketHome
    skip_mubasher = [bool]$SkipMubasher
    disclosure_home = $aqrDisclosureHome
    retire_components = $aqrRetired
    mubasher_capture = $aqrCapturePath
    mubasher_capture_note = $aqrCaptureNote
    snapshot_file = $aqrSnapshot
    outcome = $aqrOutcome
    steps = $aqrResults
    admission = 'RESEARCH_ONLY'
    production_eligible = $false
    note = 'A failing Mubasher step does not stop the snapshot; the build records which component is degraded. Only a failed build is a pipeline failure.'
}
$aqrRun | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $aqrLogRoot 'run.json') -Encoding utf8
$aqrRun | ConvertTo-Json -Depth 8
if ($aqrBuild.exit_code -ne 0) { exit 1 }
exit 0
