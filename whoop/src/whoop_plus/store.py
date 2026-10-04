"""Local SQLite store, so WHOOP data is kept, queryable and exportable outside the app."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cycles (
    id INTEGER PRIMARY KEY,
    start TEXT NOT NULL,
    "end" TEXT,
    score_state TEXT,
    strain REAL,
    kilojoule REAL,
    average_heart_rate INTEGER,
    max_heart_rate INTEGER,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cycles_start ON cycles (start);

CREATE TABLE IF NOT EXISTS recoveries (
    cycle_id INTEGER PRIMARY KEY,
    sleep_id TEXT,
    created_at TEXT,
    score_state TEXT,
    recovery_score REAL,
    resting_heart_rate REAL,
    hrv_rmssd_milli REAL,
    spo2_percentage REAL,
    skin_temp_celsius REAL,
    user_calibrating INTEGER,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sleeps (
    id TEXT PRIMARY KEY,
    start TEXT NOT NULL,
    "end" TEXT NOT NULL,
    nap INTEGER NOT NULL,
    score_state TEXT,
    respiratory_rate REAL,
    performance_pct REAL,
    efficiency_pct REAL,
    consistency_pct REAL,
    asleep_milli INTEGER,
    need_milli INTEGER,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sleeps_start ON sleeps (start);

CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,
    start TEXT NOT NULL,
    "end" TEXT NOT NULL,
    sport_name TEXT,
    strain REAL,
    average_heart_rate INTEGER,
    max_heart_rate INTEGER,
    kilojoule REAL,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

TABLES = ("cycles", "recoveries", "sleeps", "workouts")


def _asleep_milli(stages: dict) -> int | None:
    parts = [stages.get(k) for k in ("total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli",
                                     "total_rem_sleep_time_milli")]
    return sum(parts) if all(p is not None for p in parts) else None


def _need_milli(need: dict) -> int | None:
    keys = ("baseline_milli", "need_from_sleep_debt_milli", "need_from_recent_strain_milli",
            "need_from_recent_nap_milli")
    if not need or need.get("baseline_milli") is None:
        return None
    return sum(need.get(k) or 0 for k in keys)


class Store:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def commit(self) -> None:
        self.db.commit()

    def get_state(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_state(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO sync_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def upsert_cycle(self, c: dict) -> None:
        s = c.get("score") or {}
        self.db.execute(
            "INSERT OR REPLACE INTO cycles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (c["id"], c["start"], c.get("end"), c.get("score_state"), s.get("strain"), s.get("kilojoule"),
             s.get("average_heart_rate"), s.get("max_heart_rate"), json.dumps(c)),
        )

    def upsert_recovery(self, r: dict) -> None:
        s = r.get("score") or {}
        self.db.execute(
            "INSERT OR REPLACE INTO recoveries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (r["cycle_id"], r.get("sleep_id"), r.get("created_at"), r.get("score_state"),
             s.get("recovery_score"), s.get("resting_heart_rate"), s.get("hrv_rmssd_milli"),
             s.get("spo2_percentage"), s.get("skin_temp_celsius"), int(bool(s.get("user_calibrating"))),
             json.dumps(r)),
        )

    def upsert_sleep(self, sl: dict) -> None:
        s = sl.get("score") or {}
        self.db.execute(
            "INSERT OR REPLACE INTO sleeps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (str(sl["id"]), sl["start"], sl["end"], int(bool(sl.get("nap"))), sl.get("score_state"),
             s.get("respiratory_rate"), s.get("sleep_performance_percentage"),
             s.get("sleep_efficiency_percentage"), s.get("sleep_consistency_percentage"),
             _asleep_milli(s.get("stage_summary") or {}), _need_milli(s.get("sleep_needed") or {}),
             json.dumps(sl)),
        )

    def upsert_workout(self, w: dict) -> None:
        s = w.get("score") or {}
        self.db.execute(
            "INSERT OR REPLACE INTO workouts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (str(w["id"]), w["start"], w["end"], w.get("sport_name"), s.get("strain"),
             s.get("average_heart_rate"), s.get("max_heart_rate"), s.get("kilojoule"), json.dumps(w)),
        )
