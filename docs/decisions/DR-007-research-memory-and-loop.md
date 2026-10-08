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
| `agents.providers` (`RunBudget`, usage table) and `agents.attempts` | Every physical model request is reserved in the store before it is sent and counted against per-run and per-campaign ceilings, whatever its outcome. Usage reported by the provider is stored before the content is used; otherwise it stays unknown |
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
   Confirmation must then be prospective (*corrected 2026-10-08*: originally "sessions first recorded after the campaign
   was created", which would count an old session stored late; the contract is now `forward-evidence/1` in
   `research/prospective.py`: final strategy freeze, then a stored prediction, then its outcome, then a score after
   maturity). The records checked are:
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
- **Selection outside the application** (*added 2026-10-08*, `selection-provenance/1`, `research/provenance.py`): the
  attempt journal shows only models this application asked. A REAL final period is called untouched only with a current
  provenance record showing how the idea, features and parameters were chosen (generic coding help is not selection;
  a self-declared or unrecorded model cutoff is UNKNOWN). Missing provenance gives `CANNOT_ESTABLISH`.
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
2. **Propose.** The request is reserved before it is sent; its outcome, reported usage and output are recorded before
   the output is used (see *Model requests* below).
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
- **Budgets:** proposals, trial attempts, model requests and runtime are counted from records, so reopening the store
  or restarting cannot reset them. Iterations per run default to 3 and are set before execution. Budgets gate new
  iterations; an interrupted iteration is finished on the next run, and every new request, trial or run inside it is
  checked against the budgets again.
- **Restarts:** each local step looks for its own record first. A restart reuses the recorded packet, proposal and
  completed run. An interrupted run's trials stay on record and are counted, and the retry is attempt 2.
- **Model requests are the exception.** They are external side effects, so they cannot be made exactly-once from
  here. What is guaranteed is described below.
- **Runtime:** an interrupted iteration's runtime is counted up to its last recorded activity.
- **Budget re-check:** budgets are checked again before a retry. An accepted experiment that a budget stops still gets
  its memory entry (`NOT_RUN`).
- **Software errors:** an unexpected software error ends its iteration (`LOOP_ERROR`, recorded with a trace), so later
  runs start a new iteration instead of repeating the failure. An interruption (a crash or Ctrl-C) leaves the iteration
  resumable.

**Providers.** `FixtureResearchProvider` gives deterministic offline rules, labelled mock, with usage unknown. It reads
the packet as a model would, so the whole workflow is testable without API spending. `--proposer ai` uses the owner's
configured provider under the existing ceilings.

**Model requests (attempt journal, `agents.attempts`; added after review F1/F2 of 78180c3).**
- **Reserved before sending.** Each physical request is written and committed as a `ModelAttempt` (its own
  `BEGIN IMMEDIATE` transaction) before it is sent. If that cannot be done, nothing is sent. The campaign's
  `max_model_calls` counts these reservations: failed, refused, invalid and unresolved requests all count. Logical role
  calls (`ModelCallRecord`, one per role and iteration) are reported separately (`role_calls`) and list their attempts.
- **Usage before content.** The response's reported usage and its outcome (`RESPONSE_OK`, `RESPONSE_REFUSED`,
  `RESPONSE_TRUNCATED`, `RESPONSE_INVALID`, `HTTP_ERROR`, `OUTCOME_UNKNOWN`) are written in one `ModelAttemptOutcome`
  by a classification step that cannot raise, before the content is used. Unknown usage stays `null`, never zero.
- **No silent repeat.** A restart replays a recorded outcome instead of requesting again. A request without an
  outcome (the process stopped after sending) or with `OUTCOME_UNKNOWN` (transport failed after sending) may have
  been processed and billed. It is not repeated: the iteration pauses (`ITERATION_PAUSED`, stop
  `CALL_OUTCOME_UNKNOWN`) and every later run stops before sending, until the owner records a decision with
  `explore resolve-call --decision retry|abandon --by NAME --reason TEXT`. A retry is exactly one new request, counted
  against the budget like any other (it is refused when no budget remains; the unknown one stays counted). The
  provider offers no idempotency key for these requests, so exactly-once remote execution is not claimed. Attempts
  are ordered by a per-scope sequence number and by their retry links, never by clock, so a used retry decision can
  never be read as open again. A stored answer is replayed only for the same request (role, system and user text); if
  the request changed, nothing is reused or sent (`AI_REPLAY_MISMATCH`).
- **No hidden retries.** The SDK is built with `max_retries=0`; `ai.max_retries` is no longer used.
- **Ceilings.** Calls and output tokens are checked before sending against the worst case. Input tokens and cost are
  checked before sending against an estimate (about 3 characters per token, plus the full output limit, at the
  recorded list prices of 2026-09-25). Actual cost can exceed the ceiling only by the input-estimate error; the
  request is then kept and attributed, flagged `AI_BUDGET_EXCEEDED_AFTER_RESPONSE`, and every later request in the
  run is refused. For a model without a recorded price the cost ceiling cannot be checked before sending
  (`AI_COST_UNKNOWN`). A request whose usage stays unknown keeps its worst-case reservation in every ceiling, so a
  timed-out request cannot make room for the next one. Costs are estimates from that table, not provider bills.
