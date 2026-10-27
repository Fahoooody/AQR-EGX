<#
AQR-EGX verification stamp, revision 3 (T-001 draft, package rev7, 2026-10-27). Not installed in the repository.

ONE invocation form (Windows PowerShell 5.1 and PowerShell 7), from the root of a task worktree:

  powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-002 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py"
  pwsh       -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-002 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py"
(-NonInteractive makes a missing mandatory parameter an error instead of a prompt.)

Inside a PowerShell session the same parameters work with:  & .\scripts\verify.ps1 -Task T-002 -CommandLine '...'

-CommandLine is ONE string. It is split on whitespace; "double quotes" group a token that contains spaces. Tokens
cannot contain a double quote, and a quoted token cannot end with a backslash. All parameters are named; any
positional or extra argument (including the old "-- python ..." form) is rejected by PowerShell before anything runs.
The first token "python" means the -Python interpreter. Other executables must resolve with Get-Command.

What a stamp establishes, and nothing more:
  * the code under test was imported from THIS worktree (egxlab.__file__ and egxlab.config.ROOT are inside it);
  * configuration and data home are the declared ones (default: a fresh empty test home, demo mode, no config file),
    so an unintended demo fallback or a production home is detected and refused;
  * the exact state before and after the run: HEAD, every changed/untracked path (SHA-256), every ignored file that
    is a monitored input or in a protected location; any difference invalidates the run;
  * the command, its exit code, the raw log, the runtime and installed distributions.
