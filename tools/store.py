"""Read-only access to the synthetic systems. Stands in for the processor's internal services."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from config import SYNTH_DIR


class Store:
    def __init__(self, synth_dir: Path = SYNTH_DIR):
        self._alerts = {a["alert_id"]: a for a in _load(synth_dir / "alerts.json")}
        self._customers = {c["customer_id"]: c for c in _load(synth_dir / "customers.json")}
        self._devices = {d["device_id"]: d for d in _load(synth_dir / "devices.json")}
        self._merchants = {m["merchant_id"]: m for m in _load(synth_dir / "merchants.json")}
        self._transactions = _load(synth_dir / "transactions.json")

    def alert(self, alert_id: str) -> dict[str, Any]:
        if alert_id not in self._alerts:
            raise KeyError(f"unknown alert {alert_id}")
        return dict(self._alerts[alert_id])

    def alert_ids(self) -> list[str]:
        return list(self._alerts)

    def customer(self, customer_id: str) -> dict[str, Any] | None:
        return self._customers.get(customer_id)

    def device(self, device_id: str) -> dict[str, Any] | None:
        return self._devices.get(device_id)

    def merchant(self, merchant_id: str) -> dict[str, Any] | None:
        return self._merchants.get(merchant_id)

    def transactions(self, customer_id: str, window_days: int, now: datetime) -> list[dict[str, Any]]:
        cutoff = now - timedelta(days=window_days)
        rows = []
        for t in self._transactions:
            if t["customer_id"] != customer_id:
                continue
            ts = datetime.strptime(t["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if cutoff <= ts <= now:
                rows.append({**t, "_ts": ts})
        rows.sort(key=lambda r: r["_ts"], reverse=True)
        for r in rows:
            r.pop("_ts")
        return rows


def _load(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def get_store() -> Store:
    return Store()
