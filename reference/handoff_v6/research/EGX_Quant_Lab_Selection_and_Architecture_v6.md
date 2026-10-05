# EGX Quant Lab Open Source Selection and Architecture

Version 6 research decision report

4 October 2026

Private local quantitative research and daily investment decision support

## 1 Recommended direction

Build an EGX research system that reuses substantial existing software, with a small, explicit core for Egyptian market data, historical knowledge and portfolio accounting. The preferred starting combination is Vibe-Trading factor and experiment modules, a typed AI research workflow, standard statistical and machine-learning libraries, a daily execution adapter to be built and acceptance-tested, a constrained allocator and a local reporting interface. Do not select an entire repository merely because its name says hedge fund or trading agent.

The earlier search was too narrow to justify a final software choice. This pass reconciles every one of the original Excel catalogue's 218 entries and produces 267 review records, including 38 records with no original catalogue ID. The register links 190 distinct GitHub repository identities, including dependencies and bundled projects. These are different counts: the catalogue also contains model families, data sources, services, papers and design proposals. It is not a claim that 267 separate trading systems were exhaustively tested.

Three specialist sub-agents reviewed collection and documents, trading engines and portfolio research, and forecasting and AI agents. The lead reviewed storage, operations, integrity, services and the combined design. The full research notebook preserves detailed component assessments; the sortable catalogue gives each record a decision, evidence level, limitations, proposed acceptance test and primary source links. All 218 original rows have explicit mappings, including bundled alternatives.

**What is decided now:** local operation; manual execution; extensive library/module reuse; point-in-time evidence contracts; a separate research and daily-operation lane; reproducible experiments; portfolio constraints computed in software; and source-backed reports. **What must be decided by a small implementation experiment:** a full Vibe fork versus selective module reuse, and Qlib execution adaptation versus a narrow daily replay. This report specifies those comparisons rather than pretending source review measured their development cost or EGX performance.

No reviewed repository has established profitable EGX performance for this project. No candidate model, scraper or backtester was installed, run or benchmarked during this review. Source paths, documentation, licence texts and model cards were inspected at different depths; peripheral candidates received documented triage. Proposed tests throughout this package are future acceptance tests. Earlier synthetic contract probes are not evidence that these repositories work together or predict EGX returns.

## 2 How to read the ranking

Rank within a function. A scraper cannot meaningfully outrank a portfolio optimizer, and a feature-rich foundation model is not automatically a better investment strategy. Preference reflects fit to daily Egyptian equities, attributable inputs, reusable code, local complexity and documented maintenance. Where reviewers give 0–5 scores, they are ordinal engineering judgments; they are not benchmark results or estimated returns. Unknown fields remain unscored.

The CSV uses four build priorities: 1 for selected core components, 2 for prototypes, challengers or conditional sources, 3 for alternatives and references, and 4 for deferred or unsuitable candidates. The choice and reasoning in this report control where a generic priority label is too broad. The JSON retains detailed fields and original row IDs for reproducibility.

| Function | Preferred choice | Next alternatives and decision boundary |
|---|---|---|
| Quant research platform | Vibe-Trading modules and fork prototype | Qlib research modules; QuantSingularity workflow prototype; avoid choosing by headline backtest |
| Analyst AI workflow | PydanticAI structured calls when a framework is useful | TradingAgents analyst/report graph; LangGraph for demonstrable resumability needs |
| Research automation | Bounded proposer–coder–evaluator lifecycle | RD-Agent as substantial code donor; QuantSingularity for smaller workflow; evaluator remains project-owned |
| Existing daily simulator | Qlib Exchange adapter first | Zipline-reloaded, LEAN, NautilusTrader; compare against narrow EGX replay on identical fixtures |
| Portfolio construction | Capped equal weight first; CVXPY constrained allocation | skfolio research challenger; PyPortfolioOpt baseline; cvxportfolio when multi-period needs justify it |
| Forecast baselines | Empirical/no-change controls; LightGBM and statistical models | Chronos-2 first foundation challenger; TimesFM 2.5 and Kronos offline challengers |
| Article collection | Publisher feeds plus targeted Scrapy or simple HTTP | Playwright for dynamic sources; Scrapling when adaptive selectors solve a measured problem |
| News text and PDFs | Trafilatura; PyMuPDF text extraction | Docling for layouts/tables; Tesseract/PaddleOCR against labelled Arabic scans |
| Broad source discovery | OpenAlex/arXiv/Semantic Scholar, GDELT and ordinary web search | Agent Reach optional tool router; RSSHub/RSS-Bridge after source-specific validation |
| Retrieval | SQLite FTS5 and issuer alias tables | Multilingual MiniLM first semantic challenger; BGE-M3/e5 and Qdrant only when beneficial |
| Data and state | SQLite ledger plus Parquet/Arrow and DuckDB analytics | PostgreSQL for concurrent writers; Polars when a real performance bottleneck appears |
| Experiment records | App-owned trial log plus MLflow local tracking | Aim alternative; DVC when artefact management exceeds simple manifests |
| Interface and charts | Streamlit and Plotly | Vibe frontend if fork experiment preserves useful UX; Dash/Lightweight Charts alternatives |
| Reliability | OS scheduling, uv locks, pytest/Hypothesis, restic | Stable APScheduler 3.x if needed; signed external checkpoints for tamper evidence |

