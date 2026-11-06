"""Backup and restore for the byte store the capture slice created.

Three properties are the point of this slice, and each has a test that fails without it:

1. a row that points at bytes is worthless unless the bytes ride along — the snapshot copies the
   content-addressed originals, not only the database, so a restored home can still open the document;
2. restore is verified, not assumed — a tampered byte stops the restore, and a database without its
   library directory is reported as a missing original rather than quietly producing empty documents;
3. the existing facility stays the facility — one directory name in ``COPY_DIRS``, no second backup path,
   and reports and registry still ride along unchanged.

Synthetic bytes in temporary homes. No network, no model calls, no production store.
"""
from __future__ import annotations

import os
import shutil
import stat
from datetime import datetime, timedelta, timezone

import pytest

from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.newsdoc import capture as cap
from egxlab.newsdoc.records import FetchAttempt
from egxlab.ops import backup
from tests.newsdelivery import chain_claim

CAIRO = timezone(timedelta(hours=2))
T0 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
URL = "https://example.invalid/bulletin/1"

PAGE_A = b"<html><body><h1>Q1 results</h1><p>Net profit was EGP 1,234 million.</p></body></html>"
PAGE_B = b"<html><body><h1>Q1 results (corrected)</h1><p>Net profit was EGP 1,254 million.</p></body></html>"
WAF_200 = (b"<html><head><title>Request Rejected</title></head><body>The requested URL was rejected by the web"
           b" application firewall. Please contact your administrator and quote the following support ID:"
           b" <b>987654321</b></body></html>")


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


def _capture(st, s, body, *, key="egx-bulletin-1", url=URL, status=200, at=T0, claim=True, **kw):
    """Deliver one page the way a fetcher that has read the chain does (see ``tests/newsdelivery.py``)."""
    kw.setdefault("retention_basis", "synthetic test material")
    kw.setdefault("granted_by", "synthetic test harness")
    if claim and "expected_predecessor" not in kw:
        kw["expected_predecessor"] = chain_claim(s, source_id="fixture:egx-beta", url=url,
                                                 requested_at=at, body=body, doc_key=key)
    return cap.capture(s, st, source_id="fixture:egx-beta", url=url, body=body, requested_at=at,
                       responded_at=at + timedelta(seconds=2), run_id="run-1", status=status,
                       headers={"content-type": "text/html"}, doc_key=key, **kw)


def _snapshot(st, tmp_path, *, label="bk"):
    return backup.snapshot(st.home, st.db_path.name, tmp_path / "backups", label=label)


def _restore(b, tmp_path, *, name="restored"):
    """Restore into a fresh directory and hand back a settings/store pair rooted there."""
    target = tmp_path / name
    backup.restore(b.path, target)
    st = load_settings(None, home=target)
    return st, Store.open(st.db_path)


def _bytes_path(settings, sha, ext):
    return L.original_path(settings, sha, ext)


# ------------------------------------------------------------------ the bytes ride with the rows
def test_a_snapshot_carries_the_originals_that_the_library_rows_point_at(home, tmp_path):
    st, s = home
    res = _capture(st, s, PAGE_A)
    assert res.version is not None and res.version.original_sha256

    b = _snapshot(st, tmp_path)
    rel = _bytes_path(st, res.version.original_sha256, res.version.extension).relative_to(st.home).as_posix()
    assert rel.startswith(f"library/{st.mode}/originals/")
    assert (b.path / rel).read_bytes() == PAGE_A, "the file in the backup must be the bytes we held"
    assert b.manifest["files"][rel] == res.version.original_sha256, "and it must be hashed into the manifest"


