# DR-007 Evidence-linked research memory and a bounded exploratory loop

Status: implemented and tested on fixtures and DEMO data (2026-10-07).

**Code:**
- `research/campaign.py`, `research/evidence.py`, `research/memory.py`, `research/loop.py`, `research/regimes.py`,
  `research/findings.py`;
- `agents/roles.py` (exploratory researcher, critic), `agents/research_fixtures.py`;
- runner extensions in `research/runner.py`, and the CLI `egxlab explore`.

**Tests:**
- `tests/invariants/test_research_memory_loop.py`;
- `tests/invariants/test_research_runner_boundary.py`;
- `tests/unit/test_ui_research_findings.py`.

"Self-improvement" is a hypothesis this machinery lets the owner test. It is not a performance claim. Every result
produced so far comes from fictional DEMO data and says nothing about any market.

## What already existed and is reused

| Existing piece | Role in the loop |
|---|---|
| `Hypothesis`, `TrialRecord`, `research.registry` | Every experiment is a frozen hypothesis. Every attempt, including errors, interrupted variants and restarts, is a trial with a monotonic per-family number. Memory references these records and does not copy the ledger |
| `research.runner` (DR-006) | The only place results are computed: replay with modeled fees, purged walk-forward selection, block-bootstrap interval, deflated Sharpe test, 2× fee stress and gates |
| `GateSpec`, `evaluate_gates` | Frozen per campaign. The loop and the critic cannot change thresholds or outcomes |
| `Store` (single writer, append-only `docs`, idempotent `put`) | Every new record kind is a `docs` row. A changed payload under an existing id raises |
| `agents.providers` (`RunBudget`, usage table) | Model calls are bounded per run and per campaign. Actual usage is recorded when the provider reports it, and stays unknown otherwise |
| `ops.backup.checkpoint` | Also records the research-memory chain head now |

The existing source-only `propose_hypotheses` mode is unchanged. Exploratory mode is a separate function,
`propose_from_packet`.

No vector database was added. Retrieval is deterministic over the local SQLite records. It filters by eligibility and
ranks by:
- lineage;
- campaign;
- expression structure;
- unsuccessful or conflicting outcomes;
- data comparability.

The packet is capped at 12 items. Nothing so far shows a need for semantic search.

## The final-evaluation boundary (enforced in software)

1. **Frozen before the first experiment.** `create_campaign` freezes:
   - a `research_end` date, plus the final period after it;
   - gates;
   - runner settings;
   - budgets.

   The runner gets the date (`research_end`), not a session count. A count would move the boundary as data arrives.
2. **Exposure first.** If any earlier record already observed the final period, the campaign is frozen `FORWARD_ONLY`.
   Confirmation must then use sessions first recorded after the campaign was created. The records checked are:
   - a packet shown to any researcher;
   - any trial's research window;
   - any holdout read, including old records whose `used_holdout` flag was never set.

   Exposure is keyed on market, data origin and session dates. A new family name, a renamed strategy or a data revision
   for the same dates does not restore independence.
3. **Typed, allowlisted packets.** Software builds `EvidencePacket` records outside the agent. The researcher gets only
   the rendered packet: no store handle, no path, no complete trial record or promotion packet. Exclusions:
   - **Holdout runs:** a run that read, or was configured to read, a holdout is excluded, all of it. A run whose record
     carries `holdout_*` metrics or a split saying the holdout was read also counts.
   - **Late or unknown periods:** a result covering any session after `research_end` is excluded, and so is a result
     with unknown provenance.
   - **Other origins:** results from another data origin are excluded.
   - **Memory bound:** memory written by a campaign that could have seen later sessions is excluded (its
     `knowledge_end`).
   - **Metrics:** they pass an allowlist, so no `holdout_*` key and no holdout gate.
   - **Never retrieved:** judge notes, approvals, status notes and promotion packets.
4. **Recorded inputs.** Each proposal records its packet id and the exact memory versions in it. Each critique records
   the digest of the view it saw. Both are exposure records too.
5. **The loop never reads the final period.** Every run configuration sets `holdout_sessions = 0` and
   `evaluate_holdout = false` and pins `research_end`. Final evaluation stays outside the loop. With no fresh real data,
   it is not automated in this milestone.

**Fixed while inspecting the runner.** A selection trial that failed after reading the holdout was recorded with
`used_holdout=False`. It is now flagged, and older records configured to read a holdout are treated as having done so.

**Limits.**
- **Human text.** Text written by people, such as hypothesis titles and rationales, passes through as written. Someone
  who has seen final results could leak them through new free text, and software cannot detect that.
