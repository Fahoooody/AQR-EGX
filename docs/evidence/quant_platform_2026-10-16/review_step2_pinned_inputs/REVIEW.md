# Review: step 2, pinned price inputs (`staged-selection/1`), uncommitted on HEAD 70c8f77

Reviewer: egx-reviewer (Opus 5.5), read-only. Scope: src/egxlab/quant/panel.py, src/egxlab/quant/workbench.py (git diff) and
the untracked tests/unit/test_staged_panel_pinning.py. Owner WIP ignored.

Scratch trees in this folder: `cur/` (working tree copy), `head/` (same, but panel.py and workbench.py from
`git show HEAD:`), `mut/` (mutation tree, restored after each mutant). Probes: `probe_digests.py`, `probe_behaviour.py`,
`mutate.py`. Data written only under `demo/`, `tmp2/`.

Baseline (cur): new file + test_quant_core + test_quant_review_ac3f16f + test_quant_review_6efed4a +
test_event_source_selection: **63 passed**. New file alone in `mut/`: **10 passed** (before every mutant).

## Findings

**No HIGH or MEDIUM findings.** The selection, refusal, no-mixing and identity logic behaves as the lead claims.

| # | Sev | Status | Location | Scenario | Smallest fix |
|---|---|---|---|---|---|
| F1 | LOW | CONFIRMED | src/egxlab/quant/panel.py:271-277 (`_utc`) | A series whose `fetched_at` is a valid ISO time near the datetime range limit (e.g. `0001-01-01T00:00:00+01:00`) raises `OverflowError` in `astimezone`. This applies to any SUITABLE candidate of the ISIN (the sort key reads every candidate), so one odd row stops the whole panel. `run_experiment` does not catch it, and the API only catches ValueError/TypeError, so it surfaces as an unhandled error and not as a REFUSED panel. Probe: `P2 overflow in staged_panel raises OverflowError`. Pathological input; the collector writes real UTC times. | Use `except (ValueError, OverflowError)` in `_utc`. |
| F2 | LOW | CONFIRMED | panel.py:375 | A missing or unparseable `fetched_at` is recorded as `fetched_at_utc: "0001-01-01T00:00:00+00:00"`, a made-up instant presented as a recorded input (probe P6; `knowledge` says `"None"`). This matters for the owner's "record the actual inputs". Today such a series is unlikely to be SUITABLE (collection skips captures without a fetch time). | Record `None` when parsing fails, e.g. a `_utc_or_none` helper; keep the `datetime.min` sentinel for the sort key only. |
| F3 | LOW | CONFIRMED | workbench.py:223-228 and the docstring/spec claim "reproduces ... or is refused" | A replay pins the series ids, but the panel's masks come from provider events of *every* series of the ISIN, plus issues and the calendar. After a new capture of the same ISIN with a provider SPLIT is staged, replaying an older record gives SUCCEEDED, `new=True`, a **different experiment id**, the same series_ids and masks `['2025-02-04']`. It is neither reproduced nor refused. Not a hidden collision: the digest changes and the masks are recorded. But the replay contract holds only "store unchanged", as the spec says in parentheses, and the code does not say so. | Document the limit in `replay_panel_spec`'s docstring ("series are pinned; masks, issues and calendar are re-derived, so a changed store yields a new id"). Optionally have the caller compare `panel.digest` with the record's digest and report the difference. |
| F4 | LOW | CONFIRMED (mutants) | tests/unit/test_staged_panel_pinning.py:157-171 and the fixtures | The tests do not cover four claimed behaviours. (a) `build_panel` validation: `PanelRefused` subclasses `ValueError`, and every bad input also fails later, so removing the validation (M13) still passes. The practical difference is that a malformed pin now yields a *recorded* REFUSED experiment instead of "nothing recorded". (b) The fetched_at element of the tie key (M8): the twins share fetched_at. (c) UTC normalisation of the recorded `fetched_at_utc` and naive-as-UTC (M14, M15): the fixture time is already canonical UTC. (d) Replay refusal of a pre-`staged-selection/1` staged record (M16): only `panel=None` is tested. | Add: a build_panel case asserting `type(e) is ValueError` (not PanelRefused) for `{A: 5}`/`{B: "x"}`; twins differing only in fetched_at (`...Z` vs a later `+02:00`) in both orders; a fixture with `+02:00` asserting the recorded UTC string; a record with staged provenance lacking `selection_policy` -> ValueError. |
| F5 | INFO | PLAUSIBLE | panel.py:271 vs staging/collection.py:255 `_fetched_instant` | A second fetch-time parser has different conventions: `_utc` treats naive times as UTC and unparseable ones as earliest; `_fetched_instant` treats naive as *local* and unparseable as latest. Both are internally consistent, and the ordering purposes differ (the newest series is preferred here). CLAUDE.md asks to reuse existing code. | Either reuse `_fetched_instant`, inverting the sentinel, or note the deliberate difference in `_utc`'s docstring. |
| F6 | INFO | PLAUSIBLE | panel.py:338-342 | "Incompatible sources": currency, price_basis and basis_status must match across the chosen series, but different *sources* (e.g. EGX_PUBLIC_BETA for one ISIN and another provider for a second) may share a panel. Each is recorded per security, so nothing is combined *within* an ISIN. This matches the spec; the owner should know that cross-source panels are allowed. | None required; mention it in the log/handoff. |
| F7 | INFO | CONFIRMED | panel.py:338 | A pin cannot bypass the checks, because they run on the chosen set after pinning. With pinned A (UNKNOWN basis) and unpinned B, if B's best series is RAW but an UNKNOWN B series exists, the panel is **refused**; it does not fall back to the compatible B series. Safe, but the owner must pin B explicitly. | None; optionally say so in the refusal text. |
| F8 | INFO | PLAUSIBLE | run_experiment (workbench.py:~258) | When the pinned and unpinned specs resolve to the same series, the second run returns the first record. Its `pinned` flag then describes the *first* run, not the current request. This follows from the lead's identity decision. | None. |

