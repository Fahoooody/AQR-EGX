# T-119 — Competition strategy discovery and source boundaries

Status: DONE (integrated locally and verified)
Branch: task/T-119
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-119
Base: 59f509c
Reviewed code: ac8581f6668c393ad1eaf2bdc0fdd47bc6406ea0

## Goal and owner decision

The owner asked to apply the five-tool shortlist after confirming that AI authors the competition strategies and competitors leave the data untouched. The competition is scored by cumulative net return.

## Results and scope

- The normal `explore` command now supports a competition campaign with dated strategy sources. It rotates source excerpts, reserves room for its earlier development feedback, validates declarative proposals, groups structurally related variants and resumes bounded runs. Mock proposals are confined to fixture verification.
- The evaluator pins bar revisions, replay sessions, rule versions, identities, actions and fees. Each round checks the lock and opens a consistent read-only view. Development uses as-of inputs. Duplicate detection and statistical feedback are scoped to the campaign, and the final-period outcomes stay out of the proposal.
- Chronological folds select candidate variants by compounded net return after modeled costs. Historical development statistics use stitched fold returns. The reviewed continuous contest rehearsal remains separate on T-116, and real forward evaluation still needs admitted EGX data.
- The implementation applies the workflow ideas from RD-Agent, AlphaAgent, AlphaGen, Qlib and Freqtrade in AQR's native evaluator. See [the usage guide and project mapping](../research/competition_strategy_discovery.md). Upstream packages, paid calls and real-data experiments were outside these runs.

## Checks

- Clean-commit affected suite: **97 passed**. [PASS stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/runs/20261127T195752533Z_cd2cb3_ac8581f6/stamp.json>).
- Clean-commit normal CLI smoke: **both demo rounds ACCEPTED**, the second resumed at iteration 2, and the final window stayed UNTOUCHED in the fixture. [PASS stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/runs/20261127T195851588Z_1246f6_ac8581f6/stamp.json>) · [Smoke log](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/runs/20261127T195851588Z_1246f6_ac8581f6/run.log>).
- Both tests used isolated demo homes with zero changed task-worktree paths. The stamps flagged an unattributed external change under the main checkout's live data path. The test homes did not use that path. Earlier failed runs retain the fixture corrections in their logs.

## Review

Independent Codex GPT-6.2 Astra review of `a05994f` required changes. The reviewed repairs cover snapshot drift, late revisions, cross-campaign feedback, and source list crowding. The reviewer confirmed **APPROVE** on `ac8581f6668c393ad1eaf2bdc0fdd47bc6406ea0`. [Review receipt](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/INDEPENDENT_REVIEW_RECEIPT.md>).

## Next action

Use the integrated discovery workflow when approved EGX replay data are ready. T-116 and real forward performance are separate competition work.
## Owner approval

The owner said “intigrate” in response to the reviewed T-119 candidate. Codex Desktop will integrate it locally and rerun verification from the integrated commit. The pre-existing Claude settings edits are outside the task diff.
## Local integration and detached acceptance

Fast-forwarded the integration branch from `59f509c` to `0d73ffe`. Compared with reviewed code `ac8581f`, the integrated commit differs only in this task record. The two pre-existing Claude settings files retained their original status and bytes.

- Affected research verification passed **97 tests** on the integrated commit in `T-119-check`. [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/runs/20261127T203937011Z_c6319d_0d73ffee/stamp.json>).
- The integrated command completed two demo research rounds, resumed at iteration 2 and left the fixture final window untouched. [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/runs/20261127T203938798Z_22d98c_0d73ffee/stamp.json>).
- Both checks used detached isolated demo homes with zero changed paths and no state differences. The verifier again reported an unattributed change under the main checkout's live data path.
- [Local integration receipt](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-119/LOCAL_INTEGRATION.json>).
