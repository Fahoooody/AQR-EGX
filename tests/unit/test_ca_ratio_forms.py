"""DR-013A stage T2: ratio forms (English words 1-20, decimal templates in EN and AR), language versions of one notice,
TERMS_CONFLICT withheld, DATE_NOT_COMPARABLE and cross-version discrepancies. Synthetic tmp fixtures only: no real notice, no
data/ folder, no research home. Transcript cases use the in-process helpers of test_ca_transcript on tmp roots only."""
from __future__ import annotations

import hashlib
import json

import pytest

from egxlab import cli
from egxlab.ops import ca_notice as C
from egxlab.ops import ca_transcript as T
from egxlab.ops.owner_capture import capture
from egxlab.staging import notice_events as N
from tests.unit.test_ca_notice import (CAL, CAL_HEADER, COVERAGE, EX, EXCH, ISIN, NEWS, PUB, S, WHEN, _store, bars, cal_rows, env,
                                       one)
from tests.unit.test_ca_transcript import TEnv, make_pdf, revoke


def run(versions, b, transcript_state=None):
    return N.evaluate(versions, b, cal_rows(), "s" * 64, CAL, transcript_state)


PREV = S[59]
HEAD = f"Acme Cement. Security ISIN {ISIN} ordinary shares.\n"
AR_TERM = "٠٫١ سهم لكل سهم"
AR_SHARES = "307,085,100 سهم"
EN_DATES = {"ex_date_stated": {"date": EX.isoformat(), "quote": f"The ex-date is {EX}"},
            "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}}
AR_DATES = {"ex_date_stated": {"date": EX.isoformat(), "quote": f"تاريخ الاستحقاق {EX}"},
            "notice_published_stated": {"date": PUB.isoformat(), "quote": f"نشر في {PUB}"}}
V1_KEYS = {"schema", "isin", "action_key", "kind", "supersedes", "reason", "relation_quote", "evidence_sha256", "rule_id", "host",
           "url", "captured_at", "tier", "registry_entry_id", "host_list_sha256", "linkage_basis", "linkage_quote", "issuer_name",
           "share_class_basis", "action_type", "convention", "terms", "terms_quote", "share_multiplier", "price_multiplier", "dates",
           "interpreted_by", "quote_basis", "transcript_ids", "verification_ids", "text_known_at", "recorded_at", "recorded_by",
           "attestation", "research_only", "record_id"}



def en_page(ex=EX) -> str:
    return (HEAD + f"One bonus share for every ten shares held. 307,851,000 new shares are issued. The ex-date is {ex}. "
            f"Published on {PUB}. Entitlement is for holders at the close of {PREV}.\n")


def ar_page(term: str = AR_TERM, ex=EX) -> str:
    return (HEAD + f"منحة: {term}. عدد الأسهم الجديدة {AR_SHARES}. تاريخ الاستحقاق {ex}. نشر في {PUB}. حتى إغلاق 16/12/2025.\n")


def cap(env, text: str, host: str = EXCH) -> str:
    name = f"c{hashlib.sha1((host + text).encode('utf-8')).hexdigest()[:12]}.txt"
    f = env.tmp / name
    f.write_text(text, encoding="utf-8")
    return capture(rule_id="ca-notice", file=f, url=f"https://{host}/{name}", captured_at=WHEN, captured_by="owner", browser="x",
                   root=env.cap)[0]["sha256"]


def rec(env, key: str, **over) -> dict:
    return C.record_notice(env.root, **env.kw(key, **over))[0]


def ar_par(sha: str, **over) -> dict:
    d = {"evidence": sha, "language": "ar", "linkage_quote": f"Security ISIN {ISIN} ordinary shares", "convention": "bonus-decimal-per-share/1",
         "terms": {"entitlement_decimal": "0.1"}, "terms_quote": AR_TERM, "dates": AR_DATES}
    d.update(over)
    return d


def words_kw(env, **over) -> dict:
    d = {"evidence": cap(env, en_page()), "convention": "bonus-words/1", "terms": {"bonus_shares": 1, "per_held": 10},
         "terms_quote": "one bonus share for every ten shares", "primary_language": "en", "all_captured_versions_included": True,
         "dates": EN_DATES, "parallel_versions": [ar_par(cap(env, ar_page()))]}
    d.update(over)
    return d


def test_en_words_ratio_is_recorded_with_its_matched_text_and_frozen_config_hashes(env):
    sha = cap(env, HEAD + "One bonus share for every ten existing shares held.\n" + f"The ex-date is {EX}. Published on {PUB}.\n")
    r = rec(env, "W1", evidence=sha, convention="bonus-words/1", terms={"bonus_shares": 1, "per_held": 10},
            terms_quote="one bonus share for every ten existing shares", primary_language="en", all_captured_versions_included=True)
    assert (r["share_multiplier"], r["price_multiplier"]) == ("11/10", "10/11")
    assert r["terms"] == {"bonus_shares": 1, "per_held": 10} and r["terms_quote"] == "one bonus share for every ten existing shares"
    assert r["ratio"]["matched_text"] == "one bonus share for every ten existing shares" and (r["ratio"]["b"], r["ratio"]["n"]) == (1, 10)
    assert (r["ratio"]["convention"], r["ratio"]["language"]) == ("bonus-words/1", "en")
    assert r["config_sha256"] == {"ratio_templates": hashlib.sha256(C.TEMPLATES_PATH.read_bytes()).hexdigest(),
                                  "number_words": hashlib.sha256(C.NUMBER_WORDS_PATH.read_bytes()).hexdigest()}
    assert r["terms_status"] == "SINGLE_VERSION" and r["parallel_versions"] == []


@pytest.mark.parametrize("literal", [AR_TERM, "0.1 سهم لكل سهم"])
def test_ar_decimal_ratio_is_recorded_as_one_tenth_for_arabic_indic_and_latin_digits(env, literal):
    sha = cap(env, ar_page(term=literal))
    r = rec(env, "D1", evidence=sha, convention="bonus-decimal-per-share/1", terms={"entitlement_decimal": "0.1"}, terms_quote=literal,
            primary_language="ar", all_captured_versions_included=True, dates=AR_DATES)
    assert (r["share_multiplier"], r["price_multiplier"]) == ("11/10", "10/11") and r["terms"] == {"entitlement_decimal": "0.1"}
    assert (r["ratio"]["b"], r["ratio"]["n"], r["ratio"]["decimal_literal"], r["ratio"]["language"]) == (1, 10, "0.1", "ar")
    assert r["terms_quote"] == literal


DECOYS = [
    ("twenty one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty-one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("often bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("tenth bonus share for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("a bonus of ten days for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("a bonus of 10% of capital", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en", "must not contain digits"),
    ("EGP 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("bonus of 0.1 per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.10"}, "en", "is not the decimal written"),
    ("1.5 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "1.5"}, "en", "above 0 and below 1"),
    ("one bonus share for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 20}, "en", "do not match"),
    ("one bonus share for every ten shares and two bonus shares for every five shares", "bonus-words/1",
     {"bonus_shares": 1, "per_held": 10}, "en", "next to a compound number, connector"),
    ("one bonus share for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "ar",
     "has no templates for language"),
    ("0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "ar",
     "no bonus-decimal-per-share/1 template matches"),
    # H1: a compound number, connector or punctuation between the two number words
    ("twenty - one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty – one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty—one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty‐one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty, one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty/one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("twenty and one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("one hundred and one bonus shares for every ten shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 10}, "en",
     "no bonus-words/1 template matches"),
    ("zero point one bonus shares for every one shares", "bonus-words/1", {"bonus_shares": 1, "per_held": 1}, "en",
     "no bonus-words/1 template matches"),
    # M1: a currency word or symbol before the decimal, with punctuation or without a space
    ("egp: 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("(egp) 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("pounds 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("£ 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("¥ 0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    ("₹0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "no bonus-decimal-per-share/1 template matches"),
    # L1: only ASCII digits in a decimal
    ("０.１ share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "exactly one number"),
    ("०.१ share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"}, "en",
     "exactly one number"),
]


@pytest.mark.parametrize("quote,convention,terms,lang,msg", DECOYS)
def test_decoys_are_refused(env, quote, convention, terms, lang, msg):
    tail = f"تاريخ الاستحقاق {EX}. نشر في {PUB}." if lang == "ar" else f"The ex-date is {EX}. Published on {PUB}."
    sha = cap(env, HEAD + f"{quote}. {tail}\n")
    dates = AR_DATES if lang == "ar" else EN_DATES
    with pytest.raises(C.CaNoticeRefused, match=msg):
        rec(env, "D", evidence=sha, convention=convention, terms=terms, terms_quote=quote, primary_language=lang,
            all_captured_versions_included=True, dates=dates)
    assert not (env.root / f"{ISIN}.jsonl").exists()


@pytest.mark.parametrize("over,msg", [
    ({"primary_language": None, "all_captured_versions_included": True}, "primary_language"),
    ({"primary_language": "en", "all_captured_versions_included": None}, "every captured language version"),
    ({"primary_language": "en", "all_captured_versions_included": False}, "every captured language version"),
])
def test_t2_convention_needs_primary_language_and_the_all_versions_statement(env, over, msg):
    with pytest.raises(C.CaNoticeRefused, match=msg):
        rec(env, "D", convention="bonus-decimal-per-share/1", terms={"entitlement_decimal": "0.1"}, terms_quote="0.1 share per share",
            **over)
    assert not (env.root / f"{ISIN}.jsonl").exists()


def test_refuses_a_parallel_in_a_language_already_listed(env):
    with pytest.raises(C.CaNoticeRefused, match="listed twice"):
        rec(env, "P", **words_kw(env, parallel_versions=[ar_par(cap(env, ar_page()), language="en")]))


def test_refuses_a_parallel_with_the_same_evidence_as_another_version(env):
    kw = words_kw(env)
    with pytest.raises(C.CaNoticeRefused, match="same evidence"):
        rec(env, "P", **{**kw, "parallel_versions": [ar_par(kw["evidence"])]})


def test_refuses_a_parallel_on_another_host(env):
    news = cap(env, ar_page() + "Reported by a news site.\n", host=NEWS)
    with pytest.raises(C.CaNoticeRefused, match="differs from the primary host"):
        rec(env, "P", **words_kw(env, parallel_versions=[ar_par(news)]))


def test_refuses_a_discrepancy_quote_that_is_absent_from_its_version(env):
    disc = [{"description": "share count", "quotes": [{"version": "primary", "quote": "307,851,000 new shares"},
                                                       {"version": "ar", "quote": "307,999,999 سهم"}]}]
    with pytest.raises(C.CaNoticeRefused, match="does not occur verbatim"):
        rec(env, "P", **words_kw(env, cross_version_discrepancies=disc))


def test_refuses_a_discrepancy_that_cites_one_version_only(env):
    disc = [{"description": "share count", "quotes": [{"version": "primary", "quote": "307,851,000 new shares"},
                                                       {"version": "primary", "quote": "One bonus share for every ten shares"}]}]
    with pytest.raises(C.CaNoticeRefused, match="two different versions"):
        rec(env, "P", **words_kw(env, cross_version_discrepancies=disc))


def test_refuses_a_discrepancy_with_an_unknown_version_label(env):
    disc = [{"description": "share count", "quotes": [{"version": "primary", "quote": "307,851,000 new shares"},
                                                       {"version": "fr", "quote": AR_SHARES}]}]
    with pytest.raises(C.CaNoticeRefused, match="unknown version label"):
        rec(env, "P", **words_kw(env, cross_version_discrepancies=disc))


def test_refuses_dates_not_comparable_when_dates_in_can_parse_the_quote(env):
    par = ar_par(cap(env, ar_page()), dates={"ex_date_stated": AR_DATES["ex_date_stated"]},
                 dates_not_comparable={"entitlement_cutoff_stated": {"quote": f"نشر في {PUB}"}})
    with pytest.raises(C.CaNoticeRefused, match="parseable"):
        rec(env, "P", **words_kw(env, parallel_versions=[par]))


def test_refuses_an_unknown_key_on_a_parallel_version(env):
    with pytest.raises(C.CaNoticeRefused, match="unknown keys"):
        rec(env, "P", **words_kw(env, parallel_versions=[ar_par(cap(env, ar_page()), foo=1)]))


def test_config_files_are_checked_for_bom_schema_slots_and_lexicon_range(env, tmp_path):
    tpl, words = C.TEMPLATES_PATH.read_bytes(), C.NUMBER_WORDS_PATH.read_bytes()
    assert C.load_ratio_config()["config_sha256"] == {"ratio_templates": hashlib.sha256(tpl).hexdigest(),
                                                       "number_words": hashlib.sha256(words).hexdigest()}
    bom_t = tmp_path / "bom.json"
    bom_t.write_bytes(b"\xef\xbb\xbf" + tpl)
    with pytest.raises(C.CaNoticeRefused, match="byte order mark"):
        C.load_ratio_config(templates_path=bom_t)
    bad_schema = tmp_path / "schema.json"
    bad_schema.write_bytes(tpl.replace(b"ratio-templates/1", b"ratio-templates/2"))
    with pytest.raises(C.CaNoticeRefused, match="schema"):
        C.load_ratio_config(templates_path=bad_schema)
    no_n = tmp_path / "slot.json"
    no_n.write_bytes(tpl.replace(b"every {n} shares\"", b"every ten shares\""))
    with pytest.raises(C.CaNoticeRefused, match="exactly the slots"):
        C.load_ratio_config(templates_path=no_n)
    with pytest.raises(C.CaNoticeRefused, match="exactly the slots"):
        rec(env, "P", templates_path=no_n, **words_kw(env))
    big = tmp_path / "words.json"
    big.write_bytes(words.replace(b"\"twenty\": 20", b"\"twenty\": 21"))
    with pytest.raises(C.CaNoticeRefused, match="1..20"):
        C.load_ratio_config(words_path=big)
    bom_w = tmp_path / "bomw.json"
    bom_w.write_bytes(b"\xef\xbb\xbf" + words)
    with pytest.raises(C.CaNoticeRefused, match="byte order mark"):
        C.load_ratio_config(words_path=bom_w)


def test_en_words_and_ar_decimal_agreeing_are_recorded_as_agree_and_the_fractional_gate_withholds(env):
    r = rec(env, "P", **words_kw(env))
    assert r["terms_status"] == "AGREE" and r["version_comparison"]["terms"] == "AGREE"
    assert r["parallel_versions"][0]["share_multiplier"] == "11/10" and r["parallel_versions"][0]["language"] == "ar"
    assert {x["status"] for x in r["version_comparison"]["dates"]} == {"AGREE"} and len(r["version_comparison"]["dates"]) == 2
    a = one(run([r], bars(drop_at=EX)), "P")
    assert (a["result"], a["reason"]) == ("NOT_TESTED", "FRACTIONAL_HANDLING_NOT_RECORDED")
    v1 = env.record("V1")
    assert one(run([v1], bars(drop_at=EX)), "V1")["result"] == "DROP_SEEN"


def test_en_one_tenth_and_ar_point_two_is_recorded_as_terms_conflict_and_withheld(env):
    ar = cap(env, ar_page(term="0.2 سهم لكل سهم"))
    r = rec(env, "P", **words_kw(env, parallel_versions=[ar_par(ar, terms={"entitlement_decimal": "0.2"}, terms_quote="0.2 سهم لكل سهم")]))
    assert r["terms_status"] == "TERMS_CONFLICT" and r["version_comparison"]["terms"] == "CONFLICT"
    assert r["parallel_versions"][0]["share_multiplier"] == "6/5"
    a = one(run([r], bars(drop_at=EX)), "P")
    assert (a["result"], a["reason"]) == ("NOT_TESTED", "TERMS_CONFLICT")
    assert a["detail"] == "the language versions disagree on terms or dates; withheld and disclosed"


def test_a_date_mismatch_between_parseable_versions_is_terms_conflict(env):
    ar = cap(env, ar_page(ex=S[61]))
    par = ar_par(ar, dates={**AR_DATES, "ex_date_stated": {"date": S[61].isoformat(), "quote": f"تاريخ الاستحقاق {S[61]}"}})
    r = rec(env, "P", **words_kw(env, parallel_versions=[par]))
    assert r["terms_status"] == "TERMS_CONFLICT" and r["version_comparison"]["terms"] == "AGREE"
    ex_entry = next(x for x in r["version_comparison"]["dates"] if x["kind"] == "ex_date_stated")
    assert (ex_entry["status"], ex_entry["primary"], ex_entry["parallel"]) == ("CONFLICT", EX.isoformat(), S[61].isoformat())
    assert one(run([r], bars(drop_at=EX)), "P")["reason"] == "TERMS_CONFLICT"


def test_a_cutoff_written_in_a_form_dates_in_cannot_parse_is_disclosed_not_a_conflict(env):
    par = ar_par(cap(env, ar_page()), dates=AR_DATES,
                 dates_not_comparable={"entitlement_cutoff_stated": {"quote": "حتى إغلاق 16/12/2025"}})
    r = rec(env, "P", **words_kw(env, dates={**EN_DATES, "entitlement_cutoff_stated": {
        "date": PREV.isoformat(), "quote": f"holders at the close of {PREV}"}}, parallel_versions=[par]))
    cutoff = next(x for x in r["version_comparison"]["dates"] if x["kind"] == "entitlement_cutoff_stated")
    assert cutoff["status"] == "DATE_NOT_COMPARABLE" and cutoff["parallel"] is None
    assert r["terms_status"] == "AGREE"


def test_discrepancy_is_stored_verbatim_disclosed_in_the_report_and_never_changes_terms(env):
    disc = [{"description": "share count differs between versions",
             "quotes": [{"version": "primary", "quote": "307,851,000 new shares"}, {"version": "ar", "quote": AR_SHARES}]}]
    r = rec(env, "P", **words_kw(env, cross_version_discrepancies=disc))
    assert r["cross_version_discrepancies"] == disc and r["terms_status"] == "AGREE"
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    doc = C.report(store_path=store, isin=ISIN, out=env.tmp / "rep", root=env.root, calendar=cal)
    text = json.dumps(doc, ensure_ascii=False)
    assert "307,851,000 new shares" in text and AR_SHARES in text
    action = next(a for a in doc["series"][0]["evaluation"]["actions"] if a["action_key"] == "P")
    assert action["cross_version_discrepancies"] == disc and action["terms_status"] == "AGREE"
    assert doc["ratio_config_sha256"]["frozen"] == [r["config_sha256"]]
    assert doc["ratio_config_sha256"]["current"] == r["config_sha256"]


def test_v1_record_keeps_its_key_set_and_two_v1_convention_versions_are_not_gated(env):
    v1 = env.record("V1")
    assert set(v1) == V1_KEYS
    assert one(run([v1], bars(drop_at=EX)), "V1")["result"] == "DROP_SEEN"
    par = ar_par(cap(env, HEAD + f"منحة 1 سهم لكل 10 أسهم. تاريخ الاستحقاق {EX}. نشر في {PUB}.\n"),
                 convention="bonus-b-per-n/1", terms={"bonus_shares": 1, "per_held": 10}, terms_quote="منحة 1 سهم لكل 10 أسهم")
    v2 = rec(env, "V2", primary_language="en", all_captured_versions_included=True, parallel_versions=[par])
    assert v2["terms_status"] == "AGREE" and v2["convention"] == "bonus-b-per-n/1"
    assert one(run([v2], bars(drop_at=EX)), "V2")["result"] == "DROP_SEEN"


def test_transcript_parallel_is_unioned_on_the_record_and_revoking_it_supersedes_the_record(env):
    te = TEnv(env.tmp)
    pdf = te.tmp / "ar.pdf"
    make_pdf(pdf, ar_page(), "")
    sha = capture(rule_id="ca-notice", file=pdf, url=f"https://{EXCH}/ar.pdf", captured_at=WHEN, captured_by="owner", browser="x",
                  root=te.cap)[0]["sha256"]
    tv = te.verified(sha, text=ar_page(), language="ar")
    tid, vid = tv["t"]["transcript_id"], tv["v"]["verification_id"]
    par = ar_par(sha, transcripts=[tid])
    r = rec(te, "TX", **words_kw(te, parallel_versions=[par]))
    assert r["transcript_ids"] == [tid] and r["verification_ids"] == [vid] and r["parallel_versions"][0]["transcript_ids"] == [tid]
    state = lambda: T.transcript_state(te.root)                       # noqa: E731
    assert one(run([r], bars(drop_at=EX), transcript_state=state()), "TX")["reason"] == "FRACTIONAL_HANDLING_NOT_RECORDED"
    revoke(te.root, vid)
    assert one(run(C.load_versions(te.root, ISIN), bars(drop_at=EX), transcript_state=state()), "TX")["reason"] == "TEXT_BASIS_SUPERSEDED"


def _cli(capsys, *args):
    with pytest.raises(SystemExit) as e:
        cli.main(["staging", "ca-notice", *args])
    return e.value.code, capsys.readouterr().out


def test_cli_records_a_decimal_ratio_and_refuses_a_versions_file_with_a_bom(env, capsys):
    ar = cap(env, ar_page())
    common = ["--root", str(env.root), "--evidence-root", str(env.cap), "--sources", str(env.sources), "--isin", ISIN,
              "--evidence", ar, "--linkage-basis", "ISIN_IN_NOTICE", "--linkage-quote", f"Security ISIN {ISIN} ordinary shares",
              "--interpreted-by", "owner", "--recorded-by", "owner", "--action-type", "BONUS",
              "--convention", "bonus-decimal-per-share/1", "--entitlement-decimal", "0.1", "--terms-quote", AR_TERM,
              "--primary-language", "ar", "--all-captured-versions-included",
              "--ex-date-stated", str(EX), "--ex-date-stated-quote", f"تاريخ الاستحقاق {EX}",
              "--notice-published-stated", str(PUB), "--notice-published-stated-quote", f"نشر في {PUB}"]
    code, text = _cli(capsys, "record", "--action-key", "CLI1", *common)
    assert code == 0 and "recorded: RECORD" in text
    assert C.load_versions(env.root, ISIN)[0]["share_multiplier"] == "11/10"
    vf = env.tmp / "versions.json"
    vf.write_bytes(b"\xef\xbb\xbf" + json.dumps({"parallel_versions": []}).encode("utf-8"))
    code, text = _cli(capsys, "record", "--action-key", "CLI2", "--versions-file", str(vf), *common)
    assert code == 2 and text.startswith("REFUSED") and "byte order mark" in text
    assert len(C.load_versions(env.root, ISIN)) == 1


def test_a_terms_conflict_record_still_makes_a_neighbouring_v1_action_inconclusive(env):
    ar = cap(env, ar_page(term="0.2 سهم لكل سهم"))
    rec(env, "P", **words_kw(env, parallel_versions=[ar_par(ar, terms={"entitlement_decimal": "0.2"}, terms_quote="0.2 سهم لكل سهم")]))
    env.record("NEAR", dates={"ex_date_stated": {"date": S[63].isoformat(), "quote": f"Another ex-date is {S[63]}"},
                              "notice_published_stated": {"date": PUB.isoformat(), "quote": f"Published on {PUB}"}})
    out = run(C.load_versions(env.root, ISIN), bars(drop_at=EX))
    assert one(out, "P")["reason"] == "TERMS_CONFLICT"
    near = one(out, "NEAR")
    assert (near["result"], near["reason"]) == ("INCONCLUSIVE", "overlapping documented actions")


# ------------------------------------------------------------------------------- review r1 fixes: decoys the quote trims away
H2 = [
    ("twenty-one bonus shares for every ten shares", "one bonus shares for every ten shares", "bonus-words/1",
     {"bonus_shares": 1, "per_held": 10}, "no bonus-words/1 template matches"),
    ("twenty one bonus shares for every ten shares", "one bonus shares for every ten shares", "bonus-words/1",
     {"bonus_shares": 1, "per_held": 10}, "no bonus-words/1 template matches"),
    ("EGP 0.1 share per share", "0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"},
     "no bonus-decimal-per-share/1 template matches"),
    ("10.1 share per share", "0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"},
     "no bonus-decimal-per-share/1 template matches"),
    ("-0.1 share per share", "0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"},
     "no bonus-decimal-per-share/1 template matches"),
    ("0.1 share per shareholder", "0.1 share per share", "bonus-decimal-per-share/1", {"entitlement_decimal": "0.1"},
     "no bonus-decimal-per-share/1 template matches"),
]


@pytest.mark.parametrize("page_text,quote,convention,terms,msg", H2)
def test_a_trimmed_quote_cannot_hide_the_text_before_it(env, page_text, quote, convention, terms, msg):
    sha = cap(env, HEAD + f"{page_text}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match=msg):
        rec(env, "D", evidence=sha, convention=convention, terms=terms, terms_quote=quote, primary_language="en",
            all_captured_versions_included=True, dates=EN_DATES)
    assert not (env.root / f"{ISIN}.jsonl").exists()


def test_a_full_sentence_quote_with_existing_shares_still_records(env):
    q = "The board approved one bonus share for every ten existing shares held."
    sha = cap(env, HEAD + f"{q}\nThe ex-date is {EX}. Published on {PUB}.\n")
    r = rec(env, "L", evidence=sha, convention="bonus-words/1", terms={"bonus_shares": 1, "per_held": 10}, terms_quote=q,
            primary_language="en", all_captured_versions_included=True, dates=EN_DATES)
    assert (r["ratio"]["b"], r["ratio"]["n"], r["share_multiplier"]) == (1, 10, "11/10") and r["terms_quote"] == q


def test_two_word_ratios_in_one_quote_are_ambiguous(env):
    q = "one bonus share for every ten shares; one bonus share for every five shares"
    sha = cap(env, HEAD + f"{q}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match="ambiguous"):
        rec(env, "D", evidence=sha, convention="bonus-words/1", terms={"bonus_shares": 1, "per_held": 10}, terms_quote=q,
            primary_language="en", all_captured_versions_included=True, dates=EN_DATES)


def test_a_words_quote_that_states_a_contradicting_decimal_is_ambiguous(env):              # L2
    q = "one bonus share for every ten shares, i.e. 0.2 share per share"
    sha = cap(env, HEAD + f"{q}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match="must not contain digits"):
        rec(env, "D", evidence=sha, convention="bonus-words/1", terms={"bonus_shares": 1, "per_held": 10}, terms_quote=q,
            primary_language="en", all_captured_versions_included=True, dates=EN_DATES)
    assert not (env.root / f"{ISIN}.jsonl").exists()


# ------------------------------------------------------------------------------------- review r1 fixes: linkage and parallels
def test_a_parallel_capture_of_another_isin_on_the_same_host_is_refused(env):              # M2
    other = "EGS00000B022"
    par = ar_par(cap(env, ar_page().replace(ISIN, other)), linkage_quote=f"Security ISIN {other} ordinary shares")
    with pytest.raises(C.CaNoticeRefused, match="does not satisfy"):
        rec(env, "P", **words_kw(env, parallel_versions=[par]))
    assert not (env.root / f"{ISIN}.jsonl").exists()


def test_a_parallel_without_a_linkage_quote_is_refused(env):                              # M2
    par = ar_par(cap(env, ar_page()))
    del par["linkage_quote"]
    with pytest.raises(C.CaNoticeRefused, match="linkage quote is missing"):
        rec(env, "P", **words_kw(env, parallel_versions=[par]))


def test_a_v1_primary_with_a_t2_parallel_is_withheld_by_the_fractional_gate(env):         # M3 (a)
    v3 = rec(env, "V3", primary_language="en", all_captured_versions_included=True, parallel_versions=[ar_par(cap(env, ar_page()))])
    assert v3["convention"] == "bonus-b-per-n/1" and v3["terms_status"] == "AGREE"
    a = one(run([v3], bars(drop_at=EX)), "V3")
    assert (a["result"], a["reason"]) == ("NOT_TESTED", "FRACTIONAL_HANDLING_NOT_RECORDED")


@pytest.mark.parametrize("date_,msg", [(S[61].isoformat(), "is not found in its quote"), ("16/12/2025", "is not ISO"),
                                       ("2025-02-30", "is not a real date")])
def test_a_parallel_date_must_be_iso_real_and_in_its_quote(env, date_, msg):              # M3 (b)
    par = ar_par(cap(env, ar_page()), dates={"ex_date_stated": {"date": date_, "quote": f"تاريخ الاستحقاق {EX}"}})
    with pytest.raises(C.CaNoticeRefused, match=msg):
        rec(env, "P", **words_kw(env, parallel_versions=[par]))


@pytest.mark.parametrize("q,msg", [("0.1 share per share and 0.2 share per share", "exactly one number"),
                                   ("0.1 share per share and 0.10 share per share", "exactly one number"),
                                   ("0.1 share per share, i.e. one bonus share for every five shares", "more than one ratio"),
                                   ("0.1 share per share (20%)", "exactly one number"),
                                   ("0.1 share per share or 2 shares", "exactly one number")])
def test_a_decimal_quote_with_two_literals_is_ambiguous(env, q, msg):                    # M3 (c)
    sha = cap(env, HEAD + f"{q}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match=msg):
        rec(env, "D", evidence=sha, convention="bonus-decimal-per-share/1", terms={"entitlement_decimal": "0.1"}, terms_quote=q,
            primary_language="en", all_captured_versions_included=True, dates=EN_DATES)
    assert not (env.root / f"{ISIN}.jsonl").exists()


def test_the_same_kind_in_a_parallel_dates_and_dates_not_comparable_is_refused(env):      # M3 (d)
    ar = cap(env, ar_page() + "تاريخ الاستحقاق يعلن لاحقا.\n")
    par = ar_par(ar, dates={"ex_date_stated": AR_DATES["ex_date_stated"]},
                 dates_not_comparable={"ex_date_stated": {"quote": "تاريخ الاستحقاق يعلن لاحقا"}})
    with pytest.raises(C.CaNoticeRefused, match="both dates and dates_not_comparable"):
        rec(env, "P", **words_kw(env, parallel_versions=[par]))


def test_cli_refuses_a_missing_versions_file_with_exit_2_and_no_traceback(env, capsys):   # M3 (f) / L3
    ar = cap(env, ar_page())
    common = ["--root", str(env.root), "--evidence-root", str(env.cap), "--sources", str(env.sources), "--isin", ISIN,
              "--evidence", ar, "--linkage-basis", "ISIN_IN_NOTICE", "--linkage-quote", f"Security ISIN {ISIN} ordinary shares",
              "--interpreted-by", "owner", "--recorded-by", "owner", "--action-type", "BONUS",
              "--convention", "bonus-decimal-per-share/1", "--entitlement-decimal", "0.1", "--terms-quote", AR_TERM,
              "--primary-language", "ar", "--all-captured-versions-included",
              "--ex-date-stated", str(EX), "--ex-date-stated-quote", f"تاريخ الاستحقاق {EX}",
              "--notice-published-stated", str(PUB), "--notice-published-stated-quote", f"نشر في {PUB}"]
    code, text = _cli(capsys, "record", "--action-key", "CLI3", "--versions-file", str(env.tmp / "missing.json"), *common)
    assert code == 2 and text.startswith("REFUSED") and "Traceback" not in text
    assert C.load_versions(env.root, ISIN) == []


def test_report_of_a_v1_only_notice_survives_a_missing_ratio_templates_file(env, tmp_path, monkeypatch):       # L4
    env.record("V1")
    monkeypatch.setattr(C, "TEMPLATES_PATH", tmp_path / "missing_ratio_templates.json")
    store, cal = _store(env.tmp), env.tmp / "cal.csv"
    cal.write_text(CAL_HEADER + COVERAGE, encoding="utf-8")
    doc = C.report(store_path=store, isin=ISIN, out=env.tmp / "rep_l4", root=env.root, calendar=cal)
    assert doc["ratio_config_sha256"]["current"]["ratio_templates"] is None
    assert doc["ratio_config_sha256"]["current"]["number_words"] == hashlib.sha256(C.NUMBER_WORDS_PATH.read_bytes()).hexdigest()
    assert doc["ratio_config_sha256"]["frozen"] == []


# ------------------------------------------------------------------------------------- review r2 fixes (lead)
@pytest.mark.parametrize("page,lang", [("egp/0.1 share per share", "en"), ("egp - 0.1 share per share", "en"),
                                       ("egp \u2013 0.1 share per share", "en"), ("egp. 0.1 share per share", "en"),
                                       ("egp = 0.1 share per share", "en"), ("dollars 0.1 share per share", "en"),
                                       ("egp 1 0.1 share per share", "en"), ("1 0.1 share per share", "en"),
                                       ("\u062c.\u0645. 0.1 \u0633\u0647\u0645 \u0644\u0643\u0644 \u0633\u0647\u0645", "ar"),
                                       ("\u062c\u0646\u064a\u0647\u064b\u0627 0.1 \u0633\u0647\u0645 \u0644\u0643\u0644 \u0633\u0647\u0645", "ar"),
                                       ("\u062c\u0646\u064a\u0647/0.1 \u0633\u0647\u0645 \u0644\u0643\u0644 \u0633\u0647\u0645", "ar")])
def test_a_unit_or_number_before_the_decimal_is_found_across_separators_and_diacritics(env, page, lang):   # r2 MEDIUM A
    q = "0.1 share per share" if lang == "en" else "0.1 \u0633\u0647\u0645 \u0644\u0643\u0644 \u0633\u0647\u0645"
    sha = cap(env, HEAD + f"Bonus: {page}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match="no bonus-decimal-per-share/1 template matches"):
        rec(env, "U", evidence=sha, convention="bonus-decimal-per-share/1", terms={"entitlement_decimal": "0.1"}, terms_quote=q,
            primary_language=lang, all_captured_versions_included=True, dates=EN_DATES)
    assert not (env.root / f"{ISIN}.jsonl").exists()


@pytest.mark.parametrize("page", ["20/one bonus shares for every ten shares", "20\u2212one bonus shares for every ten shares",
                                  "20 one bonus shares for every ten shares"])
def test_a_digit_before_a_word_number_is_a_compound(env, page):                                # r2 LOW 1
    sha = cap(env, HEAD + f"Bonus: {page}. The ex-date is {EX}. Published on {PUB}.\n")
    with pytest.raises(C.CaNoticeRefused, match="no bonus-words/1 template matches"):
        rec(env, "W", evidence=sha, convention="bonus-words/1", terms={"bonus_shares": 1, "per_held": 10},
            terms_quote="one bonus shares for every ten shares", primary_language="en", all_captured_versions_included=True,
            dates=EN_DATES)


def test_a_template_running_past_the_end_of_the_quote_is_refused(env):                         # r2 LOW 3
    q = "one bonus share for every ten shares or zero share per"
    sha = cap(env, HEAD + f"Bonus: {q} share held. The ex-date is {EX}. Published on {PUB}.\n")
    words = {"convention": "bonus-words/1", "terms": {"bonus_shares": 1, "per_held": 10}, "primary_language": "en",
             "all_captured_versions_included": True, "dates": EN_DATES}
    rec(env, "OK", evidence=sha, terms_quote="one bonus share for every ten shares", **words)       # the clean quote records
    page = HEAD + f"Bonus: one bonus share for every ten shares or two bonus shares for every five shares. Published on {PUB}. The ex-date is {EX}.\n"
    with pytest.raises(C.CaNoticeRefused, match="compound number, connector"):
        rec(env, "S", evidence=cap(env, page), terms_quote="one bonus share for every ten shares or two bonus shares for every", **words)


@pytest.mark.parametrize("bad", [5, [5], [{"evidence": "x", "language": "ar", "terms": [1]}],
                                 [{"evidence": "x", "language": "ar", "dates": "x"}],
                                 [{"evidence": "x", "language": "ar", "dates": {"ex_date_stated": "x"}}],
                                 [{"evidence": "x", "language": "ar", "transcripts": 5}],
                                 [{"evidence": "x", "language": "ar", "dates_not_comparable": [1]}]])
def test_malformed_parallel_versions_are_refused_not_crashing(env, bad):                        # r2 LOW 5
    sha = cap(env, ar_page())                          # a real capture, so only the shape check can refuse
    bad = [{**p, "evidence": sha} if isinstance(p, dict) else p for p in bad] if isinstance(bad, list) else bad
    with pytest.raises(C.CaNoticeRefused, match="malformed|must be lists|needs evidence and language"):
        rec(env, "M", **words_kw(env, parallel_versions=bad))
    assert not (env.root / f"{ISIN}.jsonl").exists()


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_every_transcript_holding_the_quote_is_checked_not_only_the_first(env, order):          # r2 LOW 4
    import pymupdf

    te = TEnv(env.tmp)
    two = pymupdf.open()
    for _ in range(2):
        two.new_page().insert_text((72, 72), "image-only page", fontsize=11)
    f = te.tmp / "two.pdf"
    two.save(f)
    sha = capture(rule_id="ca-notice", file=f, url=f"https://{EXCH}/two.pdf", captured_at=WHEN, captured_by="owner", browser="x",
                  root=te.cap)[0]["sha256"]
    tail = f"The ex-date is {EX}. Published on {PUB}.\n"
    p1 = te.verified(sha, text=HEAD + "Bonus: one bonus share for every ten shares. " + tail, page=1)["t"]["transcript_id"]
    p2 = te.verified(sha, text=HEAD + "Bonus: twenty-one bonus share for every ten shares. " + tail, page=2)["t"]["transcript_id"]
    tids = [(p1, p2)[i] for i in order]
    with pytest.raises(C.CaNoticeRefused, match="no bonus-words/1 template matches"):
        C.record_notice(te.root, **te.kw("TT", evidence=sha, transcripts=tids, convention="bonus-words/1",
                                         terms={"bonus_shares": 1, "per_held": 10}, terms_quote="one bonus share for every ten shares",
                                         primary_language="en", all_captured_versions_included=True, dates=EN_DATES))
    assert not (te.root / f"{ISIN}.jsonl").exists()