## Claims

| Claim | Verdict | Evidence |
|---|---|---|
| P1 pins honoured only if they exist, belong to the ISIN and are SUITABLE_LIMITED in the same matrix call; unknown/foreign/NOT_SUITABLE/unrequested refused; API/CLI paths | **CONFIRMED** | Code: one `usage_matrix` call; checks at panel.py pin branch. Mutants M1, M6, M7, M18 killed. Probe: `None`/`""` pins refused by staged_panel ("does not exist") and `None`/list values refused by build_panel (ValueError). `QuantRunIn.panel: dict[str, Any]` passes `series_ids` unchanged to `run_experiment` -> `build_panel` (quant_view.py:152); the CLI passes the JSON panel the same way (cli.py:513). The GUI does not send pins (no GUI change, as specified). |
| P2 deterministic, store-order independent tie-break, also for equal keys and missing/malformed fetched_at | **CONFIRMED** (one LOW caveat, F1) | Probe, both insertion orders: same instant as `Z` vs `+02:00`, naive vs aware, missing vs malformed and later-wins all give the same choice. series_id is unique, so the key is a total order. M2 and M9 killed. F1: overflow-range offsets crash. |
| P3 currency/price_basis/basis_status enforced, never bypassed by pins | **CONFIRMED** | The check runs after selection on all chosen rows (pinned included). M3, M10, M11 killed; probe P3 (pinned A + RAW B) refused. |
| P4 synthetic and demo digests byte-identical to HEAD; staged changes only via recorded fields; excluding `pinned` cannot collide; records untouched; marker adequate | **CONFIRMED** | `probe_digests.py` run under `head/` (HEAD panel.py/workbench.py) and `cur/` on the same demo store gives identical synthetic (3 configs) and demo digests (`b81cafdf...`). The digest drops only `pinned`; `series_ids` and per-security `series_id`, capture, raw hash and data are still hashed, so different input sets cannot share a digest. M4 killed. No code rewrites stored records (`qhome.save` appends). The marker is adequate: `selection_policy` is inside the hashed provenance, so every new staged digest differs from every pre-change one. `PANEL_VERSION`/`describe().version` still read `research-panel/1` for both semantics, and the policy field is the only discriminator. Re-running an old staged spec creates a new experiment id, which is the intended versioned change and should be stated in the log. |
| P5 replay reproduces the id (pinned and unpinned) and refuses if the series becomes unsuitable; missing series id | **PARTLY** | The new test plus M4/M5 confirm reproduction and the unsuitable refusal. Probe: a recorded series id missing from the store gives REFUSED "pinned series ... does not exist" (recorded as a REFUSED experiment). A changed store (new capture of the same ISIN) gives a new id, not a reproduction or a refusal (F3). Pre-policy records: ValueError by code, untested (F4d). |
| P6 capture_id, raw_sha256, fetched_at_utc, event_selection from the payload | **PARTLY** | capture_id comes from `payload.provenance.capture_id` (collection.py:490 and collector_bridge write it there), raw_sha256 from the payload, and event_selection's four fields from `provenance.event_selection` (collection.py:654). M12 killed. fetched_at_utc is normalised from `payload.fetched_at` (= the capture's `fetched_at_utc`, collection.py:628), but it records a made-up `0001-01-01` when missing (F2), and its normalisation is untested (M14, M15 survive). |
| P7 tests test what they claim | **PARTLY** | 15 of 19 mutants killed against a passing baseline. Survivors: M8, M13, M14, M15, M16 (F4). The demo half of "synthetic_and_demo_panel_digests_are_unchanged" asserts only synthetic digests; the demo digest was verified here by probe instead. |

