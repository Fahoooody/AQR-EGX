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
#   2. Refresh TradingView Egypt scanner + balance-sheet/cash-flow metrics into enrichment_v1/tradingview_egypt_fundamentals.json
#   3. Rebuild lakehouse_v2 bars (idempotent append-only) + materialize fresh research snapshot
#   4. Print snapshot summary and live 10M SMA regime signal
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
import hashlib, json, os, pathlib, sys, time, urllib.request
from datetime import datetime, timezone

project_root = pathlib.Path(os.environ["EOD_PROJECT_ROOT"])
sys.path.insert(0, str(project_root / "src"))

if os.environ.get("EOD_SKIP_TV") != "1":
    print("[2/3] Refreshing TradingView Egypt fundamentals + BS/CF fields...")
    tv_path = pathlib.Path(os.environ["EOD_ENRICHMENT_HOME"]) / "tradingview_egypt_fundamentals.json"
    tv_cols = [
        "description", "close", "change", "volume", "market_cap_basic",
        "dividend_yield_recent", "dividends_per_share_fq", "dps_annual_fy",
        "earnings_release_date", "earnings_release_next_date",
        "price_earnings_ttm", "price_book_fq", "return_on_equity",
        "total_shares_outstanding_fundamental", "sector", "industry",
        "total_debt", "cash_n_short_term_invest_fq", "total_assets",
        "total_current_assets", "total_revenue", "net_income_fy",
        "cash_f_operating_activities_ttm", "gross_profit_fy",
        "debt_to_equity", "current_ratio",
    ]
    def _iso_epoch(v):
        if v is None:
            return None
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d")
        return str(v)

    payload = json.dumps({"columns": tv_cols, "range": [0, 500], "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}}).encode("utf-8")
    req = urllib.request.Request(
        "https://scanner.tradingview.com/egypt/scan",
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw_bytes = resp.read()
    tv_raw = json.loads(raw_bytes.decode("utf-8"))
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    for item in tv_raw.get("data", []):
        tv_sym = str(item.get("s") or "")
        vals = dict(zip(tv_cols, item.get("d") or []))
        sym = tv_sym.split(":", 1)[-1].upper()
        rows.append({
            "source": "TRADINGVIEW_SCANNER",
            "tv_symbol": tv_sym,
            "symbol": sym,
            "description": vals.get("description"),
            "close": vals.get("close"),
            "change_pct": vals.get("change"),
            "volume": vals.get("volume"),
            "market_cap_basic": vals.get("market_cap_basic"),
            "dividend_yield_recent": vals.get("dividend_yield_recent"),
            "dividends_per_share_fq": vals.get("dividends_per_share_fq"),
            "dps_annual_fy": vals.get("dps_annual_fy"),
            "earnings_release_date": _iso_epoch(vals.get("earnings_release_date")),
            "earnings_release_next_date": _iso_epoch(vals.get("earnings_release_next_date")),
            "price_earnings_ttm": vals.get("price_earnings_ttm"),
            "price_book_fq": vals.get("price_book_fq"),
            "return_on_equity": vals.get("return_on_equity"),
            "shares_outstanding": vals.get("total_shares_outstanding_fundamental"),
            "sector": vals.get("sector"),
            "industry": vals.get("industry"),
            "admission": "RESEARCH_ONLY",
            "total_debt": vals.get("total_debt"),
            "cash_n_short_term_invest_fq": vals.get("cash_n_short_term_invest_fq"),
            "total_assets": vals.get("total_assets"),
            "total_current_assets": vals.get("total_current_assets"),
            "total_revenue": vals.get("total_revenue"),
            "net_income_fy": vals.get("net_income_fy"),
            "cash_f_operating_activities_ttm": vals.get("cash_f_operating_activities_ttm"),
            "gross_profit_fy": vals.get("gross_profit_fy"),
            "debt_to_equity": vals.get("debt_to_equity"),
            "current_ratio": vals.get("current_ratio"),
        })
    doc = {
        "source": "TRADINGVIEW_SCANNER",
        "url": "https://scanner.tradingview.com/egypt/scan",
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "fetched_at_utc": now_iso,
        "raw_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "total_reported": tv_raw.get("totalCount", len(rows)),
        "row_count": len(rows),
        "rows": rows,
    }
    tv_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tv_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, tv_path)
    print(f"    TV refreshed: {len(rows)} rows (fetched_at={now_iso})")

if os.environ.get("EOD_SKIP_SNAPSHOT") != "1":
    t0 = time.perf_counter()
    from egxlab.lakehouse.build import build_bars
    from egxlab.lakehouse.research_snapshot import build_research_snapshot
    from egxlab.api import lakehouse_view as LAKE

    lh = pathlib.Path(os.environ["EOD_LAKEHOUSE_HOME"])
    os.environ["EGXLAB_LAKEHOUSE"] = str(lh)
    print("[3/3] Rebuilding lakehouse_v2 bars & snapshot...")
    eodhd = pathlib.Path(os.environ["EOD_EODHD_ROOT"])
    bb = build_bars(
        lh,
        collector_root=pathlib.Path(os.environ["EOD_COLLECTOR_ROOT"]),
        eodhd_root=eodhd if eodhd.exists() else None,
        expansion_root=pathlib.Path(os.environ["EOD_EXPANSION_ROOT"]),
        recorded_at=datetime.now(timezone.utc),
    )
    snap = build_research_snapshot(lh, knowledge_ts=datetime.now(timezone.utc))
    dt = time.perf_counter() - t0
    print(f"    Snapshot {snap['snapshot_id']} ready in {dt:.2f}s ({snap['row_counts']})")
    scan = LAKE.alpha_scanner(enrichment_home=pathlib.Path(os.environ["EOD_ENRICHMENT_HOME"]))
    print(f"    Live regime ({scan.as_of_date}): {scan.regime_note} | dist={scan.regime_bm_sma_dist_pct}% | breadth={scan.regime_breadth_126_pct}%")
'@

$env:EOD_PROJECT_ROOT = $ProjectRoot
$env:EOD_LAKEHOUSE_HOME = $LakehouseHome
$env:EOD_COLLECTOR_ROOT = $CollectorRoot
$env:EOD_EODHD_ROOT = $EodhdRoot
$env:EOD_EXPANSION_ROOT = $ExpansionRoot
$env:EOD_ENRICHMENT_HOME = $EnrichmentHome
$env:EOD_SKIP_TV = $(if ($SkipTv) { "1" } else { "0" })
$env:EOD_SKIP_SNAPSHOT = $(if ($SkipSnapshot) { "1" } else { "0" })

& $PythonExe -c $pyCode
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