- **Distinct outcomes.** `AI_NOT_SENT_BUDGET` (refused before sending, not an attempt), `AI_OUTCOME_PENDING`,
  `AI_OUTCOME_UNKNOWN`, `AI_CALL_ABANDONED`, `AI_REPLAY_MISMATCH`, `AI_HTTP_ERROR` (sent; the provider answered with an
  error), `AI_REFUSED`, `AI_RESPONSE_INVALID`, `AI_UNAVAILABLE` (no provider; nothing sent).
- **One authority.** The `usage` table and a daily report's `ai_usage` are derived summaries: the report's comes
  from the journal (so a restarted run reports what was actually requested, unknown as null), and the loop writes its
  usage row in the same transaction as the call record.
- **Identity.** The provider asked is stored on the attempt and never relabelled; a call record built from a replayed
  answer names that provider, not whichever is configured at restart (a stored answer is replayed even when no
  provider is configured). Model knowledge of the withheld
  period (a REAL campaign) is judged from every attempted request, including failed and unresolved ones.
- **Old records.** Records written before the journal (`accounting` 0) stay readable and unchanged. They count when a
  provider was asked; a record that 78180c3 relabelled `none` after a post-response budget failure still counts,
  because its stored cost shows a request was made.
- **Daily report and judge.** The daily pipeline binds a run-scoped journal (`run:<run_id>`), so its per-run call
  ceiling also holds across a restart of the same run, and an unknown-outcome request is not resent within the run.
  `research judge` journals each command as its own scope (accounting only).
- **Limits.** The reservation is durable against a process crash, and against power loss to the extent SQLite's
  `synchronous=FULL` in WAL mode is (the default here). A request lost after sending cannot be confirmed or denied
  from here; it is counted, and its usage stays unknown.

## Statistical suitability: what the existing tests do and do not license

- **Validation is reused.** Walk-forward test segments are reused across iterations. The interval and the deflated
  Sharpe test do not adjust for choosing each next experiment after seeing earlier results. Treat passing checks as
  adaptively used evidence; confirmation must be prospective (`forward-evidence/1`).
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

## Second independent review (Codex, 2026-10-07, of 78180c3)

Codex reran the 64 focused tests (all passed) and reproduced two remaining defects offline, with zero live requests:
- **F1 (HIGH): attempts recorded after the side effect.** The provider was invoked before its call record existed. A
  synthetic interruption after a response, with a one-call budget, produced two simulated calls and zero counted
  calls after reopening the store.
- **F2 (HIGH): usage lost or misclassified.** Truncation, refusal and malformed JSON raised before usage was charged
  (malformed JSON even escaped as a raw `JSONDecodeError`). A post-response cost failure was saved as provider `none`,
  so campaign usage excluded a request that had a saved cost.

Both are repaired through the single attempt journal above. Regressions: `tests/invariants/test_model_attempt_accounting.py`
(crash windows, reopened stores, refusal, truncation, malformed output, error status, transport failure,
post-response excess, pre-send refusal, retry policy and budget, no double counting, SDK retries off, legacy records,
model knowledge from failed attempts, run-scoped ceilings). Mutation checks revert each guard in turn.

**Independent review of the repair** (read-only, Opus, given the acceptance criteria rather than the implementer's
summary): 63 focused tests passed and the original reproducers now give 1 call and 1 counted; three MEDIUM and five LOW
findings, all reproduced with scripts and all repaired with regressions in the same test module:
1. a used retry decision could be read as open again when the clock stepped back or timestamps were equal (ordering
   by clock), resending on every later run;
2. an unknown-usage attempt reserved nothing in the pre-send ceilings;
3. the daily report's `ai_usage` and the `usage` table came from in-memory counters, and the loop's usage row was a
   separate commit;
4. a replayed answer was labelled with the provider configured at restart, and was dropped when none was configured;
5. a call's cost looked known when one of its attempts had no outcome;
6. resuming an open iteration skipped the runtime budget;
7. a replay ignored the request digest;
8. a sent request answered with an error status was flagged like "AI switched off".

## Usage

```powershell
uv run egxlab --mode demo explore demo                    # labelled DEMO campaign, 3 iterations, fixture researcher
uv run egxlab --mode demo explore status
uv run egxlab --mode demo explore run --campaign <id> --iterations 2
uv run egxlab --mode demo explore memory --campaign <id>
uv run egxlab --mode demo explore select --campaign <id> --memory-id <mem_...> --by Owner --reason "return to the baseline"
uv run egxlab --mode demo explore correct --memory-id <mem_...> --by Owner --reason "wording" --concern "..."
uv run egxlab --mode demo explore verify
uv run egxlab --mode demo explore resolve-call --campaign <id> --decision abandon --by Owner --reason "..."
uv run egxlab --mode real explore create --title "..." --final-sessions 60 --max-trials 40   # needs REAL price bars
```

**Real mode is blocked today.** There are no execution-eligible REAL price bars: the collected EGX history is staged,
close-only and not admitted. `create` refuses, and `run` stops at its prerequisites.

## What remains before real investment validation

- **Data admission** for real price history (calendar, identity, permission, price basis) and OHLC or a close-only
  execution model.
- **A prospective confirmation workflow** under `forward-evidence/1` (predictions stored after the final strategy freeze
  and before their outcomes, scored after maturity). The eligibility check exists (2026-10-08); the workflow is NOT
  IMPLEMENTED.
- **An owner decision** on any AI provider, and review of what it proposes.
- **Part B:** NOT VALIDATED for anything.
