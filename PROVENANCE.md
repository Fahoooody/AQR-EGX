# Provenance register: admitted third-party code and models

| Component | Upstream | Revision / version | Licence | What is used | Local changes | Acceptance tests |
|---|---|---|---|---|---|---|
| Vibe-Trading factor operators | https://github.com/HKUDS/Vibe-Trading | `251b094320c1f97d1486626d3618113526914d4c` | MIT (+ bundled notices kept) | `agent/src/factors/base.py` operators, `factor_analysis_core.py` (not yet called) | 1 import line in `base.py` (see `third_party/vibe_trading/PROVENANCE.md`) | `tests/unit/test_features_*`, `tests/invariants/test_causal_features_sentinel.py` |
| Python libraries | PyPI | exact versions in `uv.lock` | per package | pydantic, pandas, numpy, pyarrow, duckdb, scipy, statsmodels, arch, lightgbm, cvxpy, streamlit, plotly, trafilatura, PyMuPDF, feedparser, rapidfuzz, httpx | none | full test suite |
| PyMuPDF | PyPI `pymupdf` | `uv.lock` | **AGPL-3.0** (or commercial) | PDF text extraction | none | `tests/unit/test_extract_docs.py` |
| anthropic SDK (optional `ai` extra) | PyPI | `uv.lock` (1.11.0) | MIT | owner-enabled AI roles only | none | mock-provider tests (no live calls made) |

**Evaluated, not admitted.** Qlib 0.9.7 failed 7 of 15 accounting scenarios without core overrides (DR-005), so it is research
reference only. A full Vibe-Trading fork was rejected in favour of selective reuse (DR-002). Kronos, Chronos-2, TimesFM and
LightGBM forecasters have no weights downloaded and were not benchmarked; LightGBM is installed but not used yet.

**Licence notes.** PyMuPDF is AGPL-3.0. That is fine for private local use. If this software is ever distributed or offered
as a network service, replace it or obtain a commercial licence. The vendored Qlib-158 notices are kept, although no
Qlib-derived module is vendored.