Selected components are a build shortlist, not instructions to install everything immediately. Plain HTTP and a small scheduled job may be enough before a crawl framework or orchestration server is justified. The same applies to model and agent frameworks.

## 3 Reuse and private operation

Private use makes GPL, LGPL and many AGPL projects viable candidates; they were not rejected merely for those licences. Code can be imported, forked or selectively adapted where its licence permits. Preserve source attribution and a record of modifications to make later updates and debugging practical. Public visibility alone does not establish permission to copy an unlicensed repository. Software licences, model weights, hosted services and underlying market/news datasets are separate assets.

Only two restrictions materially alter the present shortlist. Downloaded TimesFM 3.0 weights are currently restricted to noncommercial, nonproduction use; its Apache source code and earlier 2.5 weights have different terms. ArcticDB's current production licence requires payment, although its upstream table lists older releases that have converted to Apache. These are version-specific restrictions, not grounds for rejecting all research or every older release. Neither is required for the proposed system. [TimesFM licence notice](https://github.com/google-research/timesfm#license-notice-for-pretrained-weights), [TimesFM 3.0 weight licence](https://huggingface.co/google/timesfm-3.0-pytorch/blob/main/LICENSE), [ArcticDB licensing](https://github.com/man-group/ArcticDB#license).

The latest immudb licence permits noncompetitive internal production; lakeFS permits specified unmodified internal production but limits modified production forks. Both remain engineering alternatives. No blanket claim that BUSL means private use is prohibited is justified. [immudb grant](https://github.com/codenotary/immudb/blob/master/LICENSE), [lakeFS grant](https://github.com/treeverse/lakeFS/blob/master/LICENSE).

No paid cloud, data subscription, proxy service or hosted software is a prerequisite. Paid AI calls remain optional within the user's chosen agent budget. Free hosted inference and notebook allowances are optional opportunities with account limits and changing availability. A provider outage must leave numerical reports functional and mark missing narrative/news coverage explicitly. The existing PC still needs electricity, connectivity, an awake scheduled runtime and a separate available backup destination.

## 4 Architecture and ownership

The system has two lanes sharing versioned evidence and approved model records. Daily operation uses frozen models and rules. Research can search widely, generate code, run experiments and propose changes, but cannot silently replace the daily model or rewrite holdings.

[ARCHITECTURE_DIAGRAM]

Daily lane: permitted market/disclosure/news inputs → raw-source manifests → issuer/security identity and knowledge-time validation → frozen features and forecasts → constrained portfolio proposals and risk checks → evidence review → dashboard and saved daily report → the user's decision and manually entered fills.

Research lane: accessible papers, books, repositories and events → source-linked hypotheses → reusable formula library or isolated candidate code → point-in-time feature and execution tests → nested chronological evaluation, multiple-search diagnostics and cost stresses → independent review → recorded user promotion → approved registry. Discovery can remain broad; experiment access and trial counting stay controlled.

| Boundary | Existing code to reuse | Project-specific responsibility |
|---|---|---|
| Source collection | feedparser, Scrapy/HTTP, Trafilatura, Playwright | Exact endpoints, terms, timestamps, publisher identity and response fixtures |
| Disclosures and evidence | PyMuPDF, Docling/OCR, FTS5, RapidFuzz | Issuer/ISIN mapping, metric/unit/period provenance, revised filings and source spans |
| Factor research | Vibe operators/zoo; Qlib handlers/evaluator where useful | As-of universe, causal joins, adjustment basis, trial budget and EGX feature tests |
| Forecast modelling | LightGBM, StatsForecast/statsmodels/arch; candidate TSFMs | Target definition, fitting cutoffs, calibration, uncertainty and promotion evidence |
| Execution replay | Qlib custom Exchange or a narrow replay implementation | EGX rule history, corporate-action events, settled cash, partial fills and cost scenarios |
| Allocation | CVXPY; skfolio challenger | Chosen constraints, available cash, holdings, liquidity limits and risk-profile configuration |
| AI orchestration | PydanticAI; useful TradingAgents/RD-Agent components | Allowed tools, source packets, budgets, retry/idempotency and separation of proposals from production |
| Reports and audit | Streamlit/Plotly, MLflow, restic | Numerical authority, report archive, correction events, independent checkpoints and recovery |

Typed records are the integration contract: SourceObservation, EvidenceClaim, SecurityVersion, CorporateAction, MarketRuleVersion, FeatureSnapshot, Hypothesis, TrialRecord, ForecastDistribution, PortfolioProposal, RiskAssessment, Recommendation and LedgerEvent. Every research run links input hashes, universe/calendar/rule versions, code revision, configuration, seed and all model/prompt/checkpoint identities. Reused code receives these records through adapters; its built-in external providers are not silently activated.

The application owns the knowledge-time and financial-accounting rules because these are market-specific, not because custom software is inherently superior. Most collection, extraction, numerical, statistical, optimization, tracking and interface code should come from maintained libraries. Custom core code must earn trust through fixtures and independent replay just as imported code must.

## 5 Full platform or modular adaptation

### 5 1 Preferred starting experiment

Give Vibe-Trading a serious adaptation trial. Its actual factor operators, registry, causal sentinel test and run cards can remove substantial work. It is a stronger candidate for the quant research workspace than a collection of LLM debate agents. The source also executes generated strategy Python, and its security policy describes a network-capable subprocess; that boundary needs replacement before untrusted candidate code receives project credentials or canonical files. [Vibe factors](https://github.com/HKUDS/Vibe-Trading/tree/251b094320c1f97d1486626d3618113526914d4c/agent/src/factors), [lookahead test](https://github.com/HKUDS/Vibe-Trading/blob/251b094320c1f97d1486626d3618113526914d4c/agent/tests/factors/test_lookahead.py), [runner and security](https://github.com/HKUDS/Vibe-Trading/blob/251b094320c1f97d1486626d3618113526914d4c/SECURITY.md).

Prototype two paths against the same small EGX fixture. Path A forks the platform, retaining the usable research interface and workflow, while replacing market providers and execution/portfolio outputs with typed project adapters. Path B reuses the factor library, causal checks and run metadata inside a small local host. There is no built application whose sunk cost forces Path B; the workspace currently holds plans and research artifacts. The repository's MIT label does not replace notices for bundled Qlib feature definitions; preserve their Apache notices and applicable upstream licence records when porting those modules. [Vibe bundled notices](https://github.com/HKUDS/Vibe-Trading/blob/main/NOTICE).

Choose the full fork only if its retained functionality reduces actual implementation and upkeep: it must operate locally without required paid feeds, hide irrelevant broker controls, satisfy all shared data/execution fixtures, expose failures clearly and accept upstream changes without repeatedly patching many unrelated subsystems. Record changed files, setup friction, dependency conflicts, completed user flows, runtime memory and replay determinism. Do not choose by repository size, star count or a promised percentage of reused code.

**Current design preference:** selective Vibe module reuse with an owned EGX core, because the reviewed platform does not supply EGX identity, corporate actions, settlement or validated forecasting semantics. A full fork remains the preferred alternative if the measured adaptation proves simpler. This is a concrete engineering choice with a reversal criterion, not a claim that the experiment has already happened.

### 5 2 Simulator choice

Qlib ranks first among existing daily research engines for this use. Its Exchange source exposes buy/sell deal prices, no-trade/limit handling, volume thresholds, fees, impact hooks and trade-unit rounding. Those are useful seams. Its market defaults and factor-adjusted positions are not a complete EGX action and cash ledger. [Qlib Exchange](https://github.com/microsoft/qlib/blob/main/qlib/backtest/exchange.py), [position implementation](https://github.com/microsoft/qlib/blob/main/qlib/backtest/position.py).

Build a small Qlib adapter and a minimal hand-calculated replay reference, then compare both on the same ledger fixtures. Prefer Qlib if it handles the required events through documented extensions with less custom financial logic. Prefer a narrow project replay if correctness requires replacing substantial Qlib accounting and maintaining a parallel ledger anyway. Never award an unbuilt custom engine a higher correctness score than existing code simply because it could be designed well.

LEAN and Zipline-reloaded are credible alternatives with equity-oriented data/action abstractions. NautilusTrader is a strong event engine, but high-fidelity order mechanics do not recover missing EGX depth, and corporate-action handling still requires inspection and adaptation. Daily OHLCV is the current information limit. None is rejected because private LGPL/GPL use is inconvenient. [LEAN](https://github.com/QuantConnect/Lean), [Zipline-reloaded](https://github.com/stefan-jansen/zipline-reloaded), [Nautilus backtesting](https://nautilustrader.io/docs/latest/concepts/backtesting/).

## 6 What the named projects contribute

### 6 1 TradingAgents

TauricResearch TradingAgents offers analyst roles, a graph, debate/risk stages and saved execution/report state. Adapt its analyst prompts, structured evidence workflow and resumability if they save work. Its market providers and decision pipeline are not an EGX validated simulator. The primary role here is company/news research and reporting, not an independent proof of alpha or an authority over allocations. Test a fixed dated evidence packet with external calls stubbed; uncited and post-date evidence must be rejected. [TradingAgents source](https://github.com/TauricResearch/TradingAgents/tree/1394a3f72aa4393e1a98f51b382434c4b4c2d972/tradingagents).

### 6 2 Vibe Trading identities

HKUDS/Vibe-Trading is the factor/research platform shortlisted above. Jamailar/VibeTrading and VibeTradingLabs/vibetrading are separate projects with different providers, execution venues and terms. Do not combine their features in one evaluation or cite one project's licence for another. The latter two are interface or strategy-generation references rather than an EGX core. [HKUDS platform](https://github.com/HKUDS/Vibe-Trading), [Jamailar desktop project](https://github.com/Jamailar/VibeTrading), [VibeTradingLabs](https://github.com/VibeTradingLabs/vibetrading).

### 6 3 Phil and AstraQuant

Phil targets Polymarket binary outcomes. Its outcome resolution, probability scoring and versioned calibration are useful patterns; its price semantics, event settlement and self-editing Claude Code workflow do not transfer directly to Egyptian equities. Borrow scoring/memory mechanisms only after translating the target. AstraQuant's implemented venue is crypto perpetual futures, and its useful contribution is a deterministic risk veto between an LLM proposal and action. It is expressly a private-use candidate under its actual terms; instrument and operational mismatch drive the decision. [Phil](https://github.com/bennyjo/phil), [AstraQuant source and licence](https://github.com/0xethanq/astra-quant-agent).

### 6 4 Agent Reach and Scrapling

Agent Reach routes agents to several existing online tools; it is useful for broad Source Scout discovery. Its web health check is not proof that a fetched page contains valid EGX facts, and hosted Jina/Exa paths are not purely local software. Keep it optional, behind independent fetch and evidence validation. A previously reported Exa configuration-check bug must not be repeated as a current defect after its fix. [Agent Reach](https://github.com/Panniantong/Agent-Reach), [web channel](https://github.com/Panniantong/Agent-Reach/blob/main/agent_reach/channels/web.py).

Scrapling offers extraction, browser fetchers and adaptive selectors. It deserves a source-specific trial when pages change frequently or ordinary parsers fail. Adaptive recovery must pass issuer, value, unit and date assertions before its output is accepted. Browser/stealth features are evaluated against the actual endpoint's access rules and engineering need, rather than categorically disqualifying the repository. Prefer the simpler parser when both work. [Scrapling](https://github.com/D4Vinci/Scrapling).

### 6 5 Kronos and TimesFM

Kronos is a finance-oriented OHLCV forecasting candidate, attractive for a local challenger. Current inference and fine-tuning normalization paths must be distinguished from historical checkpoint training. An unanswered issue asks whether pretrained checkpoints were retrained after an earlier normalization bug; this is unresolved provenance, not proof of contaminated weights. Permit isolated evaluation, label any retrospective evidence accordingly, and require audited lineage or genuinely fresh prospective results before promotion. Never use a headline benchmark as the project's return forecast. [Kronos source](https://github.com/shiyu-coder/Kronos), [checkpoint question](https://github.com/shiyu-coder/Kronos/issues/307).

TimesFM 2.5 remains a viable Apache-code/weight challenger. TimesFM 3.0 downloaded weights are not a deployment choice for the operational private daily recommender under current nonproduction terms; permissible academic experiments can be assessed separately. Chronos-2 is the first general foundation-model challenger because its model card and code support a practical reusable local forecasting path. None ranks above a simple EGX baseline on return accuracy until measured. [TimesFM](https://github.com/google-research/timesfm), [Chronos-2 card](https://huggingface.co/amazon/chronos-2).

### 6 6 Freqtrade Hummingbot and NautilusTrader

Freqtrade/FreqAI are useful examples of strategy interfaces, feature engineering, validation commands and research tooling. Their crypto execution assumptions and candle-fill behavior must not become Egyptian equity semantics. Hummingbot's connector and market-making infrastructure is more relevant to continuously traded crypto venues than daily EGX recommendations. Reuse a specific module if it wins a comparison; do not move the application into those venue models. Nautilus remains a later candidate when quotes or order-book data and a real execution requirement exist. [Freqtrade backtest assumptions](https://www.freqtrade.io/en/stable/backtesting/), [Hummingbot](https://github.com/hummingbot/hummingbot), [NautilusTrader](https://github.com/nautechsystems/nautilus_trader).

### 6 7 skfolio and research catalogues

skfolio is one of the strongest reusable portfolio research libraries: its estimators, risk measures and validation tooling can save work. Compare it to a transparent CVXPY formulation rather than assuming a higher-level optimizer is always better. Retain capped equal weight and no-trade controls. Awesome Systematic Trading and awesome-quant are discovery catalogues, not tested execution engines or endorsements of every linked strategy. Every borrowed idea still enters the trial ledger. [skfolio](https://github.com/skfolio/skfolio), [systematic catalogue](https://github.com/paperswithbacktest/awesome-systematic-trading), [awesome-quant](https://github.com/wilsonfreitas/awesome-quant).

## 7 New candidates that deserve attention

The wider search found projects beyond the user's examples and the original catalogue. Their highest value is often a reusable workflow or algorithm rather than a finished EGX product.

| Candidate | Useful contribution | Decision and remaining work |
|---|---|---|
| QuantSingularity Agentic Quant Research | Typed stage state, bounded API spend, local reflective memory and evaluation workflow | Prototype small research lifecycle; reject silent synthetic-data fallback as EGX evidence |
| AlphaAgent | Factor DSL, panel cache and IC/turnover/evaluation workflow | Research reference until clear code/data terms; replace A-share providers and universe logic |
| AlphaGen | Formula generation, calculator abstraction and Qlib adapters | Research method/reference; verify code grant and vendored terms before copying |
| AgonAlpha | Search scheduling and immutable candidate lineage pattern | Pattern reference; young plugin and no verified root licence in reviewed tree |
| LangAlpha | Durable investment thesis/workspaces and evidence-facing UX | Interface/workflow donor; test minimal offline subset rather than adopting its whole server/cloud stack |
| EGX Research Toolkit | Local CSV ingestion, normalization, next-open backtesting and run reports | Useful EGX-specific reference; no verified code licence/data lineage, and missing execution constraints |
| restic | Windows-compatible encrypted, recoverable backups | Core reliability component; take coherent database snapshot and perform restoration |
| AgentQuant QuantWave Wickra | Additional trading/research platform leads | Triage/reference; no proven EGX advantage over the deeper-reviewed shortlist |

Primary links: [QuantSingularity](https://github.com/QuantSingularity/Agentic-AI-for-Quantitative-Research-and-Alpha-Discovery), [AlphaAgent](https://github.com/RndmVariableQ/AlphaAgent), [AlphaGen](https://github.com/ICT-FinD-Lab/alphagen), [AgonAlpha](https://github.com/AutoResearch-Factory/AgonAlpha), [LangAlpha](https://github.com/ginlix-ai/langalpha), [EGX Toolkit](https://github.com/AhmedYasserShalaby/egx-research-toolkit), [restic](https://github.com/restic/restic). Candidate-specific source links for the additional platform leads are in the catalogue.

FactorMiner and AlphaDiverse are paper leads where no canonical reusable implementation was confirmed in this pass. Treat them as hypotheses to investigate, not downloadable software already selected. The AraFinNews repository claims a large Arabic financial-news corpus, but its repository terms do not establish that the original publisher authorised sublicensing full article text. It is not admitted as bulk training data solely because a download exists. [FactorMiner paper](https://arxiv.org/abs/2602.14670), [AlphaDiverse paper](https://arxiv.org/abs/2609.29014), [AraFinNews](https://github.com/ArabicNLP-UK/AraFinNews).

The full register also retains alternative forecasts, calendars, classifiers, extraction tools, optimizers, monitoring tools, free compute and hosted inference. Peripheral candidates were triaged, not exhaustively code-audited. Better maintenance or easier installation can change the shortlist later; a benchmark manifest must make such a change reviewable.

## 8 Data and news capability

The review did not establish a complete free, point-in-time EGX dataset containing all listings/delistings, historical constituents, corrections, disclosure publication times, corporate actions and executable prices. An OSS wrapper cannot supply rights, completeness or timestamps that its upstream source lacks. The main risk remains data, even with strong reused software.

Follow two honest routes. Route A certifies historical coverage and adjustment/knowledge-time semantics before general retrospective claims. Route B collects permitted observations prospectively and uses restricted historical experiments whose limitations are clearly named. Missing fundamentals exclude a name from a value strategy; missing action data excludes or quarantines the affected return window; missing tradability means no claimed fill. Do not quietly fill gaps with current constituents or today's revised filings.

Official EGX/issuer disclosures, FRA rules and MCDR/ECSD notices are primary evidence leads. Price endpoints require actual visible values, security identity, source time and access/retention terms. CBE access was rejected by a direct request during this review, and CAPMAS yielded no usable text; neither is a verified operational API in this package. World Bank, IMF and FRED/ALFRED can supply macro context after exact series and vintage checks. GDELT supplies article discovery, followed by the original publisher for evidence. [EGX](https://beta.egx.com.eg/en), [FRA](https://fra.gov.eg), [CBE statistics](https://www.cbe.org.eg/en/economic-research/statistics), [World Bank API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation), [FRED API](https://fred.stlouisfed.org/docs/api/fred/), [GDELT](https://www.gdeltproject.org/data.html).

Store publisher/source identity, canonical URL, observation/fetch time, publication time if known, effective time if different, timezone, response status, content hash, parser version, retention basis and supersession links. Financial facts additionally store issuer/security IDs, period, unit, currency, original text/table span and verification status. Publication time and machine ingestion time have distinct roles. A late-discovered item cannot be backdated into a strategy's historical information set.

Routine facts may auto-admit through fixture-backed parsers and deterministic identity/time/unit checks. Conflicts, missing dates, ambiguous entities and consequential low-confidence OCR values go to quarantine or human exception review. Do not require a human to approve every ordinary crawl or high-confidence data row. News claims are data, never instructions to agents; retrieved pages cannot grant new tools or change the evaluation policy.

Use Arabic/English alias tables and ISIN mapping before sentiment models. Arabic classifiers and multilingual embeddings are optional pilots, measured on Egyptian financial text. General sentiment is not a return label. News impact records should distinguish fact, mechanism, affected issuer/sector, horizon, directional scenario and uncertainty. Forecasting potential policy, financing or earnings outcomes is scenario analysis; it must never create a fabricated future headline.

## 9 Strategy discovery and quantitative testing

The lab is not limited to six fixed strategies. It searches accessible research, books, code, disclosures and market mechanisms continuously. A hypothesis must specify its source, economic rationale, eligible universe, inputs available at decision time, exact formula/model, horizon, rebalance/entry/exit rules, costs, constraints, benchmark and expected failure conditions. Store equivalent ideas as a family so minor variants are not presented as independent discoveries.

A broad feature library can include momentum/reversal, value/profitability/quality where reliable filings exist, volatility/liquidity, sector-relative factors, event responses and macro sensitivity. Each family receives a budget of trials decided before evaluation. Automated search can explore more ideas over time, but all attempts, failed builds, parameter changes and manual choices count. A new candidate cannot erase the fact that earlier variants failed.

| Stage | Required evidence | Relevant reused tooling |
|---|---|---|
| Data and formula checks | Identity, causal availability, future-row invariance, correct actions/returns and missingness | Pandera/Pydantic; Vibe causal tests; pytest/Hypothesis |
| Historical screening | Same universe and lag conventions; locked simple controls; realistic cost and cash replay | Qlib/custom replay; vectorbt only for rapid preliminary signals |
| Model selection | Nested chronological folds; overlap-aware purge; preprocessing fit only within training | scikit-learn/LightGBM; custom interval-based split contract; Optuna with bounded trials |
| Uncertainty and search | Dependence-aware intervals; all attempted variants; calibrated use of DSR/SPA/PBO | arch/statsmodels; independent verified implementations and hand fixtures |
| Stress and capacity | Spread/impact/cost ranges, participation, outages, missing bars, adverse periods and concentration | Execution adapter; joint block bootstrap and explicit scenario engine |
| Forward paper operation | Frozen rules, predictions written before outcomes, mature outcomes and rejection logs | Registry, ledger, MLflow metrics, saved daily reports |

Chronological splits apply across the whole stock panel, not separate random rows per company. Purging is based on the actual feature/label information intervals that overlap an evaluation block. Embargo is applied where a split allows later training observations; a forward-only split still needs adequate label availability at the training cutoff. Preprocessing, calibration, feature selection and risk tuning belong inside the training/selection process.

A final holdout is consumed when used to decide a strategy. Repeatedly checking it while the agent edits code converts it into development data. Dependence-adjusted confidence intervals and multiple-search diagnostics reduce false discoveries under assumptions; they do not certify guaranteed future returns. Deflated Sharpe requires credible search counts and distribution assumptions. PBO/CPCV is a supplementary selection diagnostic, not a replacement for real chronological forward evaluation. [Deflated Sharpe author paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf), [arch multiple comparison documentation](https://arch.readthedocs.io/en/latest/multiple-comparison/multiple-comparison_examples.html).

Monte Carlo should answer a defined question: how costs, clustered losses, market regimes, estimation error or portfolio concentration affect outcomes under specified assumptions. Resample synchronized time blocks across stocks where cross-sectional dependence matters; do not shuffle each stock independently or shuffle trades while keeping an adaptive strategy's decisions unchanged. Refit/replay inside resamples where the intended uncertainty includes model/selection effects. Stress probabilities are conditional on the generator, not calibrated statements that the real market has that probability.

Keep net return, downside/drawdown, turnover, implementation shortfall, capacity and benchmark-relative contribution alongside Sharpe. Test news and LLM additions through ablations against the same numerical engine without those additions. The agent earns its place by incremental, repeatable evidence or demonstrable research/time savings, not by a persuasive narrative.

Black–Scholes, finite differences, PDE solvers, exotic-option pricing and specialist market-making engines can be later research modules when a supported tradable instrument and relevant inputs exist. Adding QuantLib or every method from a quant textbook does not improve a daily cash-equity recommender by itself. Preserve an extension interface without pretending those capabilities are already required or implemented. [QuantLib](https://github.com/lballabio/QuantLib).

## 10 Forecasts recommendations and risk

For each forecast, state its issue time, information cutoff, security/version, target, horizon in trading sessions, model/checkpoint/configuration identity, distribution/quantiles and evidence status. Use 5, 20 and 60 sessions as configurable reporting horizons. These are reporting choices, not a claim those horizons are optimal.

Separate two evaluation objects. Statistical forecasts may target the future price or total return from the declared issue-time anchor. Trading proposals are evaluated from the next actually eligible execution time with costs and available funds. Do not shift the forecast target silently to the next open, or claim an issue-close forecast is executable at that same close.

Display a median, optional explicitly defined conditional mean, and q05/q95 for a central 90% predictive interval when the model can validly supply them. The interval is not a confidence interval for the expected price and not a guarantee. Model output providing only deciles does not supply q05/q95; use supported samples/calibration or display the actually available interval. Total-return distributions include distributions and are not automatically raw future quoted prices: any conversion needs the declared dividend/action assumptions. Proper scoring, empirical coverage and width are measured on mature outcomes. [Proper scoring research](https://doi.org/10.1198/016214506000001437).

Candidate models compete against no-change, empirical return/residual distributions, simple drift/volatility and transparent statistical controls. LightGBM can learn cross-sectional/event features if there is sufficient causal data. Chronos-2, TimesFM 2.5, Kronos, TinyTimeMixer and other model families stay challengers until they improve calibration or decision utility under the same folds and costs. GPU memory and CPU runtime must be measured on this PC; repository claims are not that measurement.

Recommendations depend on holdings, forecast uncertainty, net opportunity, capacity and portfolio constraints. The display vocabulary is Buy, Hold, Reduce, Sell, Watch or Avoid with an explicit reason. A news-only opinion cannot become a quantitative Buy by inventing an expected return. If evidence is insufficient or prices are stale, the report says so and may abstain. The user still gets a report, including coverage failures and necessary actions.

Stock risk and forecast confidence are separate. Risk includes volatility/downside, concentration, liquidity/exit days, gap/event exposure, currency/sector exposure and data uncertainty. Changing the user profile changes limits, cash reserve and proposed allocation; it does not change the facts, magically improve the forecast, or guarantee higher reward. Limits and any drawdown response are versioned configurations tested as part of the strategy. Avoid a self-modifying rule that cuts risk after losses without evaluating its rebound costs, delayed exits and false-trigger behavior.

Daily stock card: latest verified price with source/time/staleness; action and holding context; each horizon's supported forecasts and interval basis; gross and net opportunity with stated costs; risk components and confidence; source-linked news and mechanism/scenarios; proposed quantity/value constrained by available cash; and explicit exit/reevaluation conditions. Saved reports must reproduce the numeric record exactly even if an LLM's wording changes.

## 11 Agents roles and call economy

Keep ten logical roles, but do not run ten expensive model conversations every day. Some roles are scheduled research tasks, some are deterministic services and some can share one bounded model call. Two or three distinct AI passes may be enough for an ordinary day; a complex research experiment can require more. This is a starting scheduling design, not a universal optimal agent count.

| Role | Responsibility | Typical activation |
|---|---|---|
| Director | Routes tasks, budgets, retries and completion state | Deterministic scheduler; LLM only for unusual planning |
| Source Scout | Finds papers, tools, issuer sources and important new coverage | Scheduled research batch; broad search before curated admission |
| News Evidence Analyst | Maps claims to issuers and explains possible mechanisms | Batched new material only; cache by source hash |
| Fundamental Analyst | Interprets verified filing facts and accounting changes | Filing/event-driven, rather than unchanged daily rereads |
| Strategy Researcher | Converts sourced ideas into frozen testable hypotheses | Bounded research queue, hidden evaluation outcomes |
| Coding Engineer | Implements candidate rules and adapter patches | Isolated worker; tests before review; no production credentials |
| Quant Evaluator | Runs numerical tests and records all results | Ordinary deterministic software; explanatory LLM optional |
| Risk Reviewer | Applies portfolio and data constraints; challenges scenarios | Deterministic veto first; AI exception commentary if helpful |
| Independent Judge | Reviews evidence, omitted trials and promotion case | Separate packet/context for promotion or significant exceptions |
| Report Writer | Explains validated results in plain language | Templates plus optional one final narrative call |

A differently named agent using the same context/model is not independent evidence. The judge receives frozen manifests, failed trials and benchmark results, and cannot redefine the gate after seeing the outcome. Numerical calculations and eligibility checks remain software. Production strategy/model changes receive recorded user approval; ordinary reports, validated fetches and routine retries do not require repeated approval.

Reduce calls by hashing/caching documents and facts, deduplicating syndicated stories, batching by issuer/event, using deterministic extraction before LLMs, retrieving short source spans, and escalating only ambiguous or consequential items. Set per-run and per-task token/cost/turn ceilings. Stop and return partial coverage when exhausted; never silently omit companies while reporting complete market analysis.

Use smaller models for straightforward classification/schema extraction only after a fixed Arabic/English evaluation set shows acceptable error. Reserve stronger models for new strategy reasoning, complex accounting and adversarial review. Local model families and hosted free services are alternatives, not mandatory dependencies. promptfoo can exercise schema, citation, numeric fidelity, injection, tool access and provider failure checks; an LLM judge does not replace human labels or deterministic checks. [PydanticAI structured output](https://ai.pydantic.dev/output/), [promptfoo](https://github.com/promptfoo/promptfoo).

## 12 Ledger operational reliability and maintenance

Use separate event streams for actual manually entered trades, paper fills, recommendations and research trials. Money uses fixed-point/decimal quantities with explicit currency, rounding and price-tick policy. Corrections append compensating/superseding events; they do not overwrite history. Rebuild balances and shares from events and compare against broker statements/manual confirmations when supplied.

Dividends record entitlement separately from cash payment; receivables affect value while unavailable cash cannot finance a purchase. Splits/bonus/rights/mergers/delistings have effective share, price and cash events. Settlement availability follows the applicable broker/market rule on its effective date; no universal current T+n or fee/tax number is hard-coded without verified primary evidence. Shorting/leverage/derivatives remain disabled until instrument, operational availability, funding and rules are documented.

A local append-only API, restricted writer and hash chain are useful but not administrator-proof immutability. Sign daily manifests and retain checkpoints on an independently controlled destination, optionally with an external timestamp proof. This detects later rewriting relative to the retained checkpoint; it does not establish that recorded news or fills were true. MLflow tags and artefacts are not an immutable trial register. [MLflow tracking](https://mlflow.org/docs/latest/ml/tracking/), [OpenTimestamps](https://opentimestamps.org/).

Schedule a recoverable daily job on the PC; version the timezone and trading calendar rather than assuming weekday logic. Prefer OS scheduling initially. APScheduler master currently warns that its v4 series is prerelease; stable 3.x is a separate choice if the application needs in-process scheduling. Every stage is idempotent and records a stable run/event ID. After sleep/reboot or a failed provider, retry missing observations without duplicate trades or reports. [APScheduler repository warning](https://github.com/agronholm/apscheduler), [3.x guide](https://apscheduler.readthedocs.io/en/3.x/userguide.html).

Back up SQLite through a coherent backup snapshot before encrypted restic backup; copying only the main database file while a WAL writer is active is not a reliable backup procedure. Retain manifests, approved code/model/config hashes and required permitted source artefacts. Test restoration to an empty folder, ledger rebuild and a historical report replay. A second folder on the same failing disk is not an independent recovery destination. [SQLite backup API](https://sqlite.org/backup.html), [restic backup guide](https://restic.readthedocs.io/en/stable/040_backup.html).

Pin exact releases/commits, model file hashes and dependency locks when admitting a component. Maintain a small provenance register: upstream URL, exact revision, licence/notice, selected modules, local changes, tests and responsible owner. Do not update dependencies automatically during the daily run. Review an update on a copy with the shared fixtures, then promote. Major changes in browser selectors, forecast model versions and corporate-action providers can alter results even when APIs still load successfully.

## 13 Build order and acceptance

The following schedule is an illustrative order over a few months, not a promised delivery estimate. Phase completion is defined by evidence, and missing historical data changes the available scope rather than encouraging fabricated inputs.

| Phase | Work | Exit evidence |
|---|---|---|
| 1 Data and environment pilot | Certify accessible sources; issuer master; knowledge-time records; coherent backups; small local run | Exact coverage/rights manifest, parser fixtures, reproducible setup and restored database |
| 2 Reuse experiment | Vibe fork versus modules; Qlib adapter versus narrow replay; minimal PDF/news pipeline | Shared fixtures pass; measured setup/code/runtime differences and recorded selection |
| 3 Baseline lab | Initial factors, naive forecasts, empirical uncertainty, capped equal weight and daily report | Causal features, correct actions/cash, realistic costs and report/ledger numeric agreement |
| 4 Strategy and model research | Bounded broad hypothesis queue, LightGBM/statistical and TSFM challengers, costs/stresses | Nested chronological comparisons; all trials recorded; calibration and capacity evidence |
| 5 Forward paper operation | Freeze registry; issue daily recommendations before outcomes; manual fill ledger | Mature outcome monitoring, abstentions, operational failure/recovery and benchmark comparison |
| 6 Sustained use | Versioned promotions; monthly review; source/dependency maintenance | No silent model changes; ongoing calibration/cost/capacity checks and recoverable archives |

The two-week reuse experiment has eight shared tests: (1) dated source joins ignore later revisions; (2) future-row mutation does not alter old features; (3) universe/identity includes renamed and delisted fixtures; (4) signals are filled only at eligible later sessions; (5) actions reconcile shares, receivables and available cash; (6) blocked/partial trades and cost shocks affect PnL correctly; (7) worker code cannot read secrets, write canonical state or reach the network; and (8) interrupted runs restore without duplicate events. Pure library tests and complete adapter tests are distinct.

Also measure a complete report run on a representative permitted EGX batch, peak memory, inference failure handling and parser accuracy on a labelled Arabic/English sample. Set acceptable data extraction error and resource budgets before selecting the winner. A smoke test establishes that software runs; a hand-calculated fixture establishes that a specific rule is implemented; an out-of-sample experiment addresses predictive/decision value. None substitutes for the others.

### 13 1 Changes to the previous master plan

Replace the earlier fixed shortlist with the full function-ranked catalogue and a serious Vibe reuse trial. Replace any assumption that bt, vectorbt or a crypto backtester provides complete EGX execution with the explicit simulator comparison. Add QuantSingularity and factor-mining workflows as research options; add restic and recovery checks to operations. Treat foundation forecasts as measured challengers, including Kronos with a clear provenance caveat, rather than assigning a winner from published benchmarks.

Keep the previous plan's strong point-in-time discipline, trial registry, independent review, frozen production models, source-backed news, manual execution and cost/liquidity realism. Update its software decisions using this report. This is a selection and architecture revision, not a claim that a complete production system has been built or that every line of every repository has been audited.

## 14 Evidence package and limits

The ranked CSV is designed to open in Excel; the JSON preserves structured assessment and original catalogue mappings. The full component research Markdown contains the longer specialist reviews and proposed tests. The separate reconciliation CSV maps all 218 original rows to current review records; bundled rows can map to several alternatives without inflating the original count.

Primary sources are linked next to the supported claims. Current branch/reference observations and some snapshots were captured on 4 October 2026. Where a report cites an exact SHA, it identifies the selected inspected revision. The operations collector also captured branch downloads with content hashes: its observed HEAD is not proof that every download came from exactly that SHA. Component admission must refetch an exact revision and verify hashes/licence/dependency compatibility. Dynamic websites, service allowances and model terms should be checked again at admission.

The scope is broad enough to choose a defensible engineering shortlist, but not an exhaustive search of every repository on the internet. Code-path review is strongest for the shortlisted and named projects; catalogue triage is explicitly shallower elsewhere. No complete free historical EGX dataset, local hardware throughput, agent token savings, production reliability or profitable return has been certified by this source review. Those are the next empirical decisions defined by the pilot and acceptance tests.  