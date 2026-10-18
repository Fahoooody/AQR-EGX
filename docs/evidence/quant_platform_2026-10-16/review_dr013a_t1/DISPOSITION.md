# DR-013A stage T1: review disposition (lead, Opus 5.5 at medium effort, 2026-10-18)

T1 is the owner-verified transcripts for PDF captures without a text layer. Base: HEAD `9584990`. This folder holds copies of
the review evidence; the originals are in the session notes `local_727717e3-...`, which are read only.

| Folder | Contents |
|---|---|
| `round1/` | First independent review (`egx-reviewer`, Opus) of the pre-fix tree: `REVIEW.md`, probes `test_probes.py` (P1-P6), `mutants.py` (M01-M22) |
| `fixes/` | Re-review of the fixes (same reviewer, Opus) in rounds 2 and 3: `REVIEW.md`, probes `test_probes2.py` and `test_probes3.py`, mutant harnesses and outputs, console-gate probes |
| `lead/` | Lead specs and worker notes: `dr013a_t1_spec.md`, `dr013a_t1_worker.md`, `dr013a_t1_fix_spec.md`, `dr013a_t1_fix_worker.md`; the lead's extended 31-mutant harness and its results |

## Routing actually used (requested model = effective model as the client reported it)
- **Implementation:** a `general-purpose` agent with `model: sonnet`, given the verbatim rules of `egx-implementer`. The
  project agents were not registered when this session started outside the repo. It did fix rounds 1 and 2.
- **Review:** a `general-purpose` agent with `model: opus`, given the verbatim rules of `egx-reviewer`. It did the
  re-review and rounds 2 and 3, read only, writing only in its scratch folder.
- **Lead:** Opus at medium effort. Automatic model switching stayed off and was not changed.
- **Lead's direct edit:** the one-line R2-1 fix and its test (below), prescribed by the reviewer and then confirmed by it.

## Reproduction before the fixes
The round-1 probes P1-P6 passed on the pre-fix tree (6/6), which confirmed F1-F4 and F6. After the fixes all six fail,
which is expected, because they assert the old behaviour.

## Disposition
| ID | Sev | Finding | Disposition |
|---|---|---|---|
| F1 | MEDIUM | A truncated, scheme-less or case-changed footer URL passed the footer check | **Fixed.** `_text_ok` also refuses `://host` and `host/`, and a `://`-token that is a prefix of the host. Tests `test_f1_*`. |
| F2 | MEDIUM | Windows NUL stdin passed `isatty`: revoke wrote a REVOKE; verify crashed on EOF | **Fixed.** `_console_stdin()` requires `isatty` and, on win32, `GetConsoleMode`. Revoke needs `I REVOKE <12>`. EOF and Ctrl-C become refusals. Subprocess CLI tests: DEVNULL and the exact-phrase pipe give exit 2, `REFUSED:`, no traceback, nothing written. |
| F3 | LOW | ISSUER_REGISTERED was written against a registry entry whose transcript basis was revoked or superseded | **Fixed.** `record_notice` refuses `REGISTRY_SUPERSEDED:` (covers record, correct, withdraw and the CLI). |
| F4 | LOW | An exact retry of a superseding transcribe was refused | **Fixed.** The retry lookup now runs before the supersedes checks. Tests `test_f4_*`. |
| F5 | LOW | The `_isatty`, `_input` and `_append` hooks let in-process Python write a VERIFY | **Documented** in the module and function docstrings: the barrier is the worker rule, not the code. DR-013A s.1 is left unchanged (an approved decision record). Its sentence "refuses non-interactive use" is accurate for CLI stdin that is not a console; see L2 for the limit. |
| F6 | INFO | A UTF-8 BOM was refused as "presentation forms" | **Fixed.** It has its own BOM message. |
| F7 | INFO | `text_known_at` always equals `recorded_at` (M20 is equivalent) | **No change.** Equivalent while a VERIFY must precede use. |
| M05, M15, M18 | gap | Surviving mutants | **Closed** by tests `test_m05_*` (3 sha fields), `test_m15`, `test_m15b` and `test_m18_*`. The lead's extended harness (31 mutants) killed 29. M20 is equivalent. M14 (the whole-URL check removed) is equivalent for every host `check_host` accepts; for IPv6 and IDN hosts it is not, but those captures can never back a record (re-review finding 4, INFO). |
| L1 (re-review 1) | LOW | A footer wrapped after "www." backed a parent-domain registry entry | **Fixed (round 2).** Checks run on a whitespace- and ellipsis-squeezed copy, plus the host-prefix check. Test `test_l1_*`. |
| L2 (re-review 2) | LOW | A hidden console (`< CONIN$` from an agent shell) passes the gate, then blocks on the phrase; nothing is written | **Deferred to the owner; docstrings corrected.** The proposed `GetConsoleWindow() != 0` check is untested in the owner's Windows Terminal and could lock the owner out. The failure is a hang with no write. Owner decision needed. |
| L3 (re-review 3) | LOW | The write-time registry check did not re-hash or check ambiguity | **Fixed (round 2).** `load_transcript_for_use` runs for each registry transcript. Tests `test_l3_*`. |
| R2-1 | LOW | Round 2's squeezed `host/` search refused `www.cibeg.com / Hotline` | **Fixed (lead, prescribed by the reviewer).** The squeezed copy is searched only for `://host`. Test `test_r2_1_*` failed before the fix and passes after. |
| INFO | INFO | A body URL with a scheme on the capture's own host (for example `https://www.cibeg.com/ir`) is refused by design | **Accepted, fail-closed.** The transcriber cannot transcribe such a page without the refused URL. Raise this with the owner when it occurs (possible DR clarification). |
| INFO | INFO | CORRECTION and WITHDRAWAL are also refused once the registry basis is revoked | **Accepted.** Consistent with the spec; re-registering unblocks them. |

## Checks
See `lead/checks.md` (written after the final run).
