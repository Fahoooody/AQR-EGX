# T-116 — Competition return rehearsal

Status: REVIEW (independently approved, ready for authorized local integration)
Branch: task/T-116
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-116
Base: fbe47ad
Writer: Codex Desktop / GPT-6

## Owner direction

27 November 2026. The competition has no organizer-imposed strategy restrictions and the only scoring objective is the highest return. Short selling is permitted by the competition per the earlier owner decision. The evaluation compares cumulative percentage return on the same capital and dates after the costs actually modeled. Borrow, fill constraints and venue/account availability describe what is executable. They do not affect the scoring formula. This task is research and paper rehearsal.

## Scope and acceptance

- Replay fixed, named candidates through the existing continuous book on the same dated slice. Compare with idle cash and rank by terminal net return only. Preserve exact ties and show withheld results and warnings.
- Run a fixed synthetic comparison at base and stressed costs. Preserve the inputs, result and provenance in task evidence.
- Census the latest retained research-home snapshot read-only. Preserve the existing real-report calendar and data verification requirements. Report the specific gaps to a first real forward scorecard.
- Leave the main checkout to its current writers. Use the standard stamped task checks and an independent read-only numerical review of the final code commit.

## Verification

The clean code commit `a47f774f4d26565ddc12312e86316eee9b3233ac` passed 56 focused tests via `verify.ps1` with zero failures, skips or changed paths. Evidence is under `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-116/runs/20261127T144021634Z_229e6e_a47f774f/` (`stamp.json`, `junit.xml` and `run.log`). Coverage includes fixed comparison, tied ranks, omitted dates, whole-market scoring-date gaps, a stale mark on one held security, continuous fills and settlement, forward scorecard, and the existing hypothetical shorting gates.

Independent numerical review requested calendar preflight on `cd4edde`, then approved `a47f774f` after the fix. See `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-116/REVIEW.md`.

## Next action

Integrate the reviewed branch through the repo's normal local acceptance once the main checkout is clean and integration ownership is recorded. Real competition trial stays open. The retained v14 home has 560,896 staged rows and zero admitted price bars. Verify sessions, admit suitable data, and freeze dates, valuation basis, candidate set and execution inputs before ranking a real forward window. The replay is long-only. T-101 short-enabled scenarios remain hypothetical until account terms and a suitable portfolio engine are available. See `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-116/COMPETITION_READINESS.md`.
