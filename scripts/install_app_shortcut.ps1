# Create a "EGX Quant Lab" shortcut that starts the browser interface (scripts\egx_app.cmd).
# Default destination: your Desktop. Only a .lnk file is written; no setting, service or scheduled task is changed.
# Remove it by deleting the shortcut.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1 [-Destination <folder>]
#       [-Name <shortcut file name, without .lnk>] [-Mode demo|real] [-HomeDir <folder>] [-Port <1024-65535>]
#       [-StagingHome <folder>] [-BridgeHome <folder>] [-CollectorRoot <folder>]
#
# -Mode, -HomeDir, -Port, -StagingHome, -BridgeHome and -CollectorRoot are the launcher's own options (scripts\egx_app.ps1);
# each one given is written into the shortcut's Arguments with the launcher's spelling (folder values in double quotes),
# so the shortcut starts exactly the launch you tested. The folders need not exist yet but must be full paths. A value that
# cannot be quoted safely for cmd.exe and PowerShell (a double quote, a percent sign, a control character or line break)
# is refused and nothing is written. Unknown options are refused too.
# -Name lets you keep several shortcuts (for example "EGX Review"); without it the name is "EGX Quant Lab.lnk" or
# "EGX Quant Lab (<mode>).lnk". Running the installer again with the same name updates a shortcut this installer made for
# this folder; any other file already at that name is never overwritten (choose another -Name or remove it yourself).
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Destination = [Environment]::GetFolderPath("Desktop"),
    [string]$Name,
    [ValidateSet("demo", "real", "")][string]$Mode = "",
    [string]$HomeDir,
    [ValidateRange(1024, 65535)][int]$Port,
    [string]$StagingHome,
    [string]$BridgeHome,
    [string]$CollectorRoot
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $Root "scripts\egx_app.cmd"
# the fixed text that identifies a shortcut made by this installer (an older or newer wording after it is still ours)
$Description = "EGX Quant Lab: local browser interface on 127.0.0.1 (manual execution only; places no orders)"

# `-Option "value"` for the shortcut's Arguments. cmd.exe expands %* from the shortcut into the PowerShell -File command
# line, so the value is wrapped in double quotes (cmd then leaves & ( ) ' ^ alone) and anything that no quoting can protect
# is refused: a double quote, a percent sign (cmd would expand it), a control character or line break. A relative path
# would silently resolve against the shortcut's working directory, so the path must be absolute (X:\... or \\server\share\...).
function Format-FolderOption([string]$option, [string]$value) {
    if ($value -match '[\p{Cc}\p{Zl}\p{Zp}]') { throw "$option must not contain a control character or a line break; no shortcut was written." }
    if ($value.Contains('"')) { throw "$option must not contain a double quote (`"); no shortcut was written." }
    if ($value.Contains('%')) { throw "$option must not contain a percent sign (%), which cmd.exe would expand; no shortcut was written." }
    if ($value -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\/]+[\\/][^\\/])') {
        throw "$option must be a full path such as C:\EGX\data (a relative path would resolve against the shortcut's working directory); no shortcut was written."
    }
    # A trailing \ would escape the closing quote, and the launcher (Windows PowerShell 5.1) passes a value with a space and
    # a trailing \ on to Python in a way that swallows its closing quote too. So it is dropped: the folder is the same.
    # Only a drive root keeps its backslash (written doubled, which is how a quoted trailing backslash is spelled).
    $folder = $value.TrimEnd('\', '/')
    if ($folder.EndsWith(":")) { $folder += '\\' }
    return "$option `"$folder`""
}

function Test-ShortcutName([string]$value) {
    if ([string]::IsNullOrWhiteSpace($value)) { return $false }
    if ($value.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0) { return $false }
    if ($value -ne $value.Trim() -or $value.EndsWith(".")) { return $false }
    if ($value -match '\.lnk$') { return $false }
    if ($value -match '^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(\..*)?$') { return $false }
    return $true
}

if (-not (Test-Path -LiteralPath $target)) { throw "Launcher not found: $target" }
if (-not (Test-Path -LiteralPath $Destination -PathType Container)) { throw "Destination folder not found: $Destination" }
$Destination = (Resolve-Path -LiteralPath $Destination).ProviderPath

# everything is checked before the first byte is written
if ($PSBoundParameters.ContainsKey("Name")) {
    if (-not (Test-ShortcutName $Name)) {
        throw "-Name must be a plain file name without .lnk, without any of \ / : * ? `" < > |, and not ending in a dot or a space; no shortcut was written."
    }
    $baseName = $Name
} else {
    $baseName = if ($Mode) { "EGX Quant Lab ($Mode)" } else { "EGX Quant Lab" }
}
$parts = @()
if ($Mode) { $parts += "-Mode $Mode" }
if ($HomeDir) { $parts += (Format-FolderOption "-HomeDir" $HomeDir) }
if ($PSBoundParameters.ContainsKey("Port")) { $parts += "-Port $Port" }
if ($StagingHome) { $parts += (Format-FolderOption "-StagingHome" $StagingHome) }
if ($BridgeHome) { $parts += (Format-FolderOption "-BridgeHome" $BridgeHome) }
if ($CollectorRoot) { $parts += (Format-FolderOption "-CollectorRoot" $CollectorRoot) }
$arguments = $parts -join " "

$lnk = Join-Path $Destination "$baseName.lnk"
$shell = New-Object -ComObject WScript.Shell
$updating = Test-Path -LiteralPath $lnk
if ($updating) {
    # an existing file is replaced only when it is positively identified as made by this installer for this folder;
    # opening it only reads it, nothing is written until Save()
    $ours = $false
    if (Test-Path -LiteralPath $lnk -PathType Leaf) {
        try {
            $s = $shell.CreateShortcut($lnk)
            $existingTarget = [string]$s.TargetPath
            if ($existingTarget) {
                $sameTarget = [string]::Equals([IO.Path]::GetFullPath($existingTarget), [IO.Path]::GetFullPath($target), [StringComparison]::OrdinalIgnoreCase)
                $ours = $sameTarget -and ([string]$s.Description).StartsWith($Description, [StringComparison]::Ordinal)
            }
        } catch { $ours = $false }
    }
    if (-not $ours) {
        throw "$lnk already exists and was not made by this installer for this folder; it was left unchanged. Choose another -Name or remove it yourself."
    }
} else {
    $s = $shell.CreateShortcut($lnk)
}
$s.TargetPath = $target
$s.Arguments = $arguments
$s.WorkingDirectory = $Root
$s.Description = $Description
$s.WindowStyle = 7                                   # start minimised; the console only shows status and stops the app
$s.Save()
Write-Host "Shortcut $(if ($updating) { 'updated' } else { 'created' }): $lnk"
if ($arguments) { Write-Host "Arguments: $arguments" }
