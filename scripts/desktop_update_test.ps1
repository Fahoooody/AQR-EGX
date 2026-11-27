# AQR Lab: prove one-click launch and data preservation across an update, on copies only.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\desktop_update_test.ps1 -PackageA <AQR-Lab-A.exe> -PackageB <AQR-Lab-B.exe>
#
# What it does (nothing outside -Work is written; the real homes are only read, to copy them):
#  1. Copies the project's config and the launch homes (research home, staging home, collector bridge, verification
#     evidence) into <Work>\project, so the installed app's data and config links point at copies.
#  2. Installs package A into <Work>\Programs with settings in <Work>\Settings and shortcuts in <Work>\Shortcuts, port 8801.
#  3. Opens the app with one click (the shortcut, through the Windows shell), checks the window, the server and the Home
#     page (through WebView2's local debugging port), then writes real data through the app: a layout and a theme choice,
#     plus a backup with the installed code.
#  4. Closes the window (which must stop the server it started), records a manifest, installs B, records the manifest
#     again (must be identical), then opens B with one click and checks that B serves its own build and code and still
#     sees A's layout, theme and backup, with the database content unchanged.
#  5. Records the scheduled task definition, the collector root and the market home before and after (must be unchanged).
# Evidence: <Work>\evidence\result.json and screenshots. Exit 0 only when every check passed.
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory)][string]$PackageA,
    [Parameter(Mandatory)][string]$PackageB,
    [string]$Work = (Join-Path $env:USERPROFILE ("Documents\ChatGPT\AQR\outputs\tasks\T-112\update-test\" + (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ"))),
    [string]$ProjectRoot = "C:\Users\mofah\Desktop\AQR-EGX",
    [string]$HomeName = "research_home_v14_eventsource_20261018",
    [string]$StagingName = "research_home_v11_candidate_20261016",
    [string]$BridgeName = "collector_bridge_v1",
    [string]$CollectorRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data",
    [string]$MarketHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home",
    [int]$Port = 8801,
    [int]$DebugPort = 9301,
    [string]$Python = "C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
