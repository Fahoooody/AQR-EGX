param(
    [string]$ProjectRoot = "C:\Users\mofah\Desktop\AQR-EGX",
    [string]$LakehouseHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\lakehouse_v2",
    [string]$CollectorRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1",
    [string]$EodhdRoot = "C:\Users\mofah\AppData\Local\AQR Lab\research\EODHD",
    [string]$ExpansionRoot = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_expansion",
    [string]$EnrichmentHome = "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\enrichment_v1",
    [string]$PythonExe = "C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe",
    [switch]$SkipAer,
    [switch]$SkipTv,
    [switch]$SkipSnapshot
)
# Daily EOD research refresh pipeline (RESEARCH_ONLY):
#   1. Sync AER quotes, Mubasher news, and EGX bulletins/dividends into aer/data/aer.duckdb
#   2. Refresh TradingView Egypt scanner + BS/CF fields & append full-universe TRADINGVIEW_EOD bars to lakehouse_v2
#   3. Rebuild lakehouse_v2 collector/EODHD bars (append-only) + materialize fresh research snapshot + Daily Action Brief
$ErrorActionPreference = "Stop"

if (-not $SkipAer) {
    $aerDir = Join-Path $ProjectRoot "aer"
    $aerPy = Join-Path $aerDir ".venv\Scripts\python.exe"
    if ((Test-Path -LiteralPath $aerPy) -and (Test-Path -LiteralPath (Join-Path $aerDir "pipeline\sync.py"))) {
        Write-Host "[1/3] Running AER live sync..."
        Push-Location $aerDir
        try {
            & $aerPy -m pipeline.sync
            if ($LASTEXITCODE -ne 0) { Write-Warning "AER sync exited with code $LASTEXITCODE; continuing." }
        } finally {
            Pop-Location
        }
    } else {
        Write-Host "[1/3] Skipping AER sync (aer\.venv not found)."
    }
}

$pyCode = @'
import os, pathlib, sys, time
from datetime import datetime, timezone

project_root = pathlib.Path(os.environ["EOD_PROJECT_ROOT"])
sys.path.insert(0, str(project_root / "src"))

from egxlab.lakehouse.build import build_bars
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from egxlab.lakehouse.sources.bars_tv import append_tv_eod_bars, refresh_tradingview_json
from egxlab.api import lakehouse_view as LAKE

lh = pathlib.Path(os.environ["EOD_LAKEHOUSE_HOME"])
enrich = pathlib.Path(os.environ["EOD_ENRICHMENT_HOME"])
os.environ["EGXLAB_LAKEHOUSE"] = str(lh)

tv_path = enrich / "tradingview_egypt_fundamentals.json"
if os.environ.get("EOD_SKIP_TV") != "1":
    print("[2/3] Refreshing TradingView Egypt fundamentals + full-universe EOD closes...")
    tv_path, n_rows, fetched = refresh_tradingview_json(enrich)
    print(f"    TV refreshed: {n_rows} rows (fetched_at={fetched})")

if os.environ.get("EOD_SKIP_SNAPSHOT") != "1":
    t0 = time.perf_counter()
    print("[3/3] Rebuilding lakehouse_v2 bars, TV EOD batch & research snapshot...")
    eodhd = pathlib.Path(os.environ["EOD_EODHD_ROOT"])
    build_bars(
        lh,
        collector_root=pathlib.Path(os.environ["EOD_COLLECTOR_ROOT"]),
        eodhd_root=eodhd if eodhd.exists() else None,
        expansion_root=pathlib.Path(os.environ["EOD_EXPANSION_ROOT"]),
        recorded_at=datetime.now(timezone.utc),
    )
    if tv_path.is_file():
        tv_res = append_tv_eod_bars(lh, tv_path, recorded_at=datetime.now(timezone.utc))
        print(f"    TRADINGVIEW_EOD: session={tv_res['session_date']} matched={tv_res['matched_rows']} created={tv_res['created']}")
    snap = build_research_snapshot(lh, knowledge_ts=datetime.now(timezone.utc))
    brief = LAKE.generate_daily_brief(enrichment_home=enrich)
    dt = time.perf_counter() - t0
    print(f"    Snapshot {snap['snapshot_id']} ready in {dt:.2f}s ({snap['row_counts']})")
    print(f"    Live regime ({brief.as_of_date}): {brief.regime_note} | dist={brief.regime_bm_sma_dist_pct}% | brief={brief.file_path}")
'@

$env:EOD_PROJECT_ROOT = $ProjectRoot
$env:EOD_LAKEHOUSE_HOME = $LakehouseHome
$env:EOD_COLLECTOR_ROOT = $CollectorRoot
$env:EOD_EODHD_ROOT = $EodhdRoot
$env:EOD_EXPANSION_ROOT = $ExpansionRoot
$env:EOD_ENRICHMENT_HOME = $EnrichmentHome
$env:EOD_SKIP_TV = $(if ($SkipTv) { "1" } else { "0" })
$env:EOD_SKIP_SNAPSHOT = $(if ($SkipSnapshot) { "1" } else { "0" })

$pyCode | & $PythonExe -u -
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
