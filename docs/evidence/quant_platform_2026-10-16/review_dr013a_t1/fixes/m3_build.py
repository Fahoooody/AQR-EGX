from pathlib import Path
S = Path(__file__).parent
src = (S / "mutants2.py").read_text(encoding="utf-8")
start, end = src.index("M = {"), src.index("}\n\n\ndef run")
new = '''M = {
    "S1 squeeze off": (TR, "for x in (flat, squeezed)", "for x in (flat,)"),
    "S2 prefix off": (TR, " or any(h.startswith(c) for c in cut)", ""),
    "S3 L3 loop off": (CN, "try:\n                load_transcript_for_use(root, tid, capture_root)", "try:\n                pass"),
    "S4 whole-URL off": (TR, "if norm_text(url) in flat or (h and", "if (h and"),
    "S0 control": (TR, 'SCHEMA = "ca-transcript/1"', 'SCHEMA = "ca-transcript/1"  # noop'),
'''
(S / "mutants3.py").write_text(src[:start] + new + src[end:], encoding="utf-8")
