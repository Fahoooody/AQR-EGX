"""Optional ``holidays.EG`` civil-holiday candidate adapter.

Generates unverified Egyptian civil-holiday candidates when the ``holidays`` package is
installed and degrades cleanly to ``NOT_INSTALLED`` otherwise. Never modifies ``EgxCalendar``
or asserts an official exchange closure without a dated EGX notice.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import importlib
import importlib.util
from typing import Literal


@dataclass(frozen=True)
class HolidayCandidate:
    day: date
    name: str
    status: Literal["CANDIDATE_CIVIL_HOLIDAY"] = "CANDIDATE_CIVIL_HOLIDAY"
    calendar_verified: Literal[False] = False


@dataclass(frozen=True)
class HolidayCandidateResult:
    year: int
    engine_status: str
    engine_version: str | None
    candidates: tuple[HolidayCandidate, ...]
    calendar_verified: Literal[False] = False


def get_egypt_holiday_candidates(year: int) -> HolidayCandidateResult:
    """Return unverified Egyptian civil-holiday candidates for ``year`` if ``holidays`` is installed."""
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError(f"year must be an integer between 1 and 9999, got {year!r}")
    if importlib.util.find_spec("holidays") is None:
        return HolidayCandidateResult(
            year=year,
            engine_status="NOT_INSTALLED",
            engine_version=None,
            candidates=(),
        )
    mod = importlib.import_module("holidays")
    cal = mod.country_holidays("EG", years=year)
    items = tuple(
        HolidayCandidate(day=d, name=str(name))
        for d, name in sorted(cal.items(), key=lambda pair: pair[0])
    )
    return HolidayCandidateResult(
        year=year,
        engine_status="OK",
        engine_version=str(getattr(mod, "__version__", "unknown")),
        candidates=items,
    )


__all__ = [
    "HolidayCandidate",
    "HolidayCandidateResult",
    "get_egypt_holiday_candidates",
]
