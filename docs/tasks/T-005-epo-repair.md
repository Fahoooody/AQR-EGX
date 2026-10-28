# T-005 — EPO repair: sign and leverage of the budget normalisation, anchored-form labelling (T-004 findings)

Status: ACCEPTED: repaired, independently reviewed (re-review of `a29a35b`: ACCEPT, no blocking/high findings). Local
integration under the owner's 2026-10-28 authorisation is recorded in the Log. Not pushed.
Writer: Claude Code / Opus 5.5 lead (task files only), since 2026-10-28 Cairo. Code and tests: a Sonnet implementer
subagent (`egx-implementer`), sole writer of code while it works. Reviewer: a separate Sonnet subagent
(`egx-code-reviewer`), read only, author of nothing it reviews. Lead and implementer never write at the same time.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-005   Branch: task/T-005   Base: `f12fa64ff9d0beb443cb46ee91a570a2e1ccfb27`
(`task/T-004` tip, so the T-004 independent tests and records are kept)
Base check (2026-10-28): the main checkout `claude/egx-quant-lab-build-xrej1s` is at `a699c53`, clean, and is an
ancestor of `f12fa64`. `task/T-004` was clean. No `task/T-005` branch or worktree existed.
Resources: test-home
Frontend checks: not needed. The web UI takes engine titles, summaries and parameter help from
`/api/v1/quant/engines` and renders summary fields generically (`outputs\tasks\T-005\INVENTORY.md` §3). No `web/` file
changes. The web test fixture's own mock title ("Enhanced portfolio optimisation") is not the SPEC and stays.

## Goal
Repair `src/egxlab/quant/epo.py` so it never reports weights that imply non-positive or unbounded risk aversion
(owner policy: gross exposure <= 10), and relabel the anchored construction as an AQR-lab construction everywhere it is
described. Keep every behaviour T-004 verified unchanged otherwise.

## Findings to repair (T-004: `docs/tasks/T-004-epo-independent-review.md`, `outputs\tasks\T-004\ASSESSMENT.md`)
- **F-1 (High)** simple form, `w = tilt / s` with `s = 1'Sigma_s^-1 mu_s < 0`: the normalised tangency is the
  budget-constrained mean-variance solution with risk aversion `g = s`. When `s < 0` it is a utility minimum that tilts
  against the signal. Reproduction: `mu=[.05,-.10], Sigma=.04 I` -> `[-1, 2]`, long-only `[0, 1]`, OPTIMAL.
- **F-2 (High)** anchored form, `gamma = s / budget < 0`. Reproduction: same inputs, EW anchor, `anchor_cash=.5`
  -> gamma -2.5, `[-0.25, 1.25]`, long-only `[0, 1]`.
- **F-6 (Medium)** near-zero positive `s`: `[1e9, -1e9]` at `s = 1.25e-9`, OPTIMAL (long_only=False).
- **F-3 (Medium, labelling)** the anchored form lacks the reference endpoints (w=0 -> MVO; w=1 -> anchor), yet the SPEC
  and docstring call it the paper's anchored form.
- **F-5, F-7, F-8 (Low)**:
  - F-5: wording ("RAW" in `_in_sample`; the phi attribution).
  - F-7: `anchor_portfolio` is evaluated for the simple form, so inverse volatility with a zero variance gives REFUSED
    instead of UNDEFINED.
  - F-8: `DEGENERATE_TOL` is absolute below 1.
- Out of scope:
  - F-4 is task T-006 (`docs/tasks/T-006-study-upstream-window.md`); `study.py` is not touched here.
  - phi's inertness stays (it is documented).
  - Any other engine.

## Owner decisions
- 2026-10-28 (Claude Code session that ran T-004): "D-2: relabel the anchored form as an AQR-lab construction
  (option a). Accept the proposed sign/leverage refusal for D-1 (gross exposure <= 10). Open T-005 but do not start
  it yet."
- 2026-10-28 (same session, start instruction): "Proceed with T-005 under the installed workflow." "Use task/T-004 at
  f12fa64, or its verified successor, as the parent so the repair retains the independent tests and task records."
  Requirements, verbatim:
  1. "Document the gross-exposure threshold of 10 as an AQR policy. Test zero, negative and near-zero normalisation
     sums, non-finite results and threshold boundaries. Have the reviewer assess numerical tolerances and
     refusal/status semantics without asking the owner to invent mathematical tolerances."
  2. "Relabel the anchored construction consistently in engine metadata, descriptions, API/report outputs and UI text
     where applicable. Preserve historical records and identify changed behaviour or semantics through the project's
     versioning conventions."
  3. "Preserve the original reference-comparison failures as audit evidence. Keep checks for the claimed AQR
     construction meaningful and executable. Clearly separate published-method conformance from verification of the
     custom construction; do not disguise a discrepancy by weakening assertions."
  Also: "Follow the recorded integration approval rules; do not push."
