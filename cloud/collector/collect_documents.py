"""Bounded public document collection for the EGX research staging area.

Collects the public EGX homepage sample and CIB's published annual-report PDFs.
It does not assert historical publication times or complete disclosure coverage.
No account sign-in, private application endpoint, messaging or AI API is used.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

CIB_INDEX = "https://www.cibeg.com/en/investor-relations/ir-library/annual-reports"
EGX_HOME = "https://beta.egx.com.eg/en"
ALLOWED_HOSTS = {"www.cibeg.com", "cibeg.com", "beta.egx.com.eg"}
DENIED = {401, 403, 429}


class SourceRejected(ValueError):
    pass


def reject_challenge(payload: bytes) -> None:
    text = payload[:20000].decode("utf-8", errors="replace")
    if re.search(r"Request Rejected|Access Denied|verify you are human|"
                 r"_Incapsula_Resource|cf-chl-|captcha|Just a moment", text, re.I):
        raise SourceRejected("Returned an access-rejection or bot-check page")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def allowed_url(url: str) -> bool:
    try:
        p = urlsplit(url)
        path = unquote(unquote(p.path))
        return (p.scheme == "https" and p.hostname in ALLOWED_HOSTS
                and p.username is None and p.password is None and p.port in (None, 443)
                and "\\" not in path
                and not re.search(r"login|banking|portal|oauth|sign.?in", path, re.I))
    except (ValueError, TypeError):
        return False


class AllowedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl):
            raise ValueError("Redirect outside the reviewed public document hosts")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.headings: list[str] = []
        self.anchor = None
        self.anchor_parts: list[str] = []
        self.heading = None
        self.heading_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.anchor = dict(attrs).get("href")
            self.anchor_parts = []
        if tag in ("h3", "h4"):
            self.heading = tag
            self.heading_parts = []

    def handle_data(self, text):
        if self.anchor is not None:
            self.anchor_parts.append(text)
        if self.heading:
            self.heading_parts.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            self.links.append((self.anchor, " ".join(self.anchor_parts).strip()))
            self.anchor = None
        if tag == self.heading:
            self.headings.append(" ".join(self.heading_parts).strip())
            self.heading = None


def annual_report_links(payload: bytes) -> list[dict]:
    parser = PageParser()
    parser.feed(payload.decode("utf-8-sig"))
    found = {}
    for href, title in parser.links:
        url = urljoin(CIB_INDEX, href)
        if not allowed_url(url) or not urlsplit(url).path.lower().endswith(".pdf"):
            continue
        if urlsplit(url).hostname not in {"www.cibeg.com", "cibeg.com"}:
            continue
        years = re.findall(r"(?<!\d)(20\d{2})(?!\d)", title + " " + url)
        if not years:
            continue
        year = max(map(int, years))
        found[url] = {"url": url, "title": title, "report_year_label": year,
                      "isin": "EGS60121C018", "symbol": "COMI.CA",
                      "publication_time_status": "NOT_ESTABLISHED",
                      "admission": "RESEARCH_ONLY"}
    return sorted(found.values(), key=lambda r: (-r["report_year_label"], r["url"]))


def headline_sample(payload: bytes) -> list[dict]:
    text = payload.decode("utf-8-sig")
    reject_challenge(payload)
    if "Latest EGX News" not in text:
        raise ValueError("Expected public EGX news page, received a different document")
    parser = PageParser()
    parser.feed(text)
    items = []
    for title in parser.headings:
        if re.search(r"\([A-Z0-9.\-=]+\)|Dividends|Release|Report", title):
            items.append({"title": title, "source_url": EGX_HOME,
                          "source_document_id": None,
                          "published_at": None,
                          "publication_time_status": "NOT_ESTABLISHED",
                          "admission": "RESEARCH_ONLY"})
    return items


class DocumentStore:
    def __init__(self, root: Path):
        self.root = root.resolve() / "documents"
        self.root.mkdir(parents=True, exist_ok=True)
        self.raw = self.root / "raw"
        self.raw.mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.root / "manifest.sqlite3", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS attempts (
          id INTEGER PRIMARY KEY, url TEXT NOT NULL, host TEXT NOT NULL,
          cairo_day TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
          state TEXT NOT NULL, http_status INTEGER, raw_sha256 TEXT,
          content_type TEXT, bytes INTEGER, error TEXT, metadata_json TEXT);
        CREATE TABLE IF NOT EXISTS cooldowns (host TEXT PRIMARY KEY, until_utc TEXT);
        CREATE TABLE IF NOT EXISTS results (
          attempt_id INTEGER PRIMARY KEY, path TEXT NOT NULL,
          kind TEXT NOT NULL, FOREIGN KEY(attempt_id) REFERENCES attempts(id));
        """)
        self.last_call = 0.0

    def fetch(self, url: str, *, pdf=False, daily=False):
        if not allowed_url(url):
            raise ValueError("URL is outside the public source allowlist")
        current = datetime.now(timezone.utc)
        day = current.astimezone(ZoneInfo("Africa/Cairo")).date().isoformat()
        host = urlsplit(url).hostname
        previous = self.db.execute(
            "SELECT * FROM attempts WHERE url=? AND state='succeeded' "
            + ("AND cairo_day=? " if daily else "") + "ORDER BY id DESC LIMIT 1",
            (url, day) if daily else (url,)).fetchone()
        if previous:
            raw_path = self.raw / (previous["raw_sha256"] + (".pdf" if pdf else ".html"))
            payload = raw_path.read_bytes()
            if hashlib.sha256(payload).hexdigest() != previous["raw_sha256"]:
                raise ValueError("Cached document hash mismatch; refusing automatic replacement")
            if not pdf:
                try:
                    reject_challenge(payload)
                except SourceRejected as exc:
                    # Append the inspection evidence; retain the original HTTP capture.
                    inspection = {"attempt_id": previous["id"], "inspected_at_utc": now(),
                                  "reason": str(exc), "admission": "RESEARCH_ONLY"}
                    with self.db:
                        self.db.execute("UPDATE attempts SET state='quarantined',error=? WHERE id=?", (str(exc), previous["id"]))
                        self.db.execute("INSERT OR REPLACE INTO cooldowns VALUES(?,?)", (host, (current + timedelta(hours=24)).isoformat()))
                    self.save_result(previous["id"], "challenge_inspection", inspection)
                    raise
            return payload, dict(previous), True
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            cooldown = self.db.execute("SELECT until_utc FROM cooldowns WHERE host=?", (host,)).fetchone()
            if cooldown and cooldown[0] > current.isoformat():
                raise RuntimeError(f"Source cooldown until {cooldown[0]}")
            calls = self.db.execute("SELECT COUNT(*) FROM attempts WHERE host=? AND cairo_day=?", (host, day)).fetchone()[0]
            if calls >= 6:
                raise RuntimeError("Document source daily request budget exhausted")
            running = self.db.execute("SELECT started_at FROM attempts WHERE url=? AND state='running' ORDER BY id DESC LIMIT 1", (url,)).fetchone()
            if running and datetime.fromisoformat(running[0]) > current - timedelta(minutes=10):
                raise RuntimeError("This document is already being collected")
            self.db.execute("UPDATE attempts SET state='interrupted',finished_at=?,error='expired collection lease' WHERE url=? AND state='running'", (current.isoformat(), url))
            attempt_id = self.db.execute(
                "INSERT INTO attempts(url,host,cairo_day,started_at,state) VALUES(?,?,?,?, 'running')",
                (url, host, day, current.isoformat())).lastrowid
        meta = {"attempt_id": attempt_id, "url": url, "fetched_at_utc": current.isoformat(),
                "admission": "RESEARCH_ONLY", "publication_time_status": "NOT_ESTABLISHED"}
        try:
            time.sleep(max(0, 2.0 - (time.monotonic() - self.last_call)))
            self.last_call = time.monotonic()
            limit = 50_000_000 if pdf else 3_000_000
            req = Request(url, headers={"User-Agent": "EGXQuantLabResearchCollector/1.0",
                                        "Accept": "application/pdf" if pdf else "text/html"})
            with build_opener(AllowedRedirect()).open(req, timeout=25) as response:
                payload = response.read(limit + 1)
                meta.update(http_status=response.status, final_url=response.url,
                            content_type=response.headers.get("Content-Type"),
                            http_date=response.headers.get("Date"),
                            last_modified=response.headers.get("Last-Modified"))
            if len(payload) > limit:
                raise ValueError("Document exceeds bounded size")
            if not allowed_url(meta["final_url"]):
                raise ValueError("Unexpected final URL")
            digest = hashlib.sha256(payload).hexdigest()
            path = self.raw / (digest + (".pdf" if pdf else ".html"))
            if not path.exists():
                with path.open("xb") as stream:
                    stream.write(payload)
            meta.update(raw_sha256=digest, bytes=len(payload), raw_file=str(path))
            if pdf and not payload.startswith(b"%PDF-"):
                raise ValueError("Expected a PDF; the returned page is not a report")
            if not pdf and "html" not in str(meta["content_type"]).lower():
                raise ValueError("Expected public HTML")
            if not pdf:
                reject_challenge(payload)
            meta["state"] = "succeeded"
        except Exception as exc:
            meta.update(state="failed", error=f"{type(exc).__name__}: {exc}")
            if isinstance(exc, HTTPError):
                meta["http_status"] = exc.code
                if exc.code in DENIED:
                    with self.db:
                        self.db.execute("INSERT OR REPLACE INTO cooldowns VALUES(?,?)", (host, (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()))
            elif isinstance(exc, SourceRejected):
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO cooldowns VALUES(?,?)", (host, (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()))
            raise
        finally:
            meta["finished_at_utc"] = now()
            with self.db:
                self.db.execute("UPDATE attempts SET finished_at=?,state=?,http_status=?,raw_sha256=?,content_type=?,bytes=?,error=?,metadata_json=? WHERE id=?",
                    (meta["finished_at_utc"], meta.get("state", "failed"), meta.get("http_status"), meta.get("raw_sha256"), meta.get("content_type"), meta.get("bytes"), meta.get("error"), json.dumps(meta, ensure_ascii=False), attempt_id))
            (self.root / f"attempt_{attempt_id}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload, meta, False

    def save_result(self, attempt_id, kind, body):
        # Same source attempt has a stable derived result; reruns do not rewrite it.
        target = self.root / f"{kind}_{attempt_id}.json"
        if not target.exists():
            with target.open("x", encoding="utf-8") as stream:
                json.dump(body, stream, indent=2, ensure_ascii=False)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO results VALUES(?,?,?)", (attempt_id, str(target), kind))
        return target


def collect(root: Path, limit: int):
    if not 0 <= limit <= 4:
        raise ValueError("Choose 0–4 annual reports per run")
    store = DocumentStore(root)
    summary = {"started_at_utc": now(), "admission": "RESEARCH_ONLY", "reports": [],
               "complete_market_disclosure_archive": False, "errors": []}
    try:
        payload, meta, cached = store.fetch(EGX_HOME, daily=True)
        items = headline_sample(payload)
        path = store.save_result(meta.get("attempt_id", meta.get("id")), "egx_headlines", {
            "provenance": meta, "items": items, "complete_archive": False,
            "publication_times_verified": False, "admission": "RESEARCH_ONLY"})
        summary["egx_headline_count"] = len(items)
        summary["egx_headline_file"] = str(path)
    except Exception as exc:
        summary["errors"].append({"source": "EGX_HOME", "error": f"{type(exc).__name__}: {exc}"})
    try:
        payload, meta, cached = store.fetch(CIB_INDEX, daily=True)
        links = annual_report_links(payload)
        if not links:
            raise ValueError("No public annual-report PDF links found; do not claim an archive")
        store.save_result(meta.get("attempt_id", meta.get("id")), "cib_report_index", {
            "provenance": meta, "reports": links, "admission": "RESEARCH_ONLY"})
        summary["cib_report_links"] = len(links)
        new_calls = 0
        for row in links:
            if new_calls >= limit:
                break
            try:
                pdf, pdf_meta, was_cached = store.fetch(row["url"], pdf=True)
                if not was_cached:
                    new_calls += 1
                result = {**row, "provenance": pdf_meta, "text_extraction": "NOT_RUN"}
                # Optional local PDF library. Text is evidence, not parsed financial facts.
                try:
                    import fitz
                    with fitz.open(stream=pdf, filetype="pdf") as document:
                        result["pages"] = len(document)
                        result["text_extraction"] = "FIRST_20_PAGES_ONLY"
                        result["text_sample"] = "\n".join(document[i].get_text() for i in range(min(20, len(document))))[:100000]
                except ImportError:
                    pass
                except Exception as exc:
                    result["text_extraction"] = f"FAILED: {type(exc).__name__}"
                path = store.save_result(pdf_meta.get("attempt_id", pdf_meta.get("id")), "cib_annual_report", result)
                summary["reports"].append({"year_label": row["report_year_label"], "file": str(path), "cached": was_cached})
            except Exception as exc:
                summary["errors"].append({"source": row["url"], "error": f"{type(exc).__name__}: {exc}"})
                break
    except Exception as exc:
        summary["errors"].append({"source": "CIB_INDEX", "error": f"{type(exc).__name__}: {exc}"})
    summary["finished_at_utc"] = now()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    (store.root / f"run_{stamp}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    store.db.close()
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent / "data")
    parser.add_argument("--limit", type=int, default=2)
    args = parser.parse_args()
    result = collect(args.root, args.limit)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
