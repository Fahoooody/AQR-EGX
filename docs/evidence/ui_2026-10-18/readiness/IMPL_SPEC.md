# Readiness UI integration: spec for egx-implementer (lead, 2026-10-18)

**Goal:** reconcile the isolated DeepSeek data-readiness UI plus the Qwen polish and repairs with the CURRENT AQR-EGX
frontend, in an isolated copy. Verify the claimed fixes with tests, fix material findings, and leave a final tree ready for
an independent review.

## Inputs (read only)
- **Delivery:** `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\qwen_readiness_ui_polish_20261018`. Read `CLAUDE_HANDOFF.md`,
  `DESIGN_CHANGES.md` §6 and `TEST_RESULTS.md`. Patches: `COMBINED_UI.patch` (13 files, from the original baseline
  `8903ee8`) and `QWEN_ONLY.patch` (only on top of the DeepSeek tree).
- **Reviews:** `outputs\review_qwen_readiness_ui_20261018\REVIEW.md` (R1 StrictMode, R2 re-pick scroll) and
  `outputs\review_deepseek_readiness_ui_20261018\{REVIEW.md,CORRECTION_PASS_ACCEPTANCE.md}`.
- **Repo:** `C:\Users\mofah\Desktop\AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`, HEAD `9952934`. It already carries
  the Simple-view pilot, usability milestone 1 and the LOW fixes. The working tree's `web/` equals HEAD. Do NOT edit the
  repo, and do NOT run vitest or a build in it: the live site serves `web/dist`.

## Lead's pre-check
- `COMBINED_UI.patch` passes `git apply --check` on `git archive HEAD web`.
- Of its 13 files, only `web/src/terminal/registry.tsx` changed in the repo since `8903ee8`, and the patch's hunk there only
  changes the `candidates` hint text.
- The usability milestone made the `candidates` panel a Data starter and added quick-open buttons, and tests may assert the
  old hint text.

## Work
1. **Integration copy:** `C:\Users\mofah\AppData\Local\Temp\qri\int`.
   - Run `git archive HEAD web` from the repo into it.
   - Junction node_modules: `cmd /c mklink /J C:\Users\mofah\AppData\Local\Temp\qri\int\web\node_modules C:\Users\mofah\Desktop\AQR-EGX\web\node_modules`.
   - Apply `COMBINED_UI.patch`. Do not apply `QWEN_ONLY.patch` as well; they overlap.
   - Reconcile anything that conflicts with the usability changes: the hint text, starters, quick-open, deep links
     (`?panel=candidates`), saved-layout behaviour, the Simple-view `#sys-candidates` inline mount, and the existing
     usability, app and simple tests. Existing tests must keep passing unchanged, unless a test asserts text the
     delivery deliberately changed: then update the assertion minimally and record why.
2. **Verify each claimed fix with an automated test on synthetic fixtures.** Reuse the delivery's tests, and add one where
   coverage is missing:
   - a. Shared blocker explanations stay visible under React StrictMode, including re-renders. Every distinct blocker
     has exactly one reachable full explanation, and no dangling "the same reason as under ;" text appears.
   - b. Mobile (narrow): pick A, go back to the list, pick A again. The detail scrolls into view a second time. A then B
     also works, and so does a viewport change.
   - c. Research suitability and recommendation admission are rendered as separate answers. One being suitable never
     implies the other.
   - d. Missing evidence is never presented as contradictory or conflicting evidence: absent is not equal to a conflict.
   - e. An UNKNOWN price basis stays separate from any recorded assessment. The raw basis is shown as UNKNOWN, and an
     assessment never replaces or upgrades it.
   - f. Unknown reason codes stay visible verbatim, without an invented explanation.
3. **Backend vocabulary check (read only).** Compare the reason, status and basis codes the readiness UI maps
   (`web/src/terminal/readiness.ts`) against what the current backend can emit for `/api/v1/staging/candidates` and
   `/api/v1/staging/candidates/{id}`. Search `src/egxlab/` (staging, quant price-candidate, notice-events / DR-013 code)
   and the API contracts/schemas. List the codes that are mapped but never emitted, and the codes that are emitted but
   unmapped. An unmapped code must fall through to the verbatim (f) path. Do not change backend code or contracts; record
   any mismatch.
4. **Fix material findings** in frontend files only, within the 13 delivery files plus minimal edits to existing tests or
   registry entries that reconciliation requires. Write a failing test first. Do not restyle or polish beyond the fix.
5. **Checks on the final copy:** `npx tsc --noEmit`, focused vitest (readiness, candidates, readiness.test.ts, usability,
   app, simple, modeChip, portfolioSwitch), full `npx vitest run`, and `npm run build`. Record exact counts. The repo's
   current suite at HEAD is 185 tests in 23 files.
6. **Output:**
   - the final reconciled patch against HEAD at `outputs\integration_readiness_ui_20261018\READINESS_INTEGRATION.patch`
     (repo-root relative, `web/` paths only; `git diff --no-index` or a scratch git repo in the copy is fine);
   - the list of changed files;
   - the worker note `outputs\integration_readiness_ui_20261018\WORKER_NOTE.md`, covering what was applied, the
     reconciliations, each verified claim with its test name, the vocabulary table, fixes, exact check counts, deviations
     and open questions.

## Hard limits
- No backend, contract, data, eligibility, ledger or research-home changes.
- No commits or git state changes in the repo.
- No network access and no package installs.
- Synthetic fixtures only.
- Do not run anything against the live server at 127.0.0.1:8765.
- The demo entry (`readiness-demo.html`, `src/demo/*`) must not enter the production build.
- No nested agents.