- 2026-10-28 (owner, overnight instruction): "I authorise local integration of these scoped tasks after their acceptance
  checks and independent reviews pass, provided existing project rules permit it and preservation checks are
  satisfied." The integrator is the Claude Code lead of this session.

## Implementation decisions (lead, 2026-10-28; technical, within the owner's decisions)
- **D-a, D-1 rule.** Let `tilt = Sigma_s^-1 mu_s`, `s = sum(tilt)` and `L = sum|tilt|`. The unconstrained weights are
  formed exactly as before:
  - simple: `w = tilt / s`;
  - anchored: `w = w_a + tilt * budget / s`.
  They are then checked in this order:
  1. `s <= 0`: return no weights, DEGENERATE, `refusal_rule = "non_positive_normalisation"`. The reason says the
     implied risk aversion `g = s` (or `gamma = s/budget`) is not positive, so the normalised tilt would point against
     the signal.
  2. A non-finite `w` gives UNDEFINED, as before.
  3. `gross_exposure = sum|w| > GROSS_EXPOSURE_LIMIT = 10`: return no weights, DEGENERATE,
     `refusal_rule = "gross_exposure_limit"`. The reason gives the value and the limit.
  Then come the long-only and cap projections, as before. The check runs before projection, as the owner specified.
  - The limit is exact and inclusive: exactly 10 is allowed, and there is no tolerance band. The floating-point
    value as computed is what is compared. The reviewer assesses this.
  - The limit is an **AQR policy** (`SPEC.limitations`, the docstring and the summary field `gross_exposure_limit`),
    not a mathematical result.
  - The old `DEGENERATE_TOL` test is subsumed: `|s| <= 1e-12 L` implies a gross exposure of at least 1e12, so it is
    removed. This also closes F-8 and makes the rule scale invariant.
  - The anchored branch with a fully invested anchor (`budget = 0`) uses no tilt and returns the anchor, as before.
    No sign question arises, because nothing is normalised by `s`.
  - The diagnosis and summary gain `gross_exposure` (when formed), `gross_exposure_limit` and `refusal_rule`.
- **D-b, F-7.** `w_anchor` is computed only when `anchored`. The comparison set's anchor line is unchanged.
- **D-c, D-2 relabel.** The parameter names stay (`anchored`, `anchor`, `anchor_cash`), because saved records and the
  API carry them.
  - Text changes in every description of the anchored form (SPEC title, summary, purpose, parameter help,
    limitations and docstring, per `INVENTORY.md` §1): "AQR-lab anchor-plus-budget-tilt construction, not the
    Pedersen-Babu-Levine anchored EPO".
  - New summary fields:
    - `anchored_construction: "aqr_anchor_plus_budget_tilt"` (when `anchored`);
    - `published_method_conformance`: the simple form equals the PBL simple-EPO direction when s > 0; the anchored
      form is an AQR construction and is not claimed to conform.
  - The API and UI show these through the data-driven engine list and summary. The historical handoff
    `docs/handoff/qr_b08_b09_portfolio_methods/` is not edited.
- **D-d, versioning.** `VERSION = "epo/3"`. Experiment ids include the engine version and source hash
  (`workbench.py` L320), so new runs get new ids and stored `epo/2` records are neither rewritten nor reinterpreted.
  The semantic change goes in the docstring, in a history line.
