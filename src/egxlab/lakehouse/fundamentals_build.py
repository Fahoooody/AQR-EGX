"""Extract financial statements from owner-held PDFs (read only) into the append-only `fundamentals` table (T-144 B5).
Run: python -m egxlab.lakehouse.fundamentals_build --home HOME --pdf-dir DIR [--pdf-dir DIR] [--name-glob 'statements*.pdf']
Each PDF is one batch (source_sha256 = the PDF's hash, so a byte-identical copy is an idempotent retry); nothing is deleted
or rewritten. A PDF with no recognised statement writes nothing and is counted. Report: HOME/reports/fundamentals_build_<stamp>.json."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from egxlab.extract.statements import AVAILABILITY_RULE, extract_statement_facts

from .store import Lakehouse


def find_pdfs(pdf_dir, name_glob: str = "*.pdf") -> list[Path]:
    d = Path(pdf_dir)
    return sorted({*d.glob(name_glob), *(d / "raw").glob(name_glob)}) if d.exists() else []


def build_fundamentals(home, pdf_dirs, *, name_glob: str = "*.pdf", recorded_at: datetime | None = None) -> Path:
    now = recorded_at or datetime.now(timezone.utc)
    lake = Lakehouse.create(Path(home))
    con = lake.connect()
    securities = con.execute("SELECT isin, ticker, name FROM securities").df()
    con.close()
    docs, receipts = [], []
    for d in pdf_dirs:
        for pdf in find_pdfs(d, name_glob):
            try:
                df, rep = extract_statement_facts(pdf, securities)
            except Exception as e:  # a corrupt PDF is reported, never fatal for the batch
                docs.append({"document": pdf.name, "folder": str(pdf.parent), "error": f"{type(e).__name__}: {e}"})
                continue
            rep["folder"] = str(pdf.parent)
            if df.empty:
                rep["status"] = "NO_RECOGNISED_STATEMENT"
            else:
                r = lake.append("fundamentals", df, source_id=df["source_id"].iloc[0], source_path=str(pdf),
                                source_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(), recorded_at=now)
                rep["status"] = "APPENDED"
                receipts.append({"document": pdf.name, "batch_id": r.batch_id, "rows": r.row_count, "created": r.created})
            docs.append(rep)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    report = {"stamp": stamp, "schema": "lakehouse/4", "availability_rule": AVAILABILITY_RULE, "documents": docs, "receipts": receipts,
              "totals": {"pdfs": len(docs), "appended": sum(d.get("status") == "APPENDED" for d in docs),
                         "no_recognised_statement": sum(d.get("status") == "NO_RECOGNISED_STATEMENT" for d in docs),
                         "errors": sum("error" in d for d in docs), "facts": sum(d.get("facts", 0) for d in docs),
                         "image_only_pages": sum(len(d.get("image_only_pages", [])) for d in docs),
                         "garbled_pages": sum(len(d.get("garbled_pages", [])) for d in docs)}}
    out = Path(home) / "reports"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"fundamentals_build_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", required=True)
    ap.add_argument("--pdf-dir", action="append", required=True)
    ap.add_argument("--name-glob", default="*.pdf")
    a = ap.parse_args()
    print(build_fundamentals(a.home, a.pdf_dir, name_glob=a.name_glob))
