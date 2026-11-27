# Build the private AQR Lab installer (AQR-Lab-<version>.exe) from the committed state of this checkout.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_desktop_installer.ps1 [-OutDir <folder>]
#
# * Refuses a checkout with uncommitted or untracked changes, so a package always equals one commit.
# * Packs src, the launcher scripts, the built interface (web\dist, built here with npm), the window program (compiled with
#   the .NET Framework 4.8 C# compiler that ships with Windows) and the WebView2 SDK's three runtime DLLs.
# * The WebView2 SDK package is not downloaded here: it must already be in -WebView2Cache with the SHA-256 recorded below
#   (owner-approved download of Microsoft.Web.WebView2 1.0.4370.26 from nuget.org, 2026-11-27).
# * No data, home, config, credentials or node_modules go into the package. Output: the .exe, payload.zip and a manifest.
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$OutDir = (Join-Path $env:USERPROFILE "Documents\ChatGPT\AQR\outputs\aqr_lab_installers"),
    [string]$WebView2Cache = (Join-Path $env:LOCALAPPDATA "AQR Lab\build-cache\webview2\1.0.4370.26")
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$sdkName = "microsoft.web.webview2.1.0.4370.26.nupkg"
$sdkSha256 = "1C0DACAC84B70109B3FD42F90C53A0BA942ABC3A87590D7A4E0CCD86E4A06CF4"
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"

function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE) { throw "$exe $($argv -join ' ') failed (exit $LASTEXITCODE)" }
}

$dirty = git -C $Root status --porcelain
if ($dirty) { throw "Commit or remove these changes first, so the package equals a commit:`n$($dirty -join "`n")" }
$commit = (git -C $Root rev-parse HEAD).Trim()
$version = "{0}-{1}" -f (Get-Date).ToUniversalTime().ToString("yyyy.MM.dd.HHmm"), $commit.Substring(0, 8)

$pkg = Join-Path $WebView2Cache $sdkName
if (-not (Test-Path -LiteralPath $pkg)) { throw "WebView2 SDK package not found: $pkg" }
if ((Get-FileHash -LiteralPath $pkg -Algorithm SHA256).Hash -ne $sdkSha256) { throw "$pkg does not have the recorded SHA-256 $sdkSha256." }
if (-not (Test-Path -LiteralPath $csc)) { throw "The .NET Framework 4.8 C# compiler was not found: $csc" }

$work = Join-Path ([IO.Path]::GetTempPath()) ("aqr-lab-build-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
$stage = Join-Path $work "app"
$box = Join-Path $work "package"
New-Item -ItemType Directory -Force $stage, $box | Out-Null
Write-Host "Building AQR Lab $version from $commit in $work"

# 1. code at exactly this commit
$src = Join-Path $work "src.zip"
Run git @("-C", $Root, "archive", "--format=zip", "-o", $src, "HEAD", "src", "scripts", "desktop", "third_party", "fixtures/sources", "fixtures/library", "pyproject.toml", "README.md")
# (third_party: vendored operators imported at start-up; the two fixture folders: what demo mode loads)
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($src, $stage)
Remove-Item -LiteralPath $src

# 2. the interface, built from the committed web sources (the checkout is clean)
Push-Location (Join-Path $Root "web")
try {
    if (-not (Test-Path "node_modules")) { Run "npm.cmd" @("ci", "--no-audit", "--no-fund") }
    Run "npm.cmd" @("run", "build")
} finally { Pop-Location }
Copy-Item -Recurse -LiteralPath (Join-Path $Root "web\dist") -Destination (Join-Path $stage "web\dist")

# 3. the window program and the WebView2 runtime DLLs (Microsoft's redistributable files; licence and notice included)
$lib = Join-Path $work "webview2"
New-Item -ItemType Directory -Force $lib | Out-Null
$zip = [IO.Compression.ZipFile]::OpenRead($pkg)
try {
    foreach ($e in $zip.Entries) {
        if ($e.FullName -in "lib/net462/Microsoft.Web.WebView2.Core.dll", "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                            "runtimes/win-x64/native/WebView2Loader.dll", "LICENSE.txt", "NOTICE.txt") {
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $lib $e.Name), $true)
        }
    }
} finally { $zip.Dispose() }
Run $csc @("/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+", "/out:$stage\AQR Lab.exe",
           "/r:$lib\Microsoft.Web.WebView2.Core.dll", "/r:$lib\Microsoft.Web.WebView2.WinForms.dll",
           "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Net.Http.dll", "/r:System.Web.Extensions.dll",
           (Join-Path $stage "desktop\AqrLab.cs"))
Copy-Item (Join-Path $lib "Microsoft.Web.WebView2.Core.dll"), (Join-Path $lib "Microsoft.Web.WebView2.WinForms.dll"), (Join-Path $lib "WebView2Loader.dll") $stage
New-Item -ItemType Directory -Force (Join-Path $stage "licenses") | Out-Null
Copy-Item (Join-Path $lib "LICENSE.txt") (Join-Path $stage "licenses\WebView2-LICENSE.txt")
Copy-Item (Join-Path $lib "NOTICE.txt") (Join-Path $stage "licenses\WebView2-NOTICE.txt")

# 4. identity of the build
$info = [ordered]@{ version = $version; commit = $commit; built_at_utc = (Get-Date).ToUniversalTime().ToString("o")
                    webview2_sdk = "Microsoft.Web.WebView2 1.0.4370.26 (sha256 $sdkSha256)" }
($info | ConvertTo-Json) | Set-Content -LiteralPath (Join-Path $stage "BUILD_INFO.json") -Encoding UTF8
Set-Content -LiteralPath (Join-Path $stage "BUILD_COMMIT") -Value $commit -Encoding ASCII
foreach ($n in "data", "config", ".venv", "node_modules") {
    if (Get-ChildItem -LiteralPath $stage -Recurse -Directory -Filter $n -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\src\\' }) {
        throw "The package must not contain a '$n' folder."
    }
}

# 5. payload, installer script and the IExpress package
$payload = Join-Path $box "payload.zip"
[IO.Compression.ZipFile]::CreateFromDirectory($stage, $payload, [IO.Compression.CompressionLevel]::Optimal, $false)
Copy-Item (Join-Path $Root "scripts\desktop_install.ps1") (Join-Path $box "install.ps1")
Set-Content -LiteralPath (Join-Path $box "install.cmd") -Encoding ASCII -Value @(
    "@echo off",
    "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"%~dp0install.ps1`" %*")
