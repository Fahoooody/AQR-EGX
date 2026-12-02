"""Bounded, resumable public-source captures. All data remain RESEARCH_ONLY.

Uses only Python's standard library; parsing is provided by inspect_data.py.
Successful source capture is never production admission or a rights grant.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "1.0"
ADMISSION = "RESEARCH_ONLY"
EGX_BASE = "https://beta.egx.com.eg/api/bff/egx/"
ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
SYMBOL_RE = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,25}\.CA\Z")
# The provider's own source-identifier shape. Widened from ``[A-Z0-9][A-Z0-9.=_-]{0,63}`` to accept lowercase, because the
# provider issues legitimate tokens that way (``KORA_r1.CA``, the KORRA subscription right, from 2026-10-18). Nothing else about
# the shape changed: it must still start alphanumeric, may contain only ``. = _ -`` after that, and is still capped at 64
# characters, so empty, whitespace, control-character and over-length tokens remain invalid.
SOURCE_IDENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.=_-]{0,63}\Z")
RIGHTS_TOKEN = re.compile(r"_r\d+\.CA\Z", re.IGNORECASE)

# Row-level rejection reasons for the market-watch snapshot. Each is attributable to the row itself, which is what makes
# quarantining that row (instead of discarding the whole universe) honest and auditable. The vocabulary is shared with the
# application's recovery parser (egxlab/staging/market_watch.py) so a collected observation and a recovered one can be compared
# field by field and their rejection counts agree.
BAD_SCHEMA = "incomplete_row_schema"
BAD_ISIN = "invalid_isin"
BAD_IDENTIFIER = "invalid_source_identifier"
BAD_NAME = "invalid_name_or_currency"
BAD_NUMBER = "invalid_source_number"
BAD_DATE = "invalid_source_date_label"
DUPLICATE_ISIN = "duplicate_isin"
REQUIRED_SNAPSHOT_FIELDS = ("reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
                            "openPrice", "volume", "high", "low")


def instrument_kind(item):
    """What the source's own fields say the instrument is: RIGHTS, BOND, FUND or EQUITY.

    Mirrored from the application's ``egxlab/staging/market_watch.py::instrument_kind`` so that a collected row and a recovered
    one classify identically. ``symbolType`` distinguishes none of these cases — the KORRA subscription right, the corporate
    bond and the index ETF all carry ``C`` — so the source NAME and the provider token are the evidence used. A subscription
    right has its own ISIN, price and volume and is not comparable with the underlying share, so it must not enter an equity
    view as one. BOND is decided by ``typeName`` ALONE: a company whose name merely mentions bonds — a securities brokerage,
    for instance — is not a bond, and letting the name decide put one in the bond bucket. Where no rule matches, the row is
    reported EQUITY, which is the great majority of the universe.
    """
    name = str(item.get("name") or "").lower()
    token = str(item.get("reuters") or "").lower()
    type_name = str(item.get("typeName") or "").lower()
    if "subscription rights" in name or "rights of" in name or RIGHTS_TOKEN.search(token):
        return "RIGHTS"
    if "bond" in type_name:
        return "BOND"
    if ("etf" in name or "etf" in token or "etf" in type_name or "exchange traded" in name or "index fund" in name
            or "fund certificate" in name or "certificates of" in name or "investment fund" in name
            or "mutual fund" in name or "fund" in type_name):
        return "FUND"
    return "EQUITY"


def instrument_kind_basis(item):
    """How the instrument kind was decided, so a default is never mistaken for an observation.

    Mirrored from the application's ``egxlab/staging/market_watch.py::instrument_kind_basis``, which exists because 219 of the
    224 rows in the 25 October universe are the fallback: reporting them all as ``SOURCE_NAME`` would claim the source
    classified them, which it did not.

    ``SOURCE_TYPE_FIELD`` — the source's own ``typeName`` said bond or fund;
    ``SOURCE_NAME``       — the source's name or provider token said rights, ETF or fund certificates;
    ``DEFAULT_EQUITY``    — nothing in the row said otherwise, so EQUITY is the fallback, not a statement by the source.
    """
    name = str(item.get("name") or "").lower()
    type_name = str(item.get("typeName") or "").lower()
    token = str(item.get("reuters") or "")
    if "subscription rights" in name or "rights of" in name or RIGHTS_TOKEN.search(token):
        return "SOURCE_NAME"
    if "bond" in type_name or "fund" in type_name or "etf" in type_name:
        return "SOURCE_TYPE_FIELD"
    if ("etf" in name or "etf" in token.lower() or "exchange traded" in name or "index fund" in name
            or "fund certificate" in name or "certificates of" in name or "investment fund" in name
            or "mutual fund" in name):
        return "SOURCE_NAME"
    return "DEFAULT_EQUITY"


def snapshot_row_rejection(item, seen):
    """Why this market-watch row cannot be accepted as an observation, or None. Every reason is visible in the row itself.

    Only row-attributable faults are listed here. Structural faults — bad envelope, changing pagination, advertised count not
    matched by the rows returned — are deliberately absent: they say the snapshot as a whole cannot be trusted and must still
    abort it.
    """
    if not isinstance(item, dict) or any(key not in item for key in REQUIRED_SNAPSHOT_FIELDS):
        return BAD_SCHEMA
    if not ISIN_RE.fullmatch(str(item.get("isin") or "")):
        return BAD_ISIN
    if not isinstance(item.get("reuters"), str) or (item["reuters"] and not SOURCE_IDENT_RE.fullmatch(item["reuters"])):
        return BAD_IDENTIFIER
    if not isinstance(item.get("name"), str) or not item["name"].strip() or not isinstance(item.get("currShort"), str):
        return BAD_NAME
    for field in ("lastPrice", "closePrice", "openPrice", "volume", "high", "low"):
        value = item.get(field)
        try:
            if value is None or isinstance(value, bool):
                raise ValueError("Missing/boolean source number")
            number = Decimal(str(value))
            if not number.is_finite() or number < 0 or (field == "volume" and number != number.to_integral_value()):
                raise ValueError("Invalid source number")
        except (ValueError, InvalidOperation):
            return BAD_NUMBER
    for field in ("lastTradeDate", "writeTime"):
        value = item.get(field)
        if not isinstance(value, str):
            return BAD_DATE
        parsed = False
        if re.match(r"\d{4}-\d{2}-\d{2}(?:T|$)", value):
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                parsed = True
            except ValueError:
                pass
        formats = ("%m/%d/%Y %I:%M:%S %p",) if field == "lastTradeDate" else ("%Y%m%d%H%M", "%Y%m%d%H%M%S")
        for format_string in formats:
            try:
                datetime.strptime(value, format_string)
                parsed = True
                break
            except ValueError:
                pass
        if not parsed:
            return BAD_DATE
    if item["isin"] in seen:
        return DUPLICATE_ISIN
    return None
MAX_BYTES = 12_000_000
# EGX price-volume-points request windows (days). A history refresh re-requests the full backfill window, never the 30-day
# daily window, so a refreshed capture keeps the whole available history (and the corporate-action evidence inside it).
HISTORY_WINDOW_DAYS = {"backfill": 1095, "refresh": 1095, "daily": 30}
try:
    CAIRO = ZoneInfo("Africa/Cairo")
except ZoneInfoNotFoundError:
    CAIRO = None


def now():
    return datetime.now(timezone.utc)


def stamp():
    return now().isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def input_path(value, directory=False):
    path = Path(value).expanduser().resolve(strict=True)
    if (directory and not path.is_dir()) or (not directory and not path.is_file()):
        raise ValueError("Expected " + ("directory: " if directory else "file: ") + str(path))
    return path


class ProcessLock:
    """OS lock releases after a crash; an old lock file is harmless."""
    def __init__(self, path):
        self.path, self.stream = path, None

    def __enter__(self):
        self.stream = self.path.open("a+b")
        self.stream.seek(0, os.SEEK_END)
        if not self.stream.tell():
            self.stream.write(b" ")
            self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.stream.close()
            raise RuntimeError("Another collector owns this state directory") from exc
        self.stream.seek(1)
        self.stream.truncate()
        self.stream.write(dumps({"pid": os.getpid(), "started_at_utc": stamp()}).encode())
        self.stream.flush()
        return self

    def __exit__(self, *args):
        self.stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
        self.stream.close()


class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https" or urlsplit(newurl).hostname != urlsplit(req.full_url).hostname:
            raise ValueError("Refused redirect outside requested public host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


SCHEMA = """
CREATE TABLE IF NOT EXISTS securities(
 isin TEXT PRIMARY KEY, symbol TEXT, name TEXT, currency TEXT,
 mapping_json TEXT NOT NULL, mapping_sha256 TEXT NOT NULL,
 mapping_observed_at_utc TEXT, active_current INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
 isin TEXT, symbol TEXT, day_key TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'pending',
 attempt_count INTEGER NOT NULL DEFAULT 0, last_attempt_id INTEGER, last_success_attempt_id INTEGER,
 last_capture_attempt_id INTEGER,
 lease_until_utc TEXT, error TEXT,
 UNIQUE(source,kind,key,day_key));
