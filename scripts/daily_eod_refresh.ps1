param(
    [string]$ProjectRoot = "C:\Users\mofah\Desktop\AQR-EGX",
    [string]$LakehouseHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\lakehouse_v2",
    [string]$CollectorRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1",
    [string]$EodhdRoot = "C:\Users\mofah\AppData\Local\AQR Lab\research\EODHD",
    [string]$ExpansionRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_expansion",
    [string]$EnrichmentHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\enrichment_v1",
    [string]$AppHome,       # default: HOME_DIR in the installed app's launch.env, so this job and the app share one home
    [string]$PythonExe = "C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe",
    [switch]$SkipAer,
    [switch]$SkipTv,
    [switch]$SkipSnapshot,
    [switch]$ForceFullBars,
    [switch]$NoNotify,
    [switch]$NoPush
)
# Daily EOD research refresh pipeline (RESEARCH_ONLY):
#   1. Sync AER quotes, Mubasher news, and EGX bulletins/dividends into the app home's aer.duckdb
#   2. Refresh TradingView Egypt scanner + BS/CF fields & append full-universe TRADINGVIEW_EOD bars to lakehouse_v2
#   3. Rebuild lakehouse_v2 collector/EODHD bars (append-only) + materialize fresh research snapshot + Daily Action Brief
$ErrorActionPreference = "Stop"

function Send-Toast([string]$Title, [string]$Text, [bool]$Warn) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $ni = New-Object System.Windows.Forms.NotifyIcon
        $ni.Icon = [System.Drawing.SystemIcons]::Information
        $ni.Visible = $true
        $ni.ShowBalloonTip(7000, $Title, $Text, $(if ($Warn) { [System.Windows.Forms.ToolTipIcon]::Warning } else { [System.Windows.Forms.ToolTipIcon]::Info }))
        Start-Sleep -Milliseconds 1200
        $ni.Dispose()
    } catch {
        # Non-interactive or headless session: ignore desktop toast errors safely
    }
}

# A failed run must be heard: log line, desktop toast, and the phone or email channel when one is set up.
function Send-Failure([string]$Text) {
    $Text = $Text.Replace('"', "'")      # Windows PowerShell splits a native argument at a double quote
    Write-Warning $Text
    $title = "EGX nightly refresh FAILED"
    try {
        $logDir = Join-Path $ProjectRoot "aer\data"
        New-Item -ItemType Directory -Force -Path $logDir | Out-Null
        $stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        Add-Content -LiteralPath (Join-Path $logDir "eod_refresh.log") -Value "$stamp | FAILED | $Text" -Encoding UTF8
    } catch { Write-Warning "The failure could not be logged: $_" }
    if (-not $NoNotify) { Send-Toast $title $Text $true }
    if (-not $NoPush) {
        try {
            $env:PYTHONPATH = Join-Path $ProjectRoot "src"
            & $PythonExe -c "import sys; from egxlab.ops.notify import dispatch_text; dispatch_text(sys.argv[1], sys.argv[1] + ': ' + sys.argv[2])" $title $Text
        } catch { Write-Warning "The failure message could not be sent: $_" }
    }
}
trap { Send-Failure "It stopped: $($_.Exception.Message) The app keeps showing older data."; exit 1 }

if (-not $AppHome) {
    $launchEnv = Join-Path $env:LOCALAPPDATA "AQR Lab\launch.env"
    if (Test-Path -LiteralPath $launchEnv) {
        $launchLines = Get-Content -LiteralPath $launchEnv -Encoding UTF8
        if ($launchLines -contains "MODE=real") {
            $AppHome = [string](@($launchLines | Where-Object { $_ -like "HOME_DIR=*" }) | Select-Object -First 1)
            $AppHome = $AppHome -replace "^HOME_DIR=", ""
        }
    }
}
if (-not $AppHome -or -not (Test-Path -LiteralPath $AppHome -PathType Container)) {
    throw "The app's home folder was not found ('$AppHome'). Pass -AppHome <folder>."
}
$syncFailed = $false

