"""Reviewer probes (scratch only). Each test asserts the CURRENT behaviour so a pass = finding confirmed."""
import subprocess
import sys

import pytest

from egxlab.ops import ca_notice as C
from egxlab.ops import ca_transcript as T
from tests.unit.test_ca_notice import EXCH, ISIN
from tests.unit.test_ca_transcript import TEXT, TEnv, verify


@pytest.fixture
def env(tmp_path):
    return TEnv(tmp_path)


def test_P1_truncated_footer_url_passes_and_backs_a_registry_host_quote(env):
    sha = env.pdf()                                    # url https://mcdr.example.eg/n.pdf
    footer = f"https://{EXCH}/n… 1/1"             # browser footer elided with an ellipsis
    t = env.transcribe(sha, TEXT + footer + "\n")
    verify(env.root, t["transcript_id"])
    e, new = C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=EXCH, evidence=sha,
                               quote=f"https://{EXCH}/n", recorded_by="owner", capture_root=env.cap,
                               transcripts=[t["transcript_id"]])
    assert new and e["quote_basis"]["registry"]["kind"] == "TRANSCRIPT"


def test_P2_exact_retry_of_a_superseding_transcribe_is_refused(env):
    sha = env.pdf()
    a = env.transcribe(sha)
    env.transcribe(sha, TEXT + "x\n", supersedes=a["transcript_id"])
    with pytest.raises(C.CaNoticeRefused, match="already superseded"):
        env.transcribe(sha, TEXT + "x\n", supersedes=a["transcript_id"])


def _cli(args):
    return subprocess.run([sys.executable, "-m", "egxlab.cli", "staging", "ca-notice", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)


def test_P3_cli_revoke_with_stdin_NUL_passes_the_isatty_gate(env):
    sha = env.pdf()
    t = env.transcribe(sha)
    v = verify(env.root, t["transcript_id"])
    r = _cli(["revoke-verification", "--root", str(env.root), "--verification", v["verification_id"], "--reason", "agent",
              "--verified-by", "agent"])
    print(r.stdout, r.stderr[-400:])
    assert "revoked:" in r.stdout
    assert any(x["kind"] == "REVOKE" for x in T._vf(env.root))


def test_P4_cli_verify_with_stdin_NUL_passes_isatty_then_crashes_on_EOF(env):
    sha = env.pdf()
    t = env.transcribe(sha)
    r = _cli(["verify-transcript", "--root", str(env.root), "--transcript", t["transcript_id"], "--verified-by", "agent"])
    print(r.returncode, r.stdout[-300:], r.stderr[-300:])
    assert "EOFError" in r.stderr and not T._vf(env.root)


def test_P5_utf8_bom_is_refused_as_presentation_form(env):
    sha = env.pdf()
    with pytest.raises(C.CaNoticeRefused, match="presentation forms"):
        env.transcribe(sha, "﻿" + TEXT)


def test_P6_record_accepts_a_registry_entry_whose_transcript_verification_is_revoked(env):
    from tests.unit.test_ca_notice import ISSUER_HOST
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    got = env.verified(issuer_sha)
    e = C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=issuer_sha,
                          quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap,
                          transcripts=[got["t"]["transcript_id"]])[0]
    T.revoke_verification(env.root, got["v"]["verification_id"], "doubt", "owner", _isatty=lambda: True)
    rec = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                     linkage_quote="Acme Cement. Security ISIN")
    assert rec["tier"] == "ISSUER_REGISTERED" and rec["registry_entry_id"] == e["entry_id"]