- **D-e, tests.** These come first and must be red on the unchanged engine. A RED stamp is recorded before the fix.
  - `tests/unit/test_quant_epo_independent.py` (T-004's audit file) changes only in these ways, each logged:
    - The F-1/F-2/F-6/F-7 strict xfails (correct-behaviour assertions) become plain tests unchanged. They now pass.
    - The F-1/F-2/F-6/F-7 `*_engine_pins_*` tests pinned the old wrong outputs. They are converted to assert the new
      refusal with the same inputs, and each says in its docstring what it pinned before.
    - The S4 descriptive count pin becomes: 91 negative-sum cases, all now DEGENERATE.
    - **A1/A2 stay strict xfails, unchanged in their assertions**: they are the published-method conformance
      evidence. Their reason text is updated to cite D-2.
    - The file is split into clearly headed sections: published-method conformance; AQR-construction verification;
      engine invariants.
  - New tests (a new file `tests/unit/test_quant_epo_t005.py`):
    - boundaries: s = 0 exactly; s < 0; s positive and tiny; gross exposure exactly 10, the next float above 10 and
      just below; non-finite tilt;
    - status and fields: `refusal_rule`, `gross_exposure`, no `epo` column and no `oos_*`, the comparison set still
      produced;
    - the D-2 labels in the SPEC and summary; the API engine list showing the new label;
    - VERSION `epo/3` and a new experiment id;
    - AQR-construction checks from hand algebra: `w = w_a + tilt*budget/s`, sum 1, gamma = s/budget > 0, anchor when
      cash = 0.
    T-004's preserved failure evidence stays in the T-004 stamps.
  - `tests/unit/test_quant_epo.py` is edited only where the old behaviour is legitimately changed (for example the
    `epo/2` assertion at L291). Each edit is listed in the Log with its reason, and the reviewer confirms that nothing
    is weakened.

## Scope
Editable:
- `src/egxlab/quant/epo.py`;
- `tests/unit/test_quant_epo_independent.py` (only as D-e);
- `tests/unit/test_quant_epo.py` (only as D-e);
- `tests/unit/test_quant_epo_t005.py` (new);
- this file and `docs/tasks/T-006-study-upstream-window.md` (bookkeeping).
Read only: every other engine, `study.py`, `workbench.py`, `web/`, T-004 evidence, historical handoffs.

## Acceptance
- [x] RED first: the new and converted tests fail on the unchanged engine (`f12fa64` + tests only), with a stamp.
- [x] F-1/F-2/F-6/F-7 tests pass after the repair. A1/A2 remain strict xfail (published-method discrepancy preserved).
- [x] Six-file selection plus the new file PASS on the final commit:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-005 -CommandLine "python -m pytest tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py tests/unit/test_quant_covariance.py tests/unit/test_quant_frontier.py tests/unit/test_quant_study.py tests/unit/test_api_quant.py -rxX"`
- [x] Separate read-only review of the final code-changing commit by a different model. It assesses tolerances and
      refusal/status semantics. Blocking/high findings are resolved and re-reviewed.

## Bookkeeping-only paths
This file, `docs/tasks/T-006-study-upstream-window.md` and `docs/tasks/T-004-epo-independent-review.md` (status and
log only). Every other change needs a new stamp.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-005\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 00:19 | **PASS, 149 passed, 2 xfailed (A1/A2 strict), 1 warning; final, clean** | HEAD `a29a35b` (reviewed commit), 0 changed paths | seven-file selection (Acceptance) | `runs\20261028T001920081Z_b4119c_a29a35b1` |
| 2026-10-28 00:17 | PASS, 149 passed, 2 xfailed | 3f0df00 + dirty = a29a35b content | same | `runs\20261028T001750365Z_6a1313_3f0df006` |
| 2026-10-28 00:14 | PASS, 149 passed, 2 xfailed | round-2 draft before the cap-loop guard | same | `runs\20261028T001452467Z_b7ef48_3f0df006` |
| 2026-10-28 00:08 | **PASS, 148 passed, 2 xfailed (A1/A2 strict), 1 warning; clean** | HEAD `3f0df00`, 0 changed paths | seven-file selection (Acceptance) | `runs\20261028T000809455Z_5679f7_3f0df006` |
| 2026-10-28 00:06 | PASS, 148 passed, 2 xfailed | e6c46b6 + dirty = 3f0df00 content | same | `runs\20261028T000605481Z_aa10b6_e6c46b6d` |
| 2026-10-28 00:00 | FAIL, 10 failed, 138 passed, 2 xfailed | intermediate | same | `runs\20261028T000037807Z_2d1651_e6c46b6d`: 10 old fixtures whose inputs the new rule legitimately refuses; edits listed in the Log |
| 2026-10-27 23:57 | **RED as intended: FAIL, 38 failed, 25 passed, 2 xfailed** | e6c46b6 engine (`epo/2`) + new/converted tests | `python -m pytest tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py -rxX` | `runs\20261027T235720248Z_207d2b_e6c46b6d`: missing refusal_rule, OPTIMAL vs DEGENERATE, epo/2, no limit constant, S4 pin, F-7 raise; no collection errors |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 3f0df00 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`), read only; `outputs\tasks\T-005\REVIEW_1.md`, probe `review_probes\probe1.py` | **ACCEPT WITH CHANGES.** No blocking or high findings. Maths complete: in 20000 random draws, no OPTIMAL result had gross > 10 or a non-positive scale. The exact inclusive limit is defensible: 10.0 is accepted, 10+1ulp is refused. DEGENERATE + `refusal_rule` with record SUCCEEDED fits the documented classification. The test edits keep or strengthen meaning; the seed changes show earlier tests ran on inverted portfolios. Medium (ESCALATE): ~35% of random draws are now refused, the cost of the owner policy. Low: "prior-plus-tilt" at L42; an accepted-run test passed in both branches; negative gamma on refusal; the cap sweep did not count refusals; the S4 bound test was vacuous; [1.5e308,-1.5e308] UNDEFINED with s = 0. ESCALATE: the simple-form conformance claim rests on T-004 (CRAN; paper not read) | Medium: recorded as a SPEC limitation and in the docstring (owner policy, not a defect). Every Low item fixed in `a29a35b`: `normalisation_scale` with gamma None, classification order, an unconditional seed-8 test, refusals counted with a guard, a non-vacuous S4 (91/91 DEGENERATE). Conformance text cites CRAN, T-004 H1-H3/R1 and "paper text not read" |
| a29a35b | same reviewer, targeted re-review (appended to REVIEW_1.md; `probe2.py`) | **ACCEPT.** Each disposition verified. The 20000-draw counts are unchanged (13092 OPTIMAL / 6908 DEGENERATE) with no bad case, and the boundary probes are unchanged. Residual note: `tilt_l1` may be inf in the diagnosis (used only for the zero-signal test). The reviewer also ran the EPO files with PYTHONPATH set to the worktree src: an observation, not a stamp | Accepted; residual recorded |

