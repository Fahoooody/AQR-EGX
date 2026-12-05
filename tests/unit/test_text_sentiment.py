"""text_sentiment build (T-144 B6): stub scorers only, no model downloads."""
import json
import sqlite3
from datetime import datetime, timezone

import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse import sentiment_build as SB

UTC = timezone.utc
NOW = datetime(2026, 12, 2, tzinfo=UTC)


def stub(texts):  # deterministic fake model: label from a keyword
    return [{"positive": .7, "negative": .2, "neutral": .1} if "good" in t or "ربح" in t
            else {"positive": .1, "negative": .6, "neutral": .3} for t in texts]


SCORERS = {"ar": (stub, "m-ar", "r1"), "en": (stub, "m-en", "r2")}


def test_normalize_ar_dediacritises_and_unifies():
    pytest.importorskip("camel_tools")
    assert SB.normalize_ar("أَرْبَاحُ الشَّرِكَةِ") == "ارباح الشركه"
    assert SB.language_of("Good results") == "en" and SB.language_of("أرباح الشركة") == "ar"


@pytest.fixture
def home(tmp_path):
    db = tmp_path / "d.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE recovery_sighting (code INTEGER, captured_at TEXT, content_sha256 TEXT, heading_en TEXT, "
              "heading_ar TEXT, source_published_raw TEXT, page_sha256 TEXT)")
    c.executemany("INSERT INTO recovery_sighting VALUES (?,?,?,?,?,?,?)", [
        (1, "2026-11-28T12:00:00+00:00", "a" * 64, "Acme (ACME.CA) good results", "أكمي ربح", "2026-11-26T10:00:00", "p"),
        (1, "2026-11-29T12:00:00+00:00", "a" * 64, "Acme (ACME.CA) good results", "أكمي ربح", "2026-11-26T10:00:00", "p"),
        (2, "2026-11-28T12:00:00+00:00", "b" * 64, "Other (NONE.CA) bad", "   ", "x", "p")])
    c.commit()
    c.close()
    return tmp_path, db


def run(home, db, scorers=SCORERS):
    h, _ = home
    news = h / "news"
    (news / "raw").mkdir(parents=True, exist_ok=True)
    (news / "meta").mkdir(exist_ok=True)
    (news / "raw" / "8_x_posts.json").write_text(json.dumps([{
        "id": 5, "date_gmt": "2026-11-01T22:00:00", "modified_gmt": "2026-11-02T13:29:11",
        "title": {"rendered": ""}, "content": {"rendered": "<p>good &amp; fine</p>"}}, {
        "id": 6, "date_gmt": "2026-11-01T22:00:00", "modified_gmt": "2026-11-02T13:29:11",
        "title": {"rendered": ""}, "content": {"rendered": "<p> </p>"}}]), encoding="utf-8")
    (news / "meta" / "8_x_posts.json.json").write_text(json.dumps({"request_time_utc": "2026-11-03T01:28:28+00:00"}))
    lake = Lakehouse.create(h / "lake")
    lake.append("securities", pd.DataFrame([{"source_id": "S", "isin": "EGS1", "ticker": "ACME", "name": "Acme",
                                             "first_trade_date": None, "last_trade_date": None, "status": "ACTIVE",
                                             "available_at": NOW, "observed_at": None}]), source_id="S", source_path="p",
                source_sha256="x", recorded_at=NOW)
    rep = SB.build_sentiment(h / "lake", sqlite_path=db, news_dir=news, scorers=scorers, recorded_at=NOW)
    return lake, json.loads(rep.read_text(encoding="utf-8"))


def test_rows_pit_isin_empty_skipped_and_idempotent(home):
    pytest.importorskip("camel_tools")
    lake, rep = run(home, home[1])
    df = lake.connect().execute("SELECT * FROM text_sentiment ORDER BY source_id, document_id").df()
    assert rep["skipped_empty_text"] == 2  # blank Arabic heading + blank news post
    assert set(df["source_id"]) == {"CAMELBERT_SENTIMENT", "FINBERT"} and len(df) == 4
    en = df[(df.document_id == "a" * 64) & (df.source_id == "FINBERT")].iloc[0]
    assert en["isin"] == "EGS1" and en["label"] == "positive" and en["model_revision"] == "r2"
    assert en["available_at"] == pd.Timestamp("2026-11-28T12:00:00", tz="UTC")  # first capture, not the later one
    assert df[df.document_id == "b" * 64]["isin"].isna().all()
    news = df[df.document_id == "enterpriseam:5"].iloc[0]
    assert news["available_at"] == pd.Timestamp("2026-11-02T13:29:11", tz="UTC") and news["published_at"] == pd.Timestamp("2026-11-01T22:00:00", tz="UTC")
    assert abs(en.score_pos + en.score_neg + en.score_neu - 1) < 1e-6
    _, rep2 = run(home, home[1])
    assert all(not r["created"] for r in rep2["receipts"])


def test_determinism(home):
    h = SB.score_items([{"kind": "n", "document_id": "d", "isin": None, "published_at": None, "language": "en",
                         "text": "good", "available_at": NOW, "observed_at": NOW}], SCORERS)
    assert h[0].equals(SB.score_items([{"kind": "n", "document_id": "d", "isin": None, "published_at": None,
                                        "language": "en", "text": "good", "available_at": NOW,
                                        "observed_at": NOW}], SCORERS)[0])