- **Model knowledge.** A pretrained model consulted on REAL data (`--proposer ai` or `--critic ai`) may already know the
  withheld sessions from its training data. Its training cutoff is not recorded. Such a campaign's final period is
  therefore reported as `CANNOT_ESTABLISH` (`MODEL_KNOWLEDGE`), never `UNTOUCHED`. DEMO data is fictional, so the rule
  does not apply there.

## Memory (`ResearchMemoryEntry`, method `research-memory/1`)

One entry per iteration references the proposal, the experiment result, every trial, the critique and the packet. It
records:
- market, universe, horizon, parameters and variants, the parent experiment, and variant/replication/duplicate links;
- the data hash, code revision, configuration hash, rule versions, execution rules, split id, policy version and
  regime definition.

It keeps three parts apart:
- **observation:** software-derived, re-derivable;
- **interpretation:** critic concerns and explanations, always `UNTESTED`;
- **next step:** tests that would support or contradict, always `PROPOSED`.

Technical failures and statistical failures are separate fields.

**Corrections** append a new version with `supersedes` and a reason. Only the interpretation and next steps can change;
every measured or structural field is re-derived from the same records.

**Integrity:**
- the single writer and idempotent ids;
- `docs` triggers that refuse UPDATE and DELETE;
- a SHA-256 chain (`seq`, `prev_hash`);
- `memory.verify` / `check_entry`, which re-derive every measured or structural field of every version from the
  referenced records:
  - outcome, trials, period, knowledge bound, identifiers, lineage, proposal summary and observation;
  - that each version supersedes the one before it.

  Retrieval skips any version that fails (`integrity_failed`), so a forged version never reaches a researcher.

**Not administrator-proof.** Someone with write access to the file can drop the triggers, rewrite entries and recompute
the hashes. A fully re-hashed edit of the newest entry is detectable only against a checkpoint kept elsewhere
(`ops.backup.checkpoint` records `memory_seq` and `memory_hash`). A test demonstrates exactly that.

## The loop (`egxlab explore run`)

**Each iteration:**
1. **Retrieve.** The packet is recorded.
2. **Propose.** The model call and its output are recorded.
3. **Validate and freeze.** Software checks:
   - **citations:** they must exist in the packet and include earlier experiments with results;
   - **representability:** the restricted factor interface and the supported runner parameters; otherwise
     `BLOCKED_UNSUPPORTED`, and nothing is substituted;
   - **data:** every required field must be present on at least 90% of research bars; otherwise
     `BLOCKED_DATA_UNAVAILABLE`;
   - **parameter types:** whole numbers and numbers only, so a string or wrongly typed value is `REJECTED_INVALID`;
   - **identity:** the canonical strategy key (expression, typed and deduplicated variants, fee profile, label horizon),
     plus the data hash and research end. The descriptive `horizon_sessions` is not part of it, because the runner does
     not use it. The outcomes are:
     - a configuration already tested on the same data and period is `DUPLICATE`;
     - a repeat of one that ended in a technical error under the same code revision is also `DUPLICATE`, because it
       would only repeat the error;
     - under another code revision it is a `retry`;
     - on changed data or another period it is a `replication`;
   - **trial budget:** counted on the distinct variants the run will actually simulate.

   The family is assigned by software from the expression structure. Each iteration gets its own hypothesis id.
4. **Run** the existing runner. Its search accounting:
   - adds the campaign's other trials, and earlier same-structure trials under other names, to the deflated Sharpe count;
   - takes the spread of trial Sharpes from that whole search, using only trials this campaign may see (window on or
     before its research end, no holdout).

   With fewer than two trial Sharpes, the deflated Sharpe probability is withheld, so its check fails. It is never
   reduced to an undeflated probability.
5. **Critique.** The critic sees an allowlisted view only:
   - every number must equal a view value at the precision it is written with (a loose tolerance would let small
     invented returns pass);
   - citations must be view ids;
   - there is no approval or verdict field;
   - "supports the mechanism" after failed checks becomes "inconclusive".

   A deterministic checklist stands in when no model is used.
6. **Append memory.**
7. **Decide.** Stop on exhausted budgets, failed prerequisites, a duplicate, an unavailable proposer or no defensible
   proposal.

A passing experiment becomes `RESEARCH_CANDIDATE`, not a promotion candidate. The loop builds no promotion packet and
writes no approval. A research rollback (`explore select`) changes only which experiment the next proposal builds on.

**Budgets and restarts.**
- **Budgets:** proposals, trial attempts, model calls and runtime are counted from records, so reopening the store or
  restarting cannot reset them. Iterations per run default to 3 and are set before execution.
- **Restarts:** each step looks for its own record first. A restart reuses the recorded packet, proposal (no second
  model call) and completed run. An interrupted run's trials stay on record and are counted, and the retry is attempt
  2.
