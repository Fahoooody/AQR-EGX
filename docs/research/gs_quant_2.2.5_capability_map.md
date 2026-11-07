# GS Quant 2.2.5 — capability map, transaction-cost review, and backtest exclusion

Date: 2026-11-07 · Task: T-055 · Package: `gs-quant==2.2.5` (PyPI, uploaded 2026-11-06T18:02:27Z) ·
Upstream: https://github.com/goldmansachs/gs-quant · Licence: Apache-2.0 (sdist ships LICENSE and NOTICE,
"gs-quant, Copyright 2018 Goldman Sachs"; no trademark grant — "Goldman Sachs"/"Marquee" names are not licensed
for endorsement). Python requirement: >=3.10 (the lab runs 3.12).

Evidence basis: PyPI JSON metadata, the 2.2.5 sdist source, and the upstream GitHub files/issue cited below.
This document is a software capability review, not investment validation.

## 1. Capability map (three groups)

### A. Offline now — pure functions on locally supplied series, no credentials, no network at import or call

`gs_quant.timeseries` (modules `econometrics.py`, `statistics.py`, `analysis.py`, `technicals.py`, `datetime.py`):

| Function | Signature (2.2.5) | Convention to preserve |
|---|---|---|
| `returns` | `returns(series, obs=1, type=Returns.SIMPLE)` | `X_t / X_{t-obs} − 1`; `Returns.SIMPLE / LOGARITHMIC / ABSOLUTE`; `obs` may be an int lag or a date offset ('1d','1w','1m') |
| `volatility` | `volatility(x, w=Window(None,0), returns_type=Returns.SIMPLE, annualization_factor=None, assume_zero_mean=False)` | realized vol: sample std (N−1) × sqrt(annualization) × **100** (percent). `returns_type=None` means x already holds returns. Auto annualization from index spacing (252 daily) **raises on irregular spacing** — the lab passes 252 explicitly for EGX holiday gaps |
| `max_drawdown` | `max_drawdown(x, w=Window(None,0))` | rolling peak-to-trough drawdown as a **negative ratio** (20% drawdown → −0.2); default window = whole series |
| rolling statistics | `mean(x, w)`, `std(x, w)`, `var`, `zscores(x, w)`, `median`, `min_`, `max_`, `sum_`, `product`, `percentile(s)`, `winsorize`, `exponential_std` | `w` = `Window(size, ramp_up)`; int n → Window(n, n) (ramp-up suppressed); default full series |
| also offline | `sharpe_ratio`, `beta`, `correlation`, `prices`, `annualize`, `lag`, `diff`, moving averages, Bollinger, RSI, MACD, date math | same pure-function contract |

`realized_volatility()` in `measures.py` is **not** in this group: it is a `@plot_measure` that fetches spot through
`GsDataApi` (credentials) and internally calls the offline `volatility()`. The lab calls `volatility()` directly.

Import safety: `import gs_quant.timeseries` imports API client classes but opens no session and makes no network
call; `GsSession` is resolved lazily only when a credential-gated function is called.

### B. Needs an AQR adapter (or GS objects we do not construct)

- Anything taking `Asset` / `Currency` / `PositionedEntity` / security-master objects (`measures*.py`, portfolio
  functions, `tca.covariance`): these are Marquee-backed identifiers, not locally constructible in a supported way.
  An adapter would have to map AQR `SecurityVersion` identity to GS assets — not attempted; AQR identity rules
  (dated SecurityVersion, aliases, quarantine) stay authoritative.
- `gs_quant.backtests` local engines (`GenericDataSource`, `PredefinedAssetEngine`, strategies, transaction models)
  technically run offline on local series, but are **excluded from this slice** — see §3.
- Risk/pricing interfaces (`gs_quant.risk`) need GS risk models even when the call shape looks local.

### C. Needs Goldman credentials / Marquee data entitlements (out of scope for the lab)

- `GsSession` (`session.py`) and every `gs_quant.api.gs.*` client: data (`GsDataApi`, `Dataset`), asset services,
  security master, risk models, portfolios, server-side backtests (`StrategySystematic` → `GsBacktestXassetApi`),
  hedges/optimizer.
- All `@plot_measure` / `@requires_session` functions, including `realized_volatility(asset, ...)`.
- Licensed risk-model data (e.g. Barra/Axioma bid-ask via `RiskModel.get_bid_ask_spread()`).
The lab never holds broker or vendor credentials (WORKER_RULES 1); nothing in group C is wired.

