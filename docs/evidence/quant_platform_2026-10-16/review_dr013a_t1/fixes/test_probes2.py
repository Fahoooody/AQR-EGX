"""Re-review probes (scratch only, synthetic tmp roots). Each test asserts the CURRENT behaviour; a pass = statement confirmed."""
import subprocess
import sys

import pytest

from egxlab.ops import ca_notice as C
from egxlab.ops import ca_transcript as T
from egxlab.ops.owner_capture import _host, capture
from tests.unit.test_ca_notice import EX, EXCH, ISIN, ISSUER_HOST, WHEN, bars, one
from tests.unit.test_ca_transcript import TEXT, N_eval, TEnv, make_pdf, revoke, verify


@pytest.fixture
def env(tmp_path):
    return TEnv(tmp_path)


def pdf_at(env, url: str) -> str:
    f = env.tmp / f"p{abs(hash(url)) % 10**8}.pdf"
    make_pdf(f, TEXT, "x")
    return capture(rule_id="ca-notice", file=f, url=url, captured_at=WHEN, captured_by="owner", browser="x", root=env.cap)[0]["sha256"]


def reg(env, sha, host, quote, tid):
    return C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=host, evidence=sha, quote=quote,
                             recorded_by="owner", capture_root=env.cap, transcripts=[tid])


# ---------------------------------------------------------------------------------------------------------------- F1
def test_Q1_a_line_wrapped_footer_after_www_passes_and_backs_a_parent_domain_registry_entry(env):
    sha = pdf_at(env, "https://www.acme-ir.example/n.pdf")
    t = env.transcribe(sha, TEXT + "https://www.\nacme-ir.example/n.pdf 1/1\n")      # footer wrapped after "www."
    verify(env.root, t["transcript_id"])
    e, new = reg(env, sha, "acme-ir.example", "acme-ir.example/n.pdf", t["transcript_id"])
    assert new and e["quote_basis"]["registry"]["kind"] == "TRANSCRIPT"


def test_Q2_a_trailing_dot_capture_passes_transcribe_but_cannot_back_a_registry_entry(env):
    sha = pdf_at(env, "https://acme-ir.example./n.pdf")                          # meta host "acme-ir.example."
    t = env.transcribe(sha, TEXT + "https://acme-ir.example/n.pdf 1/1\n")        # browser prints it without the dot: passes
    verify(env.root, t["transcript_id"])
    with pytest.raises(C.CaNoticeRefused, match="trailing dot"):                 # but _capture's check_host refuses the capture
        reg(env, sha, "acme-ir.example", "https://acme-ir.example/n", t["transcript_id"])


def test_Q3_port_query_upper_case_and_host_only_footers_are_refused(env):
    for url, footer in (("https://acme-ir.example:8443/n.pdf", "https://acme-ir.example:8443/n… 1/1"),
                        ("https://acme-ir.example:443/n.pdf", "https://acme-ir.example/n.pdf"),
                        ("https://acme-ir.example/n.pdf?id=7", "https://acme-ir.example/n.pdf?id=7"),
                        ("https://acme-ir.example/n.pdf", "HTTPS://ACME-IR.EXAMPLE/"),
                        ("https://acme-ir.example", "https://acme-ir.example")):
        with pytest.raises(C.CaNoticeRefused, match="fragment"):
            T._text_ok(TEXT + footer, url, _host(url))


def test_Q4_m14_is_not_equivalent_ipv6_and_arabic_digit_hosts_rely_on_the_whole_url_check():
    for url in ("https://[2001:db8::1]/n.pdf", "https://مصر١.eg/n.pdf"):
        h, flat = _host(url), C.norm_text(TEXT + url)
        assert f"://{h}" not in flat and f"{h}/" not in flat                    # the fragment check alone misses it
        with pytest.raises(C.CaNoticeRefused):                                   # only norm_text(url) in flat catches it
            T._text_ok(TEXT + url, url, h)
        T._text_ok(TEXT + url[:-3] + "…", url, h)                           # a truncated fragment passes


