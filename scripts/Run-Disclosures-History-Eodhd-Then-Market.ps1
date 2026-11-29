# Scheduled after the existing collector steps. Original market publication runs even if the optional sweep fails.
[CmdletBinding()]
param(
    [string]$CollectorRoot = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data',
    [string]$CollectorPython = (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'),
    [string]$AppRoot = 'C:\Users\mofah\Desktop\AQR-EGX',
    [string]$AppPython = (Join-Path $env:LOCALAPPDATA 'egx-py312\Scripts\python.exe'),
    [string]$LogRoot,
    [ValidateRange(1,180)][int]$HistoryTimeoutSeconds = 180,
    [string]$MarketHome = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home',
    [string]$EodhdHome = (Join-Path $env:LOCALAPPDATA 'AQR Lab\research\EODHD'),
    [string]$DisclosureHome = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_disclosure_recovery',
    [string]$MacroHome = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egypt_macro_v1',
    [string]$EnrichmentHome = 'C:\Users\mofah\Documents\ChatGPT\AQR\outputs\enrichment_v1',
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
if (-not $LogRoot) { $LogRoot = Join-Path $PSScriptRoot 'runs' }
$pipeline = Join-Path $AppRoot 'scripts\Run-Market-Pipeline.ps1'
$history = Join-Path $PSScriptRoot 'egx_full_history.py'
$eodhd = Join-Path $PSScriptRoot 'eodhd_capture.py'
$disclosures = Join-Path $PSScriptRoot 'scheduled_disclosures.py'
$keyFile = Join-Path $EodhdHome 'key.dpapi'
if (-not (Test-Path -LiteralPath $pipeline -PathType Leaf)) { throw 'The existing market publisher is missing.' }
if ($DryRun) {
    [pscustomobject]@{mode='DRY_RUN_NO_REQUESTS'; collector_root=$CollectorRoot; extra_history=$history; market_pipeline=$pipeline; order=@('disclosures','history','eodhd','market','enrichment'); disclosure_daily_max=4; eodhd_configured=[bool]((Test-Path -LiteralPath $keyFile -PathType Leaf) -or $env:EODHD_API_TOKEN); eodhd_max_requests=20; history_daily_total_cap=25; history_timeout_seconds=$HistoryTimeoutSeconds; macro_home=$MacroHome; enrichment_home=$EnrichmentHome} | ConvertTo-Json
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
        try {
            $disclosureArgs = '-B -X utf8 "{0}" --collector-root "{1}" --archive "{2}"' -f $disclosures,$CollectorRoot,$DisclosureHome
            $sp = Start-Process -FilePath $AppPython -ArgumentList $disclosureArgs -PassThru -WindowStyle Hidden `
                -RedirectStandardOutput (Join-Path $run 'disclosures.stdout.txt') `
                -RedirectStandardError (Join-Path $run 'disclosures.stderr.txt')
            try {
                $disclosureHandle = $sp.Handle
                if (-not $sp.WaitForExit(125000)) {
                    $sp.Kill()
                    $null = $sp.WaitForExit(2000)
                    $ds = [pscustomobject]@{state='TIMEOUT'; exit_code=124}
                } else {
                    $sp.Refresh()
                    $ds = [pscustomobject]@{state='PROCESS_FINISHED'; exit_code=$sp.ExitCode}
                }
            } finally {
                $sp.Dispose()
            }
        } catch {
            $ds = [pscustomobject]@{state='LOCAL_ERROR'; exit_code=1}
        }
        $ds | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'disclosures.json') -Encoding UTF8
        # Keep this output out of the enclosing launcher's verdict parser.
        $historyArgs = '-B -X utf8 "{0}" --collector-root "{1}" --collector-python "{2}"' -f $history, $CollectorRoot, $CollectorPython
        $process = Start-Process -FilePath $AppPython -ArgumentList $historyArgs -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $run 'history.stdout.txt') `
            -RedirectStandardError (Join-Path $run 'history.stderr.txt')
        try {
            $processHandle = $process.Handle  # Retain the exit code of a fast Windows PowerShell child.
            if ($process.WaitForExit($HistoryTimeoutSeconds * 1000)) {
                $process.Refresh()
                $exitCode = $process.ExitCode
                if ($null -eq $exitCode) { throw 'The history sweep exit code was unavailable.' }
                $historyExit = $exitCode
            } else {
                $historyExit = 124
                $failure = 'The history sweep exceeded its time limit.'
                # The planner can be waiting on the native collector. Terminate the entire tree.
                $killer = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\taskkill.exe') `
                    -ArgumentList "/PID $($process.Id) /T /F" -PassThru -WindowStyle Hidden -Wait `
                    -RedirectStandardOutput (Join-Path $run 'history.stop.stdout.txt') `
                    -RedirectStandardError (Join-Path $run 'history.stop.stderr.txt')
                try {
                    if ($killer.ExitCode -ne 0 -and -not $process.HasExited) {
                        $process.Kill()
                        $failure += ' Process tree termination could not be confirmed.'
                    }
                } finally {
                    $killer.Dispose()
                }
            }
        } finally {
            $process.Dispose()
        }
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
try {
    $originalPythonPath = $env:PYTHONPATH
    $originalToken = $env:EODHD_API_TOKEN
    $process = $null
    $secret = $null
    $receipt = [ordered]@{state='KEY_REQUIRED'; exit_code=$null; admission='RESEARCH_ONLY'}
    try {
        if (Test-Path -LiteralPath $keyFile -PathType Leaf) {
            $secret = Get-Content -LiteralPath $keyFile -Raw | ConvertTo-SecureString
            $env:EODHD_API_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
        }
        if ($env:EODHD_API_TOKEN) {
            $env:PYTHONPATH = (Join-Path $AppRoot 'src') + [IO.Path]::PathSeparator + $PSScriptRoot
            $calendar = Join-Path $AppRoot 'config\egx_calendar.csv'
            $arguments = '-B -X utf8 "{0}" --market-home "{1}" --calendar "{2}" --state "{3}"' -f $eodhd,$MarketHome,$calendar,$EodhdHome
            $out = Join-Path $run 'eodhd.stdout.txt'
            $err = Join-Path $run 'eodhd.stderr.txt'
            $process = Start-Process -FilePath $AppPython -ArgumentList $arguments -PassThru -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err
            $processHandle = $process.Handle
            if (-not $process.WaitForExit(420000)) {
                $process.Kill()
                $receipt.state = 'TIMEOUT'
                $receipt.exit_code = 124
            } else {
                $process.Refresh()
                $receipt.state = 'PROCESS_FINISHED'
                $receipt.exit_code = $process.ExitCode
            }
        }
    } catch {
        # An exception can contain OS or credential details. Publish only a fixed receipt.
        $receipt.state = 'LOCAL_ERROR'
    } finally {
        if ($null -ne $process) { $process.Dispose() }
        if ($null -ne $secret) { $secret.Dispose() }
        $env:EODHD_API_TOKEN = $originalToken
        $env:PYTHONPATH = $originalPythonPath
    }
    $receipt | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'eodhd.json') -Encoding UTF8
} catch {
    [Console]::Error.WriteLine('Supplemental EODHD receipt unavailable.')
}
& $pipeline -CollectorRoot $CollectorRoot -MarketHome $MarketHome -DisclosureHome $DisclosureHome -SkipMubasher -RetireComponents @('yahoo_price_history','mubasher')
$pipelineExit = $LASTEXITCODE
try {
    $originalPythonPath = $env:PYTHONPATH
    $process = $null
    $enrichReceipt = [ordered]@{state='SKIPPED'; exit_code=$null; admission='RESEARCH_ONLY'}
    try {
        if (Test-Path -LiteralPath $AppPython -PathType Leaf) {
            $env:PYTHONPATH = (Join-Path $AppRoot 'src')
            $enrichArgs = '-B -X utf8 -m egxlab.staging.daily_enrichment --market-home "{0}" --eodhd-home "{1}" --disclosure-home "{2}" --macro-home "{3}" --out "{4}"' -f $MarketHome,$EodhdHome,$DisclosureHome,$MacroHome,$EnrichmentHome
            $process = Start-Process -FilePath $AppPython -ArgumentList $enrichArgs -PassThru -WindowStyle Hidden `
                -RedirectStandardOutput (Join-Path $run 'enrichment.stdout.txt') `
                -RedirectStandardError (Join-Path $run 'enrichment.stderr.txt')
            $processHandle = $process.Handle
            if (-not $process.WaitForExit(120000)) {
                $process.Kill()
                $enrichReceipt.state = 'TIMEOUT'
                $enrichReceipt.exit_code = 124
            } else {
                $process.Refresh()
                $enrichReceipt.state = 'PROCESS_FINISHED'
                $enrichReceipt.exit_code = $process.ExitCode
            }
        }
    } catch {
        $enrichReceipt.state = 'LOCAL_ERROR'
    } finally {
        if ($null -ne $process) { $process.Dispose() }
        $env:PYTHONPATH = $originalPythonPath
    }
    $enrichReceipt | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'enrichment.json') -Encoding UTF8
} catch {
    [Console]::Error.WriteLine('Supplemental enrichment receipt unavailable.')
}
exit $pipelineExit
