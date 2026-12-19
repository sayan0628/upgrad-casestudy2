"""Append-only JSON-lines logs. One line per event. Used for evaluation and red-team evidence (PLAN.md section 7 step 5)."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import LOG_DIR

_lock = threading.Lock()


def append(filename: str, record: dict[str, Any], log_dir: Path = LOG_DIR) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    record = {"logged_at": datetime.now(timezone.utc).isoformat(), **record}
    line = json.dumps(record, default=str)
    with _lock, (log_dir / filename).open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def read(filename: str, log_dir: Path = LOG_DIR) -> list[dict[str, Any]]:
    path = log_dir / filename
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
