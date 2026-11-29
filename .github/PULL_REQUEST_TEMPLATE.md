## Summary
<!-- Summarize what task T-XXX implements or fixes and why. -->

- **Task record:** `docs/tasks/T-XXX-...md`
- **Review verdict & stamps:** Link `outputs/tasks/T-XXX/REVIEW_*.md` and `verify.ps1` stamp IDs.

## Non-Inference & Safety Checklist
- [ ] Preserves two-clock PIT semantics (`available_at` and `recorded_at`) without forward leakage or silent date/price fabrication.
- [ ] Keeps unverified enrichment data strictly labelled `RESEARCH_ONLY`, `calendar_verified=False`, and `canonical_admitted=False`.
- [ ] Keeps `demo` vs `real` origin isolation intact and preserves manual-execution boundaries (zero live trading or credentials).
- [ ] Preserves `.claude/settings.json` and `.claude/settings.backup-2026-11-18.json` hashes untouched.

## Verification
- [ ] Python unit / invariant checks pass (`pytest`).
- [ ] Frontend checks pass (`npm --prefix web run typecheck`, `npm --prefix web test`, `npm --prefix web run build` with `0` warnings).
- [ ] Detached `verify.ps1 -Task T-XXX` passed on clean commit SHA.
