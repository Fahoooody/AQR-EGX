# AQR Lab: install or update the private Windows app for this user (no administrator rights, nothing outside this user).
#
# Packaged as install.ps1 inside AQR-Lab-<version>.exe (built by scripts\build_desktop_installer.ps1). It:
#   * unpacks the code into <InstallRoot>\versions\<version> (a version already installed is reused, never rewritten);
#   * links that folder's data and config to the project folder (directory junctions), so market data, research homes,
#     portfolio records, settings and backups stay exactly where they are and an update replaces only code;
#   * writes the launch settings (<SettingsDir>\launch.env) on the first install only; an update never changes them;
#   * points the "AQR Lab" shortcuts (Desktop and Start menu) at the new version and records it in <InstallRoot>\current.txt.
# It never deletes anything: earlier versions stay for rollback (run their "AQR Lab.exe", or reinstall their package).
# It changes no Windows setting, service or scheduled task; the collector's scheduled task is left exactly as it is.
#
# If a step fails after the junctions exist in the .partial-* folder, they are removed (link only, never the target)
# before the error is rethrown, so nobody later deletes the partial folder recursively through them.
# A version folder holds two junctions (data, config). Remove an old version in File Explorer, which deletes a junction
# without touching its target. Never remove one with a recursive command-line delete.
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Payload,       # default: payload.zip beside this script ($PSScriptRoot is empty in a 5.1 -File param default)
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA "Programs\AQR Lab"),
    [string]$SettingsDir = (Join-Path $env:LOCALAPPDATA "AQR Lab"),
    [string]$ProjectRoot = "C:\Users\mofah\Desktop\AQR-EGX",
    [string[]]$ShortcutDirs = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs")),
    # first-install launch settings: the recorded real launch (docs/handoff, section 0) plus the market snapshots
    [ValidateSet("demo", "real")][string]$Mode = "real",
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [string]$HomeDir = "C:\Users\mofah\Desktop\AQR-EGX\data\research_home_v14_eventsource_20261018",
    [string]$StagingHome = "C:\Users\mofah\Desktop\AQR-EGX\data\research_home_v11_candidate_20261016",
    [string]$BridgeHome = "C:\Users\mofah\Desktop\AQR-EGX\data\collector_bridge_v1",
    [string]$CollectorRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data",
    [string]$MarketHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home",
    [switch]$NoLaunch,
    [switch]$Quiet
)
$ErrorActionPreference = "Stop"
$Marker = "AQR Lab: private local app window (manual decisions only; places no orders)"

function Done([string]$text, [bool]$ok) {
    Write-Host $text
    if (-not $Quiet) {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show($text, "AQR Lab", "OK", $(if ($ok) { "Information" } else { "Warning" }))
    }
}

