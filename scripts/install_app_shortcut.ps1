# Create a "EGX Quant Lab" shortcut that starts the browser interface (scripts\egx_app.cmd).
# Default destination: your Desktop. Only a .lnk file is written; no setting, service or scheduled task is changed.
# Remove it by deleting the shortcut.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1 [-Destination <folder>] [-Mode real]
param(
    [string]$Destination = [Environment]::GetFolderPath("Desktop"),
    [ValidateSet("demo", "real", "")][string]$Mode = ""
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $Root "scripts\egx_app.cmd"
if (-not (Test-Path $target)) { throw "Launcher not found: $target" }
if (-not (Test-Path $Destination)) { throw "Destination folder not found: $Destination" }
$name = if ($Mode) { "EGX Quant Lab ($Mode).lnk" } else { "EGX Quant Lab.lnk" }
$lnk = Join-Path $Destination $name
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($lnk)
$s.TargetPath = $target
$s.Arguments = if ($Mode) { "-Mode $Mode" } else { "" }
$s.WorkingDirectory = $Root
$s.Description = "EGX Quant Lab: local browser interface on 127.0.0.1 (manual execution only; places no orders)"
$s.WindowStyle = 7                                   # start minimised; the console only shows status and stops the app
$s.Save()
Write-Host "Shortcut created: $lnk"