def test_a_blocked_page_keeps_its_bytes_in_the_backup_even_though_it_is_not_a_document(home, tmp_path):
    """An attempt-only row is evidence too: nothing here is covered by a LibraryVersion."""
    st, s = home
    res = _capture(st, s, WAF_200)
    assert res.version is None and res.attempt.raw_relpath
    assert s.query(L.LibraryVersion) == []

    b = _snapshot(st, tmp_path)
    rel = res.attempt.raw_relpath
    assert rel in b.manifest["files"] and (b.path / rel).read_bytes() == WAF_200

    st2, s2 = _restore(b, tmp_path)
    try:
        rows = s2.query(type(res.attempt))
        assert len(rows) == 1 and rows[0].content_sha == res.attempt.content_sha
        assert (st2.home / rel).read_bytes() == WAF_200
    finally:
        s2.close()


def test_the_version_history_of_a_corrected_document_survives_the_round_trip(home, tmp_path):
    st, s = home
    first = _capture(st, s, PAGE_A)
    second = _capture(st, s, PAGE_B, revision_reason="the source published a corrected page")
    assert first.version.version == 1 and second.version.version == 2

    b = _snapshot(st, tmp_path)
    st2, s2 = _restore(b, tmp_path)
    try:
        vs = L.versions(s2, "egx-bulletin-1")
        assert [v.version for v in vs] == [1, 2]
        assert {_bytes_path(st2, v.original_sha256, v.extension).read_bytes() for v in vs} == {PAGE_A, PAGE_B}
        assert L.verify(s2, st2) == []
    finally:
        s2.close()


def test_restore_into_an_empty_home_reopens_the_document_it_copied(home, tmp_path):
    st, s = home
    res = _capture(st, s, PAGE_A)
    b = _snapshot(st, tmp_path)

    st2, s2 = _restore(b, tmp_path)
    try:
        assert b.manifest["integrity_check"] == "ok"
        assert L.verify(s2, st2) == []
        row = L.catalogue(s2, st2)[0]
        assert row["doc_key"] == "egx-bulletin-1" and row["original_present"] and row["original_intact"]
        kept = _bytes_path(st2, res.version.original_sha256, res.version.extension)
        assert kept.read_bytes() == PAGE_A
        assert not os.access(kept, os.W_OK), "the read-only bit on an original is part of what gets restored"
    finally:
        s2.close()


def test_the_same_bytes_captured_twice_appear_once_in_the_backup(home, tmp_path):
    st, s = home
    first = _capture(st, s, PAGE_A)
    again = _capture(st, s, PAGE_A, at=T0 + timedelta(hours=3))
    assert again.version.version_id == first.version.version_id, "one document, two looks"
    assert len(list((st.home / "library" / st.mode / "originals").iterdir())) == 1

    b = _snapshot(st, tmp_path)
    library_files = [k for k in b.manifest["files"] if k.startswith("library/")]
    assert len(library_files) == 1, "content-addressed storage means one file, however many rows cite it"
    st2, s2 = _restore(b, tmp_path)
    try:
        assert len(s2.query(L.LibraryVersion)) == 1 and len(s2.query(FetchAttempt)) == 2
        assert L.verify(s2, st2) == []
    finally:
        s2.close()


# --------------------------------------------------------------------- verification is not decoration
def test_a_tampered_byte_in_the_backup_stops_the_restore(home, tmp_path):
    st, s = home
    _capture(st, s, PAGE_A)
    b = _snapshot(st, tmp_path)
    rel = next(k for k in b.manifest["files"] if k.startswith("library/"))
    tampered = b.path / rel
    os.chmod(tampered, stat.S_IWRITE | stat.S_IREAD)         # the copy keeps the original's read-only bit
    tampered.write_bytes(b"<html><body>Net profit was EGP 9,999 million.</body></html>")

    problems = backup.verify(b.path)
    assert any("hash mismatch" in p for p in problems), problems
    with pytest.raises(RuntimeError, match="failed verification"):
        backup.restore(b.path, tmp_path / "never")


