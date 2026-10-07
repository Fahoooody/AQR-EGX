"""Saved interface layouts (preferences only, never financial records).

Stored per home and mode in ``<home>/ui/layouts-<mode>.json`` with an atomic replace. Names are short slugs, each layout
is a bounded JSON object, and the number of layouts is capped, so a request cannot grow the file without limit or choose
a path."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_BYTES = 64_000
MAX_LAYOUTS = 20
_lock = threading.Lock()


class LayoutError(ValueError):
    pass


def _path(home: Path, mode: str) -> Path:
    return Path(home) / "ui" / f"layouts-{mode}.json"


def _read(p: Path) -> dict[str, Any]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get(home: Path, mode: str, name: str) -> dict[str, Any] | None:
    if not NAME.fullmatch(name):
        raise LayoutError("layout names are 1-40 lower-case letters, digits or hyphens")
    return _read(_path(home, mode)).get(name)


def put(home: Path, mode: str, name: str, layout: dict[str, Any]) -> dict[str, Any]:
    if not NAME.fullmatch(name):
        raise LayoutError("layout names are 1-40 lower-case letters, digits or hyphens")
    blob = json.dumps(layout, ensure_ascii=False, separators=(",", ":"))
    if len(blob.encode("utf-8")) > MAX_BYTES:
        raise LayoutError(f"a layout may be at most {MAX_BYTES} bytes")
    p = _path(home, mode)
    with _lock:
        data = _read(p)
        if name not in data and len(data) >= MAX_LAYOUTS:
            raise LayoutError(f"at most {MAX_LAYOUTS} saved layouts")
        rec = {"layout": layout, "saved_at": datetime.now(timezone.utc).isoformat()}
        data[name] = rec
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".layouts-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return rec


__all__ = ["get", "put", "LayoutError", "NAME"]
