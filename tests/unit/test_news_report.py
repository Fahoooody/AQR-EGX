"""A cited, deterministic report over one snapshot — and the discipline that it may add nothing.

The property under test is that the prose is a *rendering*, not a second source of truth: every number and every
tag in the markdown is a row of `newsdoc.export.snapshot`, each carrying the citation a reader would check first
(document, page, anchor, the review that adopted it). Where the record is silent the report says it is silent, and
text that arrived from a page is treated as evidence about that page — directional controls are named as code points
rather than obeyed, and a pipe in a printed label cannot invent a column.

Synthetic documents in a temporary home. No network, no model, no production store.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.newsdoc import events as E
from egxlab.newsdoc import export as X
from egxlab.newsdoc import facts as F
from egxlab.newsdoc import report as R
from egxlab.ops import backup

CAIRO = timezone(timedelta(hours=2))
T1 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
T2 = T1 + timedelta(hours=4)
T3 = T1 + timedelta(days=2)
ON_DATE = date(2026, 11, 3)

STATEMENT = """Consolidated Financial Statements
For the full year 2025
Revenue 3,400 million EGP
Net profit 1,250.5 million EGP
"""
AR_LINE = "أوصى مجلس الإدارة بتوزيع أرباح نقدية على المساهمين عن العام المالي ٢٠٢٥ بواقع 0.50 جنيه للسهم"


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s, tmp_path
    s.close()


def observe(store, oid="obs-1", *, at=T1, source_id="test.ir"):
    store.put_observation(C.SourceObservation(
        observation_id=oid, origin=C.Origin.FIXTURE, source_id=source_id, source_identity="Test Issuer IR",
        fetched_at=at, content_hash="sha-" + oid, parser_version="test/1", retention_basis="synthetic fixture"))


def propose(store, text=STATEMENT, *, obs="obs-1", at=T1, doc="cib-2025-fy"):
    return F.propose(store, observation_id=obs, text=text, available_at=at, recorded_at=at, doc_key=doc)


def of_metric(result, metric):
    rows = [c for c in result.candidates if c.metric == metric]
    assert len(rows) == 1, f"expected one {metric} candidate, got {[c.metric for c in result.candidates]}"
    return rows[0]


def confirm(store, cand, *, at=T2, value=None):
    return F.confirm_by_owner(store, fact_id=cand.fact_id, by="owner", at=at, typed_value=value)


def add_doc(home, *, key="cib-2025-fy", title="Consolidated Financial Statements", now=T1, published_at=None):
    st, s, tmp = home
    p = Path(tmp) / f"{key}.txt"
    p.write_bytes(STATEMENT.encode("utf-8"))
    return L.add_document(s, st, p, doc_key=key, source="fictional test source", granted_by="Owner",
                          basis="synthetic test material", now=now, published_at=published_at, title=title)


def two_facts(home, store):
    """One page, one observation, a document row, and two readings the owner put in force."""
    add_doc(home)
    observe(store)
    result = propose(store)
    net, rev = of_metric(result, "net_profit_or_loss"), of_metric(result, "revenue")
    confirm(store, net)
    confirm(store, rev)
    return net, rev


def rendered(home, at=T2, **kw):
    st, s, _ = home
    return R.render(s, st, at, **kw)


def section(markdown, title):
    """The text under one `## ` heading, so a table can be counted rather than eyeballed."""
    tail = markdown.split(f"## {title}", 1)[1]
    nxt = tail.find("\n## ")
    return tail[:nxt if nxt >= 0 else len(tail)]


def table_body(markdown, title):
    rows = [l for l in section(markdown, title).splitlines() if l.startswith("|")]
    return rows[2:]  # the header and its separator row are not data


# ------------------------------------------------------------------- the report is a rendering, not a source
def test_every_confirmed_number_in_the_text_is_a_row_in_the_snapshot(home):
    _, store, _ = home
    two_facts(home, store)
    out = rendered(home)
    rows = out["snapshot"]["facts"]
    assert len(table_body(out["markdown"], "Confirmed facts")) == len(rows) == 2
    for row in rows:
        assert out["markdown"].count(row["value"]) == 1, f"{row['value']} should appear exactly once"
        assert row["raw_text"] in out["markdown"]
    assert "9,999" not in out["markdown"], "no number that is not on the record"


def test_rendering_the_same_state_twice_gives_the_same_bytes(home):
    _, store, _ = home
    two_facts(home, store)
    first, second = rendered(home), rendered(home)
    assert first["markdown"] == second["markdown"]
    assert first["markdown_sha256"] == second["markdown_sha256"]
    assert first["digest"] == second["digest"]


def test_a_correction_at_a_later_instant_leaves_the_earlier_report_byte_identical(home):
    _, store, _ = home
    net, _ = two_facts(home, store)
    before = rendered(home, T2)["markdown"]

    confirm(store, net, at=T3, value="1,300")

    assert rendered(home, T2)["markdown"] == before, "the T2 text must not be edited by a T3 review"
    later = rendered(home, T3)
    assert later["digest"] != rendered(home, T2)["digest"]
    assert "1300" in later["markdown"] and "1300" not in before


def test_the_report_holds_no_computation_the_snapshot_lacks(home):
    _, store, _ = home
    two_facts(home, store)
    out = rendered(home)
    numbers_in_text = set(re.findall(r"\d[\d,]*(?:\.\d+)?", out["markdown"]))
    rows = {str(r["value"]) for r in out["snapshot"]["facts"] if r["value"]}
    rows |= {r["raw_text"] for r in out["snapshot"]["facts"] if r["raw_text"]}
    assert rows <= numbers_in_text
    # a derived figure (a sum, a margin, a growth rate) would be a number in the text that no row carries
    for derived in ("4650.5", "4650", "36.8"):
        assert derived not in out["markdown"]


# ---------------------------------------------------------------------------- every line shows its citation
def test_a_fact_line_names_the_document_anchor_row_label_and_the_review_that_adopted_it(home):
    _, store, _ = home
    two_facts(home, store)
    text = rendered(home)["markdown"]
    assert "doc `cib-2025-fy`" in text
    assert "anchor `char:" in text
    assert "label `Net profit" in text
    assert "reviewed " in text and "by `owner`" in text and "via `OWNER_TYPED`" in text
    assert "obs `obs-1`" in text


def test_a_fact_with_no_document_row_says_so_instead_of_borrowing_a_plausible_one(home):
    _, store, _ = home
    observe(store)
    cand = of_metric(propose(store, doc=None), "net_profit_or_loss")
    confirm(store, cand)
    text = rendered(home)["markdown"]
    assert "doc **unknown**" in text
    assert "cib-2025-fy" not in text


def test_a_cell_reading_carries_its_page_and_the_label_the_parser_asserted(home):
    _, store, _ = home
    observe(store)
    result = F.propose(store, observation_id="obs-1", text="", available_at=T1, recorded_at=T1,
                       doc_key="cib-2025-fy",
                       cells=[F.TableCell(row_label="Net profit", column_label="FY 2025", raw="1,250.5", page=3)])
    confirm(store, of_metric(result, "net_profit_or_loss"))
    out = rendered(home)
    assert "p.3" in out["markdown"]
    assert "label `Net profit`" in out["markdown"]


def test_an_unattributed_fact_is_rendered_as_not_stated_and_the_note_travels(home):
    _, store, _ = home
    two_facts(home, store)
    out = rendered(home)
    assert all(r["security_id"] is None for r in out["snapshot"]["facts"])
    assert table_body(out["markdown"], "Confirmed facts")[0].startswith("| not stated |")
    assert "EGX" not in out["markdown"], "the renderer must not invent an issuer code"
    assert any("unattributed" in n for n in out["snapshot"]["notes"])
    assert "unattributed" in section(out["markdown"], "Not handed on")


def test_a_fact_attributed_to_a_security_names_that_security_in_its_column(home):
    _, store, _ = home
    observe(store)
    result = F.propose(store, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T1,
                       doc_key="cib-2025-fy", security_id="EGX0001")
    confirm(store, of_metric(result, "net_profit_or_loss"))
    rows = table_body(rendered(home)["markdown"], "Confirmed facts")
    assert rows and all(l.startswith("| EGX0001 |") for l in rows)


def test_an_event_tag_is_reported_with_its_rule_and_the_sentence_verbatim(home):
    _, store, _ = home
    observe(store)
    hit = E.tag_document(store, observation_id="obs-1", text=AR_LINE, on_date=ON_DATE, available_at=T1,
                         recorded_at=T1, issuer_text="Test Issuer", doc_key="test-issuer-ar",
                         origin=C.Origin.FIXTURE)
    assert hit.events
    out = rendered(home)
    assert out["snapshot"]["events"]
    line = next(l for l in table_body(out["markdown"], "Event tags") if "DIVIDEND" in l)
    assert "توزيع أرباح" in line, "the excerpt is the page's own words"
    assert f"`{E.RULE_VERSION}`" in line, "the rule version travels with the tag"


# --------------------------------------------------------------------------- emptiness and refusal are stated
def test_a_report_with_nothing_confirmed_says_that_and_counts_what_is_waiting(home):
    _, store, _ = home
    observe(store)
    propose(store)
    text = rendered(home, T1)["markdown"]
    assert "No fact was confirmed at this instant" in text
    assert "2 reading(s) exist in another review state" in text
    assert "- `candidate`: 2 reading(s)" in section(text, "Not handed on")


def test_an_unprobed_source_is_reported_unknown_and_not_as_healthy(home):
    _, store, _ = home
    text = rendered(home, source_ids=["never-tried"])["markdown"]
    assert "**UNKNOWN**" in text and "not as healthy" in text
    assert "**HEALTHY**" not in text


def test_an_empty_home_still_renders_a_report_that_says_it_is_empty(home):
    out = rendered(home)
    assert out["snapshot"]["counts"]["facts"] == 0
    assert "No document version was available" in out["markdown"]
    assert "No source had an attempt on record" in out["markdown"]
    assert "Nothing was held back" in out["markdown"]
    assert table_body(out["markdown"], "Confirmed facts") == []


# -------------------------------------------------------------------- page text is data about the page
def test_a_directional_control_in_a_title_is_named_instead_of_obeyed(home):
    add_doc(home, key="hostile", title="Quarterly " + chr(0x202E) + " Report 2025")
    text = rendered(home)["markdown"]
    assert "[U+202E]" in text
    assert "\u202e" not in text, "the control character must not survive into the rendered line"
    assert "hostile" in text


def test_a_pipe_in_a_printed_label_cannot_add_a_column(home):
    _, store, _ = home
    observe(store)
    result = F.propose(store, observation_id="obs-1", text="", available_at=T1, recorded_at=T1,
                       doc_key="cib-2025-fy",
                       cells=[F.TableCell(row_label="Net profit | restated", column_label="2025", raw="1,250.5")])
    confirm(store, of_metric(result, "net_profit_or_loss"))
    out = rendered(home)
    assert "label `Net profit \\| restated`" in out["markdown"], "escaped, not deleted"
    for line in table_body(out["markdown"], "Confirmed facts"):
        assert len(re.findall(r"(?<!\\)\|", line)) == 10, "exactly the nine columns of the facts table"


def test_a_pipe_in_a_document_title_cannot_add_a_column(home):
    add_doc(home, key="pipe-doc", title="Net profit | restated")
    out = rendered(home)
    line = next(l for l in table_body(out["markdown"], "Documents held") if "pipe-doc" in l)
    assert len(re.findall(r"(?<!\\)\|", line)) == 9, "exactly the eight columns of the documents table"


# -------------------------------------------------------------------------------------------- the banner
def test_the_banner_says_who_wrote_it_and_what_it_is_not(home):
    _, store, _ = home
    two_facts(home, store)
    text = rendered(home)["markdown"]
    assert "No model wrote any sentence in this report" in text
    assert "not investment advice" in text and "places no order" in text
    assert "DEMO home" in text, "this home is demo mode and the banner must not let it look otherwise"
    assert "Snapshot digest" in text


def test_the_banner_bounds_only_the_rows_that_carry_a_write_clock(home):
    """The banner promises the clock for four row types and counts the rest — it may not claim more."""
    text = rendered(home)["markdown"]
    assert "attempts, extractions, reviews and tags" in text
    assert "Document and permission rows carry no such column" in text
    assert "counted separately rather than promised" in text
    low = text.lower()
    for overclaim in ("every row carries a write clock", "all rows are bounded by persisted_at",
                      "every writer in this package stamps"):
        assert overclaim not in low, overclaim


def test_a_review_written_after_the_instant_is_absent_from_the_reports_table(home, clock):
    """A decision dated before the cutoff but written after it cannot enter the report it claims to describe."""
    _, store, _ = home
    add_doc(home)
    observe(store)
    result = propose(store)
    net, rev = of_metric(result, "net_profit_or_loss"), of_metric(result, "revenue")
    confirm(store, net)
    before = rendered(home)
    assert len(table_body(before["markdown"], "Confirmed facts")) == 1

    clock.at(T3)
    late = confirm(store, rev, at=T1)
    assert late.at == T1 and late.persisted_at == T3, "the row declares the earlier date and carries the later write"
    assert rendered(home)["markdown"] == before["markdown"], "the T2 report does not gain a row it did not hold"
    assert rendered(home, at=T3)["markdown"] != before["markdown"], "at the write instant the row is reported"
    assert len(table_body(rendered(home, at=T3)["markdown"], "Confirmed facts")) == 2


def test_the_mode_is_a_claim_about_the_home_not_a_row_so_the_digest_still_covers_rows(home):
    _, store, _ = home
    two_facts(home, store)
    body = X.snapshot(store, T2)
    demo, real = R.to_markdown(body, mode="demo"), R.to_markdown(body, mode="real")
    assert demo != real
    assert "DEMO home" in demo and "REAL home" not in demo
    assert "REAL home" in real and "DEMO home" not in real
    assert body["digest"] in demo and body["digest"] in real
    assert rendered(home)["digest"] == body["digest"]


def test_a_real_home_says_real_and_does_not_let_that_mean_verified(tmp_path):
    st = load_settings(None, home=tmp_path / "real", mode="real")
    s = Store.open(st.db_path)
    try:
        out = R.render(s, st, T2)
    finally:
        s.close()
    assert "REAL home" in out["markdown"] and "REAL does not mean VERIFIED" in out["markdown"]
    assert "DEMO home" not in out["markdown"]


# ------------------------------------------------------------------------- the vocabulary travels with it
def test_the_vocabulary_table_is_the_exports_own(home):
    _, store, _ = home
    two_facts(home, store)
    out = rendered(home)
    table = section(out["markdown"], "Which field answers which question")
    assert len(table_body(out["markdown"], "Which field answers which question")) == len(X.VOCABULARY)
    for question, field in X.VOCABULARY:
        assert question in table
        assert f"| {field} |" in table


def test_the_policy_rule_and_report_versions_appear_in_the_footer(home):
    _, store, _ = home
    two_facts(home, store)
    footer = [l for l in rendered(home)["markdown"].splitlines() if l.startswith("Policy `")][0]
    assert f"Policy `{F.POLICY_VERSION}`" in footer
    assert f"rules `{E.RULE_VERSION}`" in footer
    assert f"report `{R.REPORT_VERSION}`" in footer


# ------------------------------------------------------------------------------------------------ saving
def test_a_saved_report_lands_in_the_reports_directory_and_the_backup_covers_it(home, tmp_path):
    st, store, _ = home
    two_facts(home, store)
    path = R.save(store, st, T2)
    assert path.parent == st.reports_dir and path.suffix == ".md"
    assert path.read_text(encoding="utf-8") == rendered(home)["markdown"]

    b = backup.snapshot(st.home, st.db_path.name, tmp_path / "backups")
    rel = path.relative_to(st.home).as_posix()
    assert rel in b.manifest["files"] and backup.verify(b.path) == []


def test_the_file_name_carries_the_digest_so_a_changed_report_cannot_overwrite_it(home):
    st, store, _ = home
    two_facts(home, store)
    out = rendered(home)
    path = R.save(store, st, T2)
    assert out["digest"][:12] in path.name
    assert R.save(store, st, T2) == path
    assert len(list(st.reports_dir.glob("news-*.md"))) == 1

    path.write_text("tampered", encoding="utf-8")
    with pytest.raises(RuntimeError, match="different bytes"):
        R.save(store, st, T2)


def test_saving_after_a_later_review_writes_a_second_file_not_an_overwrite(home):
    st, store, _ = home
    net, _ = two_facts(home, store)
    first = R.save(store, st, T2)
    confirm(store, net, at=T3, value="1,300")
    second = R.save(store, st, T3)
    assert second != first
    assert first.read_text(encoding="utf-8").count("1250.5") == 1
    assert "1300" in second.read_text(encoding="utf-8")
    assert len(list(st.reports_dir.glob("news-*.md"))) == 2
