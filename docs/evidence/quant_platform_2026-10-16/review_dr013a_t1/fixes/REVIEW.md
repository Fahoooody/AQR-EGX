# DR-013A T1 re-review after fixes (egx-reviewer, Opus 5.5, 2026-10-18), uncommitted tree on HEAD 9584990

`egxlab` imports from `C:\Users\mofah\Desktop\AQR-EGX\src` (Python 3.12.14). Focused run: **242 passed** (6 files, as the worker
reported). test_ca_transcript + test_ca_notice = 98 = 36 + 62. `git diff` of tests/unit/test_ca_notice.py is empty.

Files in this folder:
- `test_probes2.py` (Q1-Q8, 9 tests). Each asserts current behaviour, so a pass confirms the statement. All 9 pass.
- `mutants2.py` / `mutants2_out.txt`: 15 mutants on scratch copies of src/; 14 killed, 1 survived (R14).
- `conin_probe.py`, `conin_input.py`, `conwin_probe.py`: console-gate probes. They run only the helper and a bare `input()`,
  never the verify or revoke commands.

## Findings (none HIGH or MEDIUM)
1. **LOW, CONFIRMED (Q1).** `src/egxlab/ops/ca_transcript.py:80-81`. The fragment check matches only the full capture host,
   contiguous. Scenario: capture `https://www.acme-ir.example/n.pdf`, and a transcript that ends with a footer wrapped after
   "www." (`https://www.\nacme-ir.example/n.pdf 1/1`). The transcript passes transcribe. After VERIFY,
   `register_issuer(host="acme-ir.example", quote="acme-ir.example/n.pdf", transcripts=[t])` succeeds with a TRANSCRIPT
   basis. The same applies to an ISIN that appears only in the URL path (ISIN_IN_NOTICE linkage). It needs a wrapped or
   space-split footer that the transcriber failed to omit, so it is less likely than the original F1.
   Smallest fix: also run the two host checks on `re.sub(r"[\s\u2026]+", "", flat)`. Optionally also check `h` with a
   leading `www.` removed, followed by "/".
