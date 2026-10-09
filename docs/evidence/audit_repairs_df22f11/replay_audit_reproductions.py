"""Replay the independent audit's reproductions (its reproduce.py, copied unchanged into this script's working folder) and
record each outcome, including an exception (reproduce.main() stops on the first one; on the repaired tree an inverted
exposure interval is rejected with ValueError). Run from a scratch folder holding the copied reproduce.py, with PYTHONPATH
set to "<tree>;<tree>/src;." for the tree under test. Writes wrapped_reproductions.json there. Synthetic records only."""
import json
import tempfile
from pathlib import Path

import reproduce as RP

out = {"source": RP.PR.__file__}


def call(name, fn, *a):
    try:
        out[name] = fn(*a)
    except Exception as e:                     # the outcome being recorded, not an error to hide
        out[name] = {"raised": type(e).__name__, "error": str(e)}


call("prefreeze_issued", RP.prefreeze)
call("malformed_times", RP.malformed)
with tempfile.TemporaryDirectory(dir=".", prefix="repro_") as p:
    p = Path(p)
    for n, fn in [("provenance_correction", RP.provenance_correction), ("reversed_exposure", RP.reversed_exposure),
                  ("real_approval_missing_provenance", RP.real_approval), ("weaker_than_2x_stress", RP.weak_stress),
                  ("unexecuted_variant", RP.changed_variant)]:
        call(n, fn, p / (n + ".sqlite"))
    call("duplicate_quote", RP.duplicate_quote, p / "quote")
Path("wrapped_reproductions.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
