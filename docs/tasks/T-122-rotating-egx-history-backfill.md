# T-122 — Use remaining EGX daily capacity for full-history recovery

Status: VERIFIED_AND_ENABLED_FIRST_RUN_PENDING
Branch: task/T-122
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-122
Base: 29c3f88

## Goal

The owner repeated the request to collect as much market history as the app can. Add a rotating official full-history step to the existing Windows collector sequence. First use seven morning slots without spending the evening reserve. Keep the native provider client, state lock, cap, cooldown and market publisher.

## Scope and acceptance

- Preserve the existing closing capture, normal history collection and market publication order. Add a bounded history sweep after the evening capture. Use the remaining daily EGX allowance, skip recent failed names, and rotate through the oldest full captures.
- Save a local run receipt and keep all new captures research-only. Treat missing and refused history honestly. Verify offline and review the exact code before activation.
- Attach the reviewed extension to the existing Task Scheduler action. Preserve the 19:30 trigger, expiry, recovery/wake flags and the original scripts. Save rollback evidence. Verify the new configuration and record first live scheduled execution separately.

## Checks and operation

- Seven live official EGX full-window requests succeeded on 28 November. The app publication added 225 dated closing-price records across seven securities, with 210 official chart histories visible. The manual run left 18 EGX requests for the evening. The source yielded daily research histories.
- The independent GPT-6.2 Astra reviewer blocked an unbounded history process. The repair limits and terminates the history process tree and invokes the original publisher directly. Final review approved code d37d775 and the documented combined launcher allowance of 2,040 seconds. Verification stamp 20261128T092314216Z_034a1c_d37d7759 passed all five cases on clean reviewed code.
- The installed versions passed both no-request dry runs. The existing Windows task readback is Ready and the trigger, principal and settings match the original. The first scheduled run is due 28 November 2026 at 19:30 Cairo. Existing schedule expiry is 4 December 2026 at 23:59:59 Cairo. Wake and missed-start recovery remain off.
- Evidence, original scheduler XML, deployed hashes and rollback evidence live at C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-122/OPERATION.md. Source remains on task/T-122. No push.

## Next action

Confirm that a real scheduled run produces the history receipt and a published snapshot. Review its selection, calls, successes and failed rows. Validate a recovered missed start when the next naturally missed trigger occurs.

## Ongoing recovery follow-up

The owner said “Just have it work backfilling all the information that we need.” Extend the existing local task beyond the December 4 cutoff and enable missed-start recovery. Preserve the single 19:30 trigger, wake settings, account, action, ordinary provider budgets and source boundaries. No manual run before the evening capture. Save and compare the original and applied XML, then verify the next trigger and run a no-request dry run. Live proof of the automatic continuation is still pending a scheduled execution.

Applied on 28 November Cairo. Only the cutoff (moved to 31 December 2099) and missed-start recovery changed in verified task XML. Readback is Ready with next regular run 28 November at 19:30 Cairo. The seven-step launcher dry run resolved the reviewed supplemental hook and issued no requests. The coverage census found usable saved official history for 212 of 222 mapped securities, with 18 requests reserved for the evening. See RECOVERY_SCHEDULER_ACTIVATION.json, RECOVERY_LAUNCHER_DRY_RUN.json and RECOVERY_COVERAGE.json in the task evidence.
