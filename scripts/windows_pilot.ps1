# EGX Quant Lab - controlled Windows pilot. From the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_pilot.ps1 -PilotDir C:\path\to\egx_data_pilot [-SkipScheduler] [-CollectRuleEvidence] [-TimeoutSec 600]
# Produces ONE evidence bundle (data\verification\pilot_<timestamp>\ plus a .zip next to it) to send back.
# Steps (each recorded in summary.json with status PASS/FAIL/SKIPPED, duration, exit code, message):
#   environment (git commit, clean/dirty tree, OS, PowerShell and uv versions); verify (windows_verify.ps1 -TestScheduler, evidence JSON
#   captured); scheduler (from that evidence; SKIPPED with -SkipScheduler); scheduler_cleanup (always, from the ownership record:
#   stops and removes ONLY this run's temporary task and its processes, confirms execution stopped, FAIL + recovery otherwise); pilot_inputs (path, size, sha256 of every PilotDir file);
#   pilot_report (scripts\real_sample\run_pilot_report.py); rule_evidence (only with -CollectRuleEvidence: uv run egxlab rules verify-public
#   --live; FAIL on HTTP 401/403/429, never prompts for credentials); bundle (summary.json, logs, manifests, zip).
# It never touches your data home: the data pilot report runs in a NEW temporary throwaway home created by
# scripts\real_sample\run_pilot_report.py, and PilotDir is only read (hashed), never modified or copied. No vendor data file is put in the bundle.
# Exit code: 0 = PASS, 2 = PARTIAL (nothing failed but a required step was skipped), 1 = FAIL (any step failed, incl. a missing PilotDir).
# An un-requested optional step (rule_evidence without -CollectRuleEvidence) is SKIPPED but does not lower the verdict.
# STATUS: control flow tested with stub uv/git/verify under pwsh 7 on Windows and Linux (and Windows PowerShell 5.1 on Windows); not yet run
#   end-to-end on the owner's PC with real data (tests/unit/test_windows_pilot_script.py). Written to the 5.1 syntax subset, so `powershell` also works.
# -UvPath / -GitPath / -VerifyScript / -OutRoot exist so the control flow can be tested with stubs; leave them at defaults.
param(
    [Parameter(Mandatory = $true)][string]$PilotDir,
    [switch]$SkipScheduler,
    [switch]$CollectRuleEvidence,
    [int]$TimeoutSec = 600,
    [string]$UvPath = "",
    [string]$GitPath = "",
    [string]$VerifyScript = "",
    [string]$OutRoot = "",
    [int]$VerifyTimeoutSec = 0,          # 0 = derived from -TimeoutSec (see below); tests set it small
    [string]$SchedulerLib = ""           # test hook: a library that dot-sources scripts\lib\EgxScheduler.ps1 and stubs the cmdlets
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $PSScriptRoot
if (-not $VerifyScript) { $VerifyScript = Join-Path $PSScriptRoot "windows_verify.ps1" }
if (-not $OutRoot) { $OutRoot = Join-Path $repo "data\verification" }
if (-not $SchedulerLib) { $SchedulerLib = Join-Path $PSScriptRoot "lib\EgxScheduler.ps1" }
. $SchedulerLib                          # Read-EgxOwnershipRecord / Invoke-EgxOwnedTaskCleanup for scheduler recovery
# Outer deadline for windows_verify.ps1. It must exceed the scheduler's own worst case so the verifier's finally normally runs:
# uv sync + self-check (budget TimeoutSec) + demo home + 2 runs x (start wait + completion wait, each TimeoutSec) + 2 report
# checks + stop/process confirmation. If it still expires, the verifier tree is killed and the scheduler_cleanup step below
# recovers this run's task from the ownership record.
if ($VerifyTimeoutSec -le 0) { $VerifyTimeoutSec = 6 * $TimeoutSec + 300 }
$script:IsWin = ($env:OS -eq "Windows_NT")
$script:HostExe = (Get-Process -Id $PID).Path          # run .ps1 helpers with the same PowerShell that runs this script
$stamp = Get-Date -Format "yyyyMMddTHHmmss"
$startedAt = (Get-Date).ToUniversalTime().ToString("o")
$script:Steps = New-Object System.Collections.ArrayList
$script:Warnings = New-Object System.Collections.ArrayList
$script:Env = [ordered]@{}
$script:VerifyEvidenceSummary = $null
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Write-Text { param([string]$Path, [string]$Text)
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [System.IO.File]::WriteAllText($Path, $Text, $utf8) }
function Write-Json { param([string]$Path, $Object) Write-Text $Path ((ConvertTo-Json -InputObject $Object -Depth 10) + "`n") }
function Get-Sha256 { param([string]$Path)      # .NET directly: no module autoload needed (works the same on 5.1 and 7)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { $fs = [System.IO.File]::OpenRead($Path); try { $h = $sha.ComputeHash($fs) } finally { $fs.Dispose() } } finally { $sha.Dispose() }
    return (($h | ForEach-Object { $_.ToString("x2") }) -join "") }
function Get-RelPath { param([string]$Root, [string]$Full)
    $r = [System.IO.Path]::GetFullPath($Root).TrimEnd('\', '/')
    $f = [System.IO.Path]::GetFullPath($Full)
    if ($f.Length -gt $r.Length -and $f.StartsWith($r, [System.StringComparison]::OrdinalIgnoreCase)) { return ($f.Substring($r.Length).TrimStart('\', '/') -replace '\\', '/') }
    return $null }
function ConvertTo-ArgString { param([string[]]$Items)
    ($Items | ForEach-Object {
        if ($_ -eq "" -or $_ -match '[\s"]') { '"' + (($_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"' } else { $_ } }) -join " " }

# Runs a program (a .ps1 runs under the current PowerShell) with a hard timeout; captures stdout/stderr and the exit code.
function Invoke-Captured {
    param([Parameter(Mandatory)][string]$File, [string[]]$Arguments = @(), [int]$Timeout = 600, [string]$WorkDir = $repo)
    $exe = $File; $argv = @($Arguments)
    if ($File -like "*.ps1") {
        $pre = @("-NoProfile"); if ($script:IsWin) { $pre += @("-ExecutionPolicy", "Bypass") }
        $exe = $script:HostExe; $argv = $pre + @("-File", $File) + $argv }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe; $psi.Arguments = ConvertTo-ArgString $argv; $psi.WorkingDirectory = $WorkDir
    $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; $psi.CreateNoWindow = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8; $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $p = [System.Diagnostics.Process]::Start($psi)
    $so = $p.StandardOutput.ReadToEndAsync(); $se = $p.StandardError.ReadToEndAsync()
    $timedOut = $false
    if (-not $p.WaitForExit($Timeout * 1000)) {
        $timedOut = $true
        try { if ($script:IsWin) { & taskkill /T /F /PID $p.Id 2>&1 | Out-Null } else { $p.Kill() } } catch { }
        [void]$p.WaitForExit(10000)
    }
    else { $p.WaitForExit() }
    [void]$so.Wait(10000); [void]$se.Wait(10000)
    $out = if ($so.IsCompleted) { $so.Result } else { "" }
    $err = if ($se.IsCompleted) { $se.Result } else { "" }
    $code = if ($timedOut) { $null } else { $p.ExitCode }
    return [ordered]@{ exit_code = $code; timed_out = $timedOut; stdout = $out; stderr = $err; seconds = [math]::Round($sw.Elapsed.TotalSeconds, 2) } }

# Runs one step: any exception is recorded as FAIL and the script carries on with the next step.
function Invoke-Step {
    param([Parameter(Mandatory)][string]$Name, [Parameter(Mandatory)][bool]$Required, [Parameter(Mandatory)][scriptblock]$Body)
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $start = (Get-Date).ToUniversalTime().ToString("o")
    $r = $null
    try { $r = & $Body }
    catch { $r = @{ status = "FAIL"; message = "$($_.Exception.Message)" } }
    if ($r -is [System.Array] -and $r.Count -gt 0) { $r = $r[$r.Count - 1] }      # ignore stray pipeline output; the result is the last object
    $step = [ordered]@{ name = $Name; status = "PASS"; required = $Required; started_at = $start; duration_sec = 0; exit_code = $null; message = ""; details = $null }
    if ($r -is [System.Collections.IDictionary]) {
        foreach ($k in @("status", "exit_code", "message", "details")) { if ($r.Contains($k)) { $step[$k] = $r[$k] } } }
    $step.duration_sec = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    [void]$script:Steps.Add($step)
    Write-Host ("[{0}] {1} ({2}s){3}" -f $step.status, $Name, $step.duration_sec, $(if ($step.message) { " - " + $step.message } else { "" })) }

function Save-Log { param([string]$Name, $Res)
    Write-Text (Join-Path $logDir "$Name.stdout.txt") "$($Res.stdout)"
    if ("$($Res.stderr)".Length -gt 0) { Write-Text (Join-Path $logDir "$Name.stderr.txt") "$($Res.stderr)" } }
function Get-Tail { param([string]$Text, [int]$Lines = 8)
    $l = @(("$Text" -split "`r?`n") | Where-Object { $_.Trim() }); if ($l.Count -le $Lines) { return ($l -join " | ") }; return (($l | Select-Object -Last $Lines) -join " | ") }

$bundle = Join-Path $OutRoot "pilot_$stamp"
$script:OwnershipFile = Join-Path $bundle "scheduler_ownership.json"
$zipPath = "$bundle.zip"
$logDir = Join-Path $bundle "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
Set-Location $repo
Write-Host "EGX pilot bundle: $bundle"

# ---------------------------------------------------------------- 1. environment
Invoke-Step "environment" $true {
    $git = if ($GitPath) { $GitPath } else { (Get-Command git -ErrorAction Stop).Source }
    $h = Invoke-Captured -File $git -Arguments @("rev-parse", "HEAD") -Timeout 60
    Save-Log "git_rev_parse" $h
    if ($h.exit_code -ne 0) { throw "git rev-parse HEAD failed (exit $($h.exit_code)): $(Get-Tail $h.stderr 3)" }
    $commit = ("$($h.stdout)" -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -First 1).Trim()
    $s = Invoke-Captured -File $git -Arguments @("status", "--porcelain") -Timeout 60
    Save-Log "git_status_porcelain" $s
    if ($s.exit_code -ne 0) { throw "git status --porcelain failed (exit $($s.exit_code)): $(Get-Tail $s.stderr 3)" }
    $lines = @(("$($s.stdout)" -split "`r?`n") | Where-Object { $_.Trim() })
    $uvExe = if ($UvPath) { $UvPath } else { $c = Get-Command uv -ErrorAction SilentlyContinue; if ($c) { $c.Source } else { $null } }
    $uvVersion = "unknown"
    if ($uvExe) {
        try { $u = Invoke-Captured -File $uvExe -Arguments @("--version") -Timeout 60; Save-Log "uv_version" $u
              if ($u.exit_code -eq 0) { $uvVersion = (Get-Tail $u.stdout 1) } } catch { } }
    if ($uvVersion -eq "unknown") { [void]$script:Warnings.Add("could not determine the uv version") }
    $script:Env = [ordered]@{
        git_commit = $commit; uv_version = $uvVersion; git_dirty = ($lines.Count -gt 0); git_status_line_count = $lines.Count
        git_status_lines = @($lines | Select-Object -First 50)
        powershell_version = $PSVersionTable.PSVersion.ToString()
        powershell_edition = $(if ($PSVersionTable.ContainsKey("PSEdition")) { "$($PSVersionTable.PSEdition)" } else { "Desktop" })
        os_version = [System.Environment]::OSVersion.VersionString }
    if ($lines.Count -gt 0) { [void]$script:Warnings.Add("working tree is dirty ($($lines.Count) changed/untracked entries): results may not match commit $commit") }
    foreach ($pp in @($repo, $PilotDir, $bundle)) {
        if ($pp -cmatch '[^\x20-\x7E]') { [void]$script:Warnings.Add("path contains non-ASCII characters (untested on Windows): $pp") } }
    return @{ status = "PASS"; message = "commit $commit"; details = @{ dirty = ($lines.Count -gt 0) } }
}

# ---------------------------------------------------------------- 2. windows_verify (+ scheduler)
Invoke-Step "verify" $true {
    if (-not (Test-Path -LiteralPath $VerifyScript)) { throw "verify script not found: $VerifyScript" }
    $a = @(); if (-not $SkipScheduler) { $a += @("-TestScheduler", "-SchedulerTimeoutSec", "$TimeoutSec", "-OwnershipFile", $script:OwnershipFile) }
    $res = Invoke-Captured -File $VerifyScript -Arguments $a -Timeout $VerifyTimeoutSec
    Save-Log "windows_verify" $res
    $evPath = $null; $verdict = $null
    foreach ($line in ("$($res.stdout)" -split "`r?`n")) {
        if ($line -match '^\s*evidence:\s*(.+?)\s*$') { $evPath = $Matches[1] }
        if ($line -match '^\s*windows verdict:\s*(\w+)') { $verdict = $Matches[1] } }
    $copied = $null; $schedStatus = $null
    if ($evPath) {
        $full = if ([System.IO.Path]::IsPathRooted($evPath)) { $evPath } else { Join-Path $repo $evPath }
        if (Test-Path -LiteralPath $full) {
            $dest = Join-Path $bundle ("verify_evidence\" + [System.IO.Path]::GetFileName($full))
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
            Copy-Item -LiteralPath $full -Destination $dest
            $copied = "verify_evidence/" + [System.IO.Path]::GetFileName($full)
            try {
                $ev = Get-Content -LiteralPath $full -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($ev.PSObject.Properties["scheduler"] -and $ev.scheduler.PSObject.Properties["status"]) { $schedStatus = "$($ev.scheduler.status)" }
                if (-not $verdict -and $ev.PSObject.Properties["windows_verdict"]) { $verdict = "$($ev.windows_verdict)" }
            } catch { }
        }
    }
    $script:VerifyEvidenceSummary = @{ scheduler_status = $schedStatus; evidence_copied = ($null -ne $copied) }
    $details = [ordered]@{ evidence_path = $evPath; evidence_in_bundle = $copied; windows_verdict = $verdict; ran_scheduler_test = (-not $SkipScheduler); log_tail = (Get-Tail $res.stdout 4) }
    if ($res.timed_out) { return @{ status = "FAIL"; exit_code = $null; message = "windows_verify.ps1 timed out after $VerifyTimeoutSec s and was killed (scheduler_cleanup recovers its task)"; details = $details } }
    $code = [int]$res.exit_code
    if ($code -eq 0) { return @{ status = "PASS"; exit_code = $code; message = "verdict $verdict"; details = $details } }
    if ($code -eq 2) {
        # PARTIAL: expected (scheduler test not requested) or a required self-check was skipped. Either way something was skipped.
        return @{ status = "SKIPPED"; exit_code = $code; message = "windows_verify reported PARTIAL (verdict $verdict)"; details = $details } }
    return @{ status = "FAIL"; exit_code = $code; message = "windows_verify failed (exit $code, verdict $verdict): $(Get-Tail $res.stdout 3)"; details = $details }
}
Invoke-Step "scheduler" $true {
    if ($SkipScheduler) { return @{ status = "SKIPPED"; message = "-SkipScheduler: Task Scheduler test not run (overall verdict can be at most PARTIAL)" } }
    $s = $null; if ($script:VerifyEvidenceSummary) { $s = $script:VerifyEvidenceSummary.scheduler_status }
    if ($s -eq "PASS") { return @{ status = "PASS"; message = "scheduler status PASS in verify evidence" } }
    if ($s) { return @{ status = "FAIL"; message = "scheduler status $s in verify evidence" } }
    return @{ status = "FAIL"; message = "no scheduler result in the verify evidence" }
}
# Always runs after verify (also when it was killed): cleans up only the task and processes named in the ownership record.
Invoke-Step "scheduler_cleanup" $true {
    if ($SkipScheduler) { return @{ status = "SKIPPED"; message = "-SkipScheduler: no temporary task was requested" } }
    $rec = Read-EgxOwnershipRecord -Path $script:OwnershipFile
    if ($null -eq $rec) { return @{ status = "PASS"; message = "no ownership record: the verifier registered no task"; details = @{ ownership_file = $null } } }
    $d = [ordered]@{ ownership_file = "scheduler_ownership.json"; task_name = $rec['task_name']; state_reported_by_verifier = $rec['state'] }
    # Re-checked even when the verifier reported "removed": confirmation is by observation, not by the verifier's word.
    $c = Invoke-EgxOwnedTaskCleanup -Record $rec -ForceStop -StopTimeoutSec 30 -PollSec 1
    $d['cleanup'] = $c
    $rec['state'] = if ($c['status'] -eq "PASS") { "removed" } else { "cleanup_incomplete" }
    $rec['parent_cleanup'] = $c
    try { Save-EgxOwnershipRecord -Path $script:OwnershipFile -Record $rec } catch { }
    if ($c['status'] -eq "PASS") {
        $what = if ($c['task_found']) { "task found and removed" } else { "task already removed" }
        return @{ status = "PASS"; message = "$($rec['task_name']): $what; execution confirmed stopped ($(@($c['processes_stopped']).Count) leftover process(es) stopped)"; details = $d } }
    return @{ status = "FAIL"; message = "$($rec['task_name']): " + ($c['problems'] -join "; ") + ". Recovery: " + ($c['recovery'] -join " ; "); details = $d }
}

# ---------------------------------------------------------------- 3. data pilot: inputs check + manifest, then report
$script:pilotOk = $false
Invoke-Step "pilot_inputs" $true {
    if (-not (Test-Path -LiteralPath $PilotDir -PathType Container)) { throw "PilotDir does not exist or is not a folder: $PilotDir" }
    $root = (Resolve-Path -LiteralPath $PilotDir).ProviderPath
    $missing = @()
    if (-not (Test-Path -LiteralPath (Join-Path $root "CLAUDE_DATA_HANDOFF.md") -PathType Leaf)) { $missing += "CLAUDE_DATA_HANDOFF.md" }
    if (-not (Test-Path -LiteralPath (Join-Path $root "captures") -PathType Container)) { $missing += "captures\" }
    if ($missing.Count -gt 0) { throw "PilotDir $root is missing: $($missing -join ', ')" }
    $files = @(Get-ChildItem -LiteralPath $root -Recurse -File -Force | Sort-Object FullName)
    $rows = @(); $total = 0
    foreach ($f in $files) {
        $rows += [ordered]@{ path = (Get-RelPath $root $f.FullName); size = [int64]$f.Length; sha256 = (Get-Sha256 $f.FullName) }
        $total += $f.Length }
    $rows = @($rows | Sort-Object { $_.path })
    Write-Json (Join-Path $bundle "pilot_inputs_manifest.json") ([ordered]@{
        schema = "egx_pilot_inputs_manifest/1"; pilot_dir_name = (Split-Path -Leaf $root); file_count = $rows.Count; total_bytes = [int64]$total
        note = "hashes only; vendor data is NOT copied into the bundle"; files = $rows })
    $script:pilotOk = $true
    return @{ status = "PASS"; message = "$($rows.Count) files hashed"; details = @{ file_count = $rows.Count; total_bytes = [int64]$total } }
}
Invoke-Step "pilot_report" $true {
    if (-not $script:pilotOk) { return @{ status = "SKIPPED"; message = "not run: pilot inputs invalid (see pilot_inputs)" } }
    $uv = if ($UvPath) { $UvPath } else { (Get-Command uv -ErrorAction Stop).Source }
    $out = Join-Path $bundle "pilot_report"
    # No --home: run_pilot_report.py creates its own NEW marked throwaway home, never the owner's data home.
    $res = Invoke-Captured -File $uv -Arguments @("run", "python", "scripts/real_sample/run_pilot_report.py", $PilotDir, "--out", $out) -Timeout $TimeoutSec
    Save-Log "pilot_report" $res
    $d = @{ log_tail = (Get-Tail $res.stdout 4) }
    if ($res.timed_out) { return @{ status = "FAIL"; message = "run_pilot_report.py timed out after $TimeoutSec s and was killed"; details = $d } }
    if ([int]$res.exit_code -ne 0) { return @{ status = "FAIL"; exit_code = [int]$res.exit_code; message = "run_pilot_report.py failed (exit $($res.exit_code)): $(Get-Tail ($res.stderr + ' ' + $res.stdout) 3)"; details = $d } }
    if (-not (Test-Path -LiteralPath $out -PathType Container) -or @(Get-ChildItem -LiteralPath $out -Recurse -File).Count -eq 0) {
        return @{ status = "FAIL"; exit_code = 0; message = "run_pilot_report.py exited 0 but wrote no report files"; details = $d } }
    return @{ status = "PASS"; exit_code = 0; message = "report written"; details = $d }
}

# ---------------------------------------------------------------- 4. optional public-rule evidence
Invoke-Step "rule_evidence" $false {
    if (-not $CollectRuleEvidence) { return @{ status = "SKIPPED"; message = "not requested (-CollectRuleEvidence)" } }
    $uv = if ($UvPath) { $UvPath } else { (Get-Command uv -ErrorAction Stop).Source }
    $dir = Join-Path $bundle "rule_evidence"
    $res = Invoke-Captured -File $uv -Arguments @("run", "egxlab", "rules", "verify-public", "--live", "--evidence-dir", $dir) -Timeout $TimeoutSec
    Save-Log "rule_evidence" $res
    if ($res.timed_out) { return @{ status = "FAIL"; message = "rules verify-public timed out after $TimeoutSec s and was killed" } }
    $statuses = [ordered]@{}; $rules = @()
    foreach ($line in ("$($res.stdout)" -split "`r?`n")) {
        if ($line.StartsWith("{")) {
            try { $o = $line | ConvertFrom-Json } catch { continue }
            if ($o.PSObject.Properties["rule_id"] -and $o.PSObject.Properties["status"]) {
                $rules += [ordered]@{ rule_id = "$($o.rule_id)"; status = "$($o.status)"; http_status = $(if ($o.PSObject.Properties["http_status"]) { $o.http_status } else { $null }) }
                if ($statuses.Contains("$($o.status)")) { $statuses["$($o.status)"] = $statuses["$($o.status)"] + 1 } else { $statuses["$($o.status)"] = 1 } } } }
    $d = @{ status_counts = $statuses; rules = $rules }
    # Stop on authorization / rate-limit responses: never retry, never prompt for credentials.
    $blocked = @($rules | Where-Object { $null -ne $_.http_status -and "$($_.http_status)" -match '^(401|403|429)$' })
    $textHit = [regex]::Match(("$($res.stderr)`n" + (("$($res.stdout)" -split "`r?`n" | Where-Object { -not $_.StartsWith("{") -and $_ -notmatch 'rules have CANDIDATE passages' }) -join "`n")), '\b(401|403|429)\b')
    if ($blocked.Count -gt 0 -or $textHit.Success) {
        $codeSeen = if ($blocked.Count -gt 0) { "$($blocked[0].http_status)" } else { $textHit.Groups[1].Value }
        return @{ status = "FAIL"; exit_code = $(if ($null -ne $res.exit_code) { [int]$res.exit_code } else { $null }); message = "HTTP $codeSeen from a public source: stopped, no credentials requested (retry later; do not hammer the host)"; details = $d } }
    if ([int]$res.exit_code -ne 0) { return @{ status = "FAIL"; exit_code = [int]$res.exit_code; message = "rules verify-public failed (exit $($res.exit_code)): $(Get-Tail ($res.stderr + ' ' + $res.stdout) 3)"; details = $d } }
    if ($statuses.Contains("VERIFIED")) { return @{ status = "FAIL"; exit_code = 0; message = "unexpected VERIFIED status: collection must never verify"; details = $d } }
    return @{ status = "PASS"; exit_code = 0; message = "$($rules.Count) rules collected; none VERIFIED (statuses: " + (($statuses.Keys | ForEach-Object { "$_=$($statuses[$_])" }) -join ", ") + ")"; details = $d }
}

# ---------------------------------------------------------------- 5. bundle: summary, manifest, zip
function Get-Verdict {
    $failed = @($script:Steps | Where-Object { $_.status -eq "FAIL" })
    $skipped = @($script:Steps | Where-Object { $_.status -eq "SKIPPED" -and $_.required })
    if ($failed.Count -gt 0) { return "FAIL" }
    if ($skipped.Count -gt 0) { return "PARTIAL" }
    return "PASS" }
function Write-Summary {
    $bundleStep.duration_sec = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    $v = Get-Verdict
    $code = if ($v -eq "PASS") { 0 } elseif ($v -eq "PARTIAL") { 2 } else { 1 }
    Write-Json (Join-Path $bundle "summary.json") ([ordered]@{
        schema = "egx_pilot_summary/1"; verdict = $v; exit_code = $code; started_at = $startedAt; finished_at = (Get-Date).ToUniversalTime().ToString("o")
        skip_scheduler = [bool]$SkipScheduler; collect_rule_evidence = [bool]$CollectRuleEvidence; timeout_sec = $TimeoutSec
        environment = $script:Env; warnings = @($script:Warnings)
        failures = @($script:Steps | Where-Object { $_.status -eq "FAIL" } | ForEach-Object { "$($_.name): $($_.message)" })
        skipped = @($script:Steps | Where-Object { $_.status -eq "SKIPPED" } | ForEach-Object { "$($_.name): $($_.message)" })
        steps = @($script:Steps); bundle_dir_name = (Split-Path -Leaf $bundle); zip_name = (Split-Path -Leaf $zipPath) })
    return $v }
function Write-BundleManifest {
    $files = @(Get-ChildItem -LiteralPath $bundle -Recurse -File -Force | Where-Object { $_.Name -ne "bundle_manifest.json" } | Sort-Object FullName)
    $rows = @(); foreach ($f in $files) { $rows += [ordered]@{ path = (Get-RelPath $bundle $f.FullName); size = [int64]$f.Length; sha256 = (Get-Sha256 $f.FullName) } }
    $rows = @($rows | Sort-Object { $_.path })
    Write-Json (Join-Path $bundle "bundle_manifest.json") ([ordered]@{ schema = "egx_pilot_bundle_manifest/1"; file_count = $rows.Count
        note = "every file in the bundle except this manifest; the zip contains the same files plus this manifest"; files = $rows }) }
function New-BundleZip {
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
    $zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($f in (Get-ChildItem -LiteralPath $bundle -Recurse -File -Force | Sort-Object FullName)) {
            $name = (Split-Path -Leaf $bundle) + "/" + (Get-RelPath $bundle $f.FullName)    # forward slashes on every PowerShell version
            [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f.FullName, $name, [System.IO.Compression.CompressionLevel]::Optimal) }
    } finally { $zip.Dispose() } }

$bundleStep = [ordered]@{ name = "bundle"; status = "PASS"; required = $true; started_at = (Get-Date).ToUniversalTime().ToString("o"); duration_sec = 0; exit_code = $null; message = "summary, manifest and zip written"; details = $null }
[void]$script:Steps.Add($bundleStep)
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$final = $null
try {
    $final = Write-Summary; Write-BundleManifest; New-BundleZip
} catch {
    $bundleStep.status = "FAIL"; $bundleStep.message = "bundle failed: $($_.Exception.Message)"
    try { $final = Write-Summary; Write-BundleManifest } catch { }
}
if (-not $final) { $final = Get-Verdict }
Write-Host ("[{0}] bundle ({1}s) - {2}" -f $bundleStep.status, $bundleStep.duration_sec, $bundleStep.message)
Write-Host "pilot verdict: $final"
foreach ($s in $script:Steps) { Write-Host ("  {0,-14} {1}" -f $s.name, $s.status) }
foreach ($w in $script:Warnings) { Write-Host "  warning: $w" }
Write-Host "bundle: $bundle"
Write-Host "zip:    $zipPath"
if ($final -eq "PASS") { exit 0 } elseif ($final -eq "PARTIAL") { exit 2 } else { exit 1 }