if (-not $SkipAer) {
    $srcDir = Join-Path $ProjectRoot "src"
    $aerPy = Join-Path $ProjectRoot "aer\.venv\Scripts\python.exe"
    $syncPy = $(if (Test-Path -LiteralPath $PythonExe) { $PythonExe } elseif (Test-Path -LiteralPath $aerPy) { $aerPy } else { $null })
    if ($syncPy) {
        Write-Host "[1/3] Running unified live feed sync..."
        $prevPyPath = $env:PYTHONPATH
        $env:PYTHONPATH = $srcDir
        try {
            & $syncPy -m egxlab.market.live_feed.sync --home $AppHome | Tee-Object -Variable syncOut
            if ($LASTEXITCODE -ne 0) { $syncFailed = $true; Write-Warning "Live feed sync exited with code $LASTEXITCODE; continuing." }
            try {
                New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "aer\data") | Out-Null
                Add-Content -LiteralPath (Join-Path $ProjectRoot "aer\data\eod_refresh.log") -Value "$((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')) | $(@($syncOut)[-1])" -Encoding UTF8
            } catch { Write-Warning "The sync result could not be logged: $_" }
        } finally {
            if ($null -eq $prevPyPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
            else { $env:PYTHONPATH = $prevPyPath }
        }
    } else {
        Write-Host "[1/3] Skipping live feed sync (Python runtime not found)."
    }
}

$pyCode = @'
import json, os, pathlib, sys, time
from datetime import datetime, timezone

project_root = pathlib.Path(os.environ["EOD_PROJECT_ROOT"])
sys.path.insert(0, str(project_root / "src"))

from egxlab.lakehouse.build import build_bars
from egxlab.lakehouse.daily_background import refresh_background
from egxlab.lakehouse.macro_build import append_actions
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from egxlab.lakehouse.sources.bars_tv import append_missing_tv_sessions, append_tv_eod_bars, refresh_tradingview_json
from egxlab.lakehouse.store import Lakehouse
from egxlab.api import lakehouse_view as LAKE
from egxlab.ops.notify import dispatch_daily_brief_notifications
from egxlab.staging.unified_refresh import DomainTaskResult, UnifiedRefreshCoordinator


def _bars_inputs_fingerprint(dirs: list[pathlib.Path]) -> dict[str, int]:
    count = 0
    max_mtime_ns = 0
    for root in dirs:
        if not root.exists():
            continue
        for dp, _, files in os.walk(root):
            for fn in files:
                count += 1
                try:
                    st = os.stat(os.path.join(dp, fn))
                    if st.st_mtime_ns > max_mtime_ns:
                        max_mtime_ns = st.st_mtime_ns
                except OSError:
                    pass
    return {"file_count": count, "max_mtime_ns": max_mtime_ns}


lh = pathlib.Path(os.environ["EOD_LAKEHOUSE_HOME"])
enrich = pathlib.Path(os.environ["EOD_ENRICHMENT_HOME"])
actions_error = None
os.environ["EGXLAB_LAKEHOUSE"] = str(lh)

tv_path = enrich / "tradingview_egypt_fundamentals.json"
n_rows = 0
if os.environ.get("EOD_SKIP_SNAPSHOT") != "1":     # before the download: it replaces the evening capture
    caught_up = append_missing_tv_sessions(lh, enrich / "tv_snapshots", recorded_at=datetime.now(timezone.utc))
    if caught_up:
        print(f"    Caught up on missed sessions: {', '.join(caught_up)}")
    if tv_path.is_file():
        final = append_tv_eod_bars(lh, tv_path, recorded_at=datetime.now(timezone.utc))
        if final["created"]:
            print(f"    Official closes for {final['session_date']} taken from the saved capture.")
if os.environ.get("EOD_SKIP_TV") != "1":
    print("[2/3] Refreshing TradingView Egypt fundamentals + full-universe EOD closes...")
    tv_path, n_rows, fetched = refresh_tradingview_json(enrich)
    print(f"    TV refreshed: {n_rows} rows (fetched_at={fetched})")

