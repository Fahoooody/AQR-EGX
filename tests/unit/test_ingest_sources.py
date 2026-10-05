from __future__ import annotations

import pytest

from egxlab.ingest import sources as S


def test_registry_contents():
    reg = S.REGISTRY
    assert reg["csv:owner"].status == S.SourceStatus.CERTIFIED and reg["csv:owner"].usable
    assert [e.source_id for e in S.certified_sources()] == ["csv:owner"]
    for sid in ("egx.website", "fra.website", "mcdr.website", "eodhd.free", "worldbank.api", "fred.api", "gdelt.api", "rss.publisher"):
        e = reg[sid]
        assert e.status != S.SourceStatus.CERTIFIED and e.reason and e.terms_note and not e.usable
    assert reg["fred.api"].status == S.SourceStatus.BLOCKED_BY_NETWORK


def test_uncertified_adapters_refuse():
    for sid, e in S.REGISTRY.items():
        if sid != "csv:owner":
            with pytest.raises(S.SourceUnavailable):
                S.run_adapter(sid)
            with pytest.raises(S.SourceUnavailable):
                e.adapter()
    with pytest.raises(KeyError):
        S.get_source("nope")


def test_csv_owner_adapter_routes_to_importer(store, tmp_path):
    from egxlab.ingest.csv_import import ProvenanceError
    p = tmp_path / "x.csv"
    p.write_text("ticker\n", encoding="utf-8")
    with pytest.raises(ProvenanceError):
        S.run_adapter("csv:owner", store, p, "securities")
