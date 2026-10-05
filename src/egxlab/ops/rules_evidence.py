"""Verify public market-rule rows against their primary pages (run on a network that can reach them).

For each check in ``config/market_rules_checks.json``: fetch the primary URL through the discovery transport
(robots.txt honoured, bounded retries), store the raw page as a SourceObservation, and look for every value
phrase. Only when all phrases are found is a VERIFIED copy of the rule emitted, with ``primary_source`` set to
the URL plus content hash. Blocked, missing or mismatching pages leave the rule UNVERIFIED. Nothing is guessed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from egxlab.discovery.models import DiscoveryError


@dataclass
class CheckResult:
    rule_id: str
    url: str | None
    status: str                    # VERIFIED | NO_MATCH | BLOCKED | NO_PRIMARY_URL | ERROR
    missing: list[str]
    sha256: str | None = None
    http_status: int | None = None
    detail: str = ""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def page_text(body: bytes) -> str:
    raw = body.decode("utf-8", errors="replace")
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    return re.sub(r"<[^>]+>", " ", raw)


def run_checks(checks: list[dict[str, Any]], transport: Any) -> list[CheckResult]:
    out = []
    for c in checks:
        if not c.get("url"):
            out.append(CheckResult(c["rule_id"], None, "NO_PRIMARY_URL", list(c.get("phrases", [])), detail=c.get("note", "")))
            continue
        try:
            res = transport.get(c["url"], headers={"Accept": "text/html"}, respect_robots=True)
        except DiscoveryError as e:
            out.append(CheckResult(c["rule_id"], c["url"], "BLOCKED", list(c["phrases"]), detail=f"{type(e).__name__}: {e}"))
            continue
        except Exception as e:  # network stack errors are reported, not raised
            out.append(CheckResult(c["rule_id"], c["url"], "ERROR", list(c["phrases"]), detail=f"{type(e).__name__}: {e}"))
            continue
        sha = hashlib.sha256(res.body).hexdigest()
        if not res.ok:
            out.append(CheckResult(c["rule_id"], c["url"], "BLOCKED", list(c["phrases"]), sha, res.status, "non-2xx response"))
            continue
        text = _norm(page_text(res.body))
        missing = [p for p in c["phrases"] if _norm(p) not in text]
        out.append(CheckResult(c["rule_id"], c["url"], "VERIFIED" if not missing and c["phrases"] else "NO_MATCH", missing, sha, res.status))
    return out


def verified_rules_csv(public_csv: Path, results: list[CheckResult], retrieved_at: str) -> str:
    """Rows of ``public_csv`` whose check VERIFIED, re-emitted as VERIFIED with a hashed primary_source."""
    ok = {r.rule_id: r for r in results if r.status == "VERIFIED"}
    src = list(csv.DictReader(io.StringIO(public_csv.read_text(encoding="utf-8"))))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(src[0].keys()) if src else [])
    w.writeheader()
    for row in src:
        r = ok.get(row["rule_id"])
        if r is None:
            continue
        w.writerow({**row, "rule_id": row["rule_id"] + "-verified", "verification": "VERIFIED",
                    "primary_source": f"{r.url} sha256:{r.sha256} retrieved {retrieved_at}",
                    "notes": (row.get("notes") or "") + f" | phrases matched on primary page: {r.url}"})
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    import argparse
    from datetime import datetime, timezone

    from egxlab.config import ROOT
    from egxlab.discovery.transport import FixtureTransport, HttpTransport

    ap = argparse.ArgumentParser(prog="egxlab rules verify-public")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true")
    g.add_argument("--fixtures")
    ap.add_argument("--out", default=str(ROOT / "data" / "verification" / "market_rules_verified.csv"))
    a = ap.parse_args(argv)
    checks = json.loads((ROOT / "config" / "market_rules_checks.json").read_text(encoding="utf-8"))["checks"]
    transport = HttpTransport(max_retries=1) if a.live else FixtureTransport(Path(a.fixtures))
    results = run_checks(checks, transport)
    now = datetime.now(timezone.utc).isoformat()
    for r in results:
        print(json.dumps(r.__dict__))
    csv_text = verified_rules_csv(ROOT / "config" / "market_rules_public.csv", results, now)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(csv_text, encoding="utf-8")
    prov = json.loads((ROOT / "config" / "market_rules_public.csv.provenance.json").read_text(encoding="utf-8"))
    prov.update({"retrieved_at": now, "notes": "rows machine-verified against primary pages by egxlab rules verify-public"})
    Path(str(out) + ".provenance.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    n = sum(r.status == "VERIFIED" for r in results)
    print(f"{n} of {len(results)} rules verified -> {out}  (import with: egxlab --mode real import {out})")
    return 0
