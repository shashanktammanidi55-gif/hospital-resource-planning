"""Put new results in place safely, or bring the earlier ones back."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "warehouse" / "hospital_bi.sqlite"
SUMMARY = ROOT / "outputs" / "simulation_run_summary.csv"
WORK = ROOT / "warehouse" / "new"
OLD = ROOT / "warehouse" / "old"
LIVE = [WAREHOUSE, Path(f"{WAREHOUSE}-wal"), Path(f"{WAREHOUSE}-shm"), SUMMARY]


def move(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(10):
        try:
            return os.replace(src, dst)
        except PermissionError:          # another program may hold the file for a moment
            if attempt == 9:
                raise
            time.sleep(0.5)


def recover():
    """Finish or undo a swap that was cut short, and clear part-made results."""
    if OLD.exists() and not (OLD / "done").exists():
        for f in LIVE:
            if (OLD / f.name).exists():
                move(OLD / f.name, f)
    shutil.rmtree(OLD, ignore_errors=True)
    shutil.rmtree(WORK, ignore_errors=True)


def swap_in():
    """Replace the earlier results with the new ones. On any error the earlier ones return."""
    try:
        for f in LIVE:
            if f.exists():
                move(f, OLD / f.name)
        for f in (WAREHOUSE, SUMMARY):
            move(WORK / f.name, f)
        OLD.mkdir(exist_ok=True)
        (OLD / "done").touch()
    finally:
        recover()