# ---------------------------------------------------------------------------------------------------------------- F2
@pytest.mark.parametrize("which", ["verify", "revoke"])
def test_Q5_cli_refuses_with_the_agent_inherited_stdin(env, which):
    tid = env.transcribe(env.pdf())["transcript_id"]
    vfile = env.root / "transcripts" / "verifications.jsonl"
    if which == "verify":
        args = ["verify-transcript", "--root", str(env.root), "--transcript", tid, "--verified-by", "agent"]
    else:
        vid = verify(env.root, tid)["verification_id"]
        args = ["revoke-verification", "--root", str(env.root), "--verification", vid, "--reason", "r", "--verified-by", "agent"]
    before = vfile.read_bytes() if vfile.exists() else None
    r = subprocess.run([sys.executable, "-m", "egxlab.cli", "staging", "ca-notice", *args], capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    assert r.returncode == 2 and "REFUSED: verification is interactive" in out and "Traceback" not in out
    assert (vfile.read_bytes() if vfile.exists() else None) == before


# ---------------------------------------------------------------------------------------------------------------- F3
def _issuer_basis(env):
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    got = env.verified(issuer_sha)
    e = reg(env, issuer_sha, ISSUER_HOST, f"Acme investor relations site {ISSUER_HOST}", got["t"]["transcript_id"])[0]
    return issuer_sha, got, e


def test_Q6_correction_withdrawal_and_cli_record_are_refused_on_a_revoked_registry_basis(env, capsys):
    _, got, _ = _issuer_basis(env)
    ev = env.capture(ISSUER_HOST, "n2.html")
    rec = env.record(evidence=ev, linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    revoke(env.root, got["v"]["verification_id"])
    before = (env.root / f"{ISIN}.jsonl").read_bytes()
    for kind in ("CORRECTION", "WITHDRAWAL"):
        with pytest.raises(C.CaNoticeRefused, match="^REGISTRY_SUPERSEDED:"):
            env.record(evidence=ev, kind=kind, supersedes=rec["record_id"], reason="r",
                       linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    rc = C.main(["record", "--root", str(env.root), "--isin", ISIN, "--action-key", "A2", "--evidence", ev,
                 "--evidence-root", str(env.cap), "--sources", str(env.sources), "--linkage-basis", "ISIN_IN_NOTICE",
                 "--linkage-quote", f"Security ISIN {ISIN} ordinary shares", "--action-type", "DIVIDEND",
                 "--interpreted-by", "o", "--recorded-by", "o"])
    assert rc == 2 and "REFUSED: REGISTRY_SUPERSEDED:" in capsys.readouterr().out
    assert (env.root / f"{ISIN}.jsonl").read_bytes() == before


def test_Q7_exchange_and_republisher_tiers_are_unchanged_by_an_invalid_registry_entry(env):
    issuer_sha, got2, _ = _issuer_basis(env)                                     # registry entry on a transcript, then revoked
    revoke(env.root, got2["v"]["verification_id"])
    rec = env.record(evidence=env.capture(EXCH, "n3.html"))
    assert rec["tier"] == "EXCHANGE_OR_DEPOSITORY"
    rec2 = env.record("A9", evidence=env.capture("news.example.org", "n.html"), republisher=True)
    assert rec2["tier"] == "REPUBLISHER"


def test_Q8_registry_basis_at_write_time_ignores_ambiguity_and_tampering(env):
    issuer_sha, got, e = _issuer_basis(env)
    tid = got["t"]["transcript_id"]
    env.transcribe(issuer_sha, TEXT + "second reading\n")                        # a 2nd current transcript of the same page
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_AMBIGUOUS"):
        T.load_transcript_for_use(env.root, tid, env.cap)
    blob = env.root / "transcripts" / "text" / f"{got['t']['text_sha256']}.txt"
    blob.write_bytes(b"tampered")                                                 # and the text it rests on is modified
    rec = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                     linkage_quote="Acme Cement. Security ISIN")
    assert rec["tier"] == "ISSUER_REGISTERED" and rec["registry_entry_id"] == e["entry_id"]
    assert one(N_eval([rec], bars(drop_at=EX), T.transcript_state(env.root)))["result"] == "DROP_SEEN"
