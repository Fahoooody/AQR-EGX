"""Offline collector -> expansion-parser bridge. Synthetic collectors only (built in tmp_path with the real collector's CREATE TABLE
statements); no network (a socket guard fails any non-loopback connect); the collector is never written.

T-021: the default tests read nothing outside ``tmp_path``. The bridge fingerprints the expansion package's original parser files
(``expansion_parsers.COPY_ORIGINS``) when they exist; ``stand_in_parser_origins`` points that table at synthetic stand-ins for
every test. Two ``live_data`` checks (``--live-data``, read only) compare against the real files instead:
``LIVE_COLLECTOR_ROOT`` (the collector's manifest schema) and ``LIVE_PARSER_ORIGINS`` (the expansion package's parser sources)
are the external paths this module declares."""
from __future__ import annotations

import ast
import contextlib
import copy
import hashlib
import json
import os
import socket
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.staging import collector_bridge as B
from egxlab.staging import expansion_parsers as XP

UTC = timezone.utc
NOW = datetime(2026, 10, 8, 12, 0, tzinfo=UTC)

# The collector's own CREATE statements (read from sqlite_master of the real manifest, read-only). test_fixture_ddl_matches_real checks
# this copy against the real file when it is present.
DDL = [
    """CREATE TABLE archive_imports(
 id INTEGER PRIMARY KEY, raw_sha256 TEXT UNIQUE NOT NULL, dataset_json TEXT NOT NULL,
 raw_file TEXT NOT NULL, inventory_path TEXT NOT NULL, imported_from TEXT NOT NULL,
 imported_at_utc TEXT NOT NULL, status TEXT NOT NULL, admission TEXT NOT NULL DEFAULT 'RESEARCH_ONLY')""",
    """CREATE TABLE attempts(
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), origin TEXT NOT NULL,
 started_at_utc TEXT NOT NULL, cairo_day TEXT NOT NULL, finished_at_utc TEXT, status TEXT NOT NULL,
 http_status INTEGER, source_url TEXT, raw_sha256 TEXT, bytes INTEGER,
 capture_path TEXT NOT NULL, provenance_json TEXT, error TEXT)""",
    """CREATE TABLE captures(
 id INTEGER PRIMARY KEY, attempt_id INTEGER UNIQUE NOT NULL REFERENCES attempts(id),
 raw_sha256 TEXT, rows_path TEXT, events_path TEXT, quality_path TEXT,
 row_count INTEGER, first_date TEXT, last_date TEXT, quality_status TEXT,
 admission TEXT NOT NULL DEFAULT 'RESEARCH_ONLY')""",
    """CREATE TABLE provider_calls(
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, attempt_id INTEGER NOT NULL REFERENCES attempts(id),
 utc_day TEXT NOT NULL, cairo_day TEXT NOT NULL, started_at_utc TEXT NOT NULL,
 source_url TEXT NOT NULL, http_status INTEGER, raw_sha256 TEXT, bytes INTEGER, error TEXT)""",
    """CREATE TABLE securities(
 isin TEXT PRIMARY KEY, symbol TEXT, name TEXT, currency TEXT,
 mapping_json TEXT NOT NULL, mapping_sha256 TEXT NOT NULL,
 mapping_observed_at_utc TEXT, active_current INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE source_state(
 source TEXT PRIMARY KEY, cooldown_until_utc TEXT, last_call_at_utc TEXT,
 eligibility_json TEXT NOT NULL)""",
    """CREATE TABLE tasks(
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
 isin TEXT, symbol TEXT, day_key TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'pending',
 attempt_count INTEGER NOT NULL DEFAULT 0, last_attempt_id INTEGER, last_success_attempt_id INTEGER,
 last_capture_attempt_id INTEGER,
 lease_until_utc TEXT, error TEXT,
 UNIQUE(source,kind,key,day_key))""",
    "CREATE INDEX attempts_task_day ON attempts(task_id,cairo_day,origin)",
    "CREATE INDEX calls_source_day ON provider_calls(source,cairo_day)",
]
LIVE_COLLECTOR_ROOT = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1")
# The expansion package's original parser files: paths and hashes as copied into expansion_parsers (captured before any test patches them).
PARSER_ORIGINS_AS_COPIED = copy.deepcopy(XP.COPY_ORIGINS)
LIVE_PARSER_ORIGINS = PARSER_ORIGINS_AS_COPIED          # the live check reads the files these paths name
# Pin of the fixture schema (see test_the_fixture_schema_is_the_pinned_one): sha256 of the sorted {name: whitespace-normalised sql} JSON.
# Provenance: equal to the real manifest's sqlite_master as checked by the live check on 2026-10-28 (T-021 stamp 20261028T155230302Z_d70ae5_3791a2af).
DDL_SHA256 = "84873a8da08bff366460abbb5763098dee810da6ad32f5acab4ed97299452bd6"