CREATE TABLE IF NOT EXISTS attempts(
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), origin TEXT NOT NULL,
 started_at_utc TEXT NOT NULL, cairo_day TEXT NOT NULL, finished_at_utc TEXT, status TEXT NOT NULL,
 http_status INTEGER, source_url TEXT, raw_sha256 TEXT, bytes INTEGER,
 capture_path TEXT NOT NULL, provenance_json TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS captures(
 id INTEGER PRIMARY KEY, attempt_id INTEGER UNIQUE NOT NULL REFERENCES attempts(id),
 raw_sha256 TEXT, rows_path TEXT, events_path TEXT, quality_path TEXT,
 row_count INTEGER, first_date TEXT, last_date TEXT, quality_status TEXT,
 admission TEXT NOT NULL DEFAULT 'RESEARCH_ONLY');
CREATE TABLE IF NOT EXISTS source_state(
 source TEXT PRIMARY KEY, cooldown_until_utc TEXT, last_call_at_utc TEXT,
 eligibility_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS provider_calls(
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, attempt_id INTEGER NOT NULL REFERENCES attempts(id),
 utc_day TEXT NOT NULL, cairo_day TEXT NOT NULL, started_at_utc TEXT NOT NULL,
 source_url TEXT NOT NULL, http_status INTEGER, raw_sha256 TEXT, bytes INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS archive_imports(
 id INTEGER PRIMARY KEY, raw_sha256 TEXT UNIQUE NOT NULL, dataset_json TEXT NOT NULL,
 raw_file TEXT NOT NULL, inventory_path TEXT NOT NULL, imported_from TEXT NOT NULL,
 imported_at_utc TEXT NOT NULL, status TEXT NOT NULL, admission TEXT NOT NULL DEFAULT 'RESEARCH_ONLY');
CREATE INDEX IF NOT EXISTS calls_source_day ON provider_calls(source,cairo_day);
CREATE INDEX IF NOT EXISTS attempts_task_day ON attempts(task_id,cairo_day,origin);
"""


class Collector:
    def __init__(self, root):
        if CAIRO is None:
            raise RuntimeError("Africa/Cairo timezone database unavailable; use the documented bundled Python runtime")
        self.root = Path(root).expanduser().resolve()
        if self.root == Path(self.root.anchor) or self.root == Path.home().resolve():
            raise ValueError("Choose a dedicated collection state directory")
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = None

    def path(self, *parts):
        path = self.root.joinpath(*parts).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Output path escapes collection state directory")
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def atomic(self, path, payload):
        path = self.path(str(Path(path).relative_to(self.root)))
        temporary = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def json_file(self, path, value):
        self.atomic(path, (dumps(value) + "\n").encode("utf-8"))

    @contextmanager
    def writer(self):
        with ProcessLock(self.path("collector.lock")):
            self.db = sqlite3.connect(self.path("manifest.sqlite"), isolation_level=None, timeout=10)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.executescript(SCHEMA)
            task_columns = {row[1] for row in self.db.execute("PRAGMA table_info(tasks)")}
            for column in ("last_success_attempt_id", "last_capture_attempt_id"):
                if column not in task_columns:
                    self.db.execute("ALTER TABLE tasks ADD COLUMN " + column + " INTEGER")
            self.db.execute("UPDATE tasks SET last_success_attempt_id=last_attempt_id,last_capture_attempt_id=last_attempt_id WHERE state='succeeded' AND last_capture_attempt_id IS NULL")
            self.db.execute("UPDATE attempts SET status='captured_quarantined' WHERE status='failed' AND error LIKE 'Parser quarantined response:%'")
            self.db.execute("""UPDATE tasks SET last_capture_attempt_id=(SELECT MAX(a.id) FROM attempts a
                               WHERE a.task_id=tasks.id AND a.status IN ('succeeded','captured_quarantined'))
                               WHERE last_capture_attempt_id IS NULL""")
            self.db.execute("""UPDATE tasks SET state='captured_quarantined' WHERE state='failed'
                               AND last_attempt_id IN (SELECT id FROM attempts WHERE status='captured_quarantined')""")
            self.db.execute("PRAGMA user_version=1")
            eligibility = dumps({"scope": "PERSONAL_RESEARCH_PUBLIC_ROUTE", "rights_status": "RIGHTS_UNVERIFIED_METADATA_SCOPE",
                                 "admission": ADMISSION, "production_eligible": False})
            for source in ("yahoo", "egx"):
                self.db.execute("INSERT OR IGNORE INTO source_state(source,eligibility_json) VALUES (?,?)", (source, eligibility))
            self.recover_interrupted()
            try:
                yield self
            finally:
                self.export_manifest()
                self.db.close()
                self.db = None

    def recover_interrupted(self):
        # Owning the OS lock proves that no previous collector still owns these leases.
        for attempt in self.db.execute("SELECT * FROM attempts WHERE status='running'").fetchall():
            finished = stamp()
            provenance = {"collector_version": VERSION, "attempt_id": attempt["id"], "task_id": attempt["task_id"],
                          "started_at_utc": attempt["started_at_utc"], "finished_at_utc": finished,
                          "origin": attempt["origin"], "error": "Previous collector interrupted",
                          "requests": [dict(row) for row in self.db.execute("SELECT * FROM provider_calls WHERE attempt_id=?", (attempt["id"],))],
                          "admission": ADMISSION, "production_eligible": False}
            if attempt["capture_path"]:
                capture = Path(attempt["capture_path"]).resolve()
                if not capture.is_relative_to(self.root):
                    raise ValueError("Interrupted capture path escapes collection state directory")
                self.json_file(capture / "interruption.json", provenance)
            self.db.execute("UPDATE attempts SET status='interrupted',finished_at_utc=?,error=?,provenance_json=? WHERE id=?",
                            (finished, provenance["error"], dumps(provenance), attempt["id"]))
        self.db.execute("UPDATE tasks SET state='failed',lease_until_utc=NULL,error='Previous collector interrupted' WHERE state='running'")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def export_manifest(self):
        self.json_file(self.path("manifest.json"), self.summary())

    def summary(self):
        counts = [dict(row) for row in self.db.execute("SELECT source,kind,state,count(*) AS tasks FROM tasks GROUP BY source,kind,state ORDER BY source,kind,state")]
        sources = []
        today = now().astimezone(CAIRO).date().isoformat()
        for row in self.db.execute("SELECT * FROM source_state ORDER BY source"):
            value = dict(row)
            value["eligibility"] = json.loads(value.pop("eligibility_json"))
            value["calls_today_cairo"] = self.db.execute("SELECT count(*) FROM provider_calls WHERE source=? AND cairo_day=?", (row["source"], today)).fetchone()[0]
            sources.append(value)
        return {"collector_version": VERSION, "admission": ADMISSION, "production_eligible": False,
                "updated_at_utc": stamp(), "state_directory": str(self.root), "cairo_day": today,
                "current_securities": self.db.execute("SELECT count(*) FROM securities WHERE active_current=1").fetchone()[0],
                "captures": self.db.execute("SELECT count(*) FROM captures").fetchone()[0],
                "archive_inventories": self.db.execute("SELECT count(*) FROM archive_imports").fetchone()[0],
                "tasks": counts, "sources": sources}

    def plan(self, mapping_path):
        path = input_path(mapping_path)
        if path.stat().st_size > 5_000_000:
            raise ValueError("Mapping exceeds bounded input size")
        payload = path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
        if not 1 <= len(rows) <= 1000:
            raise ValueError("Expected 1–1000 current mapping rows")
        seen_isin, seen_symbol, records = set(), set(), []
        for row in rows:
            isin, reuters = row.get("isin", "").strip(), row.get("reuters", row.get("symbol", "")).strip()
            if not ISIN_RE.fullmatch(isin) or (reuters and not SOURCE_IDENT_RE.fullmatch(reuters)):
                raise ValueError("Invalid mapped ISIN or source identifier: " + isin + " / " + reuters)
            symbol = reuters if SYMBOL_RE.fullmatch(reuters) else ""
            if isin in seen_isin or (symbol and symbol in seen_symbol):
                raise ValueError("Duplicate/ambiguous mapping identity")
            seen_isin.add(isin)
            if symbol:
                seen_symbol.add(symbol)
            currency = row.get("currency") or {"L.E": "EGP", "EGP": "EGP", "USD": "USD", "US$": "USD"}.get(row.get("currShort"))
            row.update(isin=isin, symbol=symbol, currency=currency,
                       yahoo_mapping_status="EXPLICIT_CAIRO_SYMBOL" if symbol else "NO_EXPLICIT_CAIRO_SYMBOL")
            records.append(row)
        with self.transaction():
            self.db.execute("UPDATE securities SET active_current=0")
            for row in records:
                self.db.execute("""INSERT INTO securities VALUES (?,?,?,?,?,?,?,1)
                    ON CONFLICT(isin) DO UPDATE SET symbol=excluded.symbol,name=excluded.name,currency=excluded.currency,
                    mapping_json=excluded.mapping_json,mapping_sha256=excluded.mapping_sha256,
                    mapping_observed_at_utc=excluded.mapping_observed_at_utc,active_current=1""",
                    (row["isin"], row["symbol"] or None, row.get("name"), row["currency"], dumps(row), digest, row.get("fetched_at_utc")))
                for source in ("egx", "yahoo"):
                    if source == "egx" or row["symbol"]:
                        self.ensure_task(source, "backfill", row["isin"], row, "")
        self.atomic(self.path("mapping", digest + ".csv"), payload)
        return {"mapped_current_securities": len(records), "yahoo_symbols": len(seen_symbol), "mapping_sha256": digest,
                "historical_universe_status": "CURRENT_SNAPSHOT_ONLY", "admission": ADMISSION}

    def ensure_task(self, source, kind, key, mapping=None, day=""):
        mapping = mapping or {}
        self.db.execute("INSERT OR IGNORE INTO tasks(source,kind,key,isin,symbol,day_key) VALUES (?,?,?,?,?,?)",
                        (source, kind, key, mapping.get("isin"), mapping.get("symbol"), day))
        if mapping:
            self.db.execute("UPDATE tasks SET symbol=? WHERE source=? AND kind=? AND key=? AND day_key=?",
                            (mapping.get("symbol"), source, kind, key, day))
        return self.db.execute("SELECT * FROM tasks WHERE source=? AND kind=? AND key=? AND day_key=?", (source, kind, key, day)).fetchone()

    def claim(self, task, origin):
        started = now()
        with self.transaction():
            row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task["id"],)).fetchone()
            if row["state"] == "running":
                raise RuntimeError("Task already leased")
            cur = self.db.execute("INSERT INTO attempts(task_id,origin,started_at_utc,cairo_day,status,capture_path) VALUES (?,?,?,?,?,?)",
                                  (row["id"], origin, started.isoformat(), started.astimezone(CAIRO).date().isoformat(), "running", ""))
            attempt_id = cur.lastrowid
            capture = self.path("captures", started.strftime("%Y%m%dT%H%M%S%fZ") + "_" + str(attempt_id))
            capture.mkdir(exist_ok=False)
            self.db.execute("UPDATE attempts SET capture_path=? WHERE id=?", (str(capture), attempt_id))
            self.db.execute("UPDATE tasks SET state='running',attempt_count=attempt_count+1,last_attempt_id=?,lease_until_utc=?,error=NULL WHERE id=?",
                            (attempt_id, (started + timedelta(minutes=30)).isoformat(), row["id"]))
        return attempt_id, capture

    def store_raw(self, payload):
        digest = hashlib.sha256(payload).hexdigest()
        path = self.path("raw", digest[:2], digest + ".bin")
        if not path.exists():
            self.atomic(path, payload)
        elif path.stat().st_size != len(payload) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Existing content-addressed raw object is corrupt")
        return digest, str(path)

    def fetch(self, source, attempt_id, url, interval, daily_cap):
        prior = self.db.execute("SELECT * FROM source_state WHERE source=?", (source,)).fetchone()
        observed = now()
        if prior["cooldown_until_utc"] and datetime.fromisoformat(prior["cooldown_until_utc"]) > observed:
            raise RuntimeError("Source cooldown remains active until " + prior["cooldown_until_utc"])
        if prior["last_call_at_utc"]:
            pause = min(interval, interval - (observed - datetime.fromisoformat(prior["last_call_at_utc"])).total_seconds())
            if pause > 0:
                time.sleep(pause)
        observed = now()
        day = observed.astimezone(CAIRO).date().isoformat()
        with self.transaction():
            count = self.db.execute("SELECT count(*) FROM provider_calls WHERE source=? AND cairo_day=?", (source, day)).fetchone()[0]
            if count >= daily_cap:
                raise RuntimeError("Provider daily call cap reached")
            call = self.db.execute("INSERT INTO provider_calls(source,attempt_id,utc_day,cairo_day,started_at_utc,source_url) VALUES (?,?,?,?,?,?)",
                                   (source, attempt_id, observed.date().isoformat(), day, observed.isoformat(), url)).lastrowid
            self.db.execute("UPDATE source_state SET last_call_at_utc=? WHERE source=?", (observed.isoformat(), source))
        headers = {"User-Agent": "EGXPersonalResearchCollector/" + VERSION, "Accept": "application/json"}
        if source == "egx":
            headers["x-egx-bff-request"] = "1"  # Public website client header, not a credential.
        metadata = {"call_id": call, "url": url, "method": "GET", "fetched_at_utc": observed.isoformat(),
                    "headers": headers, "timeout_seconds": 25, "admission": ADMISSION}
        payload, failure = None, None
        try:
            try:
                response = build_opener(SameHostRedirect()).open(Request(url, headers=headers), timeout=25)
            except HTTPError as exc:
                response = exc
                failure = "HTTPError: " + str(exc.code)
            with response:
                metadata.update(http_status=response.code, content_type=response.headers.get("Content-Type"),
                                http_date=response.headers.get("Date"), final_url=response.url)
                payload = response.read(MAX_BYTES + 1)
            digest, raw_path = self.store_raw(payload)
            metadata.update(raw_sha256=digest, raw_file=raw_path, bytes=len(payload))
            if len(payload) > MAX_BYTES:
                failure = "Response exceeds bounded size; retained truncated bytes"
                metadata["truncated"] = True
            if metadata["http_status"] in (401, 403, 429):
                self.db.execute("UPDATE source_state SET cooldown_until_utc=? WHERE source=?", ((now() + timedelta(hours=24)).isoformat(), source))
            if failure:
                raise ValueError(failure)
            if metadata["http_status"] != 200 or "json" not in (metadata["content_type"] or "").lower():
                raise ValueError("Expected a successful JSON response")
            return payload, metadata
        except Exception as exc:
            metadata["error"] = type(exc).__name__ + ": " + str(exc)
            raise FetchFailure(metadata) from exc
        finally:
            self.db.execute("UPDATE provider_calls SET http_status=?,raw_sha256=?,bytes=?,error=? WHERE id=?",
                            (metadata.get("http_status"), metadata.get("raw_sha256"), metadata.get("bytes"), metadata.get("error"), call))

    def save_result(self, attempt_id, capture, rows, events, quality, provenance):
        for row in rows:
            row.update(admission=ADMISSION, source=provenance["source"], capture_id=capture.name, attempt_id=attempt_id)
            for key, value in (("source_url", provenance.get("url")), ("raw_sha256", provenance.get("raw_sha256")),
                               ("fetched_at_utc", provenance.get("fetched_at_utc"))):
                row.setdefault(key, value)
        fields = list(dict.fromkeys(key for row in rows for key in row))
        stream = io.StringIO(newline="")
        if fields:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        self.atomic(capture / "rows.csv", stream.getvalue().encode("utf-8-sig"))
        self.json_file(capture / "events.json", events)
        quality.update(admission=ADMISSION, production_eligible=False)
        self.json_file(capture / "quality.json", quality)
        dates = [row.get("date") or row.get("session_date") for row in rows if row.get("date") or row.get("session_date")]
        self.db.execute("INSERT INTO captures(attempt_id,raw_sha256,rows_path,events_path,quality_path,row_count,first_date,last_date,quality_status,admission) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (attempt_id, provenance.get("raw_sha256"), str(capture / "rows.csv"), str(capture / "events.json"), str(capture / "quality.json"),
                         len(rows), min(dates) if dates else None, max(dates) if dates else None, quality.get("status"), ADMISSION))

    def finish(self, task, attempt_id, capture, provenance, error=None, quarantined=False):
        if "requests" not in provenance:
            provenance["requests"] = [dict(row) for row in self.db.execute("SELECT * FROM provider_calls WHERE attempt_id=?", (attempt_id,))]
        provenance.update(collector_version=VERSION, admission=ADMISSION, production_eligible=False,
                          task_id=task["id"], attempt_id=attempt_id, finished_at_utc=stamp(), error=error)
        self.json_file(capture / "provenance.json", provenance)
        status = "captured_quarantined" if quarantined else ("failed" if error else "succeeded")
        with self.transaction():
            self.db.execute("UPDATE attempts SET finished_at_utc=?,status=?,http_status=?,source_url=?,raw_sha256=?,bytes=?,provenance_json=?,error=? WHERE id=?",
                            (provenance["finished_at_utc"], status, provenance.get("http_status"), provenance.get("url"), provenance.get("raw_sha256"),
                             provenance.get("bytes"), dumps(provenance), error, attempt_id))
            self.db.execute("UPDATE tasks SET state=?,lease_until_utc=NULL,error=? WHERE id=?", (status, error, task["id"]))
            if status == "succeeded":
                self.db.execute("UPDATE tasks SET last_success_attempt_id=? WHERE id=?", (attempt_id, task["id"]))
            if status in ("succeeded", "captured_quarantined"):
                self.db.execute("UPDATE tasks SET last_capture_attempt_id=? WHERE id=?", (attempt_id, task["id"]))
        self.export_manifest()
        return {"task_id": task["id"], "source": task["source"], "kind": task["kind"], "key": task["key"], "status": status,
                "http_status": provenance.get("http_status"), "capture": str(capture), "error": error, "admission": ADMISSION}

    def snapshot(self, attempt_id, interval, daily_cap):
        rows, requests, expected, seen = [], [], None, set()
        rejected, rejected_rows = {}, []
        for page in range(1, 21):
            url = EGX_BASE + "market-watch?" + urlencode({"Page": page, "PageSize": 50, "SortBy": "name", "SortDescending": "false"})
            try:
                payload, meta = self.fetch("egx", attempt_id, url, interval, daily_cap)
            except FetchFailure as exc:
                requests.append({k: v for k, v in exc.metadata.items() if k != "requests"})
                exc.metadata["requests"] = requests
                raise
            requests.append(meta)
            value = json.loads(payload)
            total = value.get("totalCount")
            data = value.get("data", {}).get("data") if isinstance(value.get("data"), dict) else None
            if value.get("success") is not True or type(total) is not int or not 1 <= total <= 1000 or not isinstance(data, list):
                raise SnapshotFailure("Invalid market-watch envelope", requests)
            if expected is None:
                expected = total
            if total != expected or not data or len(data) > 50:
                raise SnapshotFailure("Incomplete/changing market-watch pagination", requests)
            for item in data:
                why = snapshot_row_rejection(item, seen)
                if why:
                    rejected[why] = rejected.get(why, 0) + 1
                    rejected_rows.append({"reason": why, "page": page,
                                          "isin": item.get("isin") if isinstance(item, dict) else None,
                                          "reuters": item.get("reuters") if isinstance(item, dict) else None,
                                          "name": item.get("name") if isinstance(item, dict) else None})
                    continue
                seen.add(item["isin"])
                out = dict(item)
                out.update(instrument_kind=instrument_kind(item), instrument_kind_basis=instrument_kind_basis(item),
                           source_last_trade_date=item["lastTradeDate"], source_write_time=item["writeTime"],
                           resolved_session_date="", date_status="UNVERIFIED_LASTTRADEDATE_VS_WRITETIME",
                           open_semantics="SOURCE_FIELD_UNVERIFIED_AS_TRADED_OPEN", price_basis="UNKNOWN",
                           raw_sha256=meta["raw_sha256"], source_url=meta["url"], fetched_at_utc=meta["fetched_at_utc"])
                rows.append(out)
            if page == math.ceil(expected / 50):
                returned = len(rows) + sum(rejected.values())
                if returned != expected:
                    raise SnapshotFailure("Advertised snapshot count does not match rows", requests)
                # The listed rejections are capped (a badly broken page must not write a huge quality.json), so the record must
                # say how many were withheld: ``rejected`` is the true count and ``len(rejected_rows)`` is only the number
                # listed. Without the disclosure a consistency check cannot tell "50 is all there were" from "50 is the cap",
                # and ``len(rejected_rows) == rejected`` false-fires on a correct record (audit finding S-26).
                listed = rejected_rows[:50]
                quality = {"status": "PARSED_RESEARCH_ONLY", "row_count": len(rows), "complete_pagination": True,
                           "advertised": expected, "returned": returned, "accepted": len(rows),
                           "rejected": returned - len(rows), "rejected_reasons": rejected,
                           "rejected_rows": listed, "rejected_rows_listed": len(listed),
                           "rejected_rows_truncated": len(rejected_rows) - len(listed),
                           "partial_universe": bool(rejected),
                           "date_status": "SESSION_DATE_UNRESOLVED", "current_universe_only": True, "errors": [],
                           "flags": ["QUOTE_FRESHNESS_UNVERIFIED"] + (["PARTIAL_UNIVERSE"] if rejected else [])}
                return rows, [], quality, {"requests": requests, "fetched_at_utc": requests[0]["fetched_at_utc"],
                                           "http_status": 200, "source_success": True, "raw_sha256": None, "url": EGX_BASE + "market-watch"}
        raise SnapshotFailure("Snapshot exceeds bounded pagination", requests)

    def run_task(self, task, interval=2.0, daily_cap=25, cache=None):
        from inspect_data import parse_egx_history, parse_yahoo
        attempt_id, capture = self.claim(task, "cache" if cache else "network")
        provenance = {"source": task["source"], "kind": task["kind"], "day_key": task["day_key"], "origin": "cache" if cache else "network"}
        error, quarantined = None, False
        try:
            if task["kind"] == "snapshot":
                rows, events, quality, meta = self.snapshot(attempt_id, interval, daily_cap)
                provenance.update(meta)
            else:
                security = self.db.execute("SELECT * FROM securities WHERE isin=?", (task["isin"],)).fetchone()
                mapping = json.loads(security["mapping_json"])
                provenance.update(isin=mapping["isin"], symbol=mapping.get("symbol"), mapping_sha256=security["mapping_sha256"],
                                  mapping_observed_at_utc=security["mapping_observed_at_utc"], universe_status="CURRENT_SNAPSHOT_ONLY")
                if task["kind"] == "refresh":
                    provenance["refresh"] = {"phase": "bounded full-history refresh after the evening snapshot",
                                             "window_days": HISTORY_WINDOW_DAYS["refresh"], "cairo_day": task["day_key"],
                                             "previous_full_capture_attempt_id": self.full_capture(task["isin"], exclude=attempt_id),
                                             "previous_captures": "kept unchanged; this is a new capture"}
                if cache:
                    payload, meta = cache
                    digest, raw_path = self.store_raw(payload)
                    provenance.update(meta, raw_sha256=digest, raw_file=raw_path, bytes=len(payload), imported_at_utc=stamp())
                else:
                    if task["source"] == "yahoo":
                        period1 = int((now() - timedelta(days=30)).timestamp()) if task["kind"] == "daily" else 0
                        url = "https://query1.finance.yahoo.com/v8/finance/chart/" + mapping["symbol"] + "?" + urlencode({"period1": period1, "period2": int(time.time()), "interval": "1d", "events": "div,splits"})
                    else:
                        url = EGX_BASE + "price-volume-points?" + urlencode({"isin": mapping["isin"], "date": HISTORY_WINDOW_DAYS[task["kind"]]})
                    payload, meta = self.fetch(task["source"], attempt_id, url, interval, daily_cap)
                    provenance.update(meta)
                rows, events, quality = (parse_yahoo if task["source"] == "yahoo" else parse_egx_history)(payload, mapping)
            provenance["source_success"] = provenance.get("http_status") == 200
            provenance["parser_quality_status"] = quality.get("status")
            self.save_result(attempt_id, capture, rows, events, quality, provenance)
            if not rows or quality.get("status") == "QUARANTINED":
                error = "Parser quarantined response: " + "; ".join(map(str, quality.get("errors", [])))
                quarantined = True
        except FetchFailure as exc:
            provenance.update(exc.metadata)
            error = exc.metadata.get("error", "Fetch failed")
        except SnapshotFailure as exc:
            provenance["requests"] = exc.requests
            error = str(exc)
        except Exception as exc:
            error = type(exc).__name__ + ": " + str(exc)
        return self.finish(task, attempt_id, capture, provenance, error, quarantined)

    def collect(self, source, limit, daily=False, symbols=None, force=False, interval=2.0, daily_cap=25, snapshot=False, snapshot_phase="probe"):
        day = now().astimezone(CAIRO).date().isoformat()
        securities = [json.loads(row[0]) for row in self.db.execute("SELECT mapping_json FROM securities WHERE active_current=1 ORDER BY isin")]
        if not securities:
            raise ValueError("Run plan with a verified current mapping first")
        if symbols:
            requested = set(symbols)
            if any(not (ISIN_RE.fullmatch(s) or SYMBOL_RE.fullmatch(s)) for s in requested):
                raise ValueError("Symbols must be explicitly mapped Cairo tickers or ISINs")
            chosen = [row for row in securities if row["isin"] in requested or row.get("symbol") in requested]
            matched = {key for row in chosen for key in (row["isin"], row.get("symbol"))}
            if requested - matched:
                raise ValueError("Requested identity absent from current mapping: " + ", ".join(sorted(requested - matched)))
            securities = chosen
        if daily and not snapshot:
            last_captured = {row["isin"]: row["last_capture"] for row in self.db.execute(
                """SELECT t.isin,MAX(a.finished_at_utc) AS last_capture FROM tasks t
                   JOIN attempts a ON a.id=t.last_capture_attempt_id
                   WHERE t.source=? AND t.kind='daily' GROUP BY t.isin""", (source,))}
            securities.sort(key=lambda row: (last_captured.get(row["isin"], ""), row["isin"]))
        tasks = []
        if snapshot:
            if source != "egx":
                raise ValueError("--snapshot requires --source egx")
            if snapshot_phase not in ("probe", "evening"):
                raise ValueError("Unknown snapshot phase")
            key = "current-market" if snapshot_phase == "probe" else "current-market:evening"
            tasks.append(self.ensure_task(source, "snapshot", key, day=day))
        else:
            kind = "daily" if daily else "backfill"
            tasks = [self.ensure_task(source, kind, row["isin"], row, day if daily else "") for row in securities if source == "egx" or row.get("symbol")]
            if not daily:
                tasks.sort(key=lambda task: (0 if task["state"] == "pending" else 1 if not task["last_capture_attempt_id"] else 2, task["key"]))
        attempted = []
        for task in tasks:
            state = self.db.execute("SELECT * FROM source_state WHERE source=?", (source,)).fetchone()
            if state["cooldown_until_utc"] and datetime.fromisoformat(state["cooldown_until_utc"]) > now():
                print(dumps({"stopped": "SOURCE_COOLDOWN", "until": state["cooldown_until_utc"]}), flush=True)
                break
            calls = self.db.execute("SELECT count(*) FROM provider_calls WHERE source=? AND cairo_day=?", (source, now().astimezone(CAIRO).date().isoformat())).fetchone()[0]
            if calls >= daily_cap or len(attempted) >= limit:
                break
            if task["last_capture_attempt_id"] and (not force or task["kind"] != "backfill"):
                continue
            retries = self.db.execute("SELECT count(*) FROM attempts WHERE task_id=? AND cairo_day=? AND origin='network'", (task["id"], day)).fetchone()[0]
            if retries >= 2:
                continue
            result = self.run_task(task, interval, daily_cap)
            attempted.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if result.get("http_status") in (401, 403, 429):
                break
        return {"attempted": len(attempted), "source": source, "admission": ADMISSION, "status": self.summary()}

    def full_capture(self, isin, day=None, exclude=None):
        """Latest succeeded EGX full-window (backfill or refresh) network attempt for ``isin``, optionally on one Cairo day."""
        sql = ("SELECT a.id FROM attempts a JOIN tasks t ON t.id=a.task_id WHERE t.source='egx' AND t.kind IN ('backfill','refresh') "
               "AND t.isin=? AND a.status='succeeded' AND a.origin='network' AND a.source_url LIKE ?")
        args = [isin, "%date=" + str(HISTORY_WINDOW_DAYS["refresh"])]
        if day:
            sql, args = sql + " AND a.cairo_day=?", args + [day]
        if exclude:
            sql, args = sql + " AND a.id<>?", args + [exclude]
        row = self.db.execute(sql + " ORDER BY a.id DESC LIMIT 1", args).fetchone()
        return row[0] if row else None

    def refresh(self, source, symbols, limit, interval=2.0, daily_cap=25):
        """Bounded full-history refresh of explicitly named current securities, at most one capture per name and Cairo day.

        Pending backfills are not touched. A name already captured today (refresh, or a succeeded full-window backfill of the
        same Cairo day) is reused without a request. Requests go through fetch(): the shared per-source accounting, the daily
        cap, cooldowns and the 24 h cooldown on 401/403/429. When the budget or a cooldown stops the refresh, every skipped name
        is recorded (result and task error) and is refreshed by a later run; the cap is never raised."""
        if source != "egx":
            raise ValueError("History refresh supports --source egx only")
        if not symbols or len(symbols) > limit:
            raise ValueError("History refresh needs 1 to --limit explicitly named --symbols")
        day = now().astimezone(CAIRO).date().isoformat()
        current = [json.loads(row[0]) for row in self.db.execute("SELECT mapping_json FROM securities WHERE active_current=1 ORDER BY isin")]
        chosen = []
        for symbol in symbols:
            match = [row for row in current if symbol in (row["isin"], row.get("symbol"))]
            if not (ISIN_RE.fullmatch(symbol) or SYMBOL_RE.fullmatch(symbol)) or len(match) != 1:
                raise ValueError("Refresh identity absent from current mapping: " + symbol)
            chosen.append(match[0])
        attempted, reused, skipped, stop = [], [], [], None
        for row in chosen:
            task = self.ensure_task(source, "refresh", row["isin"], row, day)
            name = {"symbol": row.get("symbol"), "isin": row["isin"]}
            if task["last_capture_attempt_id"]:
                reused.append({**name, "attempt_id": task["last_capture_attempt_id"], "reason": "ALREADY_CAPTURED_TODAY"})
                continue
            same_day = self.full_capture(row["isin"], day=day)
            if same_day:
                with self.transaction():
                    self.db.execute("UPDATE tasks SET state='succeeded',last_success_attempt_id=?,last_capture_attempt_id=?,error=? WHERE id=?",
                                    (same_day, same_day, "REUSED full-history capture of attempt " + str(same_day) + " from this Cairo day", task["id"]))
                reused.append({**name, "attempt_id": same_day, "reason": "REUSED_SAME_DAY_FULL_CAPTURE"})
                continue
            if stop is None:
                state = self.db.execute("SELECT * FROM source_state WHERE source=?", (source,)).fetchone()
                calls = self.db.execute("SELECT count(*) FROM provider_calls WHERE source=? AND cairo_day=?", (source, day)).fetchone()[0]
                if state["cooldown_until_utc"] and datetime.fromisoformat(state["cooldown_until_utc"]) > now():
                    stop = "SOURCE_COOLDOWN until " + state["cooldown_until_utc"]
                elif calls >= daily_cap:
                    stop = "DAILY_CAP: " + str(calls) + "/" + str(daily_cap) + " " + source + " calls used on Cairo day " + day
            reason = stop
            if reason is None:
                retries = self.db.execute("SELECT count(*) FROM attempts WHERE task_id=? AND cairo_day=? AND origin='network'", (task["id"], day)).fetchone()[0]
                if retries >= 2:
                    reason = "RETRY_LIMIT: " + str(retries) + " network attempts on " + day
            if reason:
                self.db.execute("UPDATE tasks SET error=? WHERE id=?", ("SKIPPED: " + reason, task["id"]))
                skipped.append({**name, "reason": reason})
                continue
            result = self.run_task(task, interval, daily_cap)
            attempted.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if result.get("http_status") in (401, 403, 429):
                stop = "STOPPED_AFTER_HTTP_" + str(result["http_status"]) + ": source cooldown recorded"
        return {"mode": "HISTORY_REFRESH", "source": source, "cairo_day": day, "window_days": HISTORY_WINDOW_DAYS["refresh"],
                "attempted": len(attempted), "results": attempted, "reused": reused, "skipped": skipped,
                "admission": ADMISSION, "status": self.summary()}

    def import_cache(self, pilot):
        pilot = input_path(pilot, directory=True)
        metadata = {}
        paths = list(pilot.rglob("*.json"))
        if len(paths) > 2000:
            raise ValueError("Pilot exceeds bounded JSON inventory (2000 files)")
        for path in paths:
            if "manifest" not in path.name and "probe" not in path.name:
                continue
            if path.stat().st_size > MAX_BYTES:
                continue
            try:
                value = json.loads(path.read_bytes())
                entries = value if isinstance(value, list) else []
                for item in entries:
                    if isinstance(item, dict) and item.get("sha256") and item.get("task") in ("yahoo", "kaggle"):
                        metadata[item["sha256"]] = item
            except (ValueError, OSError):
                continue
        imported, skipped, seen = [], 0, set()
        for path in sorted(paths):
            if path.stat().st_size > MAX_BYTES:
                continue
            try:
                payload = path.read_bytes()
                value = json.loads(payload)
                result = value.get("chart", {}).get("result") if isinstance(value, dict) else None
                if not isinstance(result, list) or not result or not isinstance(result[0], dict):
                    continue
                symbol = result[0].get("meta", {}).get("symbol")
                if not isinstance(symbol, str) or not SYMBOL_RE.fullmatch(symbol):
                    continue
                digest = hashlib.sha256(payload).hexdigest()
                if digest in seen or self.db.execute("SELECT 1 FROM attempts WHERE raw_sha256=? AND origin='cache'", (digest,)).fetchone():
                    skipped += 1
                    continue
                seen.add(digest)
                security = self.db.execute("SELECT * FROM securities WHERE symbol=? AND active_current=1", (symbol,)).fetchone()
                if not security:
                    skipped += 1
                    continue
                mapping = json.loads(security["mapping_json"])
                task = self.ensure_task("yahoo", "backfill", mapping["isin"], mapping)
                sidecar = metadata.get(digest, {})
                meta = {"imported_from": str(path), "source_capture_metadata": sidecar,
                        "url": sidecar.get("url"), "http_status": sidecar.get("http_status"),
                        "fetched_at_utc": sidecar.get("observed_at_utc") or sidecar.get("fetched_at_utc"),
                        "fetch_time_status": "SIDECAR_SOURCE_TIME" if sidecar.get("observed_at_utc") or sidecar.get("fetched_at_utc") else "SOURCE_FETCH_TIME_UNKNOWN"}
                imported.append(self.run_task(task, cache=(payload, meta)))
            except (ValueError, OSError) as exc:
                print(json.dumps({"skipped_cache": str(path), "error": str(exc)}), flush=True)
        archives = self.import_archive_cache(pilot, metadata)
        return {"imported_yahoo_captures": len(imported), "skipped_known_or_unmapped": skipped, "admission": ADMISSION,
                "third_party_archives": archives}

    def import_archive_cache(self, pilot, metadata):
        from inspect_data import inventory_archive
        paths = sorted(pilot.rglob("*.zip"))
        if len(paths) > 20:
            raise ValueError("Pilot exceeds bounded archive inventory (20 files)")
        records, skipped = [], 0
        for path in paths:
            if path.stat().st_size > 100_000_000:
                raise ValueError("Archive exceeds bounded cache size: " + str(path))
            payload = path.read_bytes()
            digest, raw_path = self.store_raw(payload)
            if self.db.execute("SELECT 1 FROM archive_imports WHERE raw_sha256=?", (digest,)).fetchone():
                skipped += 1
                continue
            sidecar = metadata.get(digest, {})
            dataset = {"id": sidecar.get("dataset") or path.stem,
                       "identifier_status": "SOURCE_SIDECAR" if sidecar.get("dataset") else "CACHE_FILENAME_ASSERTION",
                       "source_url": sidecar.get("url"), "source_capture_metadata": sidecar,
                       "source": "THIRD_PARTY_UPLOADER_ARCHIVE", "rights_status": "RIGHTS_UNVERIFIED_METADATA_SCOPE"}
            captured = now()
            destination = self.path("archives", captured.strftime("%Y%m%dT%H%M%S%fZ") + "_" + digest[:12])
            destination.mkdir(exist_ok=False)
            inventory = inventory_archive(Path(raw_path), dataset)
            inventory.update(raw_file=raw_path, imported_from=str(path), imported_at_utc=captured.isoformat(),
                             production_eligible=False, admission=ADMISSION)
            self.json_file(destination / "inventory.json", inventory)
            self.json_file(destination / "provenance.json", {"raw_sha256": digest, "raw_file": raw_path, "bytes": len(payload),
                           "imported_from": str(path), "imported_at_utc": captured.isoformat(), "origin": "SOURCE_CACHE",
                           "dataset": dataset, "admission": ADMISSION, "production_eligible": False})
            self.db.execute("INSERT INTO archive_imports(raw_sha256,dataset_json,raw_file,inventory_path,imported_from,imported_at_utc,status,admission) VALUES (?,?,?,?,?,?,?,?)",
                            (digest, dumps(dataset), raw_path, str(destination / "inventory.json"), str(path), captured.isoformat(), inventory["status"], ADMISSION))
            records.append({"dataset": dataset["id"], "status": inventory["status"], "inventory": str(destination / "inventory.json"),
                            "raw_sha256": digest, "price_rows_inspected": inventory.get("price_row_count"), "admission": ADMISSION})
        return {"imported": len(records), "skipped_known": skipped, "archives": records,
                "normalization_status": "INVENTORY_ONLY_NO_MERGE_OR_PRODUCTION_ADMISSION"}


class FetchFailure(Exception):
    def __init__(self, metadata):
        self.metadata = metadata
        super().__init__(metadata.get("error", "Fetch failed"))


class SnapshotFailure(Exception):
    def __init__(self, message, requests):
        self.requests = requests
        super().__init__(message)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    default_root = Path(__file__).resolve().parent / "data"
    parser.add_argument("--root", type=Path, default=default_root, help="Dedicated collection state directory")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Register only explicitly mapped current identities")
    plan.add_argument("--mapping", type=Path, required=True)
    cache = commands.add_parser("import-cache", help="Copy existing Yahoo source JSON into versioned research captures")
    cache.add_argument("--pilot", type=Path, required=True)
    collect = commands.add_parser("collect", help="One bounded serial batch; rerun manually to resume")
    collect.add_argument("--source", choices=("yahoo", "egx"), required=True)
    collect.add_argument("--limit", type=int, default=10)
    collect.add_argument("--daily", action="store_true", help="Cairo-day task; overlap previous 30 calendar days")
    collect.add_argument("--symbols", nargs="+", help="Exact mapped ticker.CA or ISIN identities")
    collect.add_argument("--force", action="store_true", help="Recapture successful backfills; daily successes stay skipped")
    collect.add_argument("--refresh", action="store_true", help="Bounded full-history refresh of the named --symbols (EGX only), at most once per name and Cairo day; pending backfills untouched; shared caps and cooldowns apply")
    collect.add_argument("--snapshot", action="store_true", help="EGX full market-watch snapshot with unresolved quote dates")
    collect.add_argument("--snapshot-phase", choices=("probe", "evening"), default="probe", help="Separate a daytime probe from the scheduled evening observation; shared request caps still apply")
    collect.add_argument("--interval", type=float, default=2.0, help="Minimum seconds between source calls (at least 2)")
    collect.add_argument("--daily-call-cap", type=int, default=25, help="Shared source cap per Cairo day (1–25)")
    commands.add_parser("status", help="Read persistent task/cooldown/call accounting")
    for child in commands.choices.values():
        child.add_argument("--root", type=Path, default=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.command == "collect" and (not 1 <= args.limit <= 25 or not 2 <= args.interval <= 60 or not 1 <= args.daily_call_cap <= 25):
        parser.error("limit must be 1–25, interval 2–60 seconds, daily-call-cap 1–25")
    if args.command == "collect" and args.refresh and (args.source != "egx" or not args.symbols or args.snapshot or args.daily or args.force):
        parser.error("--refresh needs --source egx and --symbols, and cannot be combined with --snapshot, --daily or --force")
    client = Collector(args.root)
    if args.command == "status":
        database = client.path("manifest.sqlite")
        if not database.exists():
            print(dumps({"state": "UNINITIALIZED", "admission": ADMISSION}))
            return 0
        client.db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        client.db.row_factory = sqlite3.Row
        try:
            result = client.summary()
        finally:
            client.db.close()
    else:
        with client.writer():
            if args.command == "plan":
                result = client.plan(args.mapping)
            elif args.command == "import-cache":
                result = client.import_cache(args.pilot)
            elif args.refresh:
                result = client.refresh(args.source, args.symbols, args.limit, args.interval, args.daily_call_cap)
            else:
                result = client.collect(args.source, args.limit, args.daily, args.symbols, args.force, args.interval, args.daily_call_cap, args.snapshot, args.snapshot_phase)
    print(dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": type(exc).__name__ + ": " + str(exc), "admission": ADMISSION}), file=sys.stderr)
        raise SystemExit(1)
