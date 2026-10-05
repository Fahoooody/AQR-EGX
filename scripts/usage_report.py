"""Token usage per Claude Code session/worker transcript (JSONL), without inventing anything.

Sums the ``usage`` block of each distinct assistant message id. The last record per id wins. It reports
input, output, cache-creation and cache-read tokens, plus the models seen.

Caveat measured on 2026-10-05: worker (subagent) transcripts in this environment store only the **stream-start**
usage record of each message (``stop_reason`` null, ``output_tokens`` 3–16). Their output totals are therefore
NOT the real output and are reported as ``output_tokens_recorded`` with ``output_final=false``. Input and cache
counts are complete at stream start. No dollar cost is computed: no rate was exposed for this subscription.

    python scripts/usage_report.py <transcript.jsonl> [...]
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path


def summarize(path: Path) -> dict:
    last: dict[str, tuple[str | None, dict, str | None]] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        m = d.get("message") or {}
        if d.get("type") != "assistant" or not isinstance(m, dict) or not m.get("usage"):
            continue
        last[m.get("id") or d.get("uuid")] = (m.get("model"), m["usage"], m.get("stop_reason"))
    tot = collections.Counter()
    models = collections.Counter()
    final = 0
    for model, u, stop in last.values():
        models[model] += 1
        final += stop is not None
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            tot[k] += u.get(k) or 0
    return {"transcript": path.name, "assistant_messages": len(last), "models": dict(models),
            "input_tokens": tot["input_tokens"], "cache_creation_input_tokens": tot["cache_creation_input_tokens"],
            "cache_read_input_tokens": tot["cache_read_input_tokens"], "output_tokens_recorded": tot["output_tokens"],
            "output_final": final == len(last) and len(last) > 0, "messages_with_final_usage": final}


if __name__ == "__main__":
    print(json.dumps([summarize(Path(p)) for p in sys.argv[1:]], indent=2))
