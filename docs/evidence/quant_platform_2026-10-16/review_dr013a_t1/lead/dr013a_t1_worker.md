# DR-013A T1 worker note (Sonnet 5.5, 2026-10-18)

Files changed (nothing committed):
- NEW src/egxlab/ops/ca_transcript.py (transcribe, verify_transcript, revoke_verification, load_transcript_for_use, transcript_state, lineage)
- NEW tests/unit/test_ca_transcript.py (21 tests)
- src/egxlab/ops/ca_notice.py: _text_basis/_known_at, --transcript on register/record/correct/withdraw, schema ca-notice/2, new fields (quote_basis, transcript_ids, verification_ids, text_known_at) on records and registry entries, report transcript_lineage, CLI transcribe / verify-transcript / revoke-verification
- src/egxlab/staging/notice_events.py: evaluate(..., transcript_state=None), TEXT_BASIS_SUPERSEDED, REGISTRY_SUPERSEDED, lineage keys
- docs/WORKER_RULES.md and .claude/agents/egx-{implementer,reviewer,code-reviewer,scout}.md: one appended rule line each

Tests (focused, -o addopts="" -p no:cacheprovider): test_ca_transcript + test_ca_notice + test_owner_capture + test_event_source_selection + test_collection_adapter + test_staged_panel_pinning = 227 passed. test_ca_notice alone: 62 passed unchanged. No full suite.

Deviations / assumptions:
- transcript_state is a dict of sets only (not a callable).
- Order in evaluate: TEXT_BASIS_SUPERSEDED / REGISTRY_SUPERSEDED are checked before WITHDRAWN (spec: before other exclusions), after AMBIGUOUS and after overlap membership is built.
- Records freeze the VERIFY id used; a later re-VERIFY after a REVOKE does not revive older records (they stay TEXT_BASIS_SUPERSEDED until a CORRECTION re-points them).
- Registry entry is "current" only if it is the latest entry for its (isin, host), is a REGISTER, and its transcript/verification ids are current; report() always passes the state, so a v1 record whose registry entry was later revoked now reads REGISTRY_SUPERSEDED in reports (spec'd).
- Exact transcribe retry (same inputs, new produced_at) returns the existing sidecar and appends nothing.
- revoke_verification requires isatty only (no typed phrase), per spec.
- load_transcript_for_use checks supersession as direct supersedes only; verification must also match the transcript's text/render/source shas.
- Fixture PDFs are not byte-deterministic (MuPDF writes a random /ID), so tests create each PDF once per scenario. The "bytes-only clause" is a PDF comment appended after %%EOF.
- PyMuPDF imported lazily inside transcribe.