if os.environ.get("EOD_SKIP_SNAPSHOT") != "1":
    t0 = time.perf_counter()
    print("[3/3] Checking lakehouse_v2 bar inputs, TV EOD batch & research snapshot...")
    eodhd = pathlib.Path(os.environ["EOD_EODHD_ROOT"])
    collector = pathlib.Path(os.environ["EOD_COLLECTOR_ROOT"])
    expansion = pathlib.Path(os.environ["EOD_EXPANSION_ROOT"])
    input_dirs = [collector, expansion] + ([eodhd] if eodhd.exists() else [])
    fp_now = _bars_inputs_fingerprint(input_dirs)
    fp_path = lh / "reports" / "bars_inputs_fingerprint.json"
    force_full = os.environ.get("EOD_FORCE_FULL_BARS") == "1"

    need_full_bars = force_full
    if not need_full_bars:
        if fp_path.is_file():
            try:
                fp_prev = json.loads(fp_path.read_text(encoding="utf-8"))
                need_full_bars = (fp_prev != fp_now)
            except Exception:
                need_full_bars = True
        else:
            existing_reports = sorted((lh / "reports").glob("bars_build_*.json")) if (lh / "reports").is_dir() else []
            if existing_reports and int(existing_reports[-1].stat().st_mtime_ns) >= fp_now["max_mtime_ns"]:
                fp_path.parent.mkdir(parents=True, exist_ok=True)
                fp_path.write_text(json.dumps(fp_now, indent=2), encoding="utf-8")
                need_full_bars = False
            else:
                need_full_bars = True

    if need_full_bars:
        print("    Running full build_bars (input files changed or ForceFullBars)...")
        build_bars(
            lh,
            collector_root=collector,
            eodhd_root=eodhd if eodhd.exists() else None,
            expansion_root=expansion,
            recorded_at=datetime.now(timezone.utc),
        )
        fp_path.parent.mkdir(parents=True, exist_ok=True)
        fp_path.write_text(json.dumps(fp_now, indent=2), encoding="utf-8")
    else:
        print(f"    Skipping full build_bars (inputs unchanged: {fp_now['file_count']} files).")

    try:
        _, receipts = append_actions(Lakehouse.create(lh), enrichment_dir=enrich, collector_root=collector, recorded_at=datetime.now(timezone.utc))
        print(f"    Corporate actions: {sum(r['rows'] for r in receipts)} new rows.")
    except Exception as exc:  # prices still refresh; the run is reported as failed at the end
        actions_error = f"{type(exc).__name__}: {exc}"
        print(f"    Corporate actions NOT refreshed: {actions_error}")
    background_added, background_errors = refresh_background(
        lh, tv_json=tv_path, raw_dir=lh / "raw" / "yahoo", recorded_at=datetime.now(timezone.utc),
        fetch=os.environ.get("EOD_SKIP_TV") != "1")
    print(f"    Background data: {background_added} new rows, errors: {background_errors or 'none'}")

    tv_matched = 0
    coord = UnifiedRefreshCoordinator(enrich / "unified_refresh")

    def _run_step(dates, _ctx):
        global tv_matched
        tv_sess = None
        if tv_path.is_file():
            tv_res = append_tv_eod_bars(lh, tv_path, recorded_at=datetime.now(timezone.utc))
            tv_matched = int(tv_res["matched_rows"])
            tv_sess = str(tv_res["session_date"])
            print(f"    TRADINGVIEW_EOD: session={tv_sess} matched={tv_matched} confidence={tv_res.get('confidence')} created={tv_res['created']}")
            if tv_res.get("skipped_intraday", 0) > 0 and tv_matched == 0:
                return DomainTaskResult(status="FAILED", processed_dates=(), source="tradingview", error=f"INTRADAY_SKIPPED:{tv_sess}")
        snap_loc = build_research_snapshot(lh, knowledge_ts=datetime.now(timezone.utc))
        proc = (tv_sess,) if tv_sess else ((dates[-1].isoformat(),) if dates else ())
        return DomainTaskResult(
            status="OK",
            processed_dates=proc,
            source="tradingview",
            quota_used=1,
            snapshot_id=str(snap_loc["snapshot_id"]),
            snapshot_dir=str(lh / "derived" / str(snap_loc["snapshot_id"])),
        )

    cyc = coord.run_cycle(
        {"prices": _run_step},
        domain_sources={"prices": "tradingview"},
        latest_snapshot_domains=("prices",),
    )
    if cyc.get("domains", {}).get("prices", {}).get("status") != "OK":
        raise RuntimeError(f"Unified refresh prices step failed: {cyc['domains'].get('prices')}")
    lkg_info = coord.recover_last_known_good()["lkg_snapshot"] or {}
    snap = {"snapshot_id": lkg_info.get("snapshot_id", ""), "row_counts": cyc.get("domains", {}).get("prices", {})}
    brief = LAKE.home_daily_brief(pathlib.Path(os.environ["EOD_APP_HOME"]), enrichment_home=enrich)
    dt = time.perf_counter() - t0
    print(f"    Snapshot {snap['snapshot_id']} ready in {dt:.2f}s ({snap['row_counts']})")
    print(f"    Live regime ({brief.as_of_date}): {brief.regime_note} | dist={brief.regime_bm_sma_dist_pct}% | brief={brief.file_path}")

    log_path = project_root / "aer" / "data" / "eod_refresh.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    ts_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log_line = f"{ts_utc} | full_bars={need_full_bars} | tv_rows={n_rows} | tv_eod={tv_matched} | snapshot={snap['snapshot_id']} | regime={brief.regime_bm_sma_dist_pct}% | elapsed={dt:.2f}s\n"
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(log_line)

    summary_path = project_root / "aer" / "data" / "eod_last_summary.json"
    summary_path.write_text(json.dumps({
        "as_of_date": brief.as_of_date,
        "regime_note": brief.regime_note,
        "dist_pct": brief.regime_bm_sma_dist_pct,
        "risk_alerts_count": len(brief.risk_alerts),
        "first_alert": brief.risk_alerts[0] if brief.risk_alerts else None,
        "elapsed_s": round(dt, 2),
    }, indent=2), encoding="utf-8")

    if os.environ.get("EOD_NO_PUSH") != "1":
        push_res = dispatch_daily_brief_notifications(brief)
        print(f"    Push notifications: telegram={push_res['telegram']['status']}, email={push_res['email']['status']}")
    if actions_error or background_errors:
        sys.exit(f"Not refreshed: {'; '.join([*([f'corporate actions: {actions_error}'] if actions_error else []), *background_errors])}")
