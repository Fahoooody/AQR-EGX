"""Local Arabic/English sentiment for EGX disclosure headings and news (T-144 B6) into table text_sentiment.
Models are read from local folders only (local_files_only), CPU, eval, fixed batch, no sampling. Append-only, idempotent;
writes home/reports/sentiment_build_<stamp>.json. Run: python -m egxlab.lakehouse.sentiment_build --home H"""
import argparse
import hashlib
import html
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import text_schema  # noqa: F401  (registers text_sentiment)
from .store import Lakehouse

OUT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs")
BATCH = 16
MAX_LEN = 256
SRC = {"ar": "CAMELBERT_SENTIMENT", "en": "FINBERT"}
MODEL_DIR = {"ar": "camelbert-mix-sentiment", "en": "finbert"}
_AR = re.compile(r"[\u0600-\u06FF]")
_TICKER = re.compile(r"\(([A-Z0-9]{2,6})\.CA\)")


def normalize_ar(text: str) -> str:
    from camel_tools.utils.dediac import dediac_ar
    from camel_tools.utils.normalize import (normalize_alef_ar, normalize_alef_maksura_ar, normalize_teh_marbuta_ar,
                                             normalize_unicode)
    return dediac_ar(normalize_teh_marbuta_ar(normalize_alef_maksura_ar(normalize_alef_ar(normalize_unicode(text)))))


def language_of(text: str) -> str:
    return "ar" if len(_AR.findall(text)) > 0.5 * max(1, sum(c.isalpha() for c in text)) else "en"