- **Runtime:** an interrupted iteration's runtime is counted up to its last recorded activity.
- **Budget re-check:** budgets are checked again before a retry. An accepted experiment that a budget stops still gets
  its memory entry (`NOT_RUN`).
- **Software errors:** an unexpected software error ends its iteration (`LOOP_ERROR`, recorded with a trace), so later
  runs start a new iteration instead of repeating the failure. An interruption (a crash or Ctrl-C) leaves the iteration
  resumable.

**Providers.** `FixtureResearchProvider` gives deterministic offline rules, labelled mock, with usage unknown. It reads
the packet as a model would, so the whole workflow is testable without API spending. `--proposer ai` uses the owner's
configured provider under the existing ceilings.

## Statistical suitability: what the existing tests do and do not license

- **Validation is reused.** Walk-forward test segments are reused across iterations. The interval and the deflated
  Sharpe test do not adjust for choosing each next experiment after seeing earlier results. Treat passing checks as
  adaptively used evidence; confirmation needs fresh sessions.
- **The deflated Sharpe test** assumes a pre-specified set of independent trials:
  - Counting the whole search (`n_trials_search`) is conservative only in the number of trials.
  - The spread of trial Sharpes comes from full-period variant Sharpes across the eligible search. Those Sharpes are
    in-sample for each run, so the spread is an approximation.
  - With fewer than two trial Sharpes the deflation is withheld.
  - No multiple-testing adjustment removes adaptive overfitting.
- **Regime breakdown** (`mkt-trend-60/1`). Labels use only closes known at each decision cutoff, and the test shows
  later data cannot change them. Labels with fewer than 60 sessions are flagged, and no breakdown is reported as a
  cause.
- **Sensitivity and benchmark:**
  - parameter sensitivity uses full-period variant Sharpes, which are in-sample for the selection;
  - the benchmark is a gross equal-weight reference with no fees or fills.
- **Fees and liquidity:**
  - fees are the owner's `owner-flat-egp2` model (OWNER_MODEL, "after modeled fees");
  - cost stress doubles it;
  - liquidity is limited by the replay participation cap and reported as participation, with no separate liquidity
    stress run.
- **Data:**
  - fills are modeled from daily bars;
  - factors use raw quoted prices;
  - a close-only history, like the real EGX data, blocks open-price strategies honestly instead of switching them to
    the close.

## Independent review (2026-10-07, read-only, Opus)

The review reported 3 HIGH, 5 MEDIUM and 4 LOW defects, most of them reproduced with scripts. All are fixed, and each
has a regression in `tests/invariants/test_research_review_regressions.py`:
- **1. Wedged campaign:** re-proposing an errored configuration blocked the campaign (`IdempotencyConflict`).
- **2. No deflation:** single-variant experiments got none.
- **3. Invented numbers:** critic numbers passed a loose absolute tolerance.
- **4. Duplicate bypass:** duplicates slipped through on descriptive fields and number types.
- **5. Over budget:** the trial budget was exceeded by repeated grid entries and by retries.
- **6. Forged versions:** a version could change outcome, trials or knowledge bound unnoticed.
- **7. Later data:** the deflated Sharpe spread depended on sessions after the research end.
- **8. Model knowledge:** model knowledge of the withheld period was not considered.
- **9. Malformed formulas:** a legacy formula stopped packet building.
- **10. Holdout metric keys:** they were not treated as holdout use.
- **11. Lost conflict sides:** a conflict could lose its counterpart at the packet limit.
- **12. Missing memory:** a budget stop left no memory entry.

Mutation checks undo each fix in turn, and every one makes a regression test fail.

## Usage

```powershell
uv run egxlab --mode demo explore demo                    # labelled DEMO campaign, 3 iterations, fixture researcher
uv run egxlab --mode demo explore status
uv run egxlab --mode demo explore run --campaign <id> --iterations 2
uv run egxlab --mode demo explore memory --campaign <id>
uv run egxlab --mode demo explore select --campaign <id> --memory-id <mem_...> --by Owner --reason "return to the baseline"
uv run egxlab --mode demo explore correct --memory-id <mem_...> --by Owner --reason "wording" --concern "..."
uv run egxlab --mode demo explore verify
uv run egxlab --mode real explore create --title "..." --final-sessions 60 --max-trials 40   # needs REAL price bars
```

**Real mode is blocked today.** There are no execution-eligible REAL price bars: the collected EGX history is staged,
close-only and not admitted. `create` refuses, and `run` stops at its prerequisites.

## What remains before real investment validation

- **Data admission** for real price history (calendar, identity, permission, price basis) and OHLC or a close-only
  execution model.
- **A forward-only confirmation step** run on sessions recorded after a campaign's freeze. It is not automated here.
- **An owner decision** on any AI provider, and review of what it proposes.
- **Part B:** NOT VALIDATED for anything.
