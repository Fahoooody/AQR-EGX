"""DR-013A stage T1: owner-verified transcripts of image-only PDF captures and the per-quote text basis of notice records.
Synthetic tmp fixtures only: no real notice, no data/ folder, no research home."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from egxlab import cli
from egxlab.ops import ca_notice as C
from egxlab.ops import ca_transcript as T
from egxlab.ops.owner_capture import capture
from egxlab.ops.rules_evidence import norm_text, page_text
from egxlab.staging import notice_events as N
from tests.unit.test_ca_notice import (CAL, CAL_HEADER, COVERAGE, EX, EXCH, ISIN, ISSUER_HOST, PUB, WHEN, Env, _store, bars, cal_rows, one,
                                       run)

TEXT = (f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
        "The board approved a bonus of 1 share for every 10 shares held.\n"
        f"The ex-date is {EX}. Published on {PUB}.\n"
        f"Acme investor relations site {ISSUER_HOST} is the issuer's own site.\n")
HIDDEN = f"Security ISIN {ISIN} hidden-only clause"


def make_pdf(path: Path, text: str, title: str = "") -> None:
    """An image-only one-page PDF: the text is drawn, rasterised and inserted as a picture, so there is no text layer."""
    src = pymupdf.open()
    sp = src.new_page()
    sp.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontsize=11)
    out = pymupdf.open()
    op = out.new_page()
    op.insert_image(op.rect, pixmap=sp.get_pixmap(dpi=100))
    assert op.get_text().strip() == ""
    out.save(path)
    path.write_bytes(path.read_bytes() + b"\n% " + title.encode("utf-8") + b"\n")      # a comment: in the bytes, not in the page


def verify(root: Path, tid: str) -> dict:
    return T.verify_transcript(root, tid, "owner", _input=lambda _p: f"I VERIFY {tid[:12]}", _isatty=lambda: True)


def revoke(root: Path, vid: str, reason: str = "doubt") -> dict:
    return T.revoke_verification(root, vid, reason, "owner", _input=lambda _p: f"I REVOKE {vid[:12]}", _isatty=lambda: True)


class TEnv(Env):
    def pdf(self, host: str = EXCH, name: str = "n.pdf", title: str = HIDDEN) -> str:
        url = f"https://{host}/{name}"
        f = self.tmp / f"{hashlib.sha1(url.encode()).hexdigest()[:8]}.pdf"
        make_pdf(f, TEXT, title)
        return capture(rule_id="ca-notice", file=f, url=url, captured_at=WHEN, captured_by="owner", browser="x", root=self.cap)[0]["sha256"]

    def tfile(self, text: str = TEXT) -> Path:
        p = self.tmp / f"t{hashlib.sha1(text.encode()).hexdigest()[:8]}.txt"
        p.write_bytes(text.encode("utf-8"))
        return p

    def transcribe(self, sha: str, text: str = TEXT, **over):
        kw = {"source_sha256": sha, "capture_root": self.cap, "page": 1, "language": "en", "text_path": self.tfile(text),
              "method": "OWNER_TYPED", "method_detail": None, "omitted_regions": ["PRINT_HEADER_FOOTER"],
              "completeness_confirmed": True, "produced_by": "owner"}
        kw.update(over)
        return T.transcribe(self.root, **kw)[0]

    def verified(self, sha: str, text: str = TEXT, **over) -> dict:
        t = self.transcribe(sha, text, **over)
        return {"t": t, "v": verify(self.root, t["transcript_id"])}

    def tkw(self, sha: str, tids: list[str], key: str = "A1", **over) -> dict:
        return self.kw(key, evidence=sha, transcripts=tids, **over)

    def trecord(self, sha: str, tids: list[str], key: str = "A1", **over):
        return C.record_notice(self.root, **self.tkw(sha, tids, key, **over))[0]


@pytest.fixture
def env(tmp_path):
    return TEnv(tmp_path)


# ------------------------------------------------------------------------------------------------------------ refusals
def test_the_fixture_pdf_has_no_text_layer_and_its_bytes_hold_only_the_hidden_clause(env):
    sha = env.pdf()
    body = next(env.cap.joinpath("ca-notice").glob(f"{sha}.pdf")).read_bytes()
    assert "ordinary shares" not in norm_text(page_text(body)) and norm_text(HIDDEN) in norm_text(page_text(body))


def _refusals(env):
    return {
        "bad page zero": (dict(page=0), "page 0"),
        "bad page past end": (dict(page=2), "page 2"),
        "empty text": (dict(text=" \n"), "empty"),
        "not NFC": (dict(text=TEXT + "é"), "NFC"),
        "presentation form": (dict(text=TEXT + "ﺍ"), "presentation forms"),
        "contains the capture URL": (dict(text=TEXT + f"https://{EXCH}/n.pdf"), "capture URL"),
        "no print header/footer": (dict(omitted_regions=["SITE_NAVIGATION"]), "PRINT_HEADER_FOOTER"),
        "unknown region": (dict(omitted_regions=["PRINT_HEADER_FOOTER", "PARAGRAPH"]), "unknown omitted region"),
        "completeness not confirmed": (dict(completeness_confirmed=False), "completeness"),
        "unknown method": (dict(method="GUESS"), "unknown method"),
        "ocr without detail": (dict(method="OCR", method_detail=" "), "method_detail"),
        "model reading without detail": (dict(method="ASSISTANT_VISUAL_READING"), "model id"),
        "layer without detail": (dict(method="PDF_TEXT_LAYER"), "library"),
    }


def test_transcribe_refusals(env):
    sha = env.pdf()
    for name, (over, match) in _refusals(env).items():
        text = over.pop("text", TEXT)
        with pytest.raises(C.CaNoticeRefused, match=match):
            env.transcribe(sha, text, **over)
        assert not (env.root / "transcripts" / "transcripts.jsonl").exists(), name


def test_transcripts_are_only_for_pdf_captures(env):
    with pytest.raises(C.CaNoticeRefused, match="only for captures without usable text"):
        env.transcribe(env.capture())                                   # an HTML/text capture


def test_a_transcript_with_a_machine_original_and_method_detail_is_stored(env):
    sha = env.pdf()
    machine = env.tmp / "m.txt"
    machine.write_bytes(b"machine output")
    t = env.transcribe(sha, method="OCR", method_detail="tesseract 5.3; eng; psm 6", machine_transcript_path=machine)
    assert t["machine_transcript_sha256"] == hashlib.sha256(b"machine output").hexdigest()
    assert (env.root / "transcripts" / "text" / f"{t['machine_transcript_sha256']}.txt").read_bytes() == b"machine output"
    assert t["schema"] == "ca-transcript/1" and t["method"] == "OCR" and t["omitted_regions"] == ["PRINT_HEADER_FOOTER"]
    assert t["completeness"].startswith("the text contains every character of the notice region")


# ----------------------------------------------------------------------------------------------------------- integrity
def test_text_and_render_are_stored_and_rehashed_and_any_tampering_is_refused(env):
    sha = env.pdf()
    t = env.transcribe(sha)
    d = env.root / "transcripts"
    text_file, render_file = d / "text" / f"{t['text_sha256']}.txt", d / "render" / f"{t['render_sha256']}.png"
    assert text_file.read_bytes() == TEXT.encode("utf-8")
    assert hashlib.sha256(render_file.read_bytes()).hexdigest() == t["render_sha256"]
    assert t["render_tool"] == f"PyMuPDF {pymupdf.VersionBind}" and t["dpi"] == 150 and t["alpha"] is False
    assert t["source_sha256"] == sha and t["produced_at"]
    tid = t["transcript_id"]
    v = verify(env.root, tid)
    assert T.load_transcript_for_use(env.root, tid, env.cap)[2] == norm_text(TEXT)
    original = render_file.read_bytes()
    render_file.write_bytes(original + b"x")
    with pytest.raises(C.CaNoticeRefused, match="render .* modified"):
        T.load_transcript_for_use(env.root, tid, env.cap)
    render_file.write_bytes(original)
    text_file.write_bytes(b"other")
    with pytest.raises(C.CaNoticeRefused, match="text .* modified"):
        T.load_transcript_for_use(env.root, tid, env.cap)
    text_file.write_bytes(TEXT.encode("utf-8"))
    T.load_transcript_for_use(env.root, tid, env.cap)                  # restored: loads again
    text_file.unlink()
    with pytest.raises(C.CaNoticeRefused, match="missing"):
        T.load_transcript_for_use(env.root, tid, env.cap)
    text_file.write_bytes(TEXT.encode("utf-8"))
    for name, what in (("transcripts.jsonl", '"language":"en"'), ("verifications.jsonl", '"verified_by":"owner"')):
        p = d / name
        good = p.read_text(encoding="utf-8")
        p.write_text(good.replace(what, what.replace("en", "xx").replace("owner", "someone")), encoding="utf-8")
        with pytest.raises(C.CaNoticeRefused, match="modified"):
            T.load_transcript_for_use(env.root, tid, env.cap)
        p.write_text(good, encoding="utf-8")
    assert v["verification_id"]


def test_a_modified_capture_is_refused_on_use(env):
    sha = env.pdf()
    t = verified = env.verified(sha)["t"]
    next(env.cap.joinpath("ca-notice").glob(f"{sha}.pdf")).write_bytes(b"%PDF-modified")
    with pytest.raises(C.CaNoticeRefused, match="capture does not load"):
        T.load_transcript_for_use(env.root, t["transcript_id"], env.cap)
    assert verified


def test_an_exact_retry_is_a_no_op(env):
    sha = env.pdf()
    first = env.transcribe(sha)
    again, new = T.transcribe(env.root, source_sha256=sha, capture_root=env.cap, page=1, language="en", text_path=env.tfile(),
                              method="OWNER_TYPED", method_detail=None, omitted_regions=["PRINT_HEADER_FOOTER"],
                              completeness_confirmed=True, produced_by="owner")
    assert not new and again["transcript_id"] == first["transcript_id"]
    assert len((env.root / "transcripts" / "transcripts.jsonl").read_text(encoding="utf-8").splitlines()) == 1


# ----------------------------------------------------------------------------------------------------- interactive gate
def test_verification_is_interactive_and_needs_the_exact_phrase(env):
    t = env.transcribe(env.pdf())
    tid = t["transcript_id"]
    vfile = env.root / "transcripts" / "verifications.jsonl"
    with pytest.raises(C.CaNoticeRefused, match="interactive and owner-only; agents must not run it"):
        T.verify_transcript(env.root, tid, "owner", _input=lambda _p: f"I VERIFY {tid[:12]}", _isatty=lambda: False)
    with pytest.raises(C.CaNoticeRefused, match="interactive and owner-only"):                  # pytest's stdin is not a terminal
        T.verify_transcript(env.root, tid, "owner", _input=lambda _p: f"I VERIFY {tid[:12]}")
    for wrong in ("yes", "I VERIFY", f"i verify {tid[:12]}", f"I VERIFY {tid[:11]}", f"I VERIFY {tid[:12]} now"):
        with pytest.raises(C.CaNoticeRefused, match="confirmation phrase"):
            T.verify_transcript(env.root, tid, "owner", _input=lambda _p, w=wrong: w, _isatty=lambda: True)
    assert not vfile.exists()
    v = verify(env.root, tid)
    assert (v["kind"], v["attestation"], v["transcript_id"]) == ("VERIFY", "OWNER_ASSERTED", tid)
    assert (v["text_sha256"], v["render_sha256"], v["source_sha256"]) == (t["text_sha256"], t["render_sha256"], t["source_sha256"])
    assert v["statement"] == (f"I compared the whole text with render {t['render_sha256']}; it matches the notice region character "
                              "for character, including numbers, dates and clauses")
    assert v["verified_by"] == "owner" and v["verified_at"] and len(vfile.read_text(encoding="utf-8").splitlines()) == 1
    with pytest.raises(C.CaNoticeRefused, match="interactive and owner-only"):
        T.revoke_verification(env.root, v["verification_id"], "why", "owner", _isatty=lambda: False)
    with pytest.raises(C.CaNoticeRefused, match="unknown transcript"):
        verify(env.root, "f" * 64)


def test_cli_verify_and_revoke_refuse_without_a_terminal_and_transcribe_runs(env, capsys):
    sha = env.pdf()
    args = ["staging", "ca-notice", "transcribe", "--root", str(env.root), "--evidence-root", str(env.cap), "--evidence", sha,
            "--page", "1", "--language", "en", "--text-file", str(env.tfile()), "--method", "OWNER_TYPED",
            "--omitted-region", "PRINT_HEADER_FOOTER", "--completeness-confirmed", "--produced-by", "owner"]
    with pytest.raises(SystemExit) as e:
        cli.main(args)
    out = capsys.readouterr().out
    assert e.value.code == 0 and "unverified until the owner runs verify-transcript" in out
    tid = T._tr(env.root)[0]["transcript_id"]
    with pytest.raises(SystemExit) as e:
        cli.main(["staging", "ca-notice", "verify-transcript", "--root", str(env.root), "--transcript", tid, "--verified-by", "owner"])
    assert e.value.code == 2 and "agents must not run it" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["staging", "ca-notice", "revoke-verification", "--root", str(env.root), "--verification", "a" * 64,
                  "--reason", "r", "--verified-by", "owner"])
    assert e.value.code == 2 and "agents must not run it" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:                                    # a refusal through the CLI
        cli.main([x for x in args if x != "--completeness-confirmed"])
    assert e.value.code == 2 and "completeness" in capsys.readouterr().out


# ---------------------------------------------------------------------------------------------------------- lifecycle
def test_unverified_and_revoked_transcripts_cannot_back_records_or_registry_entries(env):
    sha = env.pdf()
    t = env.transcribe(sha)
    tid = t["transcript_id"]
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_UNVERIFIED"):
        env.trecord(sha, [tid])
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_UNVERIFIED"):
        C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=EXCH, evidence=sha, quote=f"site {ISSUER_HOST}",
                          recorded_by="owner", capture_root=env.cap, transcripts=[tid])
    v = verify(env.root, tid)
    assert env.trecord(sha, [tid])["verification_ids"] == [v["verification_id"]]
    r = revoke(env.root, v["verification_id"], "re-reading the notice")
    assert (r["kind"], r["revokes"]) == ("REVOKE", v["verification_id"])
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_UNVERIFIED"):
        env.trecord(sha, [tid], "A2")
    with pytest.raises(C.CaNoticeRefused, match="already revoked"):
        revoke(env.root, v["verification_id"], "again")
    verify(env.root, tid)                                                 # a later VERIFY makes it usable again
    env.trecord(sha, [tid], "A2")


def test_two_current_transcripts_of_one_page_are_ambiguous_until_one_is_superseded(env):
    sha = env.pdf()
    first = env.verified(sha)["t"]
    second = env.verified(sha, TEXT + "A further sentence of the notice.\n")["t"]
    for t in (first, second):
        with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_AMBIGUOUS"):
            env.trecord(sha, [t["transcript_id"]])
    third = env.verified(sha, TEXT + "A different final sentence.\n", supersedes=second["transcript_id"])["t"]
    with pytest.raises(C.CaNoticeRefused, match="TEXT_BASIS_SUPERSEDED"):
        env.trecord(sha, [second["transcript_id"]])
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_AMBIGUOUS"):                 # `first` is still current beside `third`
        env.trecord(sha, [third["transcript_id"]])
    env.transcribe(sha, TEXT + "A different final sentence.\n", supersedes=first["transcript_id"], language="en-GB")
    other = env.pdf(name="other.pdf", title="other")
    with pytest.raises(C.CaNoticeRefused, match="same capture and page"):
        env.transcribe(other, supersedes=third["transcript_id"])
    with pytest.raises(C.CaNoticeRefused, match="already superseded"):
        env.transcribe(sha, "x" * 20, supersedes=second["transcript_id"])


def test_supersession_with_one_current_transcript_works(env):
    sha = env.pdf()
    old = env.verified(sha)["t"]
    new = env.verified(sha, TEXT + "A corrected final sentence.\n", supersedes=old["transcript_id"])["t"]
    assert new["supersedes"] == old["transcript_id"]
    assert env.trecord(sha, [new["transcript_id"]])["transcript_ids"] == [new["transcript_id"]]
    with pytest.raises(C.CaNoticeRefused, match="TEXT_BASIS_SUPERSEDED"):
        env.trecord(sha, [old["transcript_id"]], "A2")


# ------------------------------------------------------------------------------------------------------------ quote basis
def test_a_record_stores_the_basis_of_every_quote_and_when_the_text_became_known(env):
    sha = env.pdf()
    got = env.verified(sha)
    tid, vid = got["t"]["transcript_id"], got["v"]["verification_id"]
    rec = env.trecord(sha, [tid])
    entry = {"kind": "TRANSCRIPT", "transcript_id": tid, "verification_id": vid, "page": 1}
    assert rec["quote_basis"] == {k: entry for k in ("linkage", "terms", "ex_date_stated", "notice_published_stated")}
    assert rec["schema"] == "ca-notice/2" and rec["transcript_ids"] == [tid] and rec["verification_ids"] == [vid]
    assert rec["text_known_at"] == max(rec["recorded_at"], got["v"]["verified_at"], key=C.datetime.fromisoformat)
    assert rec["tier"] == "EXCHANGE_OR_DEPOSITORY" and C.load_versions(env.root, ISIN)[0]["record_id"] == rec["record_id"]
    plain = env.record("P1")                                               # no transcripts: exactly the v1 basis
    assert plain["quote_basis"] == {k: {"kind": "CAPTURE_BYTES"} for k in plain["quote_basis"]} and plain["transcript_ids"] == []
    assert plain["verification_ids"] == [] and plain["text_known_at"] == plain["recorded_at"]


def test_a_correction_and_its_relation_quote_use_the_transcript_too(env):
    sha = env.pdf()
    tid = env.verified(sha)["t"]["transcript_id"]
    first = env.trecord(sha, [tid])
    fixed = env.trecord(sha, [tid], kind="CORRECTION", supersedes=first["record_id"], reason="re-read",
                        relation_quote="The board approved a bonus of 1 share")
    assert fixed["quote_basis"]["relation"]["transcript_id"] == tid
    with pytest.raises(C.CaNoticeRefused, match="any listed transcript"):
        env.trecord(sha, [tid], "A3", relation_quote="invented relation sentence here")


def test_a_quote_only_in_the_capture_bytes_is_refused_when_a_transcript_is_the_basis(env):
    sha = env.pdf()
    tid = env.verified(sha)["t"]["transcript_id"]
    with pytest.raises(C.CaNoticeRefused, match="linkage quote does not occur verbatim in any listed transcript"):
        env.trecord(sha, [tid], linkage_quote=HIDDEN)
    with pytest.raises(C.CaNoticeRefused, match="any listed transcript"):
        env.trecord(sha, [tid], terms_quote="a bonus of 1 share for every 10 shares held and more")
    with pytest.raises(C.CaNoticeRefused, match="ex_date_stated quote"):
        env.trecord(sha, [tid], dates={"ex_date_stated": {"date": EX.isoformat(), "quote": f"The ex-date is {EX} sharp"},
                                       "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})


def test_a_transcript_of_another_capture_is_refused(env):
    one_pdf, two_pdf = env.pdf(), env.pdf(name="other.pdf", title="other")
    tid = env.verified(one_pdf)["t"]["transcript_id"]
    with pytest.raises(C.CaNoticeRefused, match="another capture"):
        env.trecord(two_pdf, [tid])
    with pytest.raises(C.CaNoticeRefused, match="unknown transcript"):
        env.trecord(one_pdf, ["0" * 64])


def test_a_registry_host_quote_cannot_come_from_the_footer_url(env):
    sha = env.pdf()                                                        # captured from https://mcdr.example.eg/n.pdf
    tid = env.verified(sha)["t"]["transcript_id"]
    with pytest.raises(C.CaNoticeRefused, match="any listed transcript"):
        C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=EXCH, evidence=sha,
                          quote=f"Source https://{EXCH}/n.pdf", recorded_by="owner", capture_root=env.cap, transcripts=[tid])
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    itid = env.verified(issuer_sha)["t"]["transcript_id"]
    e = C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=issuer_sha,
                          quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap,
                          transcripts=[itid])[0]
    assert e["quote_basis"]["registry"]["transcript_id"] == itid and e["transcript_ids"] == [itid] and e["text_known_at"]
    n2 = env.pdf(ISSUER_HOST, "n2.pdf", "n2")
    ok = env.trecord(n2, [env.verified(n2)["t"]["transcript_id"]], linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    assert ok["tier"] == "ISSUER_REGISTERED" and ok["registry_entry_id"] == e["entry_id"]


# --------------------------------------------------------------------------------------------------- evaluation and report
def test_superseding_or_revoking_a_transcript_flags_the_record_without_changing_overlap(env):
    sha = env.pdf()
    got = env.verified(sha)
    tid = got["t"]["transcript_id"]
    a1, a2 = env.trecord(sha, [tid]), env.record("A2")                      # A2 is a v1-style capture-bytes record, same ex-date
    b = bars(drop_at=EX)
    state = T.transcript_state(env.root)
    both = run([a1, a2], b)
    both_state = lambda s: N_eval([a1, a2], b, s)                           # noqa: E731
    assert one(both, "A1")["reason"] == "overlapping documented actions" == one(both, "A2")["reason"]
    assert one(both_state(state), "A1")["reason"] == "overlapping documented actions"
    solo = N_eval([a1], b, state)
    assert one(solo)["result"] == "DROP_SEEN" and one(solo)["records"][0]["transcript_ids"] == [tid]
    revoke(env.root, got["v"]["verification_id"])
    revoked = both_state(T.transcript_state(env.root))
    assert (one(revoked, "A1")["result"], one(revoked, "A1")["reason"]) == ("NOT_TESTED", "TEXT_BASIS_SUPERSEDED")
    assert one(revoked, "A2")["reason"] == "overlapping documented actions"       # the neighbour is unchanged
    verify(env.root, tid)
    new_v = [v for v in T._vf(env.root) if v["kind"] == "VERIFY"][-1]["verification_id"]
    assert N_eval([a1], b, T.transcript_state(env.root))["actions"][0]["reason"] == "TEXT_BASIS_SUPERSEDED"      # a1 froze the old VERIFY
    assert new_v not in a1["verification_ids"]
    sup = env.verified(sha, TEXT + "More.\n", supersedes=tid)["t"]
    assert tid not in T.transcript_state(env.root)["transcripts"] and sup["transcript_id"] in T.transcript_state(env.root)["transcripts"]
    assert N_eval([a1], b, T.transcript_state(env.root))["actions"][0]["reason"] == "TEXT_BASIS_SUPERSEDED"


def N_eval(versions, b, state):                                              # noqa: N802 - local helper
    return N.evaluate(versions, b, cal_rows(), "s" * 64, CAL, state)


def test_a_superseded_or_changed_registry_entry_flags_dependent_notices(env):
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    got = env.verified(issuer_sha)
    e = C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=issuer_sha,
                          quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap,
                          transcripts=[got["t"]["transcript_id"]])[0]
    rec = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                     linkage_quote="Acme Cement. Security ISIN")
    assert rec["registry_entry_id"] == e["entry_id"]
    b = bars(drop_at=EX)
    assert one(N_eval([rec], b, T.transcript_state(env.root)))["result"] == "DROP_SEEN"
    # revoking the verification behind the registry entry
    revoke(env.root, got["v"]["verification_id"])
    assert one(N_eval([rec], b, T.transcript_state(env.root)))["reason"] == "REGISTRY_SUPERSEDED"
    # a later REVOKE entry for the same ISIN and host
    verify(env.root, got["t"]["transcript_id"])
    C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=env.capture(ISSUER_HOST, "profile.html"),
                      quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap, revoke=True)
    out = N_eval([rec], b, T.transcript_state(env.root))
    assert (one(out)["result"], one(out)["reason"]) == ("NOT_TESTED", "REGISTRY_SUPERSEDED")


def test_report_lineage_lists_transcripts_verifications_and_file_hashes(env):
    sha = env.pdf()
    got = env.verified(sha)
    tid, vid = got["t"]["transcript_id"], got["v"]["verification_id"]
    env.trecord(sha, [tid])
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    doc = C.report(store_path=store, isin=ISIN, out=env.tmp / "r1", root=env.root, calendar=cal)
    lin = doc["transcript_lineage"]
    assert lin["transcripts"] == [{"transcript_id": tid, "text_sha256": got["t"]["text_sha256"],
                                   "render_sha256": got["t"]["render_sha256"], "method": "OWNER_TYPED"}]
    assert lin["verification_ids"] == [vid]
    sha_of = lambda n: hashlib.sha256((env.root / "transcripts" / n).read_bytes()).hexdigest()           # noqa: E731
    assert lin["transcripts_jsonl_sha256"] == sha_of("transcripts.jsonl") and lin["verifications_jsonl_sha256"] == sha_of("verifications.jsonl")
    assert doc["series"][0]["evaluation"]["actions"][0]["result"] == "DROP_SEEN"
    assert json.loads((env.tmp / "r1" / "report.json").read_text(encoding="utf-8"))["transcript_lineage"] == lin
    revoke(env.root, vid)
    doc2 = C.report(store_path=store, isin=ISIN, out=env.tmp / "r2", root=env.root, calendar=cal)
    assert doc2["series"][0]["evaluation"]["actions"][0]["reason"] == "TEXT_BASIS_SUPERSEDED"


# ------------------------------------------------------------------------------------------------------- compatibility
def test_v1_records_still_load_and_evaluate_and_a_missing_transcript_folder_reports_null(env):
    rec = env.record("V1")
    v1 = {k: v for k, v in rec.items() if k not in ("quote_basis", "transcript_ids", "verification_ids", "text_known_at")}
    v1["schema"] = "ca-notice/1"
    v1["record_id"] = C._id(v1, "record_id")
    root = env.tmp / "v1root"
    root.mkdir()
    (root / f"{ISIN}.jsonl").write_text(C._canon(v1) + "\n", encoding="utf-8")
    loaded = C.load_versions(root, ISIN)
    assert loaded[0]["schema"] == "ca-notice/1" and "quote_basis" not in loaded[0]
    assert one(N_eval(loaded, bars(drop_at=EX), T.transcript_state(root)), "V1")["result"] == "DROP_SEEN"
    assert one(N_eval(loaded, bars(drop_at=EX), None), "V1")["result"] == "DROP_SEEN"
    lin = T.lineage(root, loaded)
    assert lin == {"transcripts": [], "verification_ids": [], "transcripts_jsonl_sha256": None, "verifications_jsonl_sha256": None}


# ----------------------------------------------------------------------------------------------- T1 review fixes (F1-F6)
def test_f1_a_fragment_of_the_capture_url_is_refused_but_a_bare_host_is_not(env):
    sha = env.pdf()                                                        # captured from https://mcdr.example.eg/n.pdf
    for name, tail in (("truncated footer", f"https://{EXCH}/n… 1/1"), ("scheme-less", f"{EXCH}/n.pdf"),
                       ("decoded and upper-cased", f"HTTPS://{EXCH.upper()}/N%20x"), ("scheme and host only", f"see https://{EXCH}")):
        with pytest.raises(C.CaNoticeRefused, match="capture URL or a fragment of it"):
            env.transcribe(sha, TEXT + tail + "\n")
        assert not (env.root / "transcripts" / "transcripts.jsonl").exists(), name
    t = env.transcribe(sha, TEXT + f"The depository {EXCH} also published this.\n")      # a bare host quote stays possible
    assert t["transcript_id"]


def test_f2_console_helper_is_false_without_a_real_console(monkeypatch):
    class NotATty:
        def isatty(self):
            return False

    class Boom:
        def isatty(self):
            raise ValueError("closed")

    for fake in (None, NotATty(), Boom()):
        monkeypatch.setattr(T.sys, "stdin", fake)
        assert T._console_stdin() is False


@pytest.mark.skipif(sys.platform != "win32", reason="the NUL device passes isatty only on Windows")
def test_f2_a_nul_stdin_that_claims_to_be_a_tty_is_not_a_console(monkeypatch):
    with open(os.devnull) as nul:
        monkeypatch.setattr(T.sys, "stdin", nul)
        assert nul.isatty() is True                                        # the Windows quirk the gate must not trust
        assert T._console_stdin() is False


@pytest.mark.parametrize("which", ["verify", "revoke"])
def test_f2_the_cli_refuses_non_interactive_stdin_even_with_the_exact_phrase(env, which):
    tid = env.transcribe(env.pdf())["transcript_id"]
    vfile = env.root / "transcripts" / "verifications.jsonl"
    if which == "verify":
        args = ["verify-transcript", "--root", str(env.root), "--transcript", tid, "--verified-by", "agent"]
        phrase = f"I VERIFY {tid[:12]}\n"
    else:
        vid = verify(env.root, tid)["verification_id"]
        args = ["revoke-verification", "--root", str(env.root), "--verification", vid, "--reason", "agent", "--verified-by", "agent"]
        phrase = f"I REVOKE {vid[:12]}\n"
    before = vfile.read_bytes() if vfile.exists() else None
    for stdin_kw in ({"stdin": subprocess.DEVNULL}, {"input": phrase}):
        r = subprocess.run([sys.executable, "-m", "egxlab.cli", "staging", "ca-notice", *args], capture_output=True, text=True,
                           timeout=120, **stdin_kw)
        out = r.stdout + r.stderr
        assert r.returncode != 0 and "agents must not run it" in out and "Traceback" not in out
        assert (vfile.read_bytes() if vfile.exists() else None) == before


def test_f2_revoke_needs_the_typed_phrase_and_eof_is_a_clean_refusal(env):
    tid = env.transcribe(env.pdf())["transcript_id"]
    vid = verify(env.root, tid)["verification_id"]
    vfile = env.root / "transcripts" / "verifications.jsonl"
    before = vfile.read_bytes()
    for wrong in ("yes", "I REVOKE", f"i revoke {vid[:12]}", f"I VERIFY {vid[:12]}", f"I REVOKE {vid[:11]}"):
        with pytest.raises(C.CaNoticeRefused, match="confirmation phrase"):
            T.revoke_verification(env.root, vid, "r", "owner", _input=lambda _p, w=wrong: w, _isatty=lambda: True)

    def eof(_p):
        raise EOFError

    def interrupt(_p):
        raise KeyboardInterrupt

    for hook in (eof, interrupt):
        with pytest.raises(C.CaNoticeRefused, match="nothing recorded"):
            T.revoke_verification(env.root, vid, "r", "owner", _input=hook, _isatty=lambda: True)
        with pytest.raises(C.CaNoticeRefused, match="nothing recorded"):
            T.verify_transcript(env.root, tid, "owner", _input=hook, _isatty=lambda: True)
    assert vfile.read_bytes() == before


def test_f3_a_record_on_a_registry_entry_whose_verification_was_revoked_is_refused_until_re_registered(env):
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    got = env.verified(issuer_sha)

    def reg() -> dict:
        return C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=issuer_sha,
                                 quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap,
                                 transcripts=[got["t"]["transcript_id"]])[0]

    reg()
    revoke(env.root, got["v"]["verification_id"])
    ev = env.capture(ISSUER_HOST, "n2.html")
    with pytest.raises(C.CaNoticeRefused, match="^REGISTRY_SUPERSEDED:"):
        env.record(evidence=ev, linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    assert not (env.root / f"{ISIN}.jsonl").exists()
    verify(env.root, got["t"]["transcript_id"])
    e2 = reg()
    rec = env.record(evidence=ev, linkage_basis="ISSUER_AND_CLASS_IN_NOTICE", linkage_quote="Acme Cement. Security ISIN")
    assert rec["tier"] == "ISSUER_REGISTERED" and rec["registry_entry_id"] == e2["entry_id"]


def test_f4_an_exact_retry_of_a_superseding_transcribe_is_a_no_op_but_a_new_one_cannot_supersede_twice(env):
    sha = env.pdf()
    a = env.transcribe(sha)

    def sup(text: str):
        return T.transcribe(env.root, source_sha256=sha, capture_root=env.cap, page=1, language="en", text_path=env.tfile(text),
                            method="OWNER_TYPED", method_detail=None, omitted_regions=["PRINT_HEADER_FOOTER"],
                            completeness_confirmed=True, produced_by="owner", supersedes=a["transcript_id"])

    b, new = sup(TEXT + "x\n")
    assert new
    again, new2 = sup(TEXT + "x\n")
    assert not new2 and again["transcript_id"] == b["transcript_id"]
    with pytest.raises(C.CaNoticeRefused, match="already superseded"):
        sup(TEXT + "y\n")
    assert len(T._tr(env.root)) == 2


def test_f6_a_leading_byte_order_mark_has_its_own_refusal(env):
    with pytest.raises(C.CaNoticeRefused, match="byte-order mark: save it without BOM"):
        env.transcribe(env.pdf(), chr(0xFEFF) + TEXT)


# ------------------------------------------------------------------------------------------------------- mutation gaps
@pytest.mark.parametrize("field", ["text_sha256", "render_sha256", "source_sha256"])
def test_m05_a_verify_with_a_differing_hash_is_not_a_live_verification(env, field):
    t = env.transcribe(env.pdf())
    v = {"schema": T.VERIFICATION_SCHEMA, "kind": "VERIFY", "transcript_id": t["transcript_id"], "text_sha256": t["text_sha256"],
         "render_sha256": t["render_sha256"], "source_sha256": t["source_sha256"], "statement": "s", "attestation": "OWNER_ASSERTED",
         "verified_by": "owner", "verified_at": C._now()}
    v[field] = "0" * 64
    v["verification_id"] = C._id(v, "verification_id")
    C._append(env.root / "transcripts" / "verifications.jsonl", v, "verification_id")
    with pytest.raises(C.CaNoticeRefused, match="TRANSCRIPT_UNVERIFIED"):
        T.load_transcript_for_use(env.root, t["transcript_id"], env.cap)


def _register(env, **over) -> dict:
    kw = dict(isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=env.capture(ISSUER_HOST, "profile.html"),
              quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap)
    kw.update(over)
    return C.register_issuer(env.root, **kw)[0]


def test_m15_the_registry_uses_the_latest_entry_per_isin_and_host(env):
    e1 = _register(env)
    assert T.transcript_state(env.root)["registry"] == {e1["entry_id"]}
    rec = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                     linkage_quote="Acme Cement. Security ISIN")
    assert rec["registry_entry_id"] == e1["entry_id"] and rec["transcript_ids"] == [] and rec["verification_ids"] == []
    b = bars(drop_at=EX)
    assert one(N_eval([rec], b, T.transcript_state(env.root)))["result"] == "DROP_SEEN"
    e2 = _register(env, issuer_name="Acme Cement SAE")                   # a second REGISTER replaces the first
    assert T.transcript_state(env.root)["registry"] == {e2["entry_id"]}
    assert one(N_eval([rec], b, T.transcript_state(env.root)))["reason"] == "REGISTRY_SUPERSEDED"
    _register(env, revoke=True)                                          # and a later REVOKE removes the entry
    assert T.transcript_state(env.root)["registry"] == set()


def test_m15b_a_revoke_alone_drops_a_capture_bytes_entry_from_the_current_set(env):
    e1 = _register(env)
    rec = env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                     linkage_quote="Acme Cement. Security ISIN")
    assert rec["registry_entry_id"] == e1["entry_id"] and rec["verification_ids"] == []
    _register(env, revoke=True)
    assert e1["entry_id"] not in T.transcript_state(env.root)["registry"]
    out = N_eval([rec], bars(drop_at=EX), T.transcript_state(env.root))
    assert (one(out)["result"], one(out)["reason"]) == ("NOT_TESTED", "REGISTRY_SUPERSEDED")


def test_m18_supersedes_must_name_a_transcript_of_the_same_capture_and_page(env):
    two = pymupdf.open()
    for _ in range(2):
        two.new_page().insert_text((72, 72), "image-only page", fontsize=11)
    f = env.tmp / "two.pdf"
    two.save(f)
    sha = capture(rule_id="ca-notice", file=f, url=f"https://{EXCH}/two.pdf", captured_at=WHEN, captured_by="owner", browser="x",
                  root=env.cap)[0]["sha256"]
    page1 = env.transcribe(sha, page=1)
    with pytest.raises(C.CaNoticeRefused, match="same capture and page"):
        env.transcribe(sha, TEXT + "p2\n", page=2, supersedes=page1["transcript_id"])
    other = env.pdf(name="other.pdf", title="other")
    with pytest.raises(C.CaNoticeRefused, match="same capture and page"):
        env.transcribe(other, supersedes=page1["transcript_id"])
    assert env.transcribe(sha, TEXT + "p2\n", page=2)["page"] == 2


# ------------------------------------------------------------------------------------------------------------- round 2
def test_l1_a_wrapped_or_elided_footer_url_is_refused(env):
    host = "www.acme-ir.example"
    sha = env.pdf(host, "n.pdf", "acme")
    for tail in (f"https://www.\nacme-ir.example/n.pdf 1/1", f"https://www.acme-ir{chr(0x2026)}example/n.pdf 1/1",
                 "https://www.acme-ir.example /n.pdf", "see https:// www.acme-ir.example 1/1"):
        with pytest.raises(C.CaNoticeRefused, match="capture URL or a fragment of it"):
            env.transcribe(sha, TEXT + tail + "\n")
    assert not (env.root / "transcripts" / "transcripts.jsonl").exists()
    assert env.transcribe(sha, TEXT + f"The site {host} is named in the notice.\n")["transcript_id"]


def test_r2_1_a_bare_host_followed_by_a_spaced_slash_in_the_body_is_accepted(env):
    host = "www.cibeg.com"
    sha = env.pdf(host, "n.pdf", "cib")
    for body in (f"Website: {host} / Hotline: 19666\n", f"Website: {host}\n/ Hotline: 19666\n"):
        assert env.transcribe(sha, TEXT + body)["transcript_id"]


def _registry_on_a_verified_transcript(env):
    issuer_sha = env.pdf(ISSUER_HOST, "profile.pdf", "profile")
    got = env.verified(issuer_sha)
    e = C.register_issuer(env.root, isin=ISIN, issuer_name="Acme Cement", host=ISSUER_HOST, evidence=issuer_sha,
                          quote=f"Acme investor relations site {ISSUER_HOST}", recorded_by="owner", capture_root=env.cap,
                          transcripts=[got["t"]["transcript_id"]])[0]
    return issuer_sha, got, e


def test_l3_a_registry_transcript_that_became_ambiguous_cannot_back_a_new_record(env):
    issuer_sha, got, e = _registry_on_a_verified_transcript(env)
    env.verified(issuer_sha, TEXT + "A second current reading of the same page.\n")
    assert e["entry_id"] in T.transcript_state(env.root)["registry"]
    with pytest.raises(C.CaNoticeRefused, match="REGISTRY_SUPERSEDED: .*TRANSCRIPT_AMBIGUOUS"):
        env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                   linkage_quote="Acme Cement. Security ISIN")
    assert not (env.root / f"{ISIN}.jsonl").exists()


def test_l3_a_registry_transcript_whose_text_was_tampered_cannot_back_a_new_record(env):
    _, got, _ = _registry_on_a_verified_transcript(env)
    (env.root / "transcripts" / "text" / f"{got['t']['text_sha256']}.txt").write_bytes(b"tampered")
    with pytest.raises(C.CaNoticeRefused, match="REGISTRY_SUPERSEDED: .*modified"):
        env.record(evidence=env.capture(ISSUER_HOST, "n2.html"), linkage_basis="ISSUER_AND_CLASS_IN_NOTICE",
                   linkage_quote="Acme Cement. Security ISIN")
    assert not (env.root / f"{ISIN}.jsonl").exists()