try {
    if (-not $Payload) { $Payload = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "payload.zip" }
    # ------------------------------------------------------------------ everything is checked before anything is written
    if (-not (Test-Path -LiteralPath $Payload -PathType Leaf)) { throw "Package contents not found: $Payload" }
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).ProviderPath
    foreach ($n in "data", "config") {
        if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot $n) -PathType Container)) { throw "$ProjectRoot has no $n folder; nothing was installed." }
    }
    foreach ($v in $HomeDir, $StagingHome, $BridgeHome, $CollectorRoot, $MarketHome, $SettingsDir, $InstallRoot) {
        if ($v -and $v.Contains('"')) { throw "A folder must not contain a double quote: $v" }
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($Payload)
    try {
        $entry = $zip.GetEntry("BUILD_INFO.json")
        if (-not $entry) { throw "The package has no BUILD_INFO.json." }
        $reader = New-Object IO.StreamReader($entry.Open())
        $info = $reader.ReadToEnd() | ConvertFrom-Json
        $reader.Dispose()
    } finally { $zip.Dispose() }
    $version = [string]$info.version
    if ($version -notmatch '^[0-9A-Za-z][0-9A-Za-z.\-]{0,63}$') { throw "Unexpected version '$version' in the package." }

    $versions = Join-Path $InstallRoot "versions"
    $target = Join-Path $versions $version
    New-Item -ItemType Directory -Force $versions | Out-Null
    New-Item -ItemType Directory -Force $SettingsDir | Out-Null

    # ------------------------------------------------------------------ code: unpack beside, then one rename
    if (Test-Path -LiteralPath $target) {
        if (-not (Test-Path -LiteralPath (Join-Path $target ".installed"))) {
            throw "$target exists but is not a complete installation; it was left unchanged. Rename or remove it, then run this again."
        }
        $action = "Version $version was already installed; it was reused unchanged."
    } else {
        $partial = Join-Path $versions ("$version.partial-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
        $made = @()
        try {
            [IO.Compression.ZipFile]::ExtractToDirectory($Payload, $partial)
            foreach ($n in "data", "config") {
                if (Test-Path -LiteralPath (Join-Path $partial $n)) { throw "The package must not contain a $n folder." }
                New-Item -ItemType Junction -Path (Join-Path $partial $n) -Target (Join-Path $ProjectRoot $n) | Out-Null
                $made += (Join-Path $partial $n)
            }
            $aerSrc = Join-Path $ProjectRoot "aer"
            $aerDst = Join-Path $partial "aer"
            if ((Test-Path -LiteralPath $aerSrc -PathType Container) -and -not (Test-Path -LiteralPath $aerDst)) {
                New-Item -ItemType Junction -Path $aerDst -Target $aerSrc | Out-Null
                $made += $aerDst
            }
            Set-Content -LiteralPath (Join-Path $partial ".installed") -Value ("{0} {1} {2}" -f $version, $info.commit, (Get-Date).ToString("o")) -Encoding UTF8
            Rename-Item -LiteralPath $partial -NewName $version
        } catch {
            foreach ($j in $made) { if (Test-Path -LiteralPath $j) { [IO.Directory]::Delete($j, $false) } }
            throw
        }
        $action = "Installed version $version."
    }
    $exe = Join-Path $target "AQR Lab.exe"
    if (-not (Test-Path -LiteralPath $exe)) { throw "$exe is missing from the installed version." }

    # ------------------------------------------------------------------ launch settings: first install only
    $launch = Join-Path $SettingsDir "launch.env"
    if (Test-Path -LiteralPath $launch) {
        $settingsNote = "Launch settings kept unchanged: $launch"
    } else {
        $lines = @(
            "# AQR Lab launch settings, written by the installer on $((Get-Date).ToString('yyyy-MM-dd HH:mm')). Updates never change this file.",
            "# Edit a value and reopen AQR Lab. Folders are used where they are; nothing here is copied or moved.",
            "MODE=$Mode", "PORT=$Port", "HOME_DIR=$HomeDir", "STAGING_HOME=$StagingHome", "BRIDGE_HOME=$BridgeHome",
            "COLLECTOR_ROOT=$CollectorRoot", "MARKET_HOME=$MarketHome")
        $tmp = "$launch.tmp"
        Set-Content -LiteralPath $tmp -Value $lines -Encoding UTF8
        Move-Item -LiteralPath $tmp -Destination $launch
        $settingsNote = "Launch settings written: $launch"
    }

    # ------------------------------------------------------------------ current version and shortcuts
    $cur = Join-Path $InstallRoot "current.txt"
    Set-Content -LiteralPath "$cur.tmp" -Value $version -Encoding ASCII
    Move-Item -LiteralPath "$cur.tmp" -Destination $cur -Force

    $defaultSettings = Join-Path $env:LOCALAPPDATA "AQR Lab"
    $arguments = if ([string]::Equals([IO.Path]::GetFullPath($SettingsDir).TrimEnd('\'), [IO.Path]::GetFullPath($defaultSettings).TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) { "" } else { "--settings `"$($SettingsDir.TrimEnd('\'))`"" }
    $shell = New-Object -ComObject WScript.Shell
    $made = @()
    foreach ($dir in $ShortcutDirs) {
        if (-not (Test-Path -LiteralPath $dir -PathType Container)) { continue }
        $lnk = Join-Path $dir "AQR Lab.lnk"
        if (Test-Path -LiteralPath $lnk) {
            $old = $shell.CreateShortcut($lnk)
            if (-not ([string]$old.Description).StartsWith($Marker, [StringComparison]::Ordinal)) {
                Write-Host "Left unchanged (not made by this installer): $lnk"
                continue
            }
        }
        $s = $shell.CreateShortcut($lnk)
        $s.TargetPath = $exe
        $s.Arguments = $arguments
        $s.WorkingDirectory = $target
        $s.Description = $Marker
        $s.IconLocation = "$exe,0"
        $s.Save()
        $made += $lnk
    }

    $log = @("$((Get-Date).ToString('o')) $action", $settingsNote, "Code: $target (commit $($info.commit))",
             "data -> $(Join-Path $ProjectRoot 'data')", "config -> $(Join-Path $ProjectRoot 'config')") + ($made | ForEach-Object { "Shortcut: $_" })
    Add-Content -LiteralPath (Join-Path $SettingsDir "install-log.txt") -Value $log -Encoding UTF8
    $log | ForEach-Object { Write-Host $_ }
    if (-not $NoLaunch) {
        if ($arguments) { Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $target }
        else { Start-Process -FilePath $exe -WorkingDirectory $target }
    }
    Done ("$action`n`nYour data, research, portfolio, settings and backups stay in $ProjectRoot. " +
          "Open AQR Lab from the Desktop or Start menu.") $true
    exit 0
} catch {
    Done ("AQR Lab was not installed: $($_.Exception.Message)") $false
    exit 1
}
