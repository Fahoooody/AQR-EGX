# T-150 — Phase 8: one-command reproducible paper compiler, and the integration branch for T-143..T-150

Status: INTEGRATED (fast-forwarded into `claude/egx-quant-lab-build-xrej1s` at e607d46 on 2026-12-02, owner-approved; not pushed)
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-150
Branch: task/T-150 — task/T-145 (T-143 + T-144 + T-145b/c + review fixes) + task/T-146 + task/T-147 + task/T-149
(+ T-149b) + task/T-148, plus the terminal-snapshot wiring (cbef849, 6488bcf) and the paper compiler (7599e24).
Resources: research venv; portable Quarto 1.11.9 (Typst 0.15.1) at `C:/Users/mofah/AppData/Local/quarto-1.11.9`
(zip sha256 eda220a2f39c392f622049de013ddf7b4dfdf019ba877f251be14ce43e5734d1); lakehouse_v2.

## What was built

- B17 (Sonnet, 7599e24) `src/egxlab/research/paper_build.py` + `egxlab paper build --home … [--snapshot] [--out]`:
  resolves one snapshot, refuses missing sections and overwrite, generates `results.json` from the section outputs, 9
  booktabs `.tex` + `.html` tables (maketables), 4 vector figures, `index.qmd`, `references.bib` (12 works actually
  cited), a data-driven limitations section, and `MANIFEST.json` (snapshot hash, every input hash, commit, package and
  Quarto/Typst versions, output hashes); renders PDF (Typst) and HTML with the portable Quarto.

## Real paper (canonical snapshot e51e63d1…c250)

`lakehouse_v2/derived/research_snapshot_20261202T060342691631Z/paper/20261202T113928Z/` — `_manuscript/index.pdf`
(12 pages) and `_manuscript/index.html`; paper_sha256 `d82c5492eef1debfd1dc90e4d15181cdfd5b86d535dc0895e2d53be2a3767d38`;
commit fc132be. Two earlier draft folders from failed runs (`paper/20261202T112949Z` partial, `paper/20261202T113635Z`
pre-fix) were left in place (outputs are append-only); `20261202T113928Z` is the canonical build. Lead read the PDF:
provenance, tiers by period, proxy-market label and Fama-MacBeth table render correctly.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 14:14 | PASS | `e607d46c` integrated, detached check worktree | frontend build | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T141416934Z_6f5c95_e607d46c/stamp.json>) |
| 2026-12-02 14:13 | PASS | `e607d46c` integrated, detached check worktree | Vitest 53 files / 748 tests | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T141334834Z_d60d77_e607d46c/stamp.json>) |
| 2026-12-02 12:59 | PASS | `e607d46c` integrated, detached check worktree | full backend suite `-m "not slow"`: 5,453 tests, 0 failed, 19 skipped | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T125948176Z_b71328_e607d46c/stamp.json>) |
| 2026-12-02 12:57 | PASS | `997b153a` + fix (committed next) | test_default_suite_isolation + test_release_runbook_and_licence_inventory + test_lakehouse_core (42) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T125733635Z_337dd3_997b153a/stamp.json>) |
| 2026-12-02 11:42 | FAIL | `997b153a` | full backend suite `-m "not slow"`: 5,453 tests, 2 failed, 19 skipped, 0 errors (both fixed above) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T114217432Z_260fc8_997b153a/stamp.json>) |
| 2026-12-02 11:37 | PASS | `fc132bec` + B17 (committed 7599e24) | test_paper_build (incl. a real HTML render) + test_paper_readiness (12) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T113758235Z_c8152c_fc132bec/stamp.json>) |
| 2026-12-02 11:08 | PASS | `3f0411f1` (all phases merged) | every new phase test file + tests/invariants + api_app + route coverage: 1,978 tests, 0 failed, 3 skipped | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T110858447Z_ca989a_3f0411f1/stamp.json>) |
| 2026-12-02 09:43 | PASS | `cbef8496` + follow-up | terminal snapshot wiring: API + frontend | see T-149 |

Full backend suite on the integrated branch (997b153): 5,453 tests, 5,432 passed, 2 failed, 19 skipped. Both failures
were repository-policy tests, not numerical: `test_lakehouse_core.py` hard-coded the protected main-checkout and
collector paths (now taken from `store._PROTECTED` / `store._PROTECTED_PART`), and `REUSE_AND_LICENCES.md` lacked the
`research2` extra and Perspective packages (section 10 added, licences from installed metadata; vectorbt is
Apache-2.0 + Commons Clause). Focused re-run PASS; the full suite was not re-run after this test/doc-only fix.

## Owner decisions needed before integration

1. ~~Integrate~~ done 2026-12-02 (owner: "Yes, merge it"); post-integration checks PASS above. Check worktree
   `AQR-EGX-wt/T-150-check` kept until the owner agrees to remove it.
2. CSP widening for Perspective (T-149).
3. Installing the `research2` extra into the shared interpreter, so the app itself can use skfolio/linearmodels/etc.
   (T-147); today those run in the separate research venv `C:\Users\mofah\AppData\Local\egx-research-py312`.
4. Quota-limited or terms-restricted data: more EODHD history, EGX bulk bulletin/history pulls under the collector
   budget, TradingView (tvDatafeed is GitHub-only and scrapes against TradingView's terms) (T-143).
5. Push (D5) — nothing has been pushed.

## Next action

Owner: decisions 2-5 above; push (D5) when approved; agree removal of old worktrees.
