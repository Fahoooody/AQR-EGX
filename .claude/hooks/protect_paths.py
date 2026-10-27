"""PreToolUse hook: refuse Claude edits to EGX paths that CLAUDE.md marks protected.

Blocks Edit/Write/MultiEdit/NotebookEdit on:
  - the owner's collector output (read only),
  - anything under AQR-EGX/data/ (real data, ledgers, research homes; new homes are made by the lab code),
  - existing files under AQR-EGX/docs/evidence/ (append-only; new evidence files are allowed).
Exit code 2 blocks the tool call and shows stderr to Claude. Anything unexpected exits 0 (never blocks by accident).
Bash commands are not inspected.
"""
import json
import os
import re
import sys

COLLECTOR = r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1"
EGX = r"C:\Users\mofah\Desktop\AQR-EGX"


def norm(path: str) -> str:
    path = path.strip().strip('"')
    m = re.match(r"^/([a-zA-Z])/(.*)$", path)  # Git Bash style /c/Users/...
    if m:
        path = f"{m.group(1)}:/{m.group(2)}"
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def under(path: str, root: str) -> bool:
    root = norm(root)
    return path == root or path.startswith(root + os.sep)


def reason(tool: str, raw: str) -> str | None:
    path = norm(raw)
    if under(path, COLLECTOR):
        return "the collector output is owner-managed and read only (read it via collector_bridge.snapshot)"
    if under(path, os.path.join(EGX, "data")):
        return "AQR-EGX/data holds real data, ledgers and research homes; create a new home through the lab code instead"
    if under(path, os.path.join(EGX, "docs", "evidence")) and (tool != "Write" or os.path.exists(path)):
        return "evidence is append-only; write a new versioned file instead of changing an existing one"
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        tool = event.get("tool_name", "")
        args = event.get("tool_input") or {}
        raw = args.get("file_path") or args.get("notebook_path")
        if tool not in {"Edit", "Write", "MultiEdit", "NotebookEdit"} or not raw:
            return 0
        why = reason(tool, raw)
    except Exception:
        return 0
    if why:
        print(f"Blocked by EGX protect_paths hook: {raw}: {why}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