New-Item -ItemType Directory -Force $OutDir | Out-Null
$exeOut = Join-Path $OutDir "AQR-Lab-$version.exe"
$sed = Join-Path $work "package.sed"
Set-Content -LiteralPath $sed -Encoding ASCII -Value @(
    "[Version]", "Class=IEXPRESS", "SEDVersion=3",
    "[Options]", "PackagePurpose=InstallApp", "ShowInstallProgramWindow=1", "HideExtractAnimation=1", "UseLongFileName=1",
    "InsideCompressed=0", "CAB_FixedSize=0", "CAB_ResvCodeSigning=0", "RebootMode=N",
    "InstallPrompt=%InstallPrompt%", "DisplayLicense=%DisplayLicense%", "FinishMessage=%FinishMessage%",
    "TargetName=%TargetName%", "FriendlyName=%FriendlyName%", "AppLaunched=%AppLaunched%", "PostInstallCmd=%PostInstallCmd%",
    "AdminQuietInstCmd=%AdminQuietInstCmd%", "UserQuietInstCmd=%UserQuietInstCmd%", "SourceFiles=SourceFiles",
    "[Strings]", "InstallPrompt=", "DisplayLicense=", "FinishMessage=", "TargetName=$exeOut", "FriendlyName=AQR Lab $version",
    # IExpress quirks found on this PC: "cmd /c install.cmd" silently runs nothing, and /Q runs the *QuietInstCmd lines
    "AppLaunched=install.cmd", "PostInstallCmd=<None>", "AdminQuietInstCmd=install.cmd -Quiet", "UserQuietInstCmd=install.cmd -Quiet",
    "FILE0=`"install.cmd`"", "FILE1=`"install.ps1`"", "FILE2=`"payload.zip`"",
    "[SourceFiles]", "SourceFiles0=$box\",
    "[SourceFiles0]", "%FILE0%=", "%FILE1%=", "%FILE2%=")
# a quoted absolute SED path makes IExpress fail silently (exit 1), so it is given by name from its own folder
$ix = Start-Process -FilePath (Join-Path $env:WINDIR "System32\iexpress.exe") -ArgumentList "/N", "/Q", "package.sed" -WorkingDirectory $work -Wait -PassThru -WindowStyle Hidden
if ($ix.ExitCode -or -not (Test-Path -LiteralPath $exeOut)) { throw "IExpress did not produce $exeOut (exit $($ix.ExitCode))" }
Copy-Item $payload (Join-Path $OutDir "AQR-Lab-$version.payload.zip")

$manifest = [ordered]@{ version = $version; commit = $commit; installer = (Split-Path -Leaf $exeOut)
    installer_sha256 = (Get-FileHash -LiteralPath $exeOut -Algorithm SHA256).Hash
    payload_sha256 = (Get-FileHash -LiteralPath $payload -Algorithm SHA256).Hash
    files = @(Get-ChildItem -LiteralPath $stage -Recurse -File | ForEach-Object {
        [ordered]@{ path = $_.FullName.Substring($stage.Length + 1); bytes = $_.Length; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash } }) }
($manifest | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath (Join-Path $OutDir "AQR-Lab-$version.manifest.json") -Encoding UTF8
Write-Host "Installer: $exeOut"
Write-Host "SHA-256:   $($manifest.installer_sha256)"
