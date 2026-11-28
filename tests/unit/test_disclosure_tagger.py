from __future__ import annotations

import sqlite3

from egxlab.extract.disclosure_tagger import EventTag, tag_disclosure, tag_recovery_ledger


def test_bilingual_disclosure_tagger_classifies_real_egx_patterns_as_provisional():
    r1 = tag_disclosure(
        code=298645,
        title_en="Faisal Islamic Bank Reports its Financial Results (Consolidated)",
        title_ar="بنك فيصل الاسلامي تعلن نتائج أعمالها المجمعة",
        section="Finanical Statements",
        source_time_label="2026-11-26T11:52:19",
    )
    assert r1.primary_tag == EventTag.FINANCIAL_RESULTS
    assert r1.status == "PROVISIONAL"
    assert r1.admits_financial_figures is False

    r2 = tag_disclosure(
        code=296525,
        title_en="Resume of Trading on Fitness Prime (FTNS.CA)",
        title_ar="إعادة التعامل على فتنس برايم للاندية الصحية (FTNS.CA)",
        section="Trading Notices",
        source_time_label="2026-10-26T12:18:49",
    )
    assert r2.primary_tag == EventTag.TRADING_HALT_OR_RESUME

    r3 = tag_disclosure(
        code=298686,
        title_en="Capital For Securitization Declares Bond Dividends for Coupon No. (17)",
        title_ar="كابيتال للتوريق يعلن عن توزيع كوبون سندات",
        source_time_label="2026-11-26T16:55:49",
    )
    assert r3.primary_tag == EventTag.BOND_COUPON_OR_REDEMPTION

    r4 = tag_disclosure(
        code=296533,
        title_en="Release from Ibnsina Pharma Regarding Purchase of Treasury Stocks",
        title_ar="بيان من ابن سينا فارما بشأن شراء أسهم خزينة",
        source_time_label="2026-10-26T15:35:20",
    )
    assert r4.primary_tag == EventTag.TREASURY_SHARES

    # Arabic equity cash dividend using "كوبون نقدي" must classify as DIVIDEND, not BOND_COUPON_OR_REDEMPTION
    r5 = tag_disclosure(
        code=298999,
        title_en="COMI Announces Cash Dividend",
        title_ar="البنك التجاري الدولي يعلن توزيع كوبون نقدي للمساهمين",
        source_time_label="2026-11-26T12:00:00",
    )
    assert r5.primary_tag == EventTag.DIVIDEND


def test_tag_recovery_ledger_reads_sqlite_readonly(tmp_path):
    db = tmp_path / "disclosure_recovery.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            """CREATE TABLE recovery_sighting (
                code INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                heading_en TEXT NOT NULL,
                heading_ar TEXT NOT NULL,
                source_published_raw TEXT NOT NULL,
                page_sha256 TEXT NOT NULL,
                PRIMARY KEY (code, captured_at)
            )"""
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                296532,
                "2026-11-28T12:36:16Z",
                "a" * 64,
                "Rubex International - AGM & EGM Minutes",
                "روبكس - محضر اجتماع الجمعية العامة",
                "2026-10-26T15:26:12",
                "b" * 64,
            ),
        )
    summary = tag_recovery_ledger(db)
    assert summary["total_sightings"] == 1
    assert summary["admits_financial_figures"] is False
    assert summary["counts_by_primary_tag"] == {"GENERAL_ASSEMBLY": 1}
