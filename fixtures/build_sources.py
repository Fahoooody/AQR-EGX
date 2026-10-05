"""Builds fixtures/sources/demo_report.pdf (fictional, English only: the built-in PDF fonts cannot shape Arabic).

Run: uv run python fixtures/build_sources.py
"""
from pathlib import Path

import pymupdf

PAGES = [
    "DEMO NOTICE - fictional document for software tests\n\n"
    "Fixture Phi Real Estate (FXF) - Dividend Notice\n\n"
    "The board of Fixture Phi Real Estate proposes a cash dividend of EGP 0.50 per share.\n"
    "This is synthetic content and describes no real company.",
    "DEMO NOTICE - page two\n\n"
    "Fixture Delta Foods (FXD) announces a voluntary delisting plan.\n"
    "Synthetic content for extraction tests only.",
]


def build(path: Path) -> None:
    doc = pymupdf.open()
    for text in PAGES:
        page = doc.new_page()
        page.insert_text((72, 90), text, fontsize=11)
    doc.set_metadata({"title": "Demo report (fictional)", "author": "EGX Quant Lab fixtures"})
    doc.save(path, deflate=True)


if __name__ == "__main__":
    build(Path(__file__).parent / "sources" / "demo_report.pdf")