def test_a_database_without_its_library_directory_reports_a_missing_original(home, tmp_path):
    """The gap this slice exists to close, pinned from the other side: the coherent db alone is not enough."""
    st, s = home
    _capture(st, s, PAGE_A)
    assert L.verify(s, st) == []

    b = _snapshot(st, tmp_path)
    target = tmp_path / "dbonly"
    target.mkdir()
    shutil.copy2(b.path / st.db_path.name, target / st.db_path.name)   # the rows, none of the bytes
    st2 = load_settings(None, home=target)
    s2 = Store.open(st2.db_path)
    try:
        assert len(s2.query(L.LibraryVersion)) == 1, "the snapshot's database did carry the row"
        problems = L.verify(s2, st2)
        assert len(problems) == 1 and "is missing" in problems[0], problems
    finally:
        s2.close()


def test_the_snapshot_database_holds_every_row_the_live_home_holds(home, tmp_path):
    """The db is copied with the SQLite online-backup API, not with a file copy of a live WAL database.

    A plain copy of the main file was tried first here and came back without the just-written row (it was
    still in ``-wal``), which is exactly the failure the backup API exists to avoid; this pins the property
    the file copy broke.
    """
    st, s = home
    _capture(st, s, PAGE_A)
    _capture(st, s, PAGE_B, revision_reason="the source published a corrected page")
    b = _snapshot(st, tmp_path)
    live = Store.open(b.path / st.db_path.name)
    try:
        assert len(live.query(L.LibraryVersion)) == len(s.query(L.LibraryVersion)) == 2
        assert len(live.query(FetchAttempt)) == len(s.query(FetchAttempt))
    finally:
        live.close()


def test_a_missing_byte_in_the_backup_is_reported_not_skipped(home, tmp_path):
    st, s = home
    _capture(st, s, PAGE_A)
    b = _snapshot(st, tmp_path)
    rel = next(k for k in b.manifest["files"] if k.startswith("library/"))
    gone = b.path / rel
    os.chmod(gone, stat.S_IWRITE | stat.S_IREAD)
    gone.unlink()

    problems = backup.verify(b.path)
    assert any(f"missing {rel}" == p for p in problems), problems
    with pytest.raises(RuntimeError, match="failed verification"):
        backup.restore(b.path, tmp_path / "never")


def test_restore_still_refuses_a_target_that_is_not_empty(home, tmp_path):
    st, s = home
    _capture(st, s, PAGE_A)
    b = _snapshot(st, tmp_path)
    st2, s2 = _restore(b, tmp_path)
    s2.close()
    with pytest.raises(RuntimeError, match="not empty"):
        backup.restore(b.path, tmp_path / "restored")


# ----------------------------------------------------------------- the shared facility is unchanged
def test_reports_and_registry_still_ride_along_after_the_library_joins(home, tmp_path):
    st, s = home
    _capture(st, s, PAGE_A)
    (st.home / "reports" / st.mode).mkdir(parents=True, exist_ok=True)
    (st.home / "reports" / st.mode / "note.md").write_text("report", encoding="utf-8")
    (st.home / "registry").mkdir(parents=True, exist_ok=True)
    (st.home / "registry" / "source.json").write_text("{}", encoding="utf-8")

    b = _snapshot(st, tmp_path)
    assert backup.verify(b.path) == []
    copied = {k.split("/")[0] for k in b.manifest["files"]}
    assert {"library", "reports", "registry"} <= copied
    assert "demo.sqlite" in b.manifest["files"] or st.db_path.name in b.manifest["files"]


def test_a_home_with_no_library_directory_backs_up_without_complaint(tmp_path):
    st = load_settings(None, home=tmp_path / "source")
    Store.open(st.db_path).close()
    b = backup.snapshot(st.home, st.db_path.name, tmp_path / "backups")
    assert backup.verify(b.path) == []
    assert list(b.manifest["files"]) == [st.db_path.name], "no phantom library entries for a home that has none"


def test_the_byte_store_is_covered_and_the_remaining_gap_is_named():
    """Pinned so the next reader knows what this slice fixed and what it deliberately did not."""
    assert "library" in backup.COPY_DIRS
    assert "parquet" not in backup.COPY_DIRS, "market-data columns are out of scope for the news slice"
