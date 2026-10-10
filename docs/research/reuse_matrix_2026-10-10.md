# Reuse matrix: London Strategic Edge, TradingAgents and Backtrader (10 October 2026)

What the owner's handoff (9 October 2026) offered, what was checked, and what this repository did with each part.
Decision record for the one pilot built from it: `docs/decisions/DR-010-ml-workbench-pilot.md`. Licences:
`docs/REUSE_AND_LICENCES.md`.

## Evidence boundary

- **Handoff.** `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\lse_reuse_handoff_20261009\`: `REUSE_PLAN.md`,
  `SOURCE_REVIEW_NOTES.md`, `TAURIC_AND_BACKTRADER.md`, `EGYPT_MACRO_ACQUISITION.md`. Source-based and read-only. Nothing
  upstream was installed or run, and no authenticated data was downloaded.
- **Snapshots.**
  - LSE: `...\lse_assessment_20261009\source\`. 23 files; all 23 SHA-256 values match `source_manifest.json` (checked by
    the lead).
  - TradingAgents and Backtrader: `...\lse_reuse_handoff_20261009\additional_sources\`. 20 files; all 20 hashes match
    (checked by the lead).
- **Revisions.**
  - `lse-terminal` `62c48a5ce6de37a1c115d6270dfd0eee75166d8b` (MIT).
  - `lse-data` `564c63dd99e3b447777cb396314ec6c4342f82ff`.
  - `brue` `a846522fe8af0e11ee7739ef8b6b8a4c0f7922cb` (README only).
  - `TradingAgents` `1394a3f72aa4393e1a98f51b382434c4b4c2d972` (Apache-2.0).
  - `backtrader` `b853d7c90b6721476eb5a5ea3135224e33db1f14` (GPLv3-or-later).
- **Status words used in the table.**
  - `inspected: lead`: the lead read that line in the snapshot and checked the statement.
  - `inspected: handoff notes`: the statement comes from the handoff only. It was not re-read, except that route line
    numbers for `lse_terminal/engine/server.py` were listed from the snapshot by the documentation worker. The behaviour
    behind the routes was not read.
  - `adapted and tested here`: reimplemented in this repository and covered by tests (not copied).
  - `not inspected`: no source was read.
- **What a passing check means.** A matching hash proves the local copy equals the recorded one. It does not show that the
  upstream code is correct, secure or useful. The model inventory in the handoff checks that files exist, not that they run.
  Nothing here is investment validation (NOT VALIDATED).

## Matrix

Revisions in the "Source" column are shortened: `lse@62c48a5` = `lse-terminal`, `data@564c63d` = `lse-data`,
`TA@1394a3f` = TradingAgents, `BT@b853d7c` = Backtrader.

| Area | Source (path:line@revision) | Dependencies and data needs | Status | Decision |
|---|---|---|---|---|
| Dataset preparation | `lse@62c48a5` `lse_terminal/ml/blueprint.py` (`build_dataset` at :70; manifest written with `write_text` at :63) | Local "MY DATA" imports; named outputs can overwrite (handoff) | inspected: handoff notes (the :63 and :70 lines were only listed by the documentation worker) | **Adapt** (reimplemented as `ml-dataset/1`). The idea of a named, versioned dataset is kept. Our id hashes content, artifacts are write-once and the source is our own DEMO bars. |
| Jobs and job lifecycle | `lse@62c48a5` `lse_terminal/ml/runner.py:191,234` (`subprocess.Popen`), `:246` (timeout timer), `:314-326` (`_timeout_kill`, `cancel`: `proc.kill()`) | A child Python process per job | inspected: lead | **Reject** the process model. Killing one process is not a process-tree kill and not a sandbox. We run no child process and offer no cancellation (DR-010). The attempt/result idea is kept as `MLRunAttempt` / `MLRunResult` records. |
| Model scripts and catalogue | `lse@62c48a5` `lse_terminal/ml/catalog.py:258-262` (key `random_forest`); `lse_terminal/ml/scripts/classification/random_forest_classifier.py:87-90,109,166` | scikit-learn; fetches data by dataset name | inspected: lead; `adapted and tested here` for the Random Forest and a base-rate baseline | **Adapt, two models only.** The catalogue idea (id, kind, bounded parameters) is reimplemented as `ml-models/1`. The other catalogue entries (21 in total per the handoff, referenced scripts present, none run) are **deferred**: each needs its own timing and evaluation review. |
| Random Forest labelling and split | same script: `:88-89` builds `(future_close > close).astype(int)` before `:89` `dropna`; `:109` one `train_test_split(shuffle=False)`; `:166` reports OOB score | none beyond scikit-learn | inspected: lead | **Corrected in our version.** There, the last `horizon` rows get `shift(-h)` = NaN, and `NaN > close` is false, so they become down labels (`:88-89`). Ours marks them `UNLABELLED_TAIL`, never a class. One split with no purge (`:109`) became explicit folds that train only on labels known at the cutoff. OOB (`:166`) is a diagnostic only. |
| Results panels | `lse@62c48a5` `frontend/src/pages/ModelLab.tsx`, `QuantModels.tsx` | React 18, Vite 5, extra chart and 3D packages (`frontend/package.json`) | inspected: handoff notes | **Defer.** The pilot's browser panel is our own code on our React 19 / Vite 8 stack, not a port. Port a component only if a measured gap appears. |
| Correlation, PCA, GARCH, risk fits | `lse@62c48a5` `lse_terminal/engine/quant_fit.py` (`fit_garch:386`, `fit_hmm2:474`, `fit_var:857` as listed); `lse_terminal/ml/scripts/risk_analysis/garch_volatility.py`; ours: `research/regimes.py` | numpy/scipy; assumes its own bar clock and no fitting cutoff | inspected: handoff notes | **Defer, then adapt.** Needs EGX session calendars, missing-observation handling and a fitting cutoff first. In-sample fitted diagnostics must be labelled as such. Next-step 2 in DR-010. |
| Monte Carlo on closed trades | `lse@62c48a5` `lse_terminal/backtest/research.py:81` (`monte_carlo`: bootstrap of closed-trade P&L) | A trade list from LSE's backtester | inspected: handoff notes (the function head and docstring at :81 were read by the documentation worker) | **Reject for portfolio risk.** Independent resampling of closed-trade profit ignores dependence, cash and liquidity. If ever shown, keep the label "closed-trade resample". |
| Portfolio frontier | named in `REUSE_PLAN.md` (sampled long-only portfolios) | covariance estimate | inspected: handoff notes | **Defer.** Label as portfolio exploration, never as an optimal allocation. |
| Macro API (`lse-data`) | `data@564c63d` `lse/vault.py` (`economics()` defaults to `limit=5000`, per handoff); LSE local routes `server.py:1138` (`/api/macro/catalog`), `:1152` (`/api/macro/series`) | Free key, ten downloads per hour, up to one million rows each (advertised; untested); remote service | inspected: handoff notes | **Reject a duplicate collector in this app.** Antigravity owns Egyptian macro acquisition. Consume only a reviewed export under `docs/research/macro_import_contract.md` (documented, not implemented). |
| Screeners | `lse@62c48a5` `server.py:723` (`/api/screener`); hosted page describes US equities (handoff) | Remote data in LSE; for us, eligible EGX fields with timestamps | inspected: handoff notes | **Defer.** Reuse filter and table patterns only with our own eligible fields. |
| Calendar | `lse@62c48a5` `server.py:1084` (`/api/economic-calendar`) | Remote calendar source | inspected: handoff notes | **Defer.** Historic availability of events must be established before any test. |
| News and keyword sentiment | `lse@62c48a5` `lse_terminal/ml/scripts/sentiment/sentiment_analyzer.py` (`fetch_news:46-91` falls back to labelled synthetic headlines; `score_text:113`; run is flagged `synthetic_news` at `:260`) | Remote news URL; English keyword scoring (handoff) | inspected: handoff notes (the synthetic fallback and its label were seen in the snapshot by the documentation worker) | **Reject for strategy use.** An English keyword lexicon with a synthetic fallback is not an EGX news method. A separate Arabic/English method must be validated first. |
| Shipping | hosted tool only; no source reviewed | Usable history/export not established (handoff) | not inspected | **Defer** until data access and an EGX hypothesis exist. |
| LSE backtester (not Backtrader) | `lse@62c48a5` `lse_terminal/backtest/runner.py:555` (cash and fold-reset semantics, per handoff), `contract.py`, `server.py:1013,1060,1067` (`/api/backtest`, `/montecarlo`, `/walkforward`) | Its own accounting | inspected: handoff notes | **Reject as a ledger.** Our `execution/` replay and `research/continuous.py` stay authoritative (DR-003, DR-009). Presentation ideas may be reused later. |
| Backtrader: indicators | `BT@b853d7c` `backtrader/indicators/` (not in the 20 saved files) | Python package; GPLv3-or-later | not inspected | **Defer.** Candidate for an indicator cross-check. Copyleft: decide the licence consequence before any code enters this repository. |
| Backtrader: analysers | `BT@b853d7c` `backtrader/analyzers/` (not in the saved files) | same | not inspected | **Defer.** Our trial registration and gates stay outside any imported analyser. |
| Backtrader: strategy prototypes | `BT@b853d7c` `backtrader/cerebro.py` (saved) | same | inspected: handoff notes | **Defer.** A signals-only prototype is cheaper than a second broker. |
| Backtrader: reference checks | `docs/research/backtrader_comparison_plan.md` | isolated venv; never the project venv | not run | **Plan written, nothing run.** Agreement would be a cross-check, not proof. |
| Backtrader: broker | `BT@b853d7c` `backtrader/comminfo.py:229-237` (fixed commission = `abs(size) x commission`: scales with size, no order id); `brokers/bbroker.py:228,690-700` (default `filler=None` fills the whole remaining size whatever the volume); `fillers.py` (`FixedSize`, `FixedBarPerc`, `BarPointPerc`); `setup.py:87-93` (classifiers up to Python 3.7) | Python 3.12 compatibility unestablished | inspected: lead | **Reject as authoritative.** EGP 2 once per executed order, T+2 settled cash, lots and a shared participation cap all need adapters. Python 3.12 support is unknown. |
| Broker integration | `brue@a846522` README only; LSE `/api/ai/*`, `/mcp` routes | Account credentials | inspected: lead (brue: README only) | **Reject.** The lab never places orders or holds broker credentials. |
| Code execution | LSE `blueprint.py:267` (`generate_code`: an editable Python blueprint), `server.py:834,925` (`/api/user-indicators` preview and save; the route names point to user code) | A custom-code route (handoff); route behaviour not read | inspected: handoff notes (line numbers listed only) | **Reject.** Our workbench accepts a model id and bounded parameters only: no code, path, script or serialized model (`models.py`). The committed sandbox disables candidate Python on purpose. |
| TradingAgents: analyst selection | `TA@1394a3f` `tradingagents/default_config.py`, `graph/analyst_execution.py`, `graph/trading_graph.py` | pandas>=3.0.6 conflicts with our `pandas>=2.2,<3` (`pyproject.toml:8`) | inspected: handoff notes, not re-read | **Adapt later.** Compare with ours: `agents/roles.py` (`analyse_news`, `analyse_fundamentals`, `propose_hypotheses`). Add a role only if usage and quality are measured against the simpler workflow. |
| TradingAgents: critic and report synthesis | `TA@1394a3f` research/risk discussion graph | model calls | inspected: handoff notes, not re-read | **Defer.** Ours: `critique_experiment`, `write_narrative` (with `numeric_fidelity`), `judge_packet`. Agents explain validated output; they cannot override gates. |
| TradingAgents: model tiers | `TA@1394a3f` `default_config.py` | configured providers | inspected: handoff notes, not re-read | **Defer.** Ours: `agents/providers.py` (budgets, provider errors). Bound calls, tool rounds, retries and output before copying a tier idea. |
| TradingAgents: evidence tools | `TA@1394a3f` `dataflows/vendors/yahoo/{fundamentals,news}.py`, `tests/test_news_lookahead.py` | Yahoo and FRED style fetches | inspected: handoff notes, not re-read | **Reject its tools, keep the idea of point-in-time guards.** Analysts must read a frozen, allowlisted packet: `research/evidence.py`. Historic LLM agent runs also need a contamination qualification. |
| TradingAgents: checkpointing | `TA@1394a3f` `README.md:341-343` (opt-in LangGraph checkpoint resume; text read by the documentation worker) | none | inspected: handoff notes; README text read | **Defer.** Ours: `agents/attempts.py` (attempt journal). |
| TradingAgents: memory | `TA@1394a3f` `memory/log.py`, `memory/settlement.py`, `tests/test_memory_pointintime.py` | file log | inspected: handoff notes, not re-read | **Adapt the context-selection idea only.** Its settlement rewrites pending records, which conflicts with append-only evidence. Ours: `research/memory.py` (hash-chained, versioned). |
| TradingAgents: `backtest.py` | `TA@1394a3f` `tradingagents/backtest.py` | benchmark map has no Egyptian suffix and falls back to SPY (`default_config.py`, per handoff) | inspected: handoff notes, not re-read | **Reject for portfolio results.** It scores independent ticker/date decisions with no cash ledger. Ours: `research/continuous.py` + `execution/`. An EGX benchmark must be explicit; if missing, alpha is unavailable. |

## Whole-terminal adoption or selective integration

**Recommendation: selective integration.** The handoff reached the same view. Reasons that apply to this repository:

1. **Ledger.** We have one Decimal ledger and one replay (DR-003, DR-009), including the owner's `owner-flat-egp2` fee
   and settled-cash rules. LSE's backtester has other quantity, cash-reuse and fold-reset semantics (`runner.py:555`, per
   handoff). Adopting the terminal means either running two ledgers or rebuilding ours inside it.
2. **Recovery and source controls.** Portfolio-entry recovery, append-only evidence, admission gates and ABSTAIN, provider
   budgets and the read-only collector bridge are our controls. The terminal has none of them (not read in full, but
   nothing in the handoff suggests an equivalent).
3. **Owner interface.** Our terminal, layouts, report snapshots and controlled writes are built for the owner's workflow.
4. **Frontend stack.** LSE: React 18 / Vite 5 plus chart, 3D and Radix packages (`frontend/package.json`) and an older
   Lightweight Charts. Ours: React 19, Vite 8, dockview, Lightweight Charts 5. Swapping stacks without evidence adds risk.
5. **Custom-code route.** The terminal runs user and AI-written Python and has shell, broker and AI-agent routes
   (`server.py`). A subprocess is not a sandbox. Our sandbox disables candidate Python on purpose.
6. **Remote-data dependencies.** Much of the terminal fetches hosted data (screener, calendar, news, macro). We have no
   permission to make live market requests unless the owner asks, and every request must be accounted.

Saved development work is real but unmeasured: no time, token or money saving is claimed.

## What this milestone reused

- **No LSE code was copied.** `src/egxlab/research/ml/models.py` records this in its docstring: the catalogue shape
  (model id, kind, bounded parameters) follows the idea of `ml/catalog.py` (MIT, 62c48a5); nothing was copied.
- **Reimplemented from scratch:** the dataset, the models catalogue, the fold planning and the metrics, using scikit-learn
  and our own contracts. The corrected Random Forest labelling (tail rows never become down labels) and the
  label-known-at-cutoff training rule are our own code, written against the defects at `random_forest_classifier.py:88-89`
  and `:109`.
- **Nothing from TradingAgents or Backtrader** was installed, run or copied. The Backtrader plan is a document only.
- **New third-party packages:** scikit-learn and three small dependencies, all BSD-3-Clause (see
  `docs/REUSE_AND_LICENCES.md`).

LSE data terms (internal research use allowed, redistribution restricted, per the handoff) matter only when real LSE data
is downloaded; recheck the rendered terms first. No LSE data was used here.
