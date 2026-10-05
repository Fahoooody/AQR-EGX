"""Hardware/environment measurement without private information (no user names, paths, hostnames, serials)."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def measure(data_dir: Path) -> dict[str, Any]:
    out: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "logical_cpus": os.cpu_count(),
    }
    try:
        import psutil  # type: ignore

        out["ram_gb"] = round(psutil.virtual_memory().total / 2**30, 1)
    except Exception:
        if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
            out["ram_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
        else:
            out["ram_gb"] = "unknown"
    data_dir.mkdir(parents=True, exist_ok=True)
    du = shutil.disk_usage(data_dir)
    out["data_disk_free_gb"] = round(du.free / 2**30, 1)
    gpu = "none detected"
    if shutil.which("nvidia-smi"):
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, timeout=10)
            gpu = r.stdout.strip() or gpu
        except Exception:
            gpu = "nvidia-smi present, query failed"
    out["gpu"] = gpu
    out["restic"] = "installed" if shutil.which("restic") else "not installed"
    return out
