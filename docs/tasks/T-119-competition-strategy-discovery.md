# T-119 — Competition strategy discovery and source boundaries

Status: IN_PROGRESS
Branch: task/T-119
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-119
Base: 59f509c

## Goal

Apply the reusable ideas from RD-Agent, AlphaAgent, AlphaGen, Qlib and Freqtrade to competition research. AI authors and iterates on declarative strategies. The evaluator owns chronological data access and scoring. Highest net return is the contest score.

## Scope and owner decisions

The owner asked to apply the shortlist after confirming AI-only strategy authorship, untouched competition inputs and point-in-time evaluation. Extend the existing bounded campaign and feature evaluator. Use the upstream workflows as references and record which behavior is applied. Keep runtime dependencies, paid calls, production data writes, shorting execution, live broker access, GitHub and scheduler changes outside the fixture trial. The AlphaGen license is unverified. Use independently implemented search rules and supported operators. T-116's competition replay remains on its own branch.

## Resources

Default isolated test home under the verification stamp. Existing DEMO/FIXTURE tests and recorded provider responses. Public upstream documentation and paper links. No production home or external datasets.

## Acceptance

- Run a dated-source campaign through its normal command and the existing resumable loop. Reject unavailable or unverified source dates and withhold raw contest data and final outcomes from the strategy author.
- Keep generated strategies declarative. Account for structurally related variants together and test bounded formula exploration with the same campaign budget as other proposals.
- Exercise point-in-time and changed-future-input invariance through the existing feature evaluator. Distinguish unseen forward evaluation from development scans.
- Verify through the repository wrapper and obtain independent read-only review of the code commit.

## Checks

Pending.

## Next action

Implement the competition opt-in on the current research campaign.