# ------------------------------------------------------------------------------------------------ guards and helpers
@pytest.fixture(autouse=True)
def stand_in_parser_origins(monkeypatch, tmp_path_factory):
    """The bridge hashes the expansion package's original parser files when they exist, so a default test would otherwise read
    the owner's folder. Point the table at synthetic stand-ins (same keys, hashes and function lists, a path under tmp)."""
    base = tmp_path_factory.mktemp("parser_origins")
    stand_in = {}
    for name, o in PARSER_ORIGINS_AS_COPIED.items():
        f = base / name
        f.write_text(f"# synthetic stand-in for {name} (T-021): the original is read only by the live check\n", encoding="utf-8")
        stand_in[name] = {**o, "path": str(f)}
    monkeypatch.setattr(XP, "COPY_ORIGINS", stand_in)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any attempt to reach a non-loopback address (connect or name resolution)."""
    real_connect, real_gai = socket.socket.connect, socket.getaddrinfo

    def host_of(addr):
        return addr[0] if isinstance(addr, tuple) else str(addr)

    def connect(self, address, *a, **k):
        if host_of(address) not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network access attempted: {address!r}")
        return real_connect(self, address, *a, **k)

    def gai(host, *a, **k):
        if str(host) not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"name resolution attempted: {host!r}")
        return real_gai(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", lambda self, address, *a: connect(self, address))
    monkeypatch.setattr(socket, "getaddrinfo", gai)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def chart(n: int = 3, ccy: str = "EGP", base: float = 10.0, bad_ohlc: bool = False) -> bytes:
    t0 = int(datetime(2026, 1, 4, 7, tzinfo=UTC).timestamp())
    ts = [t0 + 86400 * i for i in range(n)]
    close = [round(base + i, 2) for i in range(n)]
    high = [c + 1 for c in close]
    if bad_ohlc:
        high[0] = close[0] - 5                      # high below close: internally inconsistent bar
    doc = {"chart": {"error": None, "result": [{
        "meta": {"currency": ccy, "instrumentType": "EQUITY", "exchangeName": "CAI"}, "timestamp": ts,
        "indicators": {"quote": [{"open": [c - 0.5 for c in close], "high": high, "low": [c - 1 for c in close], "close": close,
                                  "volume": [100 + i for i in range(n)]}], "adjclose": [{"adjclose": close}]},
        "events": {"dividends": {str(ts[1]): {"amount": 0.5, "date": ts[1]}}}}]}}
    return json.dumps(doc).encode()


NOT_FOUND = json.dumps({"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found"}}}).encode()


def iso(minutes: int, seconds: int = 0) -> str:
    return (datetime(2026, 10, 6, 3, 0, tzinfo=UTC) + timedelta(minutes=minutes, seconds=seconds)).isoformat()


class Col:
    """A synthetic collector: manifest + content-addressed raw blobs."""

    def __init__(self, root: Path, *, wal: bool = False):
        self.root = root
        (root / "data" / "raw").mkdir(parents=True)
        (root / "data" / "captures").mkdir(parents=True)
        self.path = root / "data" / "manifest.sqlite"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        if wal:
            self.db.execute("PRAGMA journal_mode=WAL")
        for d in DDL:
            self.db.execute(d)
        self.db.execute("INSERT INTO source_state VALUES ('yahoo', NULL, NULL, ?)",
                        (json.dumps({"scope": "PERSONAL_RESEARCH_PUBLIC_ROUTE", "rights_status": "RIGHTS_UNVERIFIED_METADATA_SCOPE",
                                     "admission": "RESEARCH_ONLY"}),))
        self.ids = {"attempt": 0, "call": 0, "capture": 0, "task": 0}

    def close(self) -> None:
        self.db.close()

    def nid(self, k: str) -> int:
        self.ids[k] += 1
        return self.ids[k]

    def blob(self, data: bytes, *, missing: bool = False, corrupt: bool = False) -> str:
        h = sha(data)
        if not missing:
            p = self.root / "data" / "raw" / h[:2] / f"{h}.bin"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data + b" tampered" if corrupt else data)
        return h

    def security(self, isin: str, symbol: str | None, ccy: str = "EGP") -> None:
        self.db.execute("INSERT OR REPLACE INTO securities VALUES (?,?,?,?,?,?,?,?)",
                        (isin, symbol, f"Name {symbol}", ccy, json.dumps({"isin": isin}), "m" * 64, iso(-60), 1))

    def task(self, source: str, kind: str, key: str, isin: str | None, symbol: str | None, day_key: str = "") -> int:
        r = self.db.execute("SELECT id FROM tasks WHERE source=? AND kind=? AND key=? AND day_key=?", (source, kind, key, day_key)).fetchone()
        if r:
            return r[0]
        tid = self.nid("task")
        self.db.execute("INSERT INTO tasks(id,source,kind,key,isin,symbol,day_key) VALUES (?,?,?,?,?,?,?)",
                        (tid, source, kind, key, isin, symbol, day_key))
        return tid

    def attempt(self, task_id: int, *, started: str, finished: str | None, url: str | None, h: str | None, size: int | None,
                status: str = "succeeded", origin: str = "network", http: int | None = 200, prov: dict | None = None,
                aid: int | None = None) -> int:
        aid = aid or self.nid("attempt")
        self.ids["attempt"] = max(self.ids["attempt"], aid)
        self.db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (aid, task_id, origin, started, started[:10], finished, status, http, url, h, size, f"captures/{aid}",
                         json.dumps(prov) if prov is not None else None, None))
        return aid

    def call(self, aid: int, *, source: str, started: str, url: str, h: str | None, size: int | None, http: int | None = 200,
             error: str | None = None) -> int:
        cid = self.nid("call")
        self.db.execute("INSERT INTO provider_calls VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, source, aid, started[:10], started[:10], started, url, http, h, size, error))
        return cid

    def capture(self, aid: int, h: str | None, quality: str = "PARSED_RESEARCH_ONLY", rows: int | None = 3,
                first: str | None = "2026-01-04", last: str | None = "2026-01-06", admission: str = "RESEARCH_ONLY") -> int:
        cid = self.nid("capture")
        self.db.execute("INSERT INTO captures VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, aid, h, "r.csv", "e.json", "q.json", rows, first, last, quality, admission))
        return cid

    def yahoo(self, isin: str, symbol: str, *, minute: int, payload: bytes | None = None, period2: int = 1, finished: str | None = "auto",
              quality: str | None = "PARSED_RESEARCH_ONLY", missing: bool = False, corrupt: bool = False, http: int = 200,
              capture: bool = True, rows: int | None = 3) -> dict[str, int]:
        """One Yahoo chart call, with its task, attempt, (optional) capture and call rows."""
        payload = chart() if payload is None else payload
        h = self.blob(payload, missing=missing, corrupt=corrupt)
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1=0&period2={period2}&interval=1d&events=div%2Csplits"
        t = self.task("yahoo", "backfill", isin, isin, symbol)
        started = iso(minute)
        fin = iso(minute, 2) if finished == "auto" else finished
        prov = {"source": "yahoo", "isin": isin, "symbol": symbol, "admission": "RESEARCH_ONLY", "universe_status": "CURRENT_SNAPSHOT_ONLY",
                "http_date": "Tue, 06 Oct 2026 03:00:00 GMT"}
        aid = self.attempt(t, started=started, finished=fin, url=url, h=h, size=len(payload), http=http, prov=prov,
                           status="captured_quarantined" if quality == "QUARANTINED" else "succeeded")
        cid = self.call(aid, source="yahoo", started=started, url=url, h=h, size=len(payload), http=http)
        prov["call_id"] = cid
        self.db.execute("UPDATE attempts SET provenance_json=? WHERE id=?", (json.dumps(prov), aid))
        cap = self.capture(aid, h, quality, rows) if capture and quality else None
        return {"task": t, "attempt": aid, "call": cid, "capture": cap, "sha": h}


@pytest.fixture
def col(tmp_path):
    c = Col(tmp_path / "collector")
    c.security("EGS000000001", "AAA.CA")
    c.security("EGS000000002", "BBB.CA")
    yield c
    with contextlib.suppress(Exception):
        c.close()


def run(col: Col, dest: Path, now: datetime = NOW, **kw):
    with contextlib.suppress(Exception):
        col.db.commit()
    return B.import_collector(col.root, dest, now=now, **kw)


def recs(dest: Path, cls):
    db = Path(dest) / B.DB_NAME
    with B._open_nowrite(db) as conn:
        return Store(conn, db, False, None).query(cls)


def obs_by_call(dest: Path) -> dict[int, B.CollectorObservation]:
    return {o.provider_call_id: o for o in recs(dest, B.CollectorObservation) if o.provider_call_id is not None}


def gap_kinds(dest: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for g in recs(dest, B.BridgeGap):
        out[g.kind] = out.get(g.kind, 0) + 1
    return out


# ------------------------------------------------------------------------------------------------ identity and idempotency
def test_same_bytes_on_two_distinct_calls_are_two_observations_sharing_one_blob(col, tmp_path):
    a = col.yahoo("EGS000000001", "AAA.CA", minute=1, period2=111)
    b = col.yahoo("EGS000000001", "AAA.CA", minute=61, period2=222)          # identical bytes, another call an hour later
    assert a["sha"] == b["sha"] and a["call"] != b["call"]
    dest = tmp_path / "home"
    out = run(col, dest)
    obs = obs_by_call(dest)
    assert len(obs) == 2 and obs[a["call"]].observation_key != obs[b["call"]].observation_key
    assert obs[a["call"]].request_started_at_utc != obs[b["call"]].request_started_at_utc
    assert obs[a["call"]].blob_sha256 == obs[b["call"]].blob_sha256 == a["sha"]
    blobs = recs(dest, B.CollectorBlob)
    assert [(x.sha256, x.status) for x in blobs] == [(a["sha"], "VERIFIED")]                 # one blob
    assert len(recs(dest, B.BridgeDerivation)) == 1                                             # one derivation for the shared bytes
    assert obs[a["call"]].derivation_id == obs[b["call"]].derivation_id
    assert out["status"]["counts"]["blobs_shared_by_multiple_observations"] == 1
    assert len(list((dest / "blobs").rglob("*.bin"))) == 1
    # the identity is the physical call, never (url, time, hash)
    assert obs[a["call"]].physical_call_identity == f"call:{a['call']}/attempt:{a['attempt']}"


def test_an_exact_reimport_is_idempotent(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.yahoo("EGS000000002", "BBB.CA", minute=2, quality="QUARANTINED", payload=chart(base=3))
    dest = tmp_path / "home"
    first = run(col, dest)
    assert first["new"]["CollectorObservation"] == 2 and first["new"]["BridgeDerivation"] == 2
    with B._open_nowrite(dest / B.DB_NAME) as c:
        rows_before = [tuple(r) for r in c.execute("SELECT kind, id, payload_hash FROM docs ORDER BY kind, id")]
    files_before = {k: v for k, v in tree(dest).items() if k.startswith(("blobs/", "derivations/"))}
    again = run(col, dest, now=NOW + timedelta(days=1))
    assert again["new"] == {} and sum(again["unchanged"].values()) == len(rows_before)
    with B._open_nowrite(dest / B.DB_NAME) as c:
        assert [tuple(r) for r in c.execute("SELECT kind, id, payload_hash FROM docs ORDER BY kind, id")] == rows_before
    assert {k: v for k, v in tree(dest).items() if k.startswith(("blobs/", "derivations/"))} == files_before
    assert again["files"]["blobs_new"] == 0 and again["files"]["derivation_dirs_new"] == 0
    # the first import time is kept; the second run is only a status/evidence entry
    assert {o.imported_at_utc for o in recs(dest, B.CollectorObservation)} == {NOW.isoformat()}
    assert len(B.status(dest)["runs"]["history"]) == 2


def test_changed_bytes_for_the_same_url_make_a_new_derivation_and_keep_the_old_one(col, tmp_path):
    a = col.yahoo("EGS000000001", "AAA.CA", minute=1, payload=chart(base=10), period2=111)
    dest = tmp_path / "home"
    run(col, dest)
    old = obs_by_call(dest)[a["call"]]
    b = col.yahoo("EGS000000001", "AAA.CA", minute=1441, payload=chart(base=20), period2=222)   # next day, different bytes
    assert a["sha"] != b["sha"]
    out = run(col, dest, now=NOW + timedelta(days=1))
    assert out["new"]["BridgeDerivation"] == 1 and out["new"]["CollectorBlob"] == 1
    obs = obs_by_call(dest)
    assert obs[a["call"]].observation_id == old.observation_id                    # the earlier observation is untouched
    assert obs[b["call"]].prior_observation_id == old.observation_key and obs[b["call"]].payload_changed_vs_prior is True
    assert obs[a["call"]].payload_changed_vs_prior is None
    drvs = {d.blob_sha256: d for d in recs(dest, B.BridgeDerivation)}
    assert set(drvs) == {a["sha"], b["sha"]} and all(d.status == "PARSED" for d in drvs.values())
    for d in drvs.values():                                                          # both derivations still on disk and hash-true
        for name, h in d.file_sha256.items():
            assert sha((dest / d.output_relative_dir / name).read_bytes()) == h
    assert B.status(dest)["counts"]["lineage_keys_with_changed_payload"] == 1
    assert len(recs(dest, B.CollectorObservation)) == 2


def test_a_new_transformation_identity_creates_new_derivations_and_keeps_the_old(col, tmp_path, monkeypatch):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    dest = tmp_path / "home"
    run(col, dest)
    old_id = B.transformation_identity()["id"]
    monkeypatch.setattr(B, "BRIDGE_VERSION", "collector_bridge/test-next")
    assert B.transformation_identity()["id"] != old_id
    out = run(col, dest, now=NOW + timedelta(days=1))
    assert out["new"]["BridgeDerivation"] == 1 and out["new"]["CollectorObservation"] == 1       # a revision, not an overwrite
    assert len(recs(dest, B.BridgeDerivation)) == 2 and len(recs(dest, B.CollectorObservation)) == 2
    assert "OBSERVATION_REVISED" in gap_kinds(dest)
    st = B.status(dest)
    assert st["counts"]["observations"] == 1 and st["counts"]["observation_revisions"] == 2


def test_the_bridge_records_its_own_transformation_identity_not_the_packages(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    dest = tmp_path / "home"
    run(col, dest)
    t = B.status(dest)["transformation"]
    src = Path(XP.__file__).read_bytes()
    assert t["parser_source_sha256"] == sha(src) and t["python_version"] and t["bridge_module_version"] == B.BRIDGE_VERSION
    assert t["id"] == C.content_hash({"bridge_module_version": B.BRIDGE_VERSION, "parser_source_sha256": sha(src),
                                      "python_version": t["python_version"]})
    assert "yahoo_chart_parser/3.0.0" not in json.dumps({k: v for k, v in t.items() if k != "parser_copied_from"})
    (d,) = recs(dest, B.BridgeDerivation)
    assert d.transformation_id == t["id"] and d.price_basis == "UNKNOWN" and d.adjustment_basis == "UNKNOWN"
    assert d.provider_events_applied is False and d.n_rows == 3 and d.currency_reported == "EGP"
    meta = json.loads((dest / d.output_relative_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["transformation"]["id"] == t["id"] and meta["provider_events_applied"] is False


# ------------------------------------------------------------------------------------------------ integrity
def test_missing_and_corrupt_blobs_are_gaps_and_nothing_is_imported_under_the_wrong_hash(col, tmp_path):
    miss = col.yahoo("EGS000000001", "AAA.CA", minute=1, payload=chart(base=11), missing=True)
    bad_payload = chart(base=12)
    bad = col.yahoo("EGS000000002", "BBB.CA", minute=2, payload=bad_payload, corrupt=True)
    ok = col.yahoo("EGS000000001", "AAA.CA", minute=3, payload=chart(base=13), period2=9)
    dest = tmp_path / "home"
    run(col, dest)
    obs = obs_by_call(dest)
    assert obs[miss["call"]].blob_status == "MISSING" and obs[bad["call"]].blob_status == "HASH_MISMATCH"
    assert obs[ok["call"]].blob_status == "VERIFIED"
    kinds = gap_kinds(dest)
    assert kinds["BLOB_MISSING"] == 1 and kinds["BLOB_HASH_MISMATCH"] == 1
    mism = [g for g in recs(dest, B.BridgeGap) if g.kind == "BLOB_HASH_MISMATCH"][0]
    assert mism.evidence["declared"] == bad["sha"] and mism.evidence["actual"] == sha(bad_payload + b" tampered")
    # no derivation, no copy, nothing stored under either hash for the two bad payloads
    assert {d.blob_sha256 for d in recs(dest, B.BridgeDerivation)} == {ok["sha"]}
    stored = {p.stem for p in (dest / "blobs").rglob("*.bin")}
    assert stored == {ok["sha"]} and sha(bad_payload + b" tampered") not in stored and bad["sha"] not in stored
    assert not any(bad["sha"] in p or sha(bad_payload + b" tampered") in p for p in tree(dest))
    assert obs[miss["call"]].derivation_status == "NOT_DERIVED_BLOB_MISSING"
    assert obs[bad["call"]].derivation_status == "NOT_DERIVED_BLOB_HASH_MISMATCH"
    st = B.status(dest)
    assert (st["counts"]["blobs_missing"], st["counts"]["blobs_hash_mismatch"], st["counts"]["blobs_verified"]) == (1, 1, 1)
    # integrity gaps block even inspection; never repaired or refetched on a later run
    assert st["eligibility"]["inspect"]["eligible_count"] == 1
    assert st["eligibility"]["inspect"]["blocked_by"] == {"GAP_BLOB_HASH_MISMATCH": 1, "GAP_BLOB_MISSING": 1,
                                                          "PAYLOAD_HASH_MISMATCH": 1, "PAYLOAD_MISSING": 1}
    again = run(col, dest, now=NOW + timedelta(days=1))
    assert again["new"] == {}


def test_a_declared_size_that_disagrees_with_the_payload_is_a_gap(col, tmp_path):
    r = col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.db.execute("UPDATE provider_calls SET bytes=? WHERE id=?", (12345, r["call"]))
    dest = tmp_path / "home"
    run(col, dest)
    assert gap_kinds(dest) == {"DECLARED_SIZE_MISMATCH": 1}


# ------------------------------------------------------------------------------------------------ security resolution
def test_one_blob_for_two_securities_is_resolved_through_each_calls_own_task(col, tmp_path):
    a = col.yahoo("EGS000000001", "AAA.CA", minute=1, payload=NOT_FOUND, http=404, quality=None)
    b = col.yahoo("EGS000000002", "BBB.CA", minute=2, payload=NOT_FOUND, http=404, quality=None)
    assert a["sha"] == b["sha"]
    dest = tmp_path / "home"
    run(col, dest)
    obs = obs_by_call(dest)
    assert (obs[a["call"]].isin, obs[a["call"]].symbol, obs[a["call"]].mapping_status) == ("EGS000000001", "AAA.CA", "RESOLVED")
    assert (obs[b["call"]].isin, obs[b["call"]].symbol, obs[b["call"]].mapping_status) == ("EGS000000002", "BBB.CA", "RESOLVED")
    assert obs[a["call"]].blob_sha256 == obs[b["call"]].blob_sha256
    (d,) = recs(dest, B.BridgeDerivation)                                    # the provider's error body: a recorded rejection, no files
    assert d.status == "PARSE_FAILED" and "Not Found" in (d.error or "") and d.output_relative_dir is None
    assert not (dest / "derivations").exists() or not any((dest / "derivations").iterdir())


def test_a_call_without_task_or_security_mapping_is_unresolved_and_conflicting_evidence_is_ambiguous(col, tmp_path):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/{}?period1=0&period2=1&interval=1d"
    # (1) task names no ISIN; (2) ISIN absent from securities; (3) call whose attempt row is missing; (4) URL symbol contradicts the master
    t1 = col.task("yahoo", "backfill", "k1", None, None)
    h = col.blob(chart())
    a1 = col.attempt(t1, started=iso(1), finished=iso(1, 2), url=url.format("AAA.CA"), h=h, size=10, prov={"source": "yahoo"})
    c1 = col.call(a1, source="yahoo", started=iso(1), url=url.format("AAA.CA"), h=h, size=10)
    t2 = col.task("yahoo", "backfill", "k2", "EGS999999999", "ZZZ.CA")
    a2 = col.attempt(t2, started=iso(2), finished=iso(2, 2), url=url.format("ZZZ.CA"), h=h, size=10, prov={"source": "yahoo"})
    c2 = col.call(a2, source="yahoo", started=iso(2), url=url.format("ZZZ.CA"), h=h, size=10)
    c3 = col.call(777, source="yahoo", started=iso(3), url=url.format("AAA.CA"), h=h, size=10)
    t4 = col.task("yahoo", "backfill", "k4", "EGS000000002", "BBB.CA")
    a4 = col.attempt(t4, started=iso(4), finished=iso(4, 2), url=url.format("AAA.CA"), h=h, size=10, prov={"source": "yahoo"})
    c4 = col.call(a4, source="yahoo", started=iso(4), url=url.format("AAA.CA"), h=h, size=10)
    dest = tmp_path / "home"
    out = run(col, dest)
    obs = obs_by_call(dest)
    assert obs[c1].mapping_status == "UNRESOLVED" and obs[c1].mapping_reason.startswith("TASK_HAS_NO_ISIN")
    assert obs[c2].mapping_status == "UNRESOLVED" and obs[c2].mapping_reason.startswith("ISIN_NOT_IN_SECURITIES")
    assert obs[c3].mapping_status == "UNRESOLVED" and obs[c3].mapping_reason.startswith("NO_ATTEMPT_ROW")
    assert obs[c4].mapping_status == "AMBIGUOUS" and any("URL symbol" in x for x in obs[c4].mapping_conflicts)
    assert all(obs[c].isin is None for c in (c1, c2, c3)) and obs[c4].isin == "EGS000000002"     # never guessed
    kinds = gap_kinds(dest)
    assert kinds["MAPPING_UNRESOLVED"] == 3 and kinds["MAPPING_AMBIGUOUS"] == 1 and kinds["CALL_WITHOUT_ATTEMPT"] == 1
    m = out["status"]["mapping"]
    assert (m["unresolved"], m["ambiguous"]) == (3, 1)
    assert m["unresolved_by_reason"] == {"TASK_HAS_NO_ISIN": 1, "ISIN_NOT_IN_SECURITIES": 1, "NO_ATTEMPT_ROW": 1}
    # an unresolved or ambiguous mapping blocks close-only use
    assert out["status"]["eligibility"]["close_only_descriptive"]["bridge_checkable_preconditions_met"] == 0


def test_a_market_wide_snapshot_is_not_mapped_to_one_security_and_a_currency_conflict_is_recorded(col, tmp_path):
    t = col.task("egx", "snapshot", "current-market", None, None, "2026-10-06")
    h = col.blob(b'{"data":[]}')
    a = col.attempt(t, started=iso(1), finished=iso(2), url="https://beta.egx.com.eg/api/bff/egx/market-watch", h=None, size=None)
    for page in (1, 2):
        col.call(a, source="egx", started=iso(1, page), url=f"https://beta.egx.com.eg/api/bff/egx/market-watch?Page={page}", h=h, size=11)
    col.security("EGS000000003", "USD.CA", "USD")
    col.yahoo("EGS000000003", "USD.CA", minute=5)                 # the provider says EGP, the collector's master says USD
    dest = tmp_path / "home"
    run(col, dest)
    snap = [o for o in recs(dest, B.CollectorObservation) if o.source == "egx"]
    assert len(snap) == 2 and {o.mapping_status for o in snap} == {"NOT_APPLICABLE_MULTI_SECURITY"}
    assert all(o.derivation_status == "NOT_DERIVED_NO_EXPANSION_PARSER" for o in snap)     # no expansion parser for EGX JSON
    cm = [o for o in recs(dest, B.CollectorObservation) if o.source == "yahoo"][0]
    assert cm.currency_check == "MISMATCH" and gap_kinds(dest)["CURRENCY_MISMATCH"] == 1
    assert "unresolved" not in B.status(dest)["mapping"]["by_status"]


# ------------------------------------------------------------------------------------------------ times and incomplete metadata
def test_missing_finish_time_attempt_row_or_physical_call_stay_unknown_never_substituted(col, tmp_path):
    nofin = col.yahoo("EGS000000001", "AAA.CA", minute=1, finished=None)
    url = "https://query1.finance.yahoo.com/v8/finance/chart/BBB.CA?period1=0&period2=5&interval=1d"
    h = col.blob(chart(base=7))
    orphan_call = col.call(555, source="yahoo", started=iso(2), url=url, h=h, size=10)              # no attempts row at all
    t = col.task("egx", "snapshot", "m", None, None, "d")
    multi = col.attempt(t, started=iso(3), finished=iso(4), url="https://beta.egx.com.eg/api/bff/egx/market-watch", h=None, size=None)
    m1 = col.call(multi, source="egx", started=iso(3, 1), url="https://beta.egx.com.eg/x?Page=1", h=col.blob(b"p1"), size=2)
    m2 = col.call(multi, source="egx", started=iso(3, 3), url="https://beta.egx.com.eg/x?Page=2", h=col.blob(b"p2"), size=2)
    t2 = col.task("yahoo", "backfill", "EGS000000002", "EGS000000002", "BBB.CA")
    ch = col.blob(chart(base=9))
    cache = col.attempt(t2, started=iso(6), finished=iso(6, 1), url=url, h=ch, size=10, origin="cache", status="captured_quarantined",
                        prov={"source": "yahoo", "fetched_at_utc": "2026-10-05T13:40:32+00:00", "fetch_time_status": "SIDECAR_SOURCE_TIME",
                              "isin": "EGS000000002", "symbol": "BBB.CA"})
    col.capture(cache, ch, "QUARANTINED")
    col.db.execute("INSERT INTO captures VALUES (99, 4242, NULL, '', '', '', 1, NULL, NULL, 'PARSED_RESEARCH_ONLY', 'RESEARCH_ONLY')")
    dest = tmp_path / "home"
    run(col, dest)
    o = obs_by_call(dest)
    n = o[nofin["call"]]
    assert n.request_started_at_utc == iso(1) and n.response_finished_at_utc is None and n.attempt_finished_at_utc is None
    assert n.finish_basis == "ATTEMPT_FINISH_NULL" and n.available_at_utc is None and n.availability_status == "UNKNOWN"
    w = o[orphan_call]
    assert w.request_started_at_utc == iso(2) and w.attempt_started_at_utc is None and w.response_finished_at_utc is None
    assert w.finish_basis == "ATTEMPT_ROW_MISSING"
    assert o[m1].response_finished_at_utc is None and o[m1].attempt_finished_at_utc == iso(4)       # an attempt-level finish is not per call
    assert o[m1].finish_basis == "ATTEMPT_FINISH_COVERS_2_CALLS" and o[m2].request_started_at_utc == iso(3, 3)
    orphans = [x for x in recs(dest, B.CollectorObservation) if x.observation_kind == "ATTEMPT_WITHOUT_CALL"]
    assert len(orphans) == 1 and orphans[0].request_started_at_utc is None and orphans[0].finish_basis == "NO_PHYSICAL_CALL_RECORDED"
    assert orphans[0].attempt_started_at_utc == iso(6) and orphans[0].response_finished_at_utc is None
    assert orphans[0].collector_stated["fetched_at_utc"] == "2026-10-05T13:40:32+00:00"            # stated by the sidecar, not a request start
    assert orphans[0].collector_stated["fetch_time_status"] == "SIDECAR_SOURCE_TIME" and orphans[0].quarantined is True
    capture_only = [x for x in recs(dest, B.CollectorObservation) if x.observation_kind == "CAPTURE_WITHOUT_ATTEMPT"]
    assert len(capture_only) == 1 and capture_only[0].mapping_status == "UNRESOLVED"
    kinds = gap_kinds(dest)
    assert kinds["RESPONSE_FINISH_MISSING"] == 1 and kinds["CALL_WITHOUT_ATTEMPT"] == 1
    assert kinds["ATTEMPT_WITHOUT_PROVIDER_CALL"] == 1 and kinds["CAPTURE_WITHOUT_ATTEMPT"] == 1
    assert all(x.available_at_utc is None and x.availability_status == "UNKNOWN" for x in recs(dest, B.CollectorObservation))
    # the model refuses an availability claim outright
    with pytest.raises(ValueError):
        B.CollectorObservation(**{**n.model_dump(), "available_at_utc": n.request_started_at_utc})


def test_collector_evidence_that_changes_later_is_a_new_revision_and_the_old_one_is_kept(col, tmp_path):
    r = col.yahoo("EGS000000001", "AAA.CA", minute=1, finished=None)
    dest = tmp_path / "home"
    run(col, dest)
    assert gap_kinds(dest) == {"RESPONSE_FINISH_MISSING": 1}
    col.db.execute("UPDATE attempts SET finished_at_utc=? WHERE id=?", (iso(1, 5), r["attempt"]))      # the attempt finished after the first import
    out = run(col, dest, now=NOW + timedelta(hours=1))
    assert out["new"]["CollectorObservation"] == 1
    revs = sorted(recs(dest, B.CollectorObservation), key=lambda o: o.imported_at_utc)
    assert [x.response_finished_at_utc for x in revs] == [None, iso(1, 5)] and revs[0].observation_key == revs[1].observation_key
    st = B.status(dest)
    assert st["counts"]["observations"] == 1 and st["counts"]["observation_revisions"] == 2
    assert st["counts"]["gaps_by_kind"] == {"OBSERVATION_REVISED": 1} and st["counts"]["gaps_superseded_revisions"] == 1


# ------------------------------------------------------------------------------------------------ collector verdicts, nothing promoted
def test_a_quarantined_capture_stays_quarantined_and_nothing_becomes_eligible_for_backtest_or_recommendation(col, tmp_path):
    q = col.yahoo("EGS000000001", "AAA.CA", minute=1, quality="QUARANTINED", payload=chart(base=5))
    p = col.yahoo("EGS000000002", "BBB.CA", minute=2, quality="PARSED_RESEARCH_ONLY", payload=chart(base=6))
    dest = tmp_path / "home"
    out = run(col, dest)
    obs = obs_by_call(dest)
    assert obs[q["call"]].quarantined and obs[q["call"]].capture_quality_status == "QUARANTINED"
    assert obs[q["call"]].capture_admission == "RESEARCH_ONLY" and obs[q["call"]].bridge_use_status == B.BRIDGE_USE_STATUS
    assert set(obs[q["call"]].quarantine_basis) == {"capture.quality_status=QUARANTINED", "attempt.status=captured_quarantined"}
    assert not obs[p["call"]].quarantined and obs[p["call"]].capture_quality_status == "PARSED_RESEARCH_ONLY"
    assert obs[p["call"]].independent_corroboration is False and obs[p["call"]].independence_status == "SHARED_UPSTREAM"
    st = out["status"]
    assert st["counts"]["quarantined"] == 1
    elig = st["eligibility"]
    assert set(elig) == set(B.USES)
    assert elig["close_only_descriptive"]["bridge_checkable_preconditions_met"] == 1          # only the unquarantined one meets what the bridge can check
    assert elig["close_only_descriptive"]["blocked_by"]["COLLECTOR_QUARANTINED"] == 1
    assert elig["close_only_descriptive"]["eligible_count"] == 0 and elig["close_only_descriptive"]["decision"] == "NOT_ADMITTED"
    assert elig["ohlc_analysis"]["eligible_count"] == 0
    for use in ("backtest", "recommendation"):
        assert elig[use]["eligible_count"] == 0 and elig[use]["bridge_checkable_preconditions_met"] == 0
        assert elig[use]["blocked_count"] == 2 and "BRIDGE_DOES_NOT_ADMIT" in elig[use]["blocked_by"]
    for use in B.USES:
        assert elig[use]["remaining_evidence"] and all(isinstance(x, str) for x in elig[use]["remaining_evidence"])
    assert any("availability" in x for x in elig["backtest"]["remaining_evidence"])
    assert any("RIGHTS_UNVERIFIED_METADATA_SCOPE" in x for x in elig["close_only_descriptive"]["remaining_evidence"])
    text = " ".join(st["statements"])
    for phrase in ("historical availability", "adjustment correctness", "complete EGX coverage", "backtest"):
        assert phrase in text
    assert st["coverage"]["complete_egx_coverage_established"] is False and st["provider_dependence"]["independent_corroboration_established"] is False


def test_inconsistent_ohlc_blocks_ohlc_analysis_but_is_still_reported(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1, payload=chart(bad_ohlc=True))
    dest = tmp_path / "home"
    st = run(col, dest)["status"]
    (d,) = recs(dest, B.BridgeDerivation)
    assert d.n_ohlc_defect_rows == 1 and "high_below_open_or_close" in d.ohlc_defect_counts
    assert st["eligibility"]["close_only_descriptive"]["bridge_checkable_preconditions_met"] == 1
    assert st["eligibility"]["ohlc_analysis"]["bridge_checkable_preconditions_met"] == 0
    assert st["eligibility"]["ohlc_analysis"]["blocked_by"] == {"OHLC_INCONSISTENT": 1}


# ------------------------------------------------------------------------------------------------ snapshot and read-only input
def test_the_snapshot_is_a_private_read_only_point_in_time_copy(col, tmp_path):
    col.close()
    w = sqlite3.connect(col.path, isolation_level=None)
    w.execute("INSERT INTO securities VALUES ('EGS5','S5.CA','n','EGP','{}','m',NULL,1)")
    with B.snapshot(col.root) as snap:
        assert snap.path != col.path and not B._within(snap.path, col.root)
        before = snap.conn.execute("SELECT COUNT(*) FROM securities").fetchone()[0]
        w.execute("INSERT INTO securities VALUES ('EGS6','S6.CA','n','EGP','{}','m',NULL,1)")           # another connection writes meanwhile
        assert snap.conn.execute("SELECT COUNT(*) FROM securities").fetchone()[0] == before
        with pytest.raises(sqlite3.OperationalError):
            snap.conn.execute("INSERT INTO securities VALUES ('EGS7','S7.CA','n','EGP','{}','m',NULL,1)")
        copy = snap.path
    assert not copy.exists()                                                                              # the temporary copy is removed
    with B.snapshot(col.root) as snap2:
        assert snap2.conn.execute("SELECT COUNT(*) FROM securities").fetchone()[0] == before + 1
    w.close()


def test_a_concurrent_writer_in_wal_mode_is_neither_blocked_nor_imported_while_uncommitted(tmp_path):
    root = tmp_path / "wal_collector"
    c = Col(root, wal=True)
    c.security("EGS000000001", "AAA.CA")
    c.yahoo("EGS000000001", "AAA.CA", minute=1)
    writer = c.db
    writer.execute("BEGIN IMMEDIATE")                                                  # the collector is mid-write
    c.yahoo("EGS000000001", "AAA.CA", minute=2, payload=chart(base=50), period2=2)    # uncommitted: must not be imported
    dest = tmp_path / "home"
    out = B.import_collector(root, dest, now=NOW)
    assert out["totals"]["observations"] == 1 and len(obs_by_call(dest)) == 1
    writer.execute("COMMIT")                                                           # the importer took no lock: the writer commits
    out2 = B.import_collector(root, dest, now=NOW + timedelta(hours=1))
    assert out2["totals"]["observations"] == 2 and out2["new"]["CollectorObservation"] == 1
    c.close()


def test_collector_inputs_are_byte_identical_before_and_after_even_when_the_files_are_read_only(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.yahoo("EGS000000002", "BBB.CA", minute=2, quality="QUARANTINED", payload=chart(base=3))
    cap = col.root / "data" / "captures" / "1"
    cap.mkdir()
    (cap / "rows.csv").write_text("date,close\n", encoding="utf-8")
    col.close()
    files = [p for p in col.root.rglob("*") if p.is_file()]
    for p in files:
        os.chmod(p, stat.S_IREAD)
    try:
        before = tree(col.root)
        dest = tmp_path / "home"
        out = B.import_collector(col.root, dest, now=NOW)
        out2 = B.import_collector(col.root, dest, now=NOW + timedelta(days=1))
        assert tree(col.root) == before and out["inputs_unchanged"] and out2["inputs_unchanged"]
    finally:
        for p in files:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
    ev = json.loads(next((dest / "evidence").glob("*.json")).read_text(encoding="utf-8"))
    assert ev["comparison"]["unchanged"] is True and ev["before"]["manifest"]["sha256"] == ev["after"]["manifest"]["sha256"] == before["data/manifest.sqlite"]
    fp = ev["before"]
    assert set(fp["raw"]) == {k for k in before if k.startswith("data/raw/")} and set(fp["captures"]) == {"data/captures/1/rows.csv"}
    assert all(fp["raw"][k]["sha256"] == before[k] for k in fp["raw"])
    inputs = B.status(dest)["inputs"]
    assert inputs["before"]["manifest_sha256"] == inputs["after"]["manifest_sha256"] and inputs["comparison"]["unchanged"]


def test_an_unrecognised_or_missing_capture_state_never_meets_the_close_only_preconditions(col, tmp_path):
    """Only the collector's accepted state counts; an unknown state is a blocker, not a pass (review of 7 Oct, LOW)."""
    col.yahoo("EGS000000001", "AAA.CA", minute=1, quality="PARTIAL_UNKNOWN", payload=chart(base=7))
    col.yahoo("EGS000000002", "BBB.CA", minute=2, payload=chart(base=8), capture=False)
    out = run(col, tmp_path / "home")
    close = out["eligibility"]["close_only_descriptive"]
    assert close["bridge_checkable_preconditions_met"] == 0
    assert close["blocked_by"].get("CAPTURE_STATE_PARTIAL_UNKNOWN") == 1 and close["blocked_by"].get("CAPTURE_STATE_NONE") == 1


