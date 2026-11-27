"""Append-only public notice metadata for the descriptive market view.

The source and effective dates are separate from the check time. These
observations do not change the trading calendar or trading rules.
"""
from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Publisher = Literal["EGX", "FRA"]
State = Literal["READ", "PARTIAL", "REFUSED", "FAILED"]
SOURCES = {
    "EGX": ("https://beta.egx.com.eg/en/media-center", {"egx.com.eg", "www.egx.com.eg", "beta.egx.com.eg"}),
    "FRA": ("https://fra.gov.eg/en/", {"fra.gov.eg", "www.fra.gov.eg"}),
}
STORE = "official_notices"
MAX_BATCH_BYTES = 256_000
STALE_AFTER = timedelta(days=2)
CAIRO = ZoneInfo("Africa/Cairo")


def _validate_zone(value: datetime, zone: ZoneInfo | timezone) -> datetime:
    try:
        return value.astimezone(zone)
    except OverflowError as exc:
        raise ValueError("notice timestamp is outside the supported calendar range") from exc


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Notice(EvidenceModel):
    notice_id: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$")
    kind: Literal["CLOSURE", "REOPENING", "MARKET_HALT", "SUSPENSION", "RESUMPTION", "HOURS_CHANGE", "RULE_CHANGE"]
    title: str = Field(min_length=1, max_length=240)
    source_url: str = Field(max_length=2048)
    isin: str | None = Field(default=None, pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    published_on: date | None = None
    effective_on: date | None = None
    effective_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    replaces: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$", max_length=100)

    @model_validator(mode="after")
    def validate_scope_and_times(self) -> Notice:
        if self.kind in {"SUSPENSION", "RESUMPTION"} and not self.isin:
            raise ValueError("a security suspension or resumption requires an ISIN")
        if self.kind in {"CLOSURE", "REOPENING", "MARKET_HALT", "HOURS_CHANGE"} and self.isin:
            raise ValueError("this notice kind applies to the market")
        if self.ends_at is not None and (self.effective_at is None or self.ends_at <= self.effective_at):
            raise ValueError("an end time requires an earlier start time")
        if self.effective_at is not None:
            cairo_day = _validate_zone(self.effective_at, CAIRO).date()
            if self.effective_on is not None and cairo_day != self.effective_on:
                raise ValueError("effective date and Cairo start time disagree")
        if self.ends_at is not None:
            _validate_zone(self.ends_at, CAIRO)
        if self.replaces == self.notice_id:
            raise ValueError("a cross-ID replacement must name another notice ID")
        return self


class NoticeCheck(EvidenceModel):
    publisher: Publisher
    checked_at: AwareDatetime
    state: State
    detail: str = Field(min_length=1, max_length=500)
    notices: list[Notice] = Field(default_factory=list, max_length=200)

    @field_validator("checked_at")
    @classmethod
    def normalize_check(cls, value: datetime) -> datetime:
        return _validate_zone(value, timezone.utc)

    @model_validator(mode="after")
    def validate_evidence(self) -> NoticeCheck:
        if self.state in {"FAILED", "REFUSED"} and self.notices:
            raise ValueError("a refused or failed check cannot carry new notices")
        ids = {n.notice_id for n in self.notices}
        if len(ids) != len(self.notices):
            raise ValueError("the check contains duplicate notice IDs")
        hosts = SOURCES[self.publisher][1]
        for notice in self.notices:
            url = urlsplit(notice.source_url)
            if (
                url.scheme != "https" or url.hostname not in hosts or not url.path or url.path == "/"
                or url.username is not None or url.password is not None or url.port not in (None, 443)
                or any(ch.isspace() for ch in notice.source_url) or "\\" in notice.source_url
            ):
                raise ValueError("notice URLs must link to a page on the declared official source")
        self.notices.sort(key=lambda notice: notice.notice_id)
        return self


class StoredCheck(EvidenceModel):
    check: NoticeCheck
    retained_at: AwareDatetime
    receipt_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("retained_at")
    @classmethod
    def normalize_retention(cls, value: datetime) -> datetime:
        return _validate_zone(value, timezone.utc)

    @model_validator(mode="after")
    def verify_retention(self) -> StoredCheck:
        if self.retained_at < self.check.checked_at:
            raise ValueError("retention cannot precede the source check")
        if self.receipt_sha256 != _receipt_hash(self.check, self.retained_at):
            raise ValueError("retention receipt checksum does not match")
        return self


class DisplayNotice(Notice):
    publisher: Publisher
    checked_at: AwareDatetime
    recorded_at: AwareDatetime
    revision: int


class SourceStatus(EvidenceModel):
    publisher: Publisher
    index_url: str
    state: State | Literal["MISSING", "STALE"]
    checked_at: AwareDatetime | None = None
    last_notice_check: AwareDatetime | None = None
    detail: str


class NoticeFeed(EvidenceModel):
    sources: list[SourceStatus] = Field(default_factory=list)
    notices: list[DisplayNotice] = Field(default_factory=list)
    unreadable_batches: int = 0
    conflicting_notices: int = 0


def _read_payload(path: Path) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(MAX_BATCH_BYTES + 1)
    if len(data) > MAX_BATCH_BYTES:
        raise ValueError("notice input exceeds the batch byte limit")
    return data


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _check_hash(check: NoticeCheck) -> str:
    return sha256(check.model_dump_json().encode("utf-8")).hexdigest()


def _receipt_hash(check: NoticeCheck, retained_at: datetime) -> str:
    encoded = f"{_check_hash(check)}\n{_validate_zone(retained_at, timezone.utc).isoformat()}".encode("ascii")
    return sha256(encoded).hexdigest()


def publish_check(market_home: Path, path: Path) -> Path:
    check = NoticeCheck.model_validate_json(_read_payload(path))
    retained_at = utcnow()
    stored = StoredCheck(check=check, retained_at=retained_at, receipt_sha256=_receipt_hash(check, retained_at))
    content = stored.model_dump_json().encode("utf-8")
    if len(content) > MAX_BATCH_BYTES:
        raise ValueError("normalized notice batch exceeds the byte limit")
    directory = market_home / STORE
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{_check_hash(check)}.json"
    with NamedTemporaryFile(dir=directory, prefix=".pending-", suffix=".tmp", delete=False) as handle:
        pending = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            # Publish atomically without replacing a previously retained receipt.
            try:
                os.link(pending, target)
            except FileExistsError:
                prior = StoredCheck.model_validate_json(_read_payload(target))
                if _check_hash(prior.check) != target.stem:
                    raise ValueError("conflicting retained notice evidence")
        finally:
            pending.unlink(missing_ok=True)
    return target


def read_feed(market_home: Path | None, *, isin: str | None = None, now: datetime | None = None) -> NoticeFeed:
    clock = now or utcnow()
    result = NoticeFeed()
    checks: dict[str, list[StoredCheck]] = {publisher: [] for publisher in SOURCES}
    if market_home is not None:
        directory = market_home / STORE
        try:
            paths = tuple(directory.glob("*.json"))
        except OSError:
            paths = ()
            result.unreadable_batches += 1
        for path in paths:
            try:
                data = _read_payload(path)
                stored = StoredCheck.model_validate_json(data)
                if path.stem != _check_hash(stored.check):
                    raise ValueError("notice batch hash is invalid")
            except (OSError, ValidationError, ValueError):
                result.unreadable_batches += 1
            else:
                if stored.retained_at <= clock:
                    checks[stored.check.publisher].append(stored)

    for publisher, (index_url, _) in SOURCES.items():
        receipts = checks[publisher]
        entries = sorted((item.check for item in receipts), key=lambda x: x.checked_at)
        if not entries:
            result.sources.append(SourceStatus(publisher=publisher, index_url=index_url, state="MISSING",
                                               detail="No retained source check"))
            continue
        latest = entries[-1]
        checked = max((n.checked_at for n in entries if n.state in {"READ", "PARTIAL"}), default=None)
        state = "STALE" if latest.state in {"READ", "PARTIAL"} and clock - latest.checked_at > STALE_AFTER else latest.state
        # Two conflicting states at one observation instant cannot claim a clean source check.
        same_time = [entry for entry in entries if entry.checked_at == latest.checked_at]
        disagrees = len(same_time) > 1
        result.sources.append(SourceStatus(
            publisher=publisher, index_url=index_url, state="PARTIAL" if disagrees else state,
            checked_at=latest.checked_at, last_notice_check=checked,
            detail="Conflicting results for the latest source check" if disagrees else latest.detail,
        ))
        latest_notices, conflicts = _current_notices(publisher, receipts)
        result.conflicting_notices += conflicts
        result.notices.extend(n for n in latest_notices if isin is None or n.isin == isin)
    result.notices.sort(key=lambda n: (n.recorded_at, n.publisher, n.notice_id), reverse=True)
    return result


def _current_notices(publisher: Publisher, receipts: list[StoredCheck]) -> tuple[list[DisplayNotice], int]:
    groups: dict[str, dict[datetime, dict[str, datetime]]] = {}
    for receipt in receipts:
        for notice in receipt.check.notices:
            observed = groups.setdefault(notice.notice_id, {}).setdefault(receipt.check.checked_at, {})
            content = notice.model_dump_json()
            observed[content] = min(observed.get(content, receipt.retained_at), receipt.retained_at)
    current: dict[str, DisplayNotice] = {}
    link_starts: dict[str, datetime] = {}
    conflicts = 0
    for key, sightings in groups.items():
        latest = max(sightings)
        if len(sightings[latest]) > 1:
            conflicts += 1
            continue
        history = []
        for observed, contents in sorted(sightings.items()):
            if len(contents) == 1:
                (content, retained), = contents.items()
                if not history or history[-1][1] != content:
                    history.append((observed, content, retained))
        checked, final, recorded = history[-1]
        final_notice = Notice.model_validate_json(final)
        if final_notice.replaces is not None:
            for observed, contents in reversed(sorted(sightings.items())):
                if len(contents) != 1 or Notice.model_validate_json(next(iter(contents))).replaces != final_notice.replaces:
                    break
                link_starts[key] = observed
        current[key] = DisplayNotice(
            **final_notice.model_dump(),
            publisher=publisher, checked_at=checked, recorded_at=recorded, revision=len(history),
        )
    links: dict[str, str] = {}
    for notice in current.values():
        target = notice.replaces
        if target is None:
            continue
        if target not in groups or min(groups[target]) >= link_starts[notice.notice_id]:
            conflicts += 1
        else:
            links[notice.notice_id] = target

    replaced = set()
    for key, target in links.items():
        seen = {key}
        cursor = target
        while cursor in links and cursor not in seen:
            seen.add(cursor)
            cursor = links[cursor]
        if cursor in seen:
            conflicts += 1
        else:
            replaced.add(target)
    return [notice for key, notice in current.items() if key not in replaced], conflicts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market-home", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record", help="Validate and publish a retained official metadata check.")
    record.add_argument("bundle", type=Path)
    commands.add_parser("status", help="Show retained status and notices.")
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            print(publish_check(args.market_home, args.bundle))
        else:
            print(read_feed(args.market_home).model_dump_json(indent=2))
    except (OSError, ValidationError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
