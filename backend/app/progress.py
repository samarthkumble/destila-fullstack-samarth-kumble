"""Progress of the start-up calculation, so the website can say what it is doing.

The calculation runs in its own process (python -m app.snapshot). Each month writes a
small JSON file to PROGRESS_DIR; the API reads them for /api/status.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

DIR = Path(os.environ.get("PROGRESS_DIR", Path(tempfile.gettempdir()) / "destila_progress"))


def report(month: str, step: str, done: int, total: int) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / f".{month}.json"
    tmp.write_text(json.dumps(dict(month=month, step=step, done=done, total=total, at=time.time())))
    os.replace(tmp, DIR / f"{month}.json")


def read() -> dict:
    out = {}
    if DIR.is_dir():
        for f in DIR.glob("*.json"):
            try:
                d = json.loads(f.read_text())
                out[d["month"]] = d
            except (ValueError, KeyError, OSError):
                pass
    return out


def clear() -> None:
    if DIR.is_dir():
        for f in DIR.glob("*.json"):
            f.unlink(missing_ok=True)