'@

$env:EOD_PROJECT_ROOT = $ProjectRoot
$env:EOD_APP_HOME = $AppHome
$env:EOD_LAKEHOUSE_HOME = $LakehouseHome
$env:EOD_COLLECTOR_ROOT = $CollectorRoot
$env:EOD_EODHD_ROOT = $EodhdRoot
$env:EOD_EXPANSION_ROOT = $ExpansionRoot
$env:EOD_ENRICHMENT_HOME = $EnrichmentHome
$env:EOD_SKIP_TV = $(if ($SkipTv) { "1" } else { "0" })
$env:EOD_SKIP_SNAPSHOT = $(if ($SkipSnapshot) { "1" } else { "0" })
$env:EOD_FORCE_FULL_BARS = $(if ($ForceFullBars) { "1" } else { "0" })
$env:EOD_NO_PUSH = $(if ($NoPush) { "1" } else { "0" })

$pyCode | & $PythonExe -u -
if ($LASTEXITCODE -ne 0) {
    $code = $LASTEXITCODE
    Send-Failure "The refresh ended with code $code. The app may be showing older data."
    exit $code
}

if (-not $NoNotify) {
    $sumFile = Join-Path $ProjectRoot "aer\data\eod_last_summary.json"
    if (Test-Path -LiteralPath $sumFile) {
        try {
            $sum = Get-Content -LiteralPath $sumFile -Raw | ConvertFrom-Json
            $title = "EGX Quant Lab EOD ($($sum.as_of_date))"
            $alertTxt = if ($sum.risk_alerts_count -gt 0) { "$($sum.risk_alerts_count) risk alert(s): $($sum.first_alert)" } else { "0 held risk alerts" }
            if ($syncFailed) { $alertTxt = "News/quote sync incomplete. $alertTxt" }
            $msg = "$($sum.regime_note) (SMA $($sum.dist_pct)%)`n$alertTxt ($($sum.elapsed_s)s)"
            Send-Toast $title $msg ($sum.risk_alerts_count -gt 0)
        } catch {
            Write-Warning "The summary could not be shown: $_"
        }
    }
}
if ($syncFailed) {               # the refresh ran, but the task must not look fully successful
    Send-Failure "The news and quote sync failed. Prices were refreshed."
    exit 1
}
