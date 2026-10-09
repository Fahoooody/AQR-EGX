# Follow-up repairs of the independent audit of `d31b812` (2026-10-09): evidence

The audit (`independent_audit_d31b812_20261009/AUDIT.md`, outside the repository, read only) confirmed the earlier eight
cases repaired and found five remaining boundaries (R1-R5) plus one DR-009 ambiguity. Synthetic records in isolated
stores only; no real record, approval, portfolio, holding, ledger, collector, scheduler or data home was touched.
Software evidence, not investment validation.

| Finding | `d31b812` | Final tree | Repair |
|---|---|---|---|
| R1 stale packet approved directly | APPROVED (trial-3 packet after trial 4; verification `[]`) | REFUSED `SEARCH_STALE` | `search-freshness/1` (`strategy_binding.freshness_problems`) in the shared `verify_for_approval`: approval, re-promotion, API listing, result recording and every daily use. No frozen-deployment scope is defined: later family research also switches an approval in force off for daily use |
| R2 ordinary helper revived a RETIRED packet | status update accepted, PROMOTION_CANDIDATE, APPROVED | refused, status stays RETIRED, approval refused | `record_selection_status` records only for a QUEUED/FROZEN/EVALUATING hypothesis, its own packet and binding, a fresh selection stored after the event that opened the evaluation; `evaluate_and_package` re-evaluates a decided hypothesis (status, or an approval of its packets in force or retired) only with `requeue_reason` (its own QUEUED event; CLI `--requeue-reason`) |
| R3 supporting trial with other rules | APPROVED | REFUSED `SUPPORTING_TRIAL_MISMATCH ... execution rules` | rule ids compared as a set, universe version compared, and `context-manifest/1` (sha256 of the rule records and of the security-master versions up to the research end; the bar hash covers neither) recorded by the runner in every trial of a run and compared |
| R3 supporting trial with other universe | APPROVED | REFUSED `... universe` | as above |
| R4 fractional fold index 0.75 | APPROVED (truncated to 0) | REFUSED (`SELECTION_INDEX_INVALID`, no exception, no picks) | `strategy_binding.fold_picks`: every fold must carry a JSON integer index (no bool, float, string or missing index), in derivation and supporting checks |
| R5 correction preview dropped exposure | ESTABLISHED | EXPOSED | `provenance.assess(draft=...)` joins the stored chain and must correct its single head (else `DRAFT_NOT_A_CORRECTION_OF_HEAD`). Containment then and now: no production caller passes a draft, and approval assesses stored records only |
| Clean REAL control | APPROVED | APPROVED | positive path kept |
| DR-009 cash dividend | cancels and keeps orders at once | specification | a confirmed cash dividend is not a share adjustment nor an order event: orders keep ID, quantity and lifetime across the technical split, one EGP 2 fee per executed order ID; Example F (base and stress) hand-checked; sections 5 and 9 reconciled (the replay needs a carried-order input; until then such an interval is refused) |

## Files

- `before_after.json`: the audit's `test_additional_regressions.py` (before 6 failed / 1 passed; after 7 passed) and its
  `reproduce_additional.py` outputs, run from unchanged copies on a `git archive` of `d31b812` and on the final tree.
  The audit folder was byte-identical before and after (4,497 files).
- `reversal_checks.py`, `reversal_results.json`: each repaired guard undone in an isolated copy; the named regression
  must fail, and pass when restored. Run 1: 16 of 17 (rule-order case untested: the helper trials had no rule ids; the
  test now uses two). Run 2: 17 of 17. After the review fixes: 19 of 20 (the new recording-order check masked the
  status rule; a newer-result case was added). Final run: 20 of 20.

## Independent review (read-only; requested as Opus; harness-reported 210,532 tokens, 36 tool uses, about 12 minutes)

It enumerated the routes that create promotion, approval or daily use and probed copies of the tree.
- **Confirmed:** R1 on every route, the requeue mechanism, R3, R5, the audit's 7 checks, Example F's arithmetic.
- **Fixed after the review:**
  - F1 MEDIUM: a requeued run that failed before any trial left the hypothesis EVALUATING with the old packet still
    fresh, so it could be recorded and approved. A result must now have been stored after the event that opened the
    current evaluation (store insertion order, not clocks);
  - F2 LOW: `approve` and `retire` write approval records, not statuses, so the requeue rule never fired on a real
    route. An approval in force or retired now counts as decided;
  - F3 LOW: two loose test assertions tightened;
  - F4 LOW: fold entries without an index were skipped; now refused;
  - F6 LOW: the Streamlit research page now says when an approval in force is stale;
  - F9: the requeue event records the CLI `--owner`;
  - F10 LOW (specification): DR-009 sections 4a, 5 and 9 reconciled.
- **Documented, not changed:** F5 (a trial landing between packaging and recording leaves the hypothesis EVALUATING;
  fails safe, a re-run recovers); F7 (any later trial in the family, including DEMO trials under the same family name,
  stales an approval in force without warning; the exploratory loop writes only `sfam_*` families); F8 (the manifest is
  compared within a run and not recomputed at approval; the rules hash ignores effective dates; the universe hash covers
  every origin; selections recorded before it compare declared identities only); F9 (approve verifies before its writer
  transaction; a repeated identical approval returns the earlier record; a retired approval's packet can be approved
  again if still fresh; `repromote` has no CLI/API caller; the loop's own status events touch only its `hyp_x` ids).

## Final backend suite

CPython 3.12.14, JUnit-recounted, on the final tree: 1,089 collected, 1,087 passed, 0 failed, 0 errors, 2 skipped (the
optional `arch` package; the Windows symlink privilege). No frontend source changed, so the interface checks were not
rerun.