def test_an_idle_wal_collector_gets_no_new_files_and_its_inputs_stay_unchanged(tmp_path):
    """Reading an idle WAL-mode manifest (no -wal/-shm on disk) must not create them beside it (review of 7 Oct, M2)."""
    c = Col(tmp_path / "collector", wal=True)
    c.security("EGS000000001", "AAA.CA")
    c.yahoo("EGS000000001", "AAA.CA", minute=1)
    c.close()                                   # a clean close checkpoints and removes -wal/-shm
    before = sorted(p.relative_to(c.root).as_posix() for p in c.root.rglob("*") if p.is_file())
    assert not any(x.endswith(("-wal", "-shm")) for x in before)
    out = B.import_collector(c.root, tmp_path / "home", now=NOW)
    after = sorted(p.relative_to(c.root).as_posix() for p in c.root.rglob("*") if p.is_file())
    assert after == before and out["inputs_unchanged"]


def test_a_change_in_the_inputs_during_an_import_is_reported_not_hidden(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.db.commit()
    before = B.fingerprint_inputs(col.root)
    h = col.blob(b"a new payload arrives")
    after = B.fingerprint_inputs(col.root)
    cmp = B.compare_fingerprints(before, after)
    assert cmp["unchanged"] is False and any(h in a for a in cmp["added"])


# ------------------------------------------------------------------------------------------------ destination guard
def test_a_report_or_ledger_home_or_a_package_folder_is_refused_before_anything_is_written(col, tmp_path):
    from egxlab.pipeline import DailyReport

    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.db.commit()
    rep = tmp_path / "report_home"
    s = Store.open(rep / "egxlab.sqlite")
    with s.tx():
        s.put(DailyReport(report_id="rep_x", run_id="run_x", as_of_session="2026-01-05", issued_at=datetime(2026, 1, 5, tzinfo=UTC), mode="real",
                          origin=C.Origin.REAL, body={}, numeric_hash="h"), id_field="report_id")
    s.close()
    led = tmp_path / "ledger_home"
    s = Store.open(led / "any.sqlite")
    with s.tx():
        s.conn.execute("INSERT INTO ledger_events(event_id,lane,account_id,event_type,event_date,origin,payload,payload_hash,prev_hash,chain_hash,recorded_at)"
                       " VALUES ('e1','PAPER','a','CASH_DEPOSIT','2026-01-01','REAL','{}','h','p','c','2026-01-01T00:00:00+00:00')")
    s.close()
    junk = tmp_path / "junk_home"
    junk.mkdir()
    (junk / "mystery.sqlite").write_bytes(b"not a database")
    snap = {p: tree(p) for p in (rep, led, junk)}
    for d, why in ((rep, "DailyReport"), (led, "ledger"), (junk, "unreadable")):
        with pytest.raises(B.DestinationRefused, match=why):
            B.import_collector(col.root, d, now=NOW)
    assert {p: tree(p) for p in (rep, led, junk)} == snap and not (rep / B.DB_NAME).exists()          # nothing was written there
    with pytest.raises(B.DestinationRefused, match="inside"):
        B.import_collector(col.root, col.root / "data" / "bridge_home", now=NOW)
    with pytest.raises(B.DestinationRefused, match="contains"):
        B.import_collector(col.root, tmp_path, now=NOW)
    protected = tmp_path / "expansion_like"
    (protected / "verification").mkdir(parents=True)
    (protected / "verification" / "derivation_index.json").write_text("{}", encoding="utf-8")
    with pytest.raises(B.DestinationRefused, match="expansion"):
        B.import_collector(col.root, protected / "home", now=NOW)
    with pytest.raises(B.DestinationRefused, match="inside"):
        B.import_collector(col.root, tmp_path / "elsewhere" / "sub", now=NOW, protected_roots=[tmp_path / "elsewhere"])
    assert not (protected / "home").exists() and not (tmp_path / "elsewhere").exists()
    # a separate new home, and a re-import into the same bridge home, are accepted
    B.import_collector(col.root, tmp_path / "ok_home", now=NOW)
    B.import_collector(col.root, tmp_path / "ok_home", now=NOW + timedelta(days=1))


def test_a_home_built_from_a_different_collector_is_refused(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    dest = tmp_path / "home"
    run(col, dest)
    other = Col(tmp_path / "other_collector")
    other.security("EGS000000009", "ZZZ.CA")
    other.yahoo("EGS000000009", "ZZZ.CA", minute=77)
    other.close()
    before = tree(dest)
    with pytest.raises(B.DestinationRefused, match="different collector"):
        B.import_collector(other.root, dest, now=NOW)
    assert tree(dest) == before


def test_a_collector_with_a_foreign_schema_is_refused_without_writing(tmp_path):
    root = tmp_path / "bad"
    (root / "data").mkdir(parents=True)
    db = sqlite3.connect(root / "data" / "manifest.sqlite")
    db.execute("CREATE TABLE provider_calls(id INTEGER PRIMARY KEY)")
    db.commit()
    db.close()
    with pytest.raises(B.CollectorSchemaError, match="lacks"):
        B.import_collector(root, tmp_path / "home", now=NOW)
    assert not (tmp_path / "home" / B.DB_NAME).exists()


# ------------------------------------------------------------------------------------------------ status, CLI, parser copy
def test_status_is_read_only_and_matches_the_status_file(col, tmp_path):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.yahoo("EGS000000002", "BBB.CA", minute=2, payload=NOT_FOUND, http=404, quality=None)
    dest = tmp_path / "home"
    out = run(col, dest)
    before = tree(dest)
    names = sorted(p.name for p in dest.iterdir())
    st = B.status(dest)
    assert tree(dest) == before and sorted(p.name for p in dest.iterdir()) == names
    on_disk = json.loads((dest / B.STATUS_NAME).read_text(encoding="utf-8"))
    assert st["counts"] == on_disk["counts"] == out["status"]["counts"]
    assert st["counts"]["observations"] == 2 and st["counts"]["derivations_parsed"] == 1 and st["counts"]["derivations_parse_failed"] == 1
    assert st["per_source"]["yahoo"]["observations"] == 2 and st["per_source"]["yahoo"]["blobs"] == 2
    assert st["not_established"] == ["historical availability", "adjustment correctness", "complete EGX coverage", "backtest admission",
                                     "recommendation admission"]
    assert st["inputs"]["before"]["aggregate_sha256"] == st["inputs"]["after"]["aggregate_sha256"]
    assert on_disk["runs"]["last"]["imported_at_utc"] == NOW.isoformat()
    ghost = tmp_path / "never_imported"
    assert B.status(ghost)["state"] == "NO_BRIDGE_HOME" and not ghost.exists()


def test_the_command_line_entry_points(col, tmp_path, capsys):
    col.yahoo("EGS000000001", "AAA.CA", minute=1)
    col.db.commit()
    dest = tmp_path / "home"
    assert B.main(["import", "--collector-root", str(col.root), "--dest", str(dest), "--now", NOW.isoformat()]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["new"]["CollectorObservation"] == 1 and printed["inputs_unchanged"] is True
    assert B.main(["status", "--dest", str(dest)]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["observations"] == 1
    assert B.main(["import", "--collector-root", str(col.root), "--dest", str(col.root / "data" / "h")]) == 2
    assert "REFUSED" in capsys.readouterr().err


def test_the_parser_copy_is_labelled_and_free_of_network_code():
    src = Path(XP.__file__).read_text(encoding="utf-8")
    for name, o in PARSER_ORIGINS_AS_COPIED.items():
        assert o["path"] in src.replace("\\\\", "\\") and o["sha256_at_copy"] in src and all(f.split(" / ")[0] in src for f in o["functions"])
    tree_ = ast.parse(src)
    imported = {a.name.split(".")[0] for n in ast.walk(tree_) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree_) if isinstance(n, ast.ImportFrom) and n.module}
    assert not imported & {"socket", "requests", "urllib", "http", "httpx", "ssl", "sqlite3", "subprocess"}


@pytest.mark.live_data
def test_live_the_parser_copy_is_verbatim_when_the_original_is_unchanged_since_the_copy():
    """Reads the expansion package's original parser files (read only). Verbatim means every copied function or class has the
    original's exact source; the comparison is made only when the original still hashes to ``sha256_at_copy``."""
    src = Path(XP.__file__).read_text(encoding="utf-8")
    tree_ = ast.parse(src)
    for fname, o in LIVE_PARSER_ORIGINS.items():
        orig = Path(o["path"])
        assert orig.is_file(), f"the original of {fname} is not at {orig}"
        if sha(orig.read_bytes()) != o["sha256_at_copy"]:
            continue
        otree = ast.parse(orig.read_text(encoding="utf-8"))
        want = {n.name: ast.get_source_segment(orig.read_text(encoding="utf-8"), n) for n in ast.walk(otree)
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in {f.split(" / ")[0] for f in o["functions"]}}
        got = {n.name: ast.get_source_segment(src, n) for n in ast.walk(tree_) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        assert want and all(got[k] == v for k, v in want.items())


def test_the_bridge_reads_no_file_outside_the_synthetic_origins(tmp_path):
    """The default suite's isolation: the origin table the bridge consults points only at the stand-ins under tmp."""
    for name, o in XP.COPY_ORIGINS.items():
        assert Path(o["path"]).is_file() and Path(o["path"]).resolve().is_relative_to(tmp_path.parent.resolve()), (name, o["path"])
        assert o["sha256_at_copy"] == PARSER_ORIGINS_AS_COPIED[name]["sha256_at_copy"]      # hashes and functions are unchanged


def _fixture_ddl_sql() -> dict[str, str]:
    mine = sqlite3.connect(":memory:")
    for d in DDL:
        mine.execute(d)
    return {r[0]: " ".join(r[1].split()) for r in mine.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL")}


def test_the_fixture_schema_is_the_pinned_one():
    """The fixture's CREATE statements are the collector's own, copied. Pinning their hash stops a fixture edit from drifting
    away from the real schema unnoticed; the live check below compares the real manifest itself."""
    assert sha(json.dumps(_fixture_ddl_sql(), sort_keys=True).encode("utf-8")) == DDL_SHA256


@pytest.mark.live_data
def test_live_the_fixture_schema_matches_the_real_collector():
    """Reads the real manifest through the bridge's read-only snapshot (``LIVE_COLLECTOR_ROOT``)."""
    with B.snapshot(LIVE_COLLECTOR_ROOT) as snap:
        real_sql = {r[0]: " ".join(r[1].split()) for r in snap.conn.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL")}
    assert _fixture_ddl_sql() == real_sql


def test_the_socket_guard_really_blocks_outside_connections():
    with pytest.raises(AssertionError, match="network access attempted"):
        socket.socket().connect(("203.0.113.9", 80))
    with pytest.raises(AssertionError, match="name resolution attempted"):
        socket.getaddrinfo("example.invalid", 80)