def load_scorer(lang: str, models_dir: Path = OUT / "models"):
    """Returns (predict, model_id, revision); predict(list[str]) -> list of {label: prob}."""
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    d = models_dir / MODEL_DIR[lang]
    man = json.loads((d / "MODEL_MANIFEST.json").read_text(encoding="utf-8"))
    for f, sha in man["files_sha256"].items():  # the loaded weights must be the manifested ones
        if hashlib.sha256((d / f).read_bytes()).hexdigest() != sha:
            raise ValueError(f"{d / f} does not match MODEL_MANIFEST.json")
    torch.manual_seed(0)
    tok = AutoTokenizer.from_pretrained(d, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(d, local_files_only=True).eval()
    labels = {int(i): v.lower() for i, v in model.config.id2label.items()}

    def predict(texts):
        out = []
        for i in range(0, len(texts), BATCH):
            enc = tok(texts[i:i + BATCH], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt")
            with torch.no_grad():
                p = torch.softmax(model(**enc).logits, dim=-1)
            out += [{labels[j]: float(v) for j, v in enumerate(row)} for row in p]
        return out
    return predict, man["repo_id"], man["revision"]


def disclosure_items(sqlite_path: Path, ticker_isin: dict) -> list[dict]:
    """One Arabic and one English item per disclosure; available_at = first capture (published time zone is uncertified)."""
    uri = f"{Path(sqlite_path).resolve().as_uri()}?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as c:
        rows = c.execute("SELECT content_sha256, heading_ar, heading_en, MIN(captured_at) FROM recovery_sighting "
                         "GROUP BY content_sha256").fetchall()
    items = []
    for doc, ar, en, cap in rows:
        t = _TICKER.search(en or "")
        when = datetime.fromisoformat(cap).astimezone(timezone.utc)
        for lang, text in (("ar", ar), ("en", en)):
            items.append({"kind": "disclosure", "document_id": doc, "isin": ticker_isin.get(t.group(1)) if t else None,
                          "published_at": None, "language": lang, "text": text or "", "available_at": when,
                          "observed_at": when})
    return items


def news_items(raw_json: Path, meta_json: Path) -> list[dict]:
    """WordPress posts JSON saved by the news evidence run; available_at = the post's modified_gmt."""
    posts = json.loads(Path(raw_json).read_text(encoding="utf-8"))
    seen = datetime.fromisoformat(json.loads(Path(meta_json).read_text(encoding="utf-8"))["request_time_utc"])
    items = []
    for p in posts:
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", p[k]["rendered"])) for k in ("title", "content"))
        text = " ".join(text.split())
        utc = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)  # noqa: E731
        items.append({"kind": "news", "document_id": f"enterpriseam:{p['id']}", "isin": None,
                      "published_at": utc(p["date_gmt"]), "language": language_of(text) if text else "en", "text": text,
                      "available_at": utc(p["modified_gmt"]), "observed_at": seen})
    return items


def score_items(items: list[dict], scorers: dict) -> tuple[pd.DataFrame, dict]:
    """scorers: lang -> (predict, model_id, revision). Empty text is skipped and counted."""
    skipped = sum(not i["text"].strip() for i in items)
    rows = []
    for lang, (predict, model_id, revision) in scorers.items():
        todo = [i for i in items if i["language"] == lang and i["text"].strip()]
        texts = [normalize_ar(i["text"]) if lang == "ar" else i["text"] for i in todo]
        for i, t, s in zip(todo, texts, predict(texts) if texts else []):
            rows.append({"source_id": SRC[lang], "document_id": i["document_id"], "isin": i["isin"],
                         "published_at": i["published_at"], "language": lang,
                         "text_sha256": hashlib.sha256(i["text"].encode("utf-8")).hexdigest(),
                         "label": max(s, key=s.get), "score_pos": round(s["positive"], 6),
                         "score_neg": round(s["negative"], 6), "score_neu": round(s["neutral"], 6),
                         "model_id": model_id, "model_revision": revision, "available_at": i["available_at"],
                         "observed_at": i["observed_at"]})
    return pd.DataFrame(rows), {"skipped_empty_text": skipped}


def build_sentiment(home, *, sqlite_path=None, news_dir=None, scorers=None, recorded_at: datetime | None = None) -> Path:
    t0 = time.time()
    now = recorded_at or datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    lake = Lakehouse.create(Path(home))
    con = lake.connect()
    try:
        sec = con.execute("SELECT isin, ticker FROM securities WHERE ticker IS NOT NULL").df()
    finally:
        con.close()
    t2i = dict(zip(sec["ticker"].str.removesuffix(".CA"), sec["isin"]))
    sqlite_path = sqlite_path or OUT / "egx_disclosure_recovery" / "disclosure_recovery.sqlite"
    news_dir = Path(news_dir or OUT / "aqr_news_evidence_20261103")
    items = disclosure_items(sqlite_path, t2i)
    news_skipped = []
    for n, name in ((8, "ent_posts"), (9, "ent_posts_cib")):
        raw = next(iter((news_dir / "raw").glob(f"{n}_*posts*.json")), None)
        meta = next(iter((news_dir / "meta").glob(f"{n}_*posts*.json.json")), None)
        if raw and meta:
            items += news_items(raw, meta)
        else:
            news_skipped.append(name)
    scorers = scorers or {lang: load_scorer(lang) for lang in SRC}
    df, counts = score_items(items, scorers)
    report = {"stamp": stamp, "items_by_kind_language": {f"{k}/{l}": n for (k, l), n in
                                                          pd.DataFrame(items).groupby(["kind", "language"]).size().items()},
              **counts, "news_files_missing": news_skipped,
              "isin_matched_disclosure_rows": int(df[df["document_id"].str.len() == 64]["isin"].notna().sum()),
              "label_distribution": {f"{s}/{l}": int(n) for (s, l), n in df.groupby(["source_id", "label"]).size().items()},
              "benchmark": {"status": "NOT_RUN", "reason": "AraFinNews (drelhaj/AraFinNews) is a summarisation corpus "
                            "(id, title, date, article, url) with no sentiment labels, so accuracy/macro-F1 cannot be computed"},
              "receipts": []}
    for src, g in df.groupby("source_id"):
        r = lake.append("text_sentiment", g.reset_index(drop=True), source_id=src, source_path=str(sqlite_path),
                        source_sha256=hashlib.sha256(Path(sqlite_path).read_bytes()).hexdigest(), recorded_at=now)
        report["receipts"].append({"source_id": src, "batch_id": r.batch_id, "rows": r.row_count, "created": r.created})
    report["runtime_seconds"] = round(time.time() - t0, 1)
    out = Path(home) / "reports"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"sentiment_build_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", required=True)
    print(build_sentiment(ap.parse_args().home))
