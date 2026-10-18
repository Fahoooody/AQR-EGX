# Independent review of Qwen UI polish — 2026-10-18

Disposition: useful layout improvement, but two interaction/rendering repairs are needed before integration. Preserve the previous corrected DeepSeek baseline. Do not apply either Qwen patch to the main repository yet.

## Verified

- All 53 QWEN_DELIVERABLES.sha256 entries match current file hashes.
- COMBINED_UI.patch headers contain only the 13 expected frontend paths; the Qwen handoff identifies five polish changes on top of DeepSeek.
- TypeScript no-emit check passes.
- Inspected the saved desktop detail screenshot: decisions are earlier, session count has its own column, verbatim reasons and secondary tables are expandable. This is inspection of an existing image, not new live browser verification.
- Existing full-suite run attempted here initially failed at infrastructure/import setup: 16 suite-load failures from missing Vitest temporary transform files, with 76 tests passing. This does not establish 16 product defects. A serial rerun with a dedicated reviewer temp directory was started separately; final outcome recorded in TEST_RERUN.md.

## R1 — shared mutable render state removes the only full blocker explanation

File: web/src/terminal/panels/readiness.tsx, BlockerList / ReadinessAnswers.

ReadinessAnswers creates a Set and passes it to child lists. BlockerList mutates that prop during render (`seen.add`). React Strict Mode invokes rendering more than once; the second invocation sees the populated Set and emits a reference instead of the original full block. The recommendation list has no seenUnder, so the reference is also dangling.

Independent reproduction: strict_probe.cjs extracts the delivered BlockerList function unchanged through the TypeScript AST and renders it using actual React StrictMode/Testing Library. Only the full-block child is replaced by a simple marker, making the branch outcome observable. Result: full_blocks=0, reference_rows=1, text=`Cross-source conflict — the same reason as under ; written out once there.` The delivered web/src/main.tsx enables StrictMode. This is a demonstrated rendering defect, not a screenshot preference.

Fix: compute cross-group reference decisions without mutating shared state during render. Every distinct blocker must retain one reachable full explanation. Add StrictMode regressions for a recommendation-only blocker and a shared blocker, including rerenders. Assert full evidence and reason content, not merely textContent counts.

## R2 — reselecting the same history does not scroll again

File: web/src/terminal/panels/candidates.tsx, pick/backToList and scrolling effect.

Source-level finding: pick sets wantScroll.current=true and calls setSel(id); the effect depends only on sel and narrow. Back to the list scrolls without clearing sel. Selecting the same id after returning does not change either dependency, so the effect is not scheduled and the requested detail scroll does not occur. No full-app browser reproduction was performed here.

Fix: repeated user selection must trigger the intended scroll even when the ID is unchanged. Preserve selection, query caching and confirmation boundaries. Add a regression: pick A, return to list, pick A again, observe another detail scroll; also cover A to B and viewport changes. Do not introduce a mutation or unnecessary re-fetch to make scrolling happen.

## Scope

No backend, eligibility, source-selection or financial-rule changes. Avoid another general polish pass. Repair these two issues, regenerate both patches and hashes, and verify in the normal StrictMode-enabled app shell or an equivalent synthetic harness. Do not use the demo entry alone as proof that StrictMode behavior works.