## Log (newest first)
- 2026-10-28 00:27 UTC lead (integrator, owner authorisation 2026-10-28): `claude/egx-quant-lab-build-xrej1s` fast-forwarded
  `a699c53` -> `33ec10d` (T-004 + T-005; main was clean; reviewed commit `a29a35b` is the last code-changing commit with a
  clean PASS stamp; no listener on 8799/8765). Post-integration check in detached `AQR-EGX-wt/T-005-check` at `33ec10d`:
  **PASS, 149 passed, 2 xfailed**, `runs/20261028T002659757Z_a57316_33ec10d7` (under `outputs/tasks/T-005`). Not pushed. This line is recorded in
  `task/T-006` (bookkeeping), because `task/T-005` is integrated.
- 2026-10-28 00:25 lead: re-review ACCEPT; T-005 ACCEPTED (acceptance items met: RED stamp, repaired tests, clean
  PASS on the reviewed commit, independent review and re-review).
- 2026-10-28 00:10 lead: implementer (Sonnet `egx-implementer`) work committed as `3f0df00`.
  - Files: `epo.py`, `test_quant_epo.py`, `test_quant_epo_independent.py`, `test_quant_epo_t005.py` (new, 24 tests).
  - Edits to `test_quant_epo.py`, as the implementer reported them (detail in
    `outputs\tasks\T-005\IMPLEMENTER_LOG.md` and the implementer report):
    1. `epo/2` becomes `epo/3`.
    2. The zero-net-tilt test asserts DEGENERATE under either new rule, with the numbers in the reason. The old
       wording came from the removed `DEGENERATE_TOL`.
    3. The infeasible-cap test moves from seed 3 to seed 5, plus a premise `tilt_sum > 0`.
    4. The cap-projection sweep asserts that each refused draw is DEGENERATE, then replaces it, until 200
       projections per cap are checked.
    5. The singular covariance at omega 0.01 is now asserted DEGENERATE by gross exposure: 14.1 > 10, computed in
       numpy first.
    6. The numerically singular test uses `mu = (mean + .001)*252`, and the noise-mean case is asserted refused.
    7. The training-rows test moves from seed 5 to seed 8.
  - Edits to the independent file:
    - D-e as designed.
    - Seeds 5/6/7 become 8 in L1/L2/L3: those synthetic panels now have s < 0. Before T-005 they produced inverted
      portfolios, so earlier tests ran on them.
    - The weight fetch in `test_S2_default_run_must_not_concentrate` is now conditional; the assertion is unchanged.
  - A1/A2 assertions are unchanged.
  - Independent review requested.
- 2026-10-28 lead: worktree created from `f12fa64`; T-006 opened (bookkeeping); design D-a..D-e recorded. Haiku
  (`egx-scout`) inventory saved as `outputs\tasks\T-005\INVENTORY.md`.

## Next action
1. Integrate `task/T-005` locally by fast-forwarding `claude/egx-quant-lab-build-xrej1s`, which also brings in T-004.
2. Run the seven-file selection in a detached `AQR-EGX-wt\T-005-check` with `-ExpectBranch DETACHED`.
3. Start T-006 from the T-005 tip.
