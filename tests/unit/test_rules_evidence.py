import json
from pathlib import Path

from egxlab.discovery.transport import FixtureTransport
from egxlab.ops.rules_evidence import run_checks, verified_rules_csv


def _fx(d: Path, name: str, url: str, body: str, **extra) -> None:
    (d / f"{name}.json").write_text(json.dumps({"_note": "FIXTURE", "url": url, "status": 200,
                                                "headers": {"content-type": "text/html"}, "body": body, **extra}), encoding="utf-8")


def test_rule_verified_only_when_all_value_phrases_present(tmp_path):
    _fx(tmp_path, "a", "https://ex.test/settle", "<html><p>Settlement is <b>T+2</b> for listed securities</p></html>")
    _fx(tmp_path, "b", "https://ex.test/fees", "<html><script>var x='0.1%'</script><p>Fee: EGP 3 per order</p></html>")
    _fx(tmp_path, "c", "https://ex.test/blocked", "<p>20%</p>", robots="disallow")
    checks = [{"rule_id": "r1", "url": "https://ex.test/settle", "phrases": ["t+2"]},
              {"rule_id": "r2", "url": "https://ex.test/fees", "phrases": ["0.1%", "EGP 2"]},      # 0.1% only inside <script>
              {"rule_id": "r3", "url": "https://ex.test/blocked", "phrases": ["20%"]},
              {"rule_id": "r4", "url": None, "phrases": []}]
    res = {r.rule_id: r for r in run_checks(checks, FixtureTransport(tmp_path))}
    assert res["r1"].status == "VERIFIED" and res["r1"].sha256
    assert res["r2"].status == "NO_MATCH" and set(res["r2"].missing) == {"0.1%", "EGP 2"}
    assert res["r3"].status == "BLOCKED"
    assert res["r4"].status == "NO_PRIMARY_URL"
    pub = tmp_path / "pub.csv"
    pub.write_text("rule_id,rule_type,scope,value_json,effective_from,effective_to,adopted_at,published_at,verification,primary_source,notes\n"
                   'r1,SETTLEMENT_LAG_SESSIONS,EGX,"{""sessions"": 2}",2024-01-01,,,,UNVERIFIED,,n\n'
                   'r2,COMMISSION,broker:x,"{""rate"": ""0.001""}",2024-01-01,,,,UNVERIFIED,,n\n', encoding="utf-8")
    out = verified_rules_csv(pub, list(res.values()), "2026-10-05T00:00:00+00:00")
    lines = out.strip().splitlines()
    assert len(lines) == 2 and lines[1].startswith("r1-verified,") and ",VERIFIED," in lines[1] and "sha256:" in lines[1]
