"""Incremental sync from the WHOOP API into the local store."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .client import WhoopClient
from .store import Store

# Scores are filled in after the fact (a cycle stays open all day, sleeps get re-scored),
# so each sync re-pulls this window before the last sync time.
REVISION_WINDOW = timedelta(days=3)


@dataclass
class SyncResult:
    counts: dict[str, int] = field(default_factory=dict)

    def add(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sync_all(client: WhoopClient, store: Store, backfill_days: int = 90, now: datetime | None = None) -> SyncResult:
    now = now or datetime.now(timezone.utc)
    last = store.get_state("last_sync")
    start = datetime.fromisoformat(last) - REVISION_WINDOW if last else now - timedelta(days=backfill_days)
    window = {"start": _iso(start), "end": _iso(now)}
    result = SyncResult()

    for item in client.cycles(**window):
        store.upsert_cycle(item)
        result.add("cycles")
    for item in client.recoveries(**window):
        store.upsert_recovery(item)
        result.add("recoveries")
    for item in client.sleeps(**window):
        store.upsert_sleep(item)
        result.add("sleeps")
    for item in client.workouts(**window):
        store.upsert_workout(item)
        result.add("workouts")

    store.set_state("last_sync", now.isoformat())
    store.commit()
    return result