2. **LOW, CONFIRMED (conin probes).** `ca_transcript.py:158-169`. In the agent's own PowerShell tool,
   `cmd /c "python ... < CONIN$"` gives a real handle to the agent's hidden console. `isatty()` and `GetConsoleMode` both
   succeed, so `_interactive(None)` passes and `input()` then blocks (probe: still blocked after 8 s). Nothing is written
   unless someone injects keystrokes into that console, which is deliberate circumvention (F5 territory). But this is a
   hang, not a refusal. It also contradicts the docstring ("stop ... a scripted CLI run") and DR s.1 ("refuses
   non-interactive use"). Probe: `GetConsoleWindow()` returns 0 in that context.
   Smallest fix: on win32 also require `ctypes.windll.kernel32.GetConsoleWindow() != 0`. That is PLAUSIBLE to keep the
   owner's Windows Terminal working (ConPTY returns a pseudo-window), but I did not test it there.
3. **LOW, CONFIRMED (Q8).** `src/egxlab/ops/ca_notice.py:279-284`. The new F3 check uses `transcript_state`, which neither
   re-hashes nor checks ambiguity. Scenario: register on verified transcript T, then a second current transcript of the same
   page is added (T is now TRANSCRIPT_AMBIGUOUS for `load_transcript_for_use`), or T's text blob is modified on disk. A
   record is still written ISSUER_REGISTERED on that entry, and `evaluate` gives DROP_SEEN. DR s.1 says "every load
   re-hashes" and that nothing is written on an unverified basis.
   Smallest fix: in that branch also call `load_transcript_for_use(root, tid, capture_root)` for each
   `registry["transcript_ids"]`.
4. **INFO, CONFIRMED (Q4).** The lead's M14 equivalence claim does not strictly hold. `meta["host"]` is
   `urlsplit(url).hostname.lower()` (checked on load, `owner_capture.py:103`), but it is not always a substring of
   `norm_text(url)`:
   - an IPv6 literal (`https://[2001:db8::1]/n.pdf`: the host lacks the brackets);
   - an IDN host with Arabic-Indic digits (`norm_text` maps the text's digits but not `h`).

   For these, only the whole-URL check refuses, and a truncated fragment passes. It is immaterial, because `check_host` in
   `_capture` refuses such captures for any registry entry or record (Q2 shows the same for a trailing-dot host). M14 is
   equivalent for every host that can back an artifact. If you want it exact, use `h = norm_text(host)`.
5. **INFO.** A CORRECTION or WITHDRAWAL of an ISSUER_REGISTERED record is also refused once the registry basis is revoked
   (Q6). That is consistent with the spec: the old record is already NOT_TESTED, and re-registering unblocks it. It is
   noted so the owner is not surprised.
6. **INFO.** Mutant RF2e (KeyboardInterrupt not caught) is "killed" only because the KeyboardInterrupt escapes and aborts
   pytest. That is acceptable, though the result is noisy.

## Mutants (mutants2.py, test_ca_transcript + test_ca_notice, -x)

**Killed (14):**
- RF1 (fragment check removed);
- RF1a / RF1b (one of the two host patterns removed);
- RF2a (GetConsoleMode skipped). In isolation it is also killed by both subprocess CLI tests: DEVNULL then passes the gate
  and hits EOF;
- RF2b (revoke phrase skipped);
- RF2c (revoke gate skipped). In isolation it is also killed by the revoke subprocess test;
- RF2d (EOF not caught);
- RF2e (Ctrl-C not caught);
- RF3 (write-time registry check off);
- RF4 (retry after the supersedes checks);
- RF6 (BOM check off);
- RM05;
- RM15. In isolation it is killed by both test_m15 and test_m15b, so the "latest" logic is isolated;
- RM18.

**Survived:** R14 (whole-URL check removed). It is equivalent for every host that can back an artifact; see finding 4.

## Claims
| # | Claim | Status |
|---|---|---|
| 1 | F1 fixed; residual bypasses immaterial | PARTLY. These are refused (Q3, tests): truncated, scheme-less, differently cased, port, explicit default port, query, scheme+host only. A trailing-dot capture passes transcribe but cannot back a registry entry or record (Q2: `check_host`). IDN, punycode and IPv6 cannot be registered. Bare host in the body is allowed by design. Residual: a footer split by whitespace or a line break after "www." backs a parent-domain registry entry (finding 1, LOW). |
| 2 | F2 fixed: NUL/pipe/non-interactive stdin refused cleanly; revoke phrase; EOF/Ctrl-C refusals; all routes | PARTLY. NUL, the exact-phrase pipe and the agent's inherited stdin (Q5) all refuse: exit 2, `REFUSED:`, no traceback, verifications.jsonl unchanged. The revoke phrase is enforced. EOF and Ctrl-C become refusals. The only writers are verify/revoke and in-process `_append` (F5, documented). Gap: `< CONIN$` on the agent's hidden console passes the gate and blocks (finding 2). |
| 3 | F3 fixed; other tiers unchanged; correct/withdraw and the CLI | CONFIRMED. Record, CORRECTION, WITHDRAWAL and CLI `record` are refused with `REGISTRY_SUPERSEDED:` and nothing is written (Q6). EXCHANGE_OR_DEPOSITORY and REPUBLISHER are unaffected (Q7). Re-verify plus re-register allows the record (test). Limit: no re-hash or ambiguity check (finding 3). |
| 4 | F4 retry no-op and double supersede refused; F5 documented without overclaim; F6 BOM message | CONFIRMED for F4 and F6 (tests, RF4, RF6). F5: the docstrings correctly name the hooks. "Stop ... a scripted CLI run" slightly overclaims (finding 2). |
| 5 | 29/31 killed; M20 and M14 survive; M14 equivalent | PARTLY. I re-ran 15 key mutants: 14 killed and R14 survived, which agrees with the lead. I did not re-run the lead's 31. M14 is equivalent only for hosts that `check_host` accepts, not for every URL (finding 4). |
| 6 | Nothing outside T1 changed; test_ca_notice unchanged; 242 passed | CONFIRMED. 242 passed. Against the pre-fix snapshot (review_dr013a_t1/mut_M01/src), the fix round changed only the F3 block in ca_notice.py and ca_transcript.py; notice_events.py is unchanged. git status under src/tests/config shows only the T1 files. The docs carry one rule line each (WORKER_RULES adds a blank line plus the rule). |
| 7 | Tests adequate; subprocess tests exercise NUL on Windows; M15 isolated | CONFIRMED. The DEVNULL subprocess case fails as intended when GetConsoleMode is skipped (it reaches the phrase and EOF). test_m15 and test_m15b each kill the "first-not-latest" mutant with a record that froze a CAPTURE_BYTES entry. |

## Verdict
T1 is commit-ready. There are no HIGH or MEDIUM findings, and every fix is real and tested. Findings 1-3 are LOW hardening,
cheap to add now or in T2:
- whitespace-stripped fragment check;
- `GetConsoleWindow` check;
- `load_transcript_for_use` for the registry transcripts in record_notice.

Tool calls: 37.

## Round 2 (L1 and L3 code changes; L2 docstrings only)

New files in this folder:
- `test_probes3.py`: 14 tests, all pass. Each one asserts the current behaviour.
- `mutants3.py` and `mutants3_out.txt`: 5 mutants.

The S0 control run (no-op mutant) gives 101 passed (39 in test_ca_transcript plus 62 in test_ca_notice), which matches the
worker's counts. `git status` under src/ and tests/ still shows only the T1 files.

### (a) Round-1 findings 1 and 3 now refuse: CONFIRMED
- Q1 (wrapped footer backing a parent-domain registry entry) now fails at transcribe with "fragment".
- Q8 now fails: the tampered registry transcript is refused with
  `REGISTRY_SUPERSEDED: the registry transcript is no longer usable: ... was modified`.
- R3: a TRANSCRIPT_AMBIGUOUS registry transcript is refused, and nothing is written.
- R1: the wrapped footer is refused at transcribe.

### (b) False refusals of legitimate text
These are accepted, so there is no false refusal for them:
- another site's URL;
- an email with the parent domain (`ir@cibeg.com`);
- a bare host;
- Arabic text around a bare host;
- a bare host followed by `| Hotline`;
- a look-alike host.

These are refused, and the refusal is wrong. All are CONFIRMED by `test_F_false_refusals`; capture host `www.cibeg.com`.

**New finding R2-1. LOW, CONFIRMED.** `src/egxlab/ops/ca_transcript.py:83,85`.
- **Cause:** the squeezed copy drops all whitespace and is then searched for `host + "/"`.
- **Scenario:** a bare host followed by a spaced slash separator, `Website: www.cibeg.com / Hotline: 19666`, is refused. So are
  the same text in Arabic (`... www.cibeg.com / الخط الساخن ...`) and a host at a line end with the next line starting with "/".
- **Why it matters:** this style is common in Egyptian notices and contact blocks. The owner cannot omit the line without
  breaking the completeness attestation, so a legitimate notice cannot be transcribed. It fails closed: no wrong record, but
  a blocked capture.
- **Mutant evidence:** S1 (squeeze removed) SURVIVES. The new prefix check already catches the wrapped footer, because the
  token after `://` is `www.`, a prefix of the host. The squeeze adds coverage only for scheme-less wrapped footers and for
  `https:// www...`, and no test covers either.
- **Smallest fix:** search the squeezed copy only for `"://" + h`, not for `h + "/"`. That keeps the `https:// www...` case and
  removes the false refusals. Otherwise drop the squeeze entirely, since the prefix check covers the browser footer cases.

Lesser cases:
- **INFO:** a body token of 3 or more characters after `://` that is a strict prefix of the host (for example `https://www`)
  is refused by the prefix check. This is negligible in real text.
- **INFO, pre-existing since round 1 and by design:** a body URL with a scheme on the capture's own host
  (`visit https://www.cibeg.com/en/investor-relations`) is refused. The DR may want to say this explicitly, because the
  transcriber must then decide between completeness and the URL rule.

### (c) L3 capture_root: CONFIRMED correct, fails closed
`record_notice` passes its own `capture_root` (the notice evidence root, CLI `--evidence-root`) to
`load_transcript_for_use` for the registry transcripts. Registry and notice captures share one owner-capture root by design.
If the registry entry's capture is absent from that root, the record is refused with
`REGISTRY_SUPERSEDED: ... capture does not load` (probe `test_C_...`). That is a refusal, never a pass.

### (d) Docstrings: CONFIRMED accurate
- The module docstring and `_console_stdin` say the gate refuses NUL, a file or a pipe. They also say a hidden console
  (`< CONIN$`) passes and blocks on the phrase without writing. Both statements match my round-1 probes.
- The `verify_transcript` docstring keeps "the gate stops CLI runs without a console", which is accurate.
- The "scripted CLI run" overclaim is gone.

### Mutants (mutants3.py)
| Mutant | Result | Meaning |
|---|---|---|
| S2: prefix check off | KILLED (test_l1) | |
| S3: L3 loop off | KILLED (test_l3) | |
| S1: squeeze off | SURVIVED | Redundant for every tested case; see R2-1 |
| S4: whole-URL off | SURVIVED | The M14 equivalence from round 1, unchanged |
| S0: no-op control | SURVIVED | The harness is sound |

### Verdict (round 2)
L1 and L3 work. The round-1 probes now refuse, L3 uses the right root and fails closed, and the L2 docstrings are accurate.
One new LOW finding, R2-1, should be fixed before commit, because it fails closed on common notice text: the
`host + "/"` search on the squeezed copy wrongly refuses `www.cibeg.com / Hotline`. Restricting the squeezed search to
`"://" + h` is a one-line change and needs one acceptance test (`www.cibeg.com / Hotline: 19666`). With that change T1 is
commit-ready. Without it, T1 is safe (it never writes on a wrong basis) but can block legitimate transcripts.

Round 2 tool calls: 16 (total 53).

## Round 3 (lead's R2-1 fix): CONFIRMED

The fix is `ca_transcript.py:85`. The squeezed copy is now searched only for `"://" + h`.

**test_probes3 rerun: 11 passed, 3 failed.** The 3 failures are the expected ones: the
`test_F_false_refusals` texts are now accepted.
- Now accepted:
  - `www.cibeg.com / Hotline: 19666`;
  - the same line in Arabic;
  - a host at a line end followed by `/` on the next line.
- Still refused, as before:
  - R1 (the wrapped footer);
  - R3 (an ambiguous registry transcript);
  - the (c) wrong-root case, which fails closed;
  - `test_F_pre_existing` (by design);
  - `https://www` (INFO).

**Spot checks on `_text_ok`.** Each of these is still refused:
- `https:// www.cibeg.com/x`
- `https://www.cibeg.co… 1/1`
- `https://www.\ncibeg.com/n.pdf`
- `www.cibeg.com/en/ir`

**Mutants (`mutants3_round3_out.txt`):**
- S2 (prefix check removed): KILLED.
- S4 (whole-URL check removed): SURVIVED. This is the known M14 equivalence.
- S1 (squeezed `"://"+h` removed): SURVIVED.

S1 survives because no test covers a space after the scheme. That case is `https:// www.host/...`, and only the squeezed
check refuses it.

**New finding, INFO:** a test gap, not a defect. Suggested fix: add `https:// www.cibeg.com/x` to `test_l1`.

**Verdict:** T1 is commit-ready.

Round 3 tool calls: 3 (total 56).
