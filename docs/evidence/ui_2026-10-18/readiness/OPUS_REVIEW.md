# Independent review: reconciled data-readiness UI integration (READINESS_INTEGRATION.patch vs HEAD 9952934)

Reviewer copy: `outputs\review_readiness_integration_20261018\web` (own `git archive HEAD web` + patch, node_modules junctioned).
Worker copy at `%TEMP%\qri\int` not used.

## Checks run on my copy (CONFIRMED)
- `npx tsc --noEmit`: exit 0.
- Full `npx vitest run` (before my probes were added): 25 files, 293 tests passed.
- `npm run build`: exit 0, only the two existing warnings (chunk > 900 kB, System.tsx dynamic import). `dist/` = index.html, favicon.svg, 5 assets; no `readiness-demo` / `src/demo` string in any asset.
- Commit simulation (scratch git repo, `core.autocrlf=true` like the repo): apply + `git add` gives exactly 13 files, +2590/-93; registry.tsx nets to a 1-line hint change.
- Reviewer probes (left in the copy): `web/src/terminal/panels/review_probe.test.tsx` (3 tests), `web/src/terminal/review_vocab.test.ts` (1 test), all pass.
- Mutation checks (reverted afterwards): (1) render-time `Set` in BlockerList (the R1 bug) makes 8 readiness tests fail; (2) a scroll guard keyed on the selected id (the R2 bug) makes 2 tests fail. The tests catch both bugs.

## Findings
1. LOW, CONFIRMED: `web/src/terminal/readiness.ts:94-95`. An unmapped decision status is shown lowercased with spaces, next to a sentence that says "the code is shown as it arrived".
   - Scenario: `application_use.research_close_only = "SOMETHING_NEW"`. The card reads "something new", and the exact string `SOMETHING_NEW` appears nowhere in the page (probe: `inBody:false`). The uses table shows only `words()` = "SOMETHING NEW", and that table is folded.
   - The backend can only emit mapped statuses today (`matrix.py:166,169`), so this cannot happen now. No meaning is invented, but the sentence is false.
   - Not material under claim 6, which is about reason codes. It is still worth the 2-line fix: `label: raw`, plus the pinned assertion at `web/src/terminal/panels/readiness.test.tsx:568` changes to `"SOMETHING_NEW"`.
2. INFO, CONFIRMED: `web/src/terminal/panels/readiness.tsx:136-142`. With the real backend vocabulary, the "shared reason, written out once" path never triggers.
   - Recommendation issues arrive as `ISSUE:<kind>@<session|->` (`core.py:425`). Research issues arrive as `ISSUE:<kind>` (`matrix.py:154`). No other string is common to both lists.
   - Effect: one open issue gets one full block under each use. That is correct, only repetitive, and it is never dangling.
   - The claim-a fixtures use a string identical in both lists, which is synthetic. Nothing to fix. Know that the dedup is effectively dormant.
3. INFO, CONFIRMED: the patch file is CRLF-encoded.
   - `git apply --stat` reports +3094/-597, and registry.tsx shows as a full 139/139 rewrite. `readiness.test.tsx` lands with mixed line endings in the working tree.
   - Under the repo's `core.autocrlf=true`, `git add` normalizes this to the intended +2590/-93. The worker note's "LF" is wrong about the artifact, but the result is the same.
   - Fix: none needed. Check that `git diff --cached --stat` shows 13 files, +2590/-93, registry.tsx 2 +-, before committing.
4. INFO, PLAUSIBLE: `web/src/terminal/readiness.css:66-67`. Two unscoped `table.dt` rules restyle every DTable in the app: the selected-row symbol turns accent-coloured, and rows get a focus-visible outline. Visual only, with no logic impact. Scope them under a readiness wrapper if that is unwanted.
5. INFO, PLAUSIBLE: `web/src/terminal/panels/candidates.tsx:216-221`. On a wide screen, the first pick of an uncached history scrolls to "nearest" while the loading line is shown. The detail then grows below the fold. UX only; narrow screens use `start` and are unaffected.
6. INFO, CONFIRMED: test gap. The positive raw-check branch ("Verified by this application") was asserted at HEAD (`candidates.test.tsx`, old `i[6]`). The delivery removed the list column, and nothing asserts that branch now. Suggest one assertion in the provenance test.

No HIGH or MEDIUM findings.

## Claims
| # | Claim | Verdict | Basis |
|---|---|---|---|
| 1 | StrictMode: one full explanation per distinct blocker, no dangling refs | CONFIRMED | Probe: StrictMode + 2 rerenders, backend-shaped codes plus duplicates in and across lists. Each distinct code has exactly 1 full block, and the 4 refs all resolve. Mutation (1) caught. strict_probe.cjs is not directly adaptable (signature changed from `seen` to `elsewhere`), so it was replaced by this full-panel probe. A reference only arises from a code in `recBlockers`, whose first occurrence is always rendered in full, so it cannot dangle (readiness.tsx:87-88, 139-141). |
| 2 | Mobile re-pick scrolls; A→B and viewport change work; no extra mutation or refetch | CONFIRMED | Probe A, A, back, A, B, A: 6 scrolls, 1 list fetch, no `candidateAction`. Re-picking the same id: 0 refetches. A viewport change alone does not scroll. A→B→A re-reads A only when the cache is stale; the app sets `staleTime` to 60 s (main.tsx:10), as at HEAD. Mutation (2) caught. |
| 3 | Suitability and admission separate | CONFIRMED | Separate status functions and cards; the 4 claim-c tests pass; the SUITABLE wording says "not an admission for recommendations". |
| 4 | Missing evidence never shown as contradiction | CONFIRMED | Only a captured `CONTRADICTED` gets mismatch wording (readiness.ts:250-252). Ran the 5 outcome cases plus absent decisions. |
| 5 | UNKNOWN basis separate from any assessment | CONFIRMED | The "Price basis" metric and "Raw price basis" row come from `price_basis` only. "Basis outcome" is a separate echoed row. Tests ran. |
| 6 | Unknown reason codes verbatim, nothing invented | CONFIRMED for reason codes; PARTLY overall | Recommendation and research unknown codes are shown whole and unfolded, with the generic evidence line. The unmapped decision status is lowercased (finding 1, LOW, cannot be reached today). |
| 7 | No regression of the usability milestone; no backend, contract or data change; demo excluded | CONFIRMED | Only 13 `web/` files change: no schemas, api, System.tsx, Terminal, kit or backend file. The registry key and starters are unchanged; the hint is only a tooltip (Terminal.tsx:286). The existing usability, app, simple, modeChip and portfolioSwitch tests pass unchanged. The demo is not in `dist`. |
| 8 | Backend vocabulary table accurate | CONFIRMED | Spot-checked `core.py:406-447`, `matrix.py:128-179` and `candidate_integration.py:438-440`. All 16 recommendation and 11 research backend-shaped strings map to non-generic blocks (`review_vocab.test.ts`). NO_DATA and NO_STAGED_DATA are mapped but never emitted for candidates. "not the ISIN's candidate series" is suppressed by NOT_CANDIDATE. |
| 9 | Tests adequate, counts hold | CONFIRMED | tsc 0; 25 files / 293 passed; build OK. Both mutations are caught. Minor gap in finding 6. |

## Verdict
Commit-ready. Optionally first apply the 2-line finding-1 fix (`label: raw` plus its pinned test). After `git add`, confirm the staged stat is 13 files, +2590/-93.