## Mutation table (tests/unit/test_staged_panel_pinning.py; baseline 10 passed)

| Mutant | Result |
|---|---|
| M1 drop foreign-ISIN check | KILLED |
| M2 no sort (store order) | KILLED |
| M3 skip currency check | KILLED |
| M4 hash `pinned` in digest | KILLED |
| M5 replay returns only pinned ids | KILLED |
| M6 drop unrequested-pin check (staged_panel) | KILLED |
| M7 drop NOT_SUITABLE check for pins | KILLED |
| M8 drop fetched_at from tie key | SURVIVED |
| M9 drop series_id from tie key | KILLED |
| M10 skip price_basis check | KILLED |
| M11 skip basis_status check | KILLED |
| M12 event_selection read from payload top level | KILLED |
| M13 drop build_panel series_ids validation | SURVIVED |
| M14 record raw fetched_at string | SURVIVED |
| M15 naive fetched_at as local time | SURVIVED |
| M16 replay without selection_policy check | SURVIVED |
| M17 no selection_policy in provenance | KILLED |
| M18 ignore pins (unpinned path) | KILLED |
| M19 `pinned` always False | KILLED |

Tool calls: 24.

## Lead disposition (2026-10-18; not part of the independent report)
Implementer egx-implementer (requested sonnet); reviewer egx-reviewer (requested opus).
Lead decision before review: a panel's identity is its actual inputs; the per-security pinned flag is recorded but excluded from the digest, so replaying an unpinned run reproduces its id.
- F1 LOW: FIXED (_utc catches ValueError and OverflowError; an odd fetch time never raises out of staged_panel).
- F2 LOW: FIXED (unreadable or missing fetch time recorded as fetched_at_utc None; the sentinel is used for sorting only).
- F3 LOW: FIXED (replay_panel_spec documents that it reproduces only on an unchanged store; test: a later capture with a split gives a different, visibly recorded digest and experiment id, never a silent identical one).
- F4 LOW: FIXED (tests for build_panel ValueError with nothing recorded, fetch-time twins in both orders, UTC normalisation of +02:00 and naive times, refusal to replay a staged record without selection_policy, demo digest formula).
- F5-F8 INFO: noted (duplicate UTC parsing helper; panels may mix sources across ISINs, recorded per security; a pinned incompatible series refuses rather than falls back; first-recorded pinned flag wins for identical inputs).

Checks: 9 affected files 102 passed; synthetic and demo panel digests identical to HEAD on a fixed scratch store (implementer and reviewer probes). Full suite: see the commit message.