if ($Port -in 8765, 8799) { throw "Never use the owner's ports 8765 or 8799." }
$checks = [ordered]@{}
$facts = [ordered]@{}
function Check([string]$name, [bool]$ok, $detail) {
    $checks[$name] = [ordered]@{ ok = $ok; detail = $detail }
    Write-Host ("[{0}] {1}: {2}" -f $(if ($ok) { "PASS" } else { "FAIL" }), $name, ($detail | ConvertTo-Json -Compress -Depth 4))
}
function Busy([int]$p) { [bool](Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue) }
function Session { try { (Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/v1/session" -TimeoutSec 3).data } catch { $null } }

# ------------------------------------------------------------------ CDP: read and set the page inside the WebView2 window
function Invoke-Page([string]$expression) {
    $targets = Invoke-RestMethod -Uri "http://127.0.0.1:$DebugPort/json" -TimeoutSec 5
    $page = $targets | Where-Object { $_.type -eq "page" -and $_.url -like "http://127.0.0.1:$Port/*" } | Select-Object -First 1
    if (-not $page) { throw "No AQR Lab page on the debugging port." }
    $ws = New-Object System.Net.WebSockets.ClientWebSocket
    $ws.ConnectAsync([Uri]$page.webSocketDebuggerUrl, [Threading.CancellationToken]::None).Wait()
    try {
        $msg = @{ id = 1; method = "Runtime.evaluate"; params = @{ expression = $expression; returnByValue = $true; awaitPromise = $true } } | ConvertTo-Json -Depth 5 -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($msg)
        $ws.SendAsync([ArraySegment[byte]]::new($bytes), "Text", $true, [Threading.CancellationToken]::None).Wait()
        $buf = New-Object byte[] 1048576
        $sb = New-Object Text.StringBuilder
        do {
            $r = $ws.ReceiveAsync([ArraySegment[byte]]::new($buf), [Threading.CancellationToken]::None).Result
            [void]$sb.Append([Text.Encoding]::UTF8.GetString($buf, 0, $r.Count))
        } while (-not $r.EndOfMessage)
        return ($sb.ToString() | ConvertFrom-Json).result.result.value
    } finally { $ws.Dispose() }
}
function Wait-Until([scriptblock]$cond, [int]$seconds, [string]$what) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { try { if (& $cond) { return $true } } catch { }; Start-Sleep -Milliseconds 700 }
    Write-Host "Timed out waiting for $what"
    return $false
}
function Shot([string]$name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $p = Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
    if (-not $p) { return $null }
    Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r); [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); public struct RECT { public int L, T, R, B; }' -ErrorAction SilentlyContinue
    $r = New-Object W.U+RECT
    [void][W.U]::SetForegroundWindow($p.MainWindowHandle); Start-Sleep -Milliseconds 600
    [void][W.U]::GetWindowRect($p.MainWindowHandle, [ref]$r)
    $bmp = New-Object Drawing.Bitmap ([Math]::Max(1, $r.R - $r.L)), ([Math]::Max(1, $r.B - $r.T))
    $g = [Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size); $g.Dispose()
    $file = Join-Path $evidence "$name.png"; $bmp.Save($file, [Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    return $file
}

# ------------------------------------------------------------------ manifests
function Get-FileManifest([string]$dir, [switch]$Metadata) {
    $out = [ordered]@{}
    if (-not (Test-Path -LiteralPath $dir)) { return $out }
    foreach ($f in Get-ChildItem -LiteralPath $dir -Recurse -File -Force | Sort-Object FullName) {
        $rel = $f.FullName.Substring($dir.Length).TrimStart('\')
        $out[$rel] = if ($Metadata) { "{0}|{1:o}" -f $f.Length, $f.LastWriteTimeUtc } else { (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash }
    }
    return $out
}
function Compare-Manifest($a, $b) {
    $diff = @()
    foreach ($k in ($a.Keys + $b.Keys | Sort-Object -Unique)) { if ($a[$k] -ne $b[$k]) { $diff += $k } }
    return , $diff
}
function Get-DbDigest([string]$db) {
    # logical content of a SQLite file read from a private copy (a checkpoint may rewrite bytes without changing content)
    $tmp = Join-Path $env:TEMP ("aqr-db-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory $tmp | Out-Null
    foreach ($s in "", "-wal") { if (Test-Path -LiteralPath "$db$s") { Copy-Item -LiteralPath "$db$s" -Destination (Join-Path $tmp ("db.sqlite$s")) } }
    $code = "import hashlib,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);h=hashlib.sha256();[h.update((l+'\n').encode()) for l in c.iterdump()];print(h.hexdigest())"
    $d = (& $Python -I -c $code (Join-Path $tmp "db.sqlite")).Trim()
    return $d
}
function Get-TaskXmlHash {
    $x = Export-ScheduledTask -TaskName "EGX-Research-Collector-v1" -ErrorAction SilentlyContinue
    if (-not $x) { return "absent" }
    return [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($x))).Replace("-", "")
}

# ------------------------------------------------------------------ setup on copies
$project = Join-Path $Work "project"; $programs = Join-Path $Work "Programs"; $settings = Join-Path $Work "Settings"
$shortcuts = Join-Path $Work "Shortcuts"; $evidence = Join-Path $Work "evidence"
New-Item -ItemType Directory -Force $project, $programs, $settings, $shortcuts, $evidence, (Join-Path $project "data") | Out-Null
if (Busy $Port) { throw "Port $Port is already in use; stop that program first." }
if (Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue) { throw "An AQR Lab window is already open; close it first." }
$egx = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'egxlab' }
if ($egx) { throw "An egxlab process is running (it could be writing the homes being copied): $($egx.ProcessId -join ', ')" }

$facts.task_xml_sha256_before = Get-TaskXmlHash
$collectorBefore = Get-FileManifest (Join-Path $CollectorRoot "captures") -Metadata
$marketBefore = Get-FileManifest $MarketHome -Metadata
Copy-Item -Recurse -LiteralPath (Join-Path $ProjectRoot "config") -Destination (Join-Path $project "config")
foreach ($n in $HomeName, $StagingName, $BridgeName, "verification") {
    Copy-Item -Recurse -LiteralPath (Join-Path $ProjectRoot "data\$n") -Destination (Join-Path $project "data\$n")
}
$homeCopy = Join-Path $project "data\$HomeName"
Get-ChildItem -LiteralPath $homeCopy -Filter "*.writer.lock" -Force | Remove-Item     # a copied lock file names a writer that is not running here

function Install([string]$package, [string]$tag) {
    $x = Join-Path $Work "extract-$tag"
    New-Item -ItemType Directory -Force $x | Out-Null
    $p = Start-Process -FilePath $package -ArgumentList "/T:$x", "/C", "/Q" -Wait -PassThru
    if ($p.ExitCode) { throw "Extracting $package failed (exit $($p.ExitCode))." }
    $ErrorActionPreference = "Continue"     # the installer's own error text must be captured, not thrown as a stderr record
    $log = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $x "install.ps1") -Quiet -NoLaunch `
        -InstallRoot $programs -SettingsDir $settings -ProjectRoot $project -ShortcutDirs $shortcuts -Mode real -Port $Port `
        -HomeDir $homeCopy -StagingHome (Join-Path $project "data\$StagingName") -BridgeHome (Join-Path $project "data\$BridgeName") `
        -CollectorRoot $CollectorRoot -MarketHome $MarketHome 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    Set-Content -LiteralPath (Join-Path $evidence "install-$tag.log") -Value $log -Encoding UTF8
    if ($code) { throw "Installing $tag failed (exit $code):`n$log" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead((Join-Path $x "payload.zip"))
    try {
        $info = (New-Object IO.StreamReader(($z.GetEntry("BUILD_INFO.json")).Open())).ReadToEnd() | ConvertFrom-Json
        $e = $z.GetEntry("web/dist/index.html"); if (-not $e) { $e = $z.GetEntry("web\dist\index.html") }
        $ms = New-Object IO.MemoryStream; $e.Open().CopyTo($ms)
        $indexSha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($ms.ToArray())).Replace("-", "")
    } finally { $z.Dispose() }
    return [ordered]@{ version = $info.version; commit = $info.commit; index_sha256 = $indexSha; folder = (Join-Path $programs "versions\$($info.version)") }
}

function Open-OneClick([string]$tag) {
    $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=$DebugPort"
    try { Start-Process -FilePath (Join-Path $shortcuts "AQR Lab.lnk") }      # the shortcut, through the Windows shell
    finally { Remove-Item Env:\WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS }
    $okServer = Wait-Until { Session } 150 "the server"
    $okWin = Wait-Until { Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 } 60 "the window"
    $okHome = Wait-Until { (Invoke-Page "document.body.innerText") -match "Last successful collection" } 90 "the Home collection widget"
    $text = try { Invoke-Page "document.body.innerText" } catch { "" }
    $p = Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | Select-Object -First 1
    Check "$tag one-click opens window, server and Home" ($okServer -and $okWin -and $okHome) ([ordered]@{
        window_title = $(if ($p) { $p.MainWindowTitle }); exe = $(if ($p) { $p.Path }); server = [bool](Session); home_has_collection = $okHome })
    if ($tag -eq "B") {
        # a DPI-unaware window is drawn at 100% and stretched (blurry): the page must see the display's real scale
        $dpi = (Get-ItemProperty "HKCU:\Control Panel\Desktop\WindowMetrics" -Name AppliedDPI -ErrorAction SilentlyContinue).AppliedDPI
        $ratio = try { [double](Invoke-Page "window.devicePixelRatio") } catch { 0 }
        $want = if ($dpi) { $dpi / 96.0 } else { 1.0 }
        Check "B renders at the display's scale (sharp)" ([Math]::Abs($ratio - $want) -lt 0.01) ([ordered]@{ devicePixelRatio = $ratio; display_scale = $want })
    }
    $start = $text.IndexOf("Collection"); $snip = if ($start -ge 0) { $text.Substring($start, [Math]::Min(600, $text.Length - $start)) } else { "" }
    $facts["$tag`_collection_widget_text"] = $snip
    $facts["$tag`_screenshot"] = Shot "window-$tag"
    try {
        [void](Invoke-Page "[...document.querySelectorAll('h2,h3')].find(h => h.textContent.trim().startsWith('Collection'))?.scrollIntoView({block:'center'}); true")
        Start-Sleep -Milliseconds 500
        $facts["$tag`_screenshot_collection"] = Shot "window-$tag-collection"
    } catch { }
}

function Close-Window([string]$tag) {
    $p = Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
    if ($p) { [void]$p.CloseMainWindow(); $p.WaitForExit(20000) | Out-Null }
    $stopped = Wait-Until { -not (Busy $Port) } 30 "the server to stop"
    # the WebView2 browser processes of this profile flush their storage as they exit; wait for them before any manifest
    $profile = Join-Path $settings "webview2"
    [void](Wait-Until { -not (Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | Where-Object { $_.CommandLine -like "*$profile*" }) } 30 "the WebView2 processes to exit")
    Check "$tag closing the window stops the server it started" ($stopped -and -not (Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue)) @{ port_free = $stopped }
}

$facts.work = $Work
try {
    # ------------------------------------------------------------------ A
    $A = Install $PackageA "A"; $facts.A = $A
    Open-OneClick "A"
    $served = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/").Content
    $servedSha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($served))).Replace("-", "")
    Check "A serves its own build" ($servedSha -eq $A.index_sha256) @{ served = $servedSha; package = $A.index_sha256 }

    # second click: the existing window comes forward, no second window or server
    Start-Process -FilePath (Join-Path $shortcuts "AQR Lab.lnk"); Start-Sleep 4
    $n = @(Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue).Count
    Check "A second click reuses the open window" ($n -eq 1) @{ windows = $n }

    # writes through the app: a layout (home), a theme choice (WebView2 profile) and a backup (home)
    $tok = (Session).token
    $layout = @{ layout = @{ t112 = "update-test"; at = (Get-Date).ToUniversalTime().ToString("o") } } | ConvertTo-Json -Compress
    $put = Invoke-RestMethod -Method Put -Uri "http://127.0.0.1:$Port/api/v1/layouts/t112-update-test" -Body $layout -ContentType "application/json" `
        -Headers @{ Origin = "http://127.0.0.1:$Port"; "X-EGX-Session" = $tok }
    $facts.layout_saved = $put.data
    [void](Invoke-Page "localStorage.setItem('egx-theme','light'); localStorage.getItem('egx-theme')")
    $env:PYTHONPATH = Join-Path $A.folder "src"
    try { $bk = & $Python -m egxlab.cli --mode real --home $homeCopy backup 2>&1 | Out-String } finally { Remove-Item Env:\PYTHONPATH }
    $facts.backup_output = $bk.Trim()
    $backups = @(Get-ChildItem -LiteralPath (Join-Path $homeCopy "backups") -Directory -ErrorAction SilentlyContinue)
    Check "A writes landed in the project copy" (($backups.Count -ge 1) -and (Test-Path (Join-Path $homeCopy "ui"))) @{ backups = $backups.Name }
    Close-Window "A"

    $dataBefore = Get-FileManifest (Join-Path $project "data"); $configBefore = Get-FileManifest (Join-Path $project "config")
    $launchBefore = (Get-FileHash (Join-Path $settings "launch.env")).Hash
    $themeFiles = Get-FileManifest (Join-Path $settings "webview2\EBWebView\Default\Local Storage")
    $dbBefore = Get-DbDigest (Join-Path $homeCopy "egxlab.sqlite")

    # ------------------------------------------------------------------ B (the update)
    $B = Install $PackageB "B"; $facts.B = $B
    Check "B is a different version than A" ($B.version -ne $A.version) @{ A = $A.version; B = $B.version }
    $dataAfter = Get-FileManifest (Join-Path $project "data"); $configAfter = Get-FileManifest (Join-Path $project "config")
    $d1 = Compare-Manifest $dataBefore $dataAfter; $d2 = Compare-Manifest $configBefore $configAfter
    Check "Update leaves data byte-identical" ($d1.Count -eq 0) @{ files = $dataBefore.Count; differing = $d1 }
    Check "Update leaves config byte-identical" ($d2.Count -eq 0) @{ files = $configBefore.Count; differing = $d2 }
    Check "Update keeps launch settings" ((Get-FileHash (Join-Path $settings "launch.env")).Hash -eq $launchBefore) @{}
    $d3 = Compare-Manifest $themeFiles (Get-FileManifest (Join-Path $settings "webview2\EBWebView\Default\Local Storage"))
    Check "Update keeps the window profile" ($d3.Count -eq 0) @{ files = $themeFiles.Count; differing = $d3 }
    Check "Version A kept for rollback" (Test-Path (Join-Path $A.folder ".installed")) @{ folder = $A.folder }
    foreach ($v in $A.folder, $B.folder) {
        foreach ($j in "data", "config") {
            $item = Get-Item -LiteralPath (Join-Path $v $j)
            Check "$(Split-Path -Leaf $v) $j is a junction to the project copy" (($item.LinkType -eq "Junction") -and ($item.Target -contains (Join-Path $project $j))) @{ link = $item.LinkType; target = $item.Target }
        }
    }
    Check "Shortcut points at B" (((New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $shortcuts "AQR Lab.lnk")).TargetPath) -like "$($B.folder)\*") @{}

    Open-OneClick "B"
    $served = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/").Content
    $servedSha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($served))).Replace("-", "")
    Check "B serves its own build" ($servedSha -eq $B.index_sha256) @{ served = $servedSha; package = $B.index_sha256 }
    $wlog = Get-ChildItem (Join-Path $settings "logs") -Filter "window-*.log" | Sort-Object LastWriteTime | Select-Object -Last 1
    $codeLine = (Select-String -LiteralPath $wlog.FullName -Pattern "^Code: " | Select-Object -Last 1).Line
    Check "B runs the code installed for B" ($codeLine -and $codeLine.Contains("$($B.folder)\src")) @{ line = $codeLine }
    $exeB = (Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | Select-Object -First 1).Path
    Check "The one-click window is B's program" ($exeB -like "$($B.folder)\*") @{ exe = $exeB }
    $got = (Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/v1/layouts/t112-update-test").data
    Check "B sees the layout saved by A" ($got.layout.t112 -eq "update-test") @{ layout = $got.layout }
    $theme = Invoke-Page "localStorage.getItem('egx-theme')"
    Check "B keeps the theme chosen in A" ($theme -eq "light") @{ theme = $theme }
    Close-Window "B"
    $dbAfter = Get-DbDigest (Join-Path $homeCopy "egxlab.sqlite")
    Check "Database content unchanged by the update" ($dbBefore -eq $dbAfter) @{ before = $dbBefore; after = $dbAfter }
    $backupsAfter = @(Get-ChildItem -LiteralPath (Join-Path $homeCopy "backups") -Directory).Name
    Check "Backup from A still present" (($backups.Name | Where-Object { $backupsAfter -notcontains $_ }).Count -eq 0) @{ backups = $backupsAfter }
} catch {
    Check "run completed" $false @{ error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage }
    Get-Process -Name "AQR Lab" -ErrorAction SilentlyContinue | ForEach-Object { [void]$_.CloseMainWindow() }
} finally {
    $facts.task_xml_sha256_after = Get-TaskXmlHash
    Check "Scheduled task definition unchanged" ($facts.task_xml_sha256_before -eq $facts.task_xml_sha256_after) @{ before = $facts.task_xml_sha256_before; after = $facts.task_xml_sha256_after }
    $c = Compare-Manifest $collectorBefore (Get-FileManifest (Join-Path $CollectorRoot "captures") -Metadata)
    $m = Compare-Manifest $marketBefore (Get-FileManifest $MarketHome -Metadata)
    Check "Collector captures and market home not written by the test" (($c.Count -eq 0) -and ($m.Count -eq 0)) @{ collector_changed = $c; market_changed = $m }
    $ok = -not ($checks.Values | Where-Object { -not $_.ok })
    $result = [ordered]@{ verdict = $(if ($ok) { "PASS" } else { "FAIL" }); at_utc = (Get-Date).ToUniversalTime().ToString("o"); checks = $checks; facts = $facts }
    ($result | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath (Join-Path $evidence "result.json") -Encoding UTF8
    Write-Host "VERDICT: $($result.verdict)  ->  $(Join-Path $evidence 'result.json')"
}
if (-not $ok) { exit 1 }
