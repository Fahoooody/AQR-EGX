# Provenance register: admitted third-party code and models

| Component | Upstream | Revision / version | Licence | What is used | Local changes | Acceptance tests |
|---|---|---|---|---|---|---|
| Vibe-Trading factor operators | https://github.com/HKUDS/Vibe-Trading | `251b094320c1f97d1486626d3618113526914d4c` | MIT (+ bundled notices kept) | `agent/src/factors/base.py` operators, `factor_analysis_core.py` (not yet called) | 1 import line in `base.py` (see `third_party/vibe_trading/PROVENANCE.md`) | `tests/unit/test_features_*`, `tests/invariants/test_causal_features_sentinel.py` |
| Python libraries | PyPI | exact versions in `uv.lock` | per package | pydantic, pandas, numpy, pyarrow, duckdb, scipy, statsmodels, arch, lightgbm, cvxpy, streamlit, plotly, trafilatura, PyMuPDF, feedparser, rapidfuzz, httpx | none | full test suite |
| PyMuPDF | PyPI `pymupdf` | `uv.lock` | **AGPL-3.0** (or commercial) | PDF text extraction | none | `tests/unit/test_extract_docs.py` |
| anthropic SDK (optional `ai` extra) | PyPI | `uv.lock` (1.11.0) | MIT | owner-enabled AI roles only | none | mock-provider tests (no live calls made) |
| GS Quant (optional `gsquant` extra) | PyPI `gs-quant` / https://github.com/goldmansachs/gs-quant | `gs-quant==2.2.5` (public release 2026-11-06, in `uv.lock`) | Apache-2.0 | offline `gs_quant.timeseries` only (returns, volatility, max_drawdown, mean/std/zscores) via the `gsquant` engine; no credentials, no network, no `gs_quant.backtests` (upstream #375) | none | `tests/unit/test_quant_gsquant.py` |

**Evaluated, not admitted.** Qlib 0.9.7 failed 7 of 15 accounting scenarios without core overrides (DR-005), so it is research
reference only. A full Vibe-Trading fork was rejected in favour of selective reuse (DR-002). Kronos, Chronos-2, TimesFM and
LightGBM forecasters have no weights downloaded and were not benchmarked; LightGBM is installed but not used yet.

**Licence notes.** PyMuPDF is AGPL-3.0. That is fine for private local use. If this software is ever distributed or offered
as a network service, replace it or obtain a commercial licence. The vendored Qlib-158 notices are kept, although no
Qlib-derived module is vendored.

## Data sources staged as RESEARCH_ONLY (milestone 3; not redistributed; mirror is git-ignored)

| Source | Origin in the owner's package | Licence / terms | Integrity | Status |
|---|---|---|---|---|
| EGX public beta API (`beta.egx.com.eg/api/bff/egx/market-watch`, `price-volume-points`) | Owner's capture 2026-10-05T13:27Z | Terms not reviewed; no permitted-use record | Raw history JSONs re-hashed (3/3 OK); 5 quote pages not mirrored | RESEARCH_ONLY |
| Yahoo chart API (`COMI.CA`, `CCAP.CA`, `HRHO.CA`) | Owner's capture 2026-10-05T13:40Z | Yahoo terms; personal research only | JSON sha256 matches the owner's probe (3/3) | RESEARCH_ONLY |
| Kaggle `mahmoudalrefaey/egx-egyptian-stocks-2021-2026` | zip, publisher update 2026-02-05 | CC0 | zip sha256 `8ca158b0…` matches probe | RESEARCH_ONLY |
| Kaggle `noureldinomran/egyptian-stock-exchange-egx30` | zip, publisher update 2023-08-10 | CC0 | zip sha256 `da53466b…` matches probe | RESEARCH_ONLY |
| Kaggle `theahmedrmdan/latest-egx-ipos-ohlcv-data` | zip, publisher update 2026-04-05 | Apache-2.0 | zip sha256 `1e9f1c39…` matches probe | RESEARCH_ONLY |

The Kaggle archives are read in memory with `zipfile`; nothing inside is extracted or executed. Committed test fixtures
(`tests/fixtures/pilot/`) are a few-row excerpts, documented in their README. Per-file hashes of the mirror are in
`docs/evidence/pilot_mirror_manifest.json`.
