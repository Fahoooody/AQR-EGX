---
name: Research / Engineering Task (T-XXX)
about: Scope a bounded quantitative, data-enrichment, or UI task with explicit acceptance checks
title: "[T-XXX] "
labels: enhancement
---

## Goal & Scope
<!-- Define the exact hypothesis, pipeline change, or UI capability and out-of-scope boundaries. -->

## Acceptance Criteria & Invariants
- [ ] Preserves `RESEARCH_ONLY`, `calendar_verified=False`, and `canonical_admitted=False` honesty labels unless separately verified by primary-source evidence.
- [ ] External API calls obey quota caps, non-blocking locks (`collector-lock.sqlite`), and offline `dry_run` defaults.
- [ ] Covered by deterministic unit/UI tests, `verify.ps1 -Task T-XXX` stamps, and an independent Pro review.
