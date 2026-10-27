# T-002 — Independent verification of the delivered Hawkes residual-calibration repair

Status: READY (prepared 2026-10-27 by the T-001 lead; not started). Qoder's continuation is delivered; the owner has not accepted it.
Writer: none. This is a verification task. Engine code is read only; the verifier writes only the paths under Scope.
Verifier: a client and model other than the Qoder continuation, which made the repair. Qoder's own tests and its subagent review are not independent acceptance.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-002   Branch: task/T-002   Base: the T-001 setup commit S built from capture 2 (full SHA recorded in T-001's Log)
Resources: test-home
Frontend checks: not needed (no frontend change in scope; any needed change becomes a separate repair task)

## What is under review (delivered, captured 2026-10-27 13:22–13:25 UTC)
| Path | Git blob (in B and S) | SHA-256 of the captured working file (CRLF) | Last write (UTC) | Source |
| --- | --- | --- | --- | --- |
| `src/egxlab/quant/hawkes.py` | `88aa3d9e57df713bc311f3e31f231769232b90d2` | `bc06ffd871cd091a03b9d49c620a49def58ade196e8fe853e9ba7181a33e82a9` | 2026-10-26 23:06 | Qoder `evidence/hashes_p4_close.txt` and capture 2 (identical) |
| `tests/unit/test_quant_hawkes.py` | `d74153eb79b40790bd4bb7c0a5cd9cee3b11b682` | `69ad6071c5d1b28db7bfe0c5f4deb9957dd0e2d910f0e2e2346ac89d2b4d00b4` | 2026-10-26 23:10 | capture 2 |
| `src/egxlab/quant/tails.py` (read only, P1-A conventions) | `24f6fcfdd39e078e01fe4212b863652b2a2ceecf` | `f6f0ec6dfda44220d55c5178f08b34522c073cf904a618a44e1eaec34f3b4d66` | — | capture 2 |
| pre-repair `hawkes.py` (for the regression check) | — | `57c9c6e99e80f9d850dc67cbc6ac6ae9810c008defc32e3791df4430461a73aa` | 2026-10-26 12:27 | Phase 0 tar `workflow_setup_t001_rev3_20261027/preservation/` |

Blob IDs were computed on 2026-10-27 with `git hash-object` (autocrlf=true) from the main checkout's captured files, which
CheckBaseline proves equal to their blobs in B. Re-verify at the start in the task worktree: `git rev-parse S:<path>`
must equal the blob column, and `git hash-object <path>` of the checked-out file too. If any differs, stop.

What Qoder reports it delivered (attributed, not accepted), from `FINDINGS_AND_FIXES.md` §Priority 2 and
`evidence/p2/hawkes_review.md`:
- `ks_pvalue` is null by default, with `ks_pvalue_kind` and a note, and the descriptive statistic always reported;
- calibration by parametric bootstrap with refit (`calibrate_residual_ks`, `resid_n_mc`, `RESID_GOF_VERSION =
  "hawkes-resid-gof/1"`), with withholding when too few draws are usable (`WITHHELD_INSUFFICIENT_DRAWS`);
- negative or non-finite event times are refused.

## Goal
Establish, independently of the implementer's tests and review, whether those three behaviours are correct and honestly
labelled. Do not change engine code.

## Scope
Editable:
- `tests/unit/test_quant_hawkes_independent.py` (new), written from the method, not from the implementer's tests or
  helpers;
- this task file.

Read only: `hawkes.py`, `test_quant_hawkes.py`, `tails.py` (the P1-A conventions), Qoder's delivery folder.

Out of scope: editing engine code (a defect becomes a separate repair task), other engines, choosing an implementation
pilot.

## Acceptance
All checks use the AGENTS.md form:
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-002 -CommandLine "python -m pytest tests/unit/test_quant_hawkes_independent.py"`

- [ ] **Default output.** With `resid_n_mc = 0`, no p-value is presented as inferential: `ks_pvalue` is None, its
      kind names the reason, and the statistic is present.
- [ ] **Null calibration.** Simulate from known parameters, recording the seed, replications and Monte Carlo
      standard error. The calibrated p-value is approximately uniform under the null, by a stated test and
      tolerance. The naive same-data p-value is not, which confirms the original defect.
- [ ] **Withheld path.** With too few usable draws: p-value None, kind `WITHHELD_INSUFFICIENT_DRAWS`, a reason given.
- [ ] **Input refusal.** Negative or non-finite event times are refused as a domain refusal (REFUSED, not FAILED)
      through the workbench path.
- [ ] **Reproducibility.** The same seed gives the same result; different seeds stay within the stated Monte Carlo error.
- [ ] **Existing tests.** `tests/unit/test_quant_hawkes.py` still passes.
- [ ] **Old behaviour detected.** The independent test fails against the pre-repair `hawkes.py` (hash above), run in
      a scratch checkout through verify.ps1.
- [ ] Findings recorded under Review against the hashes above. Nothing is fixed inside this task.

## Outstanding programme work (recorded here so it is not lost; not part of T-002)
- **`epo` has no independent review.** Qoder's P2 review of `epo.py` is a self-review by the agent that repaired it
  (`evidence/p2/epo_review.md`; REMAINING_WORK §B2). The current `epo.py` hash is
  `14c6d1d5e7fc8485c214940f5f07db7279244a78e94d60e69f678f9ea4552659`.
- **The full repository suite has never been run** on this tree. Qoder ran only the quant selection: 556 passed,
  reported, not reproduced here (REMAINING_WORK §B1).

## Owner decisions
- 2026-10-27 13:30 Cairo: "Provisionally change T-002 to independent verification of Qoder's Hawkes calibration
  repair, subject to its final delivery." "Do not select a replacement implementation pilot yet."
- 2026-10-27 16:21 Cairo: "Update provisional T-002 to independent verification of the delivered Hawkes calibration
  repair." "Do not … treat Qoder's completion report as independent acceptance."

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-27 13:22 UTC | Tree equals Qoder's `hashes_p4_close.txt` for all 77 listed files; `hawkes.py` = `bc06ffd8…` | Claude (read-only) | `outputs\workflow_setup_t001_capture2_20261027\evidence\qoder_p4_close_vs_current.tsv` |

## Review
| Reviewed hashes / commit | Verifier (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

## Next action
Assign a verifier that is not the Qoder continuation (owner's choice of client/model), record it under Writer/Verifier,
then in `C:\Users\mofah\Desktop\AQR-EGX-wt\T-002` re-verify the identities table against `S` and write
`tests/unit/test_quant_hawkes_independent.py`. Not started.