Detection only: it does not prevent writes. External production locations are summarised and REPORTED if they change,
but other processes (the owner's app, the scheduled collector) also write there, so such a change is a warning.

Exit codes: 0 PASS · 1 FAIL (command failed) · 3 INVALID_* (state, runtime or resources) · 4 REFUSED_* (did not run)
PowerShell parameter errors exit 1 and write no stamp.

rev7: a run that is REFUSED_* or INVALID_RUNTIME/INVALID_RESOURCES is decided BEFORE the expensive state capture; nothing is hashed
(stamp.state_captured = false, state_before/state_after null), so a refused run from the main checkout never touches its data\ or .venv.
rev7: every EGXLAB_* variable present at start is recorded in stamp.environment. Any EGXLAB_* other than EGXLAB_HOME and EGXLAB_CONFIG
gives REFUSED_ENVIRONMENT (exit 4) unless named in -AllowEnv (semicolon or comma separated). With -Resources declared the stamp records
the SHA-256 of the config file (resources.config_sha256).
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^T-\d{3,}$')][string]$Task,
    [Parameter(Mandatory = $true)][string]$CommandLine,
    [string]$Base = "",
    [ValidateSet("test-home", "declared")][string]$Resources = "test-home",
    [string]$ConfigPath = "",
    [string]$HomePath = "",
    [ValidateSet("demo", "real")][string]$ExpectMode = "demo",
    [string]$ExpectBranch = "",
    [string]$Python = "C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe",
    [string]$MainCheckout = "C:\Users\mofah\Desktop\AQR-EGX",
    [string]$ProtectedExternal = "C:\Users\mofah\Desktop\AQR-EGX\data;C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1",
    [string]$OutRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks",
    [switch]$SelfTest,
    [string]$SelfTestPythonPath = "",
    [switch]$AllowMain,
    [switch]$SkipExternalSummary,
    [string]$AllowEnv = ""
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
# D-1 (rev5): git is resolved once to its Application path and never invoked by bare name.
$GitExe = @(Get-Command git -CommandType Application -ErrorAction Stop)[0].Source
$launchCwd = (Get-Location).Path
# rev7 (F-04): every EGXLAB_* variable present at start, recorded in the stamp
$envStart = [ordered]@{}
foreach ($k in @([Environment]::GetEnvironmentVariables("Process").Keys | Sort-Object)) { if ("$k" -like "EGXLAB_*") { $envStart["$k"] = [string][Environment]::GetEnvironmentVariable("$k", "Process") } }

# ---------- helpers ----------
function Norm([string]$p) {
    if (-not $p) { return "" }
    return ([System.IO.Path]::GetFullPath(($p -replace '/', '\'))).TrimEnd('\').ToLowerInvariant()
}
function IsUnder([string]$child, [string]$parent) {
    $c = Norm $child; $p = Norm $parent
    return ($p -ne "") -and (($c -eq $p) -or $c.StartsWith($p + "\"))
}
function GitOut([string[]]$GitArgs) {
    $prev = $ErrorActionPreference; $ErrorActionPreference = "Continue"   # PS 5.1: native stderr must not throw
    $out = & $GitExe --no-optional-locks @GitArgs 2>$null
    $code = $LASTEXITCODE; $ErrorActionPreference = $prev
    if ($code -ne 0) { throw "git $($GitArgs -join ' ') failed (exit $code)" }
    return $out
}
function Split-CommandLine([string]$s) {
    $tokens = New-Object System.Collections.Generic.List[string]
    $cur = New-Object System.Text.StringBuilder
    $inQ = $false; $has = $false; $quoted = $false
    foreach ($ch in $s.ToCharArray()) {
        if ($ch -eq '"') { $inQ = -not $inQ; $has = $true; $quoted = $true; continue }
        if ((-not $inQ) -and [char]::IsWhiteSpace($ch)) {
            if ($has) { $tokens.Add($cur.ToString()); [void]$cur.Clear(); $has = $false; $quoted = $false }
            continue
        }
        [void]$cur.Append($ch); $has = $true
    }
    if ($inQ) { throw "CommandLine: unclosed double quote" }
    if ($has) { $tokens.Add($cur.ToString()) }
    foreach ($t in $tokens) {
        if ($t -match '\s' -and $t.EndsWith('\')) { throw "CommandLine: a token with spaces cannot end with a backslash: $t" }
    }
    if ($tokens.Count -lt 1) { throw "CommandLine is empty" }
    return , $tokens.ToArray()
}
function Hash([string]$full) { return (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash.ToLowerInvariant() }

# Ignored-file boundary (paths relative to the worktree root, forward slashes)
$PermittedGenerated = '(^|/)__pycache__/|\.pyc$|^\.pytest_cache/|^web/node_modules/|^web/dist/|^web/\.vitest/|\.egg-info/'
$ProtectedInWorktree = '^data/|^var/|^backups/|^secrets/|^\.env$'

function Get-State([string]$root) {
    $changed = [ordered]@{}
    $raw = & $GitExe --no-optional-locks status --porcelain=v1 -z -uall --no-renames
    if ($LASTEXITCODE -ne 0) { throw "git status failed" }
    foreach ($rec in (($raw -join "") -split [char]0)) {
        if ($rec.Length -lt 4) { continue }
        $xy = $rec.Substring(0, 2); $path = $rec.Substring(3)
        $full = Join-Path $root ($path -replace '/', '\')
        if (Test-Path -LiteralPath $full -PathType Leaf) { $h = Hash $full } else { $h = "DELETED" }
        $changed[$path] = "$xy $h"
    }
    $monitored = [ordered]@{}; $protected = [ordered]@{}; $permittedCount = 0
    $ign = & $GitExe --no-optional-locks ls-files -z --others --ignored --exclude-standard -- . ":(exclude)web/node_modules"
    if ($LASTEXITCODE -ne 0) { throw "git ls-files (ignored) failed" }
    foreach ($path in (($ign -join "") -split [char]0)) {
        if (-not $path) { continue }
        if ($path -match $PermittedGenerated) { $permittedCount++; continue }
        $full = Join-Path $root ($path -replace '/', '\')
        $h = "MISSING"; if (Test-Path -LiteralPath $full -PathType Leaf) { $h = Hash $full }
        if ($path -match $ProtectedInWorktree) { $protected[$path] = $h } else { $monitored[$path] = $h }
    }
    & $GitExe --no-optional-locks diff --cached --quiet
    $indexSame = ($LASTEXITCODE -eq 0)
    return [ordered]@{
        head = [string](GitOut @("rev-parse", "HEAD")); head_tree = [string](GitOut @("rev-parse", "HEAD^{tree}"))
        branch = [string](& $GitExe --no-optional-locks branch --show-current); index_matches_head = $indexSame
        changed = $changed; ignored_monitored = $monitored; ignored_protected = $protected
        ignored_permitted_generated_count = $permittedCount
        node_modules_present = (Test-Path -LiteralPath (Join-Path $root "web\node_modules"))
    }
}
function Diff-Maps($a, $b, [string]$label) {
    $d = @()
    foreach ($k in $a.Keys) { if (-not $b.Contains($k)) { $d += "$label removed: $k" } elseif ($a[$k] -ne $b[$k]) { $d += "$label changed: $k" } }
    foreach ($k in $b.Keys) { if (-not $a.Contains($k)) { $d += "$label added: $k" } }
    return $d
}
function Get-ExternalSummary([string[]]$paths) {
    $res = [ordered]@{}
    foreach ($p in $paths) {
        if (-not $p) { continue }
        if (-not (Test-Path -LiteralPath $p)) { $res[$p] = "ABSENT"; continue }
        $n = 0; [long]$bytes = 0; [long]$maxTicks = 0
        try {
            $di = New-Object System.IO.DirectoryInfo($p)
            foreach ($f in $di.EnumerateFiles("*", [System.IO.SearchOption]::AllDirectories)) {
                $n++; $bytes += $f.Length; if ($f.LastWriteTimeUtc.Ticks -gt $maxTicks) { $maxTicks = $f.LastWriteTimeUtc.Ticks }
            }
            $res[$p] = "files=$n bytes=$bytes max_mtime_utc=" + ([datetime]$maxTicks).ToString("o")
        } catch { $res[$p] = "UNREADABLE: $($_.Exception.Message)" }
    }
    return $res
}

# ---------- identity and run folder ----------
$tokens = Split-CommandLine $CommandLine          # malformed command lines fail here, before any folder is created
$top = GitOut @("rev-parse", "--show-toplevel")
$root = [System.IO.Path]::GetFullPath(($top -replace '/', '\')).TrimEnd('\')
Set-Location -LiteralPath $root
[Environment]::CurrentDirectory = $root            # .NET path resolution follows the worktree, not the launch folder
$head = [string](GitOut @("rev-parse", "HEAD"))
$gitDir = [string](GitOut @("rev-parse", "--absolute-git-dir"))
$commonDir = [string](GitOut @("rev-parse", "--path-format=absolute", "--git-common-dir"))
$isLinked = ((Norm $gitDir) -ne (Norm $commonDir))
$rand = ([guid]::NewGuid().ToString("N")).Substring(0, 6)
$stampId = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssfffZ") + "_" + $rand + "_" + $head.Substring(0, 8)
$kind = "runs"; if ($SelfTest) { $kind = "selftest" }
$runDir = Join-Path (Join-Path (Join-Path $OutRoot $Task) $kind) $stampId
if (IsUnder $runDir $root) { throw "OutRoot must be outside the worktree" }
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

$reasons = @(); $verdict = $null
$protExt = @($ProtectedExternal -split ';' | Where-Object { $_ })
$branch = [string](& $GitExe --no-optional-locks branch --show-current)
if (-not $ExpectBranch) { $ExpectBranch = "task/$Task" }

# ---------- refusals (nothing runs) ----------
if ($SelfTestPythonPath) {
    # Wrong-import control: point Python at a DIFFERENT disposable copy and show the run is rejected.
    if (-not $SelfTest) { throw "-SelfTestPythonPath is allowed only with -SelfTest" }
    $stp = [System.IO.Path]::GetFullPath($SelfTestPythonPath)
    if (-not (Test-Path -LiteralPath (Join-Path $stp "egxlab") -PathType Container)) { throw "-SelfTestPythonPath must contain an egxlab package: $stp" }
    if (IsUnder $stp $root) { throw "-SelfTestPythonPath must be outside the worktree under test" }
    if ((IsUnder $stp $MainCheckout) -or (IsUnder $stp "C:\Users\mofah\Desktop\AQR-EGX")) { throw "-SelfTestPythonPath must not be an integration or real checkout" }
}
if ((Norm $root) -eq (Norm $MainCheckout) -and -not $AllowMain) { $verdict = "REFUSED_MAIN_CHECKOUT"; $reasons += "worktree root is the integration checkout $MainCheckout" }
if (-not $verdict) {
    if ($ExpectBranch -eq "DETACHED") { if ($branch) { $verdict = "REFUSED_BRANCH"; $reasons += "expected detached HEAD, found $branch" } }
    elseif ($branch -ne $ExpectBranch) { $verdict = "REFUSED_BRANCH"; $reasons += "expected branch $ExpectBranch, found '$branch'" }
}
if (-not $verdict) { foreach ($p in $protExt) { if (IsUnder $root $p) { $verdict = "REFUSED_PROTECTED_RESOURCE"; $reasons += "worktree is inside protected $p" } } }
$allowEnvList = @($AllowEnv -split '[;,]' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$envUnexpected = @($envStart.Keys | Where-Object { ($_ -ine "EGXLAB_HOME") -and ($_ -ine "EGXLAB_CONFIG") -and ($allowEnvList -notcontains $_) })
if (-not $verdict -and $envUnexpected.Count -gt 0) { $verdict = "REFUSED_ENVIRONMENT"; $reasons += "unexpected EGXLAB_* variable(s) in the calling environment: $($envUnexpected -join ', ') (name them in -AllowEnv only if the task requires them)" }

# ---------- resources ----------
$cfgUsed = ""; $homeUsed = ""; $cfgSha = ""
if ($Resources -eq "test-home") {
    if ($ExpectMode -ne "demo") { throw "-Resources test-home always runs in demo mode; use -Resources declared for real mode" }
    $homeUsed = Join-Path $runDir "home"; New-Item -ItemType Directory -Path $homeUsed -Force | Out-Null
    $cfgUsed = Join-Path $runDir "no-config.toml"      # deliberately absent: defaults apply
} else {
    if (-not $ConfigPath -or -not $HomePath) { throw "-Resources declared needs -ConfigPath and -HomePath" }
    $cfgUsed = [System.IO.Path]::GetFullPath($ConfigPath); $homeUsed = [System.IO.Path]::GetFullPath($HomePath)
    if (-not (Test-Path -LiteralPath $cfgUsed -PathType Leaf)) { if (-not $verdict) { $verdict = "REFUSED_RESOURCES" }; $reasons += "declared config file absent: $cfgUsed" }
    else { $cfgSha = Hash $cfgUsed }
    if (-not (Test-Path -LiteralPath $homeUsed -PathType Container)) { if (-not $verdict) { $verdict = "REFUSED_RESOURCES" }; $reasons += "declared home absent: $homeUsed" }
    foreach ($p in ($protExt + @($MainCheckout))) {
        if ((IsUnder $homeUsed $p) -or (IsUnder $cfgUsed $p)) { if (-not $verdict) { $verdict = "REFUSED_PROTECTED_RESOURCE" }; $reasons += "declared resource is inside protected/production location $p (use a copy)" }
    }
}

# ---------- environment ----------
$saved = @{}
foreach ($n in @("PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING", "PYTHONNOUSERSITE", "EGXLAB_HOME", "EGXLAB_CONFIG")) { $saved[$n] = [Environment]::GetEnvironmentVariable($n, "Process") }
if ($SelfTestPythonPath) { $env:PYTHONPATH = $stp } else { $env:PYTHONPATH = Join-Path $root "src" }
$pyPathUsed = $env:PYTHONPATH
$env:PYTHONDONTWRITEBYTECODE = "1"; $env:PYTHONIOENCODING = "utf-8"; $env:PYTHONNOUSERSITE = "1"
$env:EGXLAB_HOME = $homeUsed; $env:EGXLAB_CONFIG = $cfgUsed

# ---------- runtime probe (script file: avoids PS 5.1 quoting of inline code) ----------
$probeFile = Join-Path $runDir "probe.py"
@'
import json, os, sys, importlib.metadata as md
import egxlab, egxlab.config as cfg
s = cfg.load_settings()
p = os.environ.get("EGXLAB_CONFIG") or str(cfg.ROOT / "config" / "egxlab.toml")
print(json.dumps({"executable": sys.executable, "version": sys.version, "egxlab_file": egxlab.__file__,
    "config_root": str(cfg.ROOT), "config_path": p, "config_exists": os.path.exists(p),
    "settings_home": str(s.home), "settings_home_exists": s.home.exists(), "settings_mode": s.mode,
    "sys_path_head": sys.path[:5],
    "distributions": sorted(f"{d.metadata['Name']}=={d.version}" for d in md.distributions())}))
'@ | Set-Content -LiteralPath $probeFile -Encoding ASCII
$runtime = $null; $runtimeOk = $false; $resourcesOk = $false
if (-not $verdict) {
    $prevEap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $probeOut = & $Python $probeFile 2>&1 | ForEach-Object { "$_" }
    $probeExit = $LASTEXITCODE; $ErrorActionPreference = $prevEap
    if ($probeExit -ne 0) { $verdict = "INVALID_RUNTIME"; $reasons += "runtime probe failed: " + ($probeOut -join " | ") }
    else {
        $runtime = ($probeOut | Select-Object -Last 1) | ConvertFrom-Json
        $runtimeOk = (IsUnder $runtime.egxlab_file (Join-Path $root "src\egxlab")) -and ((Norm $runtime.config_root) -eq (Norm $root))
        if (-not $runtimeOk) { $verdict = "INVALID_RUNTIME"; $reasons += "egxlab imported from $($runtime.egxlab_file), ROOT=$($runtime.config_root); expected inside $root" }
        $resourcesOk = ((Norm $runtime.settings_home) -eq (Norm $homeUsed)) -and ((Norm $runtime.config_path) -eq (Norm $cfgUsed)) -and ($runtime.settings_mode -eq $ExpectMode)
        if ($Resources -eq "test-home") { $resourcesOk = $resourcesOk -and (-not $runtime.config_exists) }
        else { $resourcesOk = $resourcesOk -and $runtime.config_exists }
        foreach ($p in ($protExt + @($MainCheckout))) { if (IsUnder $runtime.settings_home $p) { $resourcesOk = $false; $reasons += "settings home inside protected/production location $p" } }
        if ($runtimeOk -and -not $resourcesOk) { $verdict = "INVALID_RESOURCES"; $reasons += "resources: home=$($runtime.settings_home) config=$($runtime.config_path) exists=$($runtime.config_exists) mode=$($runtime.settings_mode); expected home=$homeUsed config=$cfgUsed mode=$ExpectMode" }
        $runtime.distributions | Set-Content -LiteralPath (Join-Path $runDir "distributions.txt") -Encoding UTF8
    }
}

# ---------- resolve the command ----------
$cmd = @($tokens); $exe = $null
if (-not $verdict) {
    if ($cmd[0] -eq "python") { $exe = $Python }
    else { $gc = Get-Command $cmd[0] -ErrorAction SilentlyContinue; if ($gc) { $exe = $gc.Source } }
    if (-not $exe -or -not (Test-Path -LiteralPath $exe -PathType Leaf)) { $verdict = "REFUSED_COMMAND"; $reasons += "first token does not resolve to an executable: $($cmd[0])" }
    if ($cmd[0] -in @("npm", "npx")) {
        $nm = Join-Path $root "web\node_modules"
        if (-not (Test-Path -LiteralPath $nm -PathType Container)) { $verdict = "REFUSED_COMMAND"; $reasons += "web\node_modules missing: run npm ci in this worktree (D6)" }
        elseif ((Get-Item -LiteralPath $nm -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { $verdict = "REFUSED_COMMAND"; $reasons += "web\node_modules is a link; it must be this worktree's own npm ci result" }
    }
}
$isPytest = ($cmd.Count -ge 3) -and ($cmd[0] -eq "python") -and ($cmd[1] -eq "-m") -and ($cmd[2] -eq "pytest")
if ($isPytest) {
    if (-not ($cmd | Where-Object { $_ -like "--basetemp*" })) { $cmd += "--basetemp=$(Join-Path $runDir 'basetemp')" }
    if (-not ($cmd | Where-Object { $_ -like "--junitxml*" })) { $cmd += "--junitxml=$(Join-Path $runDir 'junit.xml')" }
    if (-not ($cmd -contains "no:cacheprovider")) { $cmd += @("-p", "no:cacheprovider") }
}

# ---------- before / run / after ----------
$extNames = @(); if (-not $SkipExternalSummary) { $extNames = $protExt }
$stateCaptured = (-not $verdict)
$before = $null; $extBefore = [ordered]@{}; $after = $null; $extAfter = [ordered]@{}
if ($stateCaptured) { $before = Get-State $root; $extBefore = Get-ExternalSummary $extNames }
else { Write-Host "state capture: skipped (verdict $verdict was decided before the run; nothing was hashed)" }
$started = (Get-Date).ToUniversalTime().ToString("o"); $exitCode = $null
if (-not $verdict) {
    $rest = @(); if ($cmd.Count -gt 1) { $rest = $cmd[1..($cmd.Count - 1)] }
    $prevEap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $out = & $exe @rest 2>&1 | ForEach-Object { "$_" }
    $exitCode = $LASTEXITCODE; $ErrorActionPreference = $prevEap
    $out | Set-Content -LiteralPath (Join-Path $runDir "run.log") -Encoding UTF8
    $out | Select-Object -Last 15 | ForEach-Object { Write-Host $_ }
}
$finished = (Get-Date).ToUniversalTime().ToString("o")
if ($stateCaptured) { $after = Get-State $root; $extAfter = Get-ExternalSummary $extNames }

$stateDiff = @(); $extChanged = @(); $evidence = @()
if ($stateCaptured) {
    foreach ($k in @("head", "head_tree", "branch", "index_matches_head")) { if ([string]$before[$k] -ne [string]$after[$k]) { $stateDiff += "$k changed" } }
    $stateDiff += Diff-Maps $before.changed $after.changed "tracked/untracked"
    $stateDiff += Diff-Maps $before.ignored_monitored $after.ignored_monitored "ignored monitored input"
    $stateDiff += Diff-Maps $before.ignored_protected $after.ignored_protected "PROTECTED (worktree)"
    foreach ($k in $extBefore.Keys) { if ($extBefore[$k] -ne $extAfter[$k]) { $extChanged += $k } }
    foreach ($k in $after.changed.Keys) { if ($k -like "docs/evidence/*" -and -not ($after.changed[$k] -match '^(\?\?|A ) ')) { $evidence += "$($after.changed[$k].Substring(0,2)) $k" } }
}
$mergeBase = $null
if ($Base) {
    $mergeBase = [string](GitOut @("merge-base", $Base, "HEAD"))
    foreach ($l in (GitOut @("diff", "--name-status", "--no-renames", "$mergeBase..HEAD", "--", "docs/evidence"))) { if ($l -and -not $l.StartsWith("A")) { $evidence += "committed: $l" } }
}

if (-not $verdict) {
    if ($stateDiff.Count -gt 0) { $verdict = "INVALID_STATE_CHANGED"; $reasons += $stateDiff }
    elseif ($exitCode -ne 0) { $verdict = "FAIL" }
    else { $verdict = "PASS" }
}

foreach ($n in $saved.Keys) { [Environment]::SetEnvironmentVariable($n, $saved[$n], "Process") }

$dirtyDigest = $null; $identity = "HEAD $head (state not captured: the run was decided before execution)"
if ($stateCaptured) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $canon = ($after.changed.Keys | Sort-Object | ForEach-Object { "$_ $($after.changed[$_])" }) -join "`n"
    $dirtyDigest = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($canon))) -replace '-', '').ToLowerInvariant()
    $identity = "HEAD $head + dirty-digest $dirtyDigest ($($after.changed.Count) changed paths)"
}

$stamp = [ordered]@{
    schema = "aqr-verify-stamp/2"; task = $Task; self_test = [bool]$SelfTest; stamp_id = $stampId; verdict = $verdict; reasons = $reasons
    tested_identity = $identity; launched_from = $launchCwd; state_captured = $stateCaptured
    environment = [ordered]@{ egxlab_at_start = $envStart; allow_env = $allowEnvList; unexpected = $envUnexpected }
    worktree = [ordered]@{ root = $root; branch = $branch; expected_branch = $ExpectBranch; linked_worktree = $isLinked; git_dir = $gitDir; common_dir = $commonDir; main_checkout = $MainCheckout; allow_main = [bool]$AllowMain }
    base = $Base; merge_base = $mergeBase
    command_line = $CommandLine; command_tokens = $tokens; command_executed = $cmd; executable = $exe; exit_code = $exitCode
    started_utc = $started; finished_utc = $finished
    runtime = $runtime; runtime_ok = $runtimeOk; pythonpath_used = $pyPathUsed; selftest_wrong_import_path = $SelfTestPythonPath
    resources = [ordered]@{ mode_declared = $Resources; expect_mode = $ExpectMode; config_used = $cfgUsed; config_sha256 = $cfgSha; home_used = $homeUsed; ok = $resourcesOk }
    shell = [ordered]@{ edition = $PSVersionTable.PSEdition; version = $PSVersionTable.PSVersion.ToString() }
    git_version = [string](& $GitExe --version)
    state_before = $before; state_after = $after; state_differences = $stateDiff
    external_protected_before = $extBefore; external_protected_after = $extAfter
    external_protected_changed_warning = $extChanged
    evidence_append_only_violations = $evidence
    boundary = [ordered]@{ permitted_generated = $PermittedGenerated; protected_in_worktree = $ProtectedInWorktree; monitored = "every other ignored file in the worktree, plus all tracked/untracked changes"; external_protected = $protExt }
    not_covered = @("running services and ports", "network data", "files outside the worktree except the external summaries", "contents of web\node_modules")
}
$stamp | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $runDir "stamp.json") -Encoding UTF8
Write-Host "verdict: $verdict  exit: $exitCode  stamp: $(Join-Path $runDir 'stamp.json')"
foreach ($r in $reasons) { Write-Host "  reason: $r" }
if ($extChanged.Count -gt 0) { Write-Host "WARNING: external protected location changed during the run (cannot be attributed): $($extChanged -join ', ')" }
if ($evidence.Count -gt 0) { Write-Host "WARNING: existing evidence changed:"; $evidence | ForEach-Object { Write-Host "  $_" } }
switch -Wildcard ($verdict) { "PASS" { exit 0 } "FAIL" { exit 1 } "INVALID_*" { exit 3 } default { exit 4 } }