## 2. Transaction-cost components — review for the separate Engine Settings work

Findings (2.2.5 source):

1. **There is no data-driven TCA estimator.** `gs_quant/timeseries/tca.py` contains exactly one function,
   `covariance(asset, asset_2, ...)`, an intraday covariance measure from the `QES_INTRADAY_COVARIANCE` dataset —
   Marquee entitlement required, and not a cost model.
2. **Local backtest cost models are user-parameterized placeholders** (`backtests/backtest_objects.py`):
   `ConstantTransactionModel(cost=0)`, `ScaledTransactionModel(scaling_type='notional_amount', scaling_level=1e-4)`,
   `AggregateTransactionModel` (SUM/MAX/MIN), `TransactionCostEntry`. Scaling on a string instrument property is
   offline; scaling on a `RiskMeasure` needs pricing/credentials. No built-in bid/ask, market-impact, fee or borrow
   estimation from data — the caller supplies every number.
3. **Server-side TCA config** (`api/gs/backtests_xasset/.../backtest_datatypes.py`): `FixedCostModel`,
   `ScaledCostModel` (Quantity/Notional/Delta/Vega), `AggregateCostModel`, `TradingCosts(entry, exit)`,
   `TransactionCostConfig` — payloads for the Marquee backtesting service (credentials).
4. Bid/ask spreads: `RiskModel.get_bid_ask_spread()` needs licensed risk-model data. Borrow costs appear only as
   `borrowCostBps` fields in GS hedge/optimizer APIs.

**Conclusion for Engine Settings:** GS Quant offers composition plumbing (constant + scaled + aggregate), not
Egyptian cost evidence. AQR's rules stay authoritative: applied fees, borrow rules and EGX execution policy remain
under `MarketRuleVersion` with primary-source evidence and the existing `quant/costs.py` / `execution/fees.py`
contracts (WORKER_RULES 6: unknown rules block; no invented EGX numbers). The only transferable idea is the
constant/scaled/aggregate composition shape, which AQR's cost assumptions already cover. No GS cost component is
adopted in this slice.

## 3. GitHub issue #375 — why the local backtest path is excluded

https://github.com/goldmansachs/gs-quant/issues/375 (open, filed 2026-08-22, reported on 2.1.4):
`GenericDataSource.get_data()` appends a NaN row for a missing date and then calls `self.data_set.sort_index()`
**without assigning the result** on the non-DatetimeIndex branch, so `ffill()`/`interpolate()` fills the missing
date with the **last value of the whole series** — a look-ahead: exchange holidays mark-to-market and fill orders
at end-of-sample prices. It also mutates the caller's Series in place. Confirmed still present in 2.2.5
(`gs_quant/backtests/data_sources.py`, bare `sort_index()` at line 148 of that file).

This violates AQR causality rules (WORKER_RULES 5) in exactly the way the lab's panel contract forbids (missing
sessions are never filled). The entire `gs_quant.backtests` path stays out of the first slice. If it is ever
considered: upstream fix or a `pd.DatetimeIndex` + copy workaround, plus an independent causality review, would be
prerequisites.

## 4. What the first slice wires (T-055)

`src/egxlab/quant/gsquant.py` — engine `gsquant`, group A functions only:
`returns` (simple/log, obs=1), `volatility` (returns_type=None, explicit annualization_factor=252),
`max_drawdown` (full series), rolling `mean`/`std`/`zscores` on the panel's admitted, withheld-masked returns.
Inputs come exclusively from `ResearchPanel` (the existing admission/PIT contract); outputs keep GS units and
signs; provider + `gs_quant.__version__` are recorded in the summary, a `provider` artifact, and the
`implementation()` library versions. Optional extra: `gsquant = ["gs-quant==2.2.5"]`; absent package → the engine
is declared but visibly unavailable with an install hint, and the rest of the lab is unaffected.

Core dependencies of gs-quant (unconditional, 24): aenum, backoff, cachetools, certifi, dataclasses_json,
deprecation, inflection, lmfit, more_itertools, msgpack, nest-asyncio, numpy, opentelemetry-api/sdk, pandas,
pydash<7, python-dateutil, requests, httpx>=0.28.1, scipy, statsmodels>=0.14.5, pyyaml, tqdm, websockets.
The lab already pins compatible numpy/pandas/scipy/statsmodels/httpx versions (quant extra); the rest are additive
in uv.lock under the optional extra.