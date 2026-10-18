"""Round 2 probes (scratch only, synthetic tmp roots). Each asserts CURRENT behaviour; a pass = statement confirmed."""
import pytest

from egxlab.ops import ca_notice as C
from egxlab.ops import ca_transcript as T
from egxlab.ops.owner_capture import _host
from tests.unit.test_ca_notice import ISSUER_HOST
from tests.unit.test_ca_transcript import TEXT, TEnv, revoke, verify  # noqa: F401
from test_probes2 import _issuer_basis, pdf_at, reg

URL = "https://www.cibeg.com/en/ir/notice.pdf"
H = _host(URL)


@pytest.fixture
def env(tmp_path):
    return TEnv(tmp_path)


def ok(body):
    T._text_ok(TEXT + body, URL, H)


def refused(body):
    with pytest.raises(C.CaNoticeRefused, match="fragment"):
        T._text_ok(TEXT + body, URL, H)


# (a) round-1 findings now refuse
def test_R1_wrapped_footer_is_refused_at_transcribe(env):
    sha = pdf_at(env, "https://www.acme-ir.example/n.pdf")
    with pytest.raises(C.CaNoticeRefused, match="fragment"):
        env.transcribe(sha, TEXT + "https://www.\nacme-ir.example/n.pdf 1/1\n")


def test_R3_registry_basis_ambiguous_or_tampered_is_refused(env):
    issuer_sha, got, _ = _issuer_basis(env)
    env.transcribe(issuer_sha, TEXT + "second reading\n")
    with pytest.raises(C.CaNoticeRefused, match="^REGISTRY_SUPERSEDED:.*TRANSCRIPT_AMBIGUOUS"):
        env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                   linkage_quote="Acme Cement. Security ISIN")
    assert not (env.root / "A.jsonl").exists()


# (b) legitimate body text that must stay accepted
@pytest.mark.parametrize("body", [
    "Visit https://www.egx.com.eg/en/news for details.",                     # another site's URL
    "Contact ir@cibeg.com or investor.relations@cibeg.com.",                 # email with the parent domain
    "Website: www.cibeg.com",                                                # bare host, by design
    "الموقع www.cibeg.com للمزيد",  # Arabic around a bare host
    "Website: www.cibeg.com | Hotline 19666",                                # pipe separator
    "https://www.cib-egypt.org/x",                                           # look-alike other host
])
def test_B_legitimate_text_is_accepted(body):
    ok(body)


# (b) false refusals of legitimate body text (each pass = a false refusal exists)
@pytest.mark.parametrize("body", [
    "Website: www.cibeg.com / Hotline: 19666",                               # bare host then " / " separator
    "الموقع www.cibeg.com / الخط الساخن 19666",  # same, Arabic
    "www.cibeg.com\n/ 2026",                                                 # host at line end, next line starts with "/"
    "ref https://www to be confirmed",                                       # a 3-char prefix token after ://
])
def test_F_false_refusals(body):
    refused(body)


def test_F_pre_existing_body_url_of_the_capture_host_is_refused():
    refused("For details visit https://www.cibeg.com/en/investor-relations")   # by design since round 1


# (c) L3 uses record_notice's capture_root for the registry transcript's own capture
def test_C_registry_capture_in_another_root_is_refused_fail_closed(env, tmp_path):
    issuer_sha, got, e = _issuer_basis(env)
    other = tmp_path / "other_cap"
    import shutil
    shutil.copytree(env.cap, other)                                         # notice capture root differs from the registry one
    shutil.rmtree(other / "ca-notice")
    (other / "ca-notice").mkdir()
    ev = env.capture(ISSUER_HOST, "n2.html")
    for p in (env.cap / "ca-notice").glob(f"{ev}.*"):
        shutil.copy(p, other / "ca-notice" / p.name)
    kw = env.kw(evidence=ev, linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    kw["capture_root"] = other
    with pytest.raises(C.CaNoticeRefused, match="^REGISTRY_SUPERSEDED:.*capture does not load"):
        C.record_notice(env.root, **kw)
