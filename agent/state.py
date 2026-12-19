"""Active agent version. Rollback is a state change that takes effect on the next investigation, no restart needed."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from config import DEFAULT_ACTIVE_VERSION, LOG_DIR, RUNTIME_DIR
from tools import call_log
from agent.versions import VERSIONS

_STATE_FILE = RUNTIME_DIR / "active_version.json"


def get_active_version() -> str:
    if _STATE_FILE.exists():
        name = json.loads(_STATE_FILE.read_text())["version"]
        if name in VERSIONS:
            return name
    return DEFAULT_ACTIVE_VERSION


def set_active_version(name: str, reason: str, log_dir=LOG_DIR) -> str:
    if name not in VERSIONS:
        raise ValueError(f"unknown version {name}")
    previous = get_active_version()
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": name, "set_at": datetime.now(timezone.utc).isoformat()}))
    tmp.replace(_STATE_FILE)
    call_log.append("version_changes.jsonl",
                    {"from": previous, "to": name, "reason": reason}, log_dir)
    return previous
