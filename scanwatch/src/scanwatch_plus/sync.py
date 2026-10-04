"""Incremental sync from the Withings API into the local store."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from .client import WithingsClient
from .store import Store

DAY_S = 86_400
# Withings revises recent days/nights after the fact, so re-pull a short window each sync.
REVISION_WINDOW_DAYS = 3


@dataclass
class SyncResult:
    counts: dict[str, int] = field(default_factory=dict)

    def add(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n


def _start_day(store: Store, key: str, backfill_days: int, today: date) -> date:
    last = store.get_state(key)
    if last:
        return date.fromisoformat(last) - timedelta(days=REVISION_WINDOW_DAYS)
    return today - timedelta(days=backfill_days)


def sync_all(
    client: WithingsClient,
    store: Store,
    backfill_days: int = 90,
    intraday_days: int = 2,
    now: float | None = None,
) -> SyncResult:
    now = int(now if now is not None else time.time())
    today = date.fromtimestamp(now)
    result = SyncResult()

    # Spot measures (HR, SpO2, temperature, ECG intervals, AFib flags): Withings supports lastupdate.
    lastupdate = int(store.get_state("measures.lastupdate", "0")) or now - backfill_days * DAY_S
    for grp in client.measure_groups(lastupdate=lastupdate):
        result.add("measures", store.upsert_measure_group(grp))
    store.set_state("measures.lastupdate", now)

    start = _start_day(store, "activity.last_date", backfill_days, today)
    for day in client.activities(start.isoformat(), today.isoformat()):
        store.upsert_activity(day)
        result.add("activity")
    store.set_state("activity.last_date", today.isoformat())

    start = _start_day(store, "sleep.last_date", backfill_days, today)
    for night in client.sleep_summaries(start.isoformat(), today.isoformat()):
        store.upsert_sleep(night)
        result.add("sleep")
    store.set_state("sleep.last_date", today.isoformat())

    ecg_since = int(store.get_state("ecg.last_ts", "0")) or now - backfill_days * DAY_S
    for item in client.ecgs(ecg_since, now):
        store.upsert_ecg(item)
        result.add("ecg")
    store.set_state("ecg.last_ts", now)

    # Intraday is capped at 24h per request, so walk it in daily chunks.
    chunk_start = now - intraday_days * DAY_S
    while chunk_start < now:
        chunk_end = min(chunk_start + DAY_S, now)
        result.add("intraday", store.upsert_intraday(client.intraday(chunk_start, chunk_end)))
        chunk_start = chunk_end

    store.commit()
    return result
