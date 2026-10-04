"""Local SQLite store, so data is kept, queryable and exportable outside the Withings app."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .measures import decode_value

SCHEMA = """
CREATE TABLE IF NOT EXISTS measures (
    grpid INTEGER NOT NULL,
    type INTEGER NOT NULL,
    ts INTEGER NOT NULL,
    value REAL NOT NULL,
    deviceid TEXT,
    PRIMARY KEY (grpid, type)
);
CREATE INDEX IF NOT EXISTS measures_type_ts ON measures (type, ts);

CREATE TABLE IF NOT EXISTS activity (
    date TEXT PRIMARY KEY,
    steps INTEGER,
    moderate INTEGER,
    intense INTEGER,
    hr_average INTEGER,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sleep (
    startdate INTEGER PRIMARY KEY,
    enddate INTEGER NOT NULL,
    date TEXT NOT NULL,
    total_sleep_time INTEGER,
    hr_min INTEGER,
    hr_average INTEGER,
    sleep_score INTEGER,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ecg (
    signalid INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    heart_rate INTEGER,
    afib INTEGER
);

CREATE TABLE IF NOT EXISTS intraday (
    ts INTEGER PRIMARY KEY,
    heart_rate INTEGER,
    steps INTEGER,
    calories REAL,
    spo2 REAL
);

CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

TABLES = ("measures", "activity", "sleep", "ecg", "intraday")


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

    def set_state(self, key: str, value: str | int) -> None:
        self.db.execute(
            "INSERT INTO sync_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )

    def upsert_measure_group(self, grp: dict) -> int:
        rows = [
            (grp["grpid"], m["type"], grp["date"], decode_value(m["value"], m["unit"]), grp.get("deviceid"))
            for m in grp.get("measures", [])
        ]
        self.db.executemany("INSERT OR REPLACE INTO measures VALUES (?, ?, ?, ?, ?)", rows)
        return len(rows)

    def upsert_activity(self, day: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO activity VALUES (?, ?, ?, ?, ?, ?)",
            (day["date"], day.get("steps"), day.get("moderate"), day.get("intense"),
             day.get("hr_average"), json.dumps(day)),
        )

    def upsert_sleep(self, night: dict) -> None:
        data = night.get("data", {})
        self.db.execute(
            "INSERT OR REPLACE INTO sleep VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (night["startdate"], night["enddate"], night["date"], data.get("total_sleep_time"),
             data.get("hr_min"), data.get("hr_average"), data.get("sleep_score"), json.dumps(night)),
        )

    def upsert_ecg(self, item: dict) -> None:
        ecg = item.get("ecg", {})
        if "signalid" not in ecg:
            return
        self.db.execute(
            "INSERT OR REPLACE INTO ecg VALUES (?, ?, ?, ?)",
            (ecg["signalid"], item["timestamp"], item.get("heart_rate"), ecg.get("afib")),
        )

    def upsert_intraday(self, series: dict[str, dict]) -> int:
        rows = [
            (int(ts), s.get("heart_rate"), s.get("steps"), s.get("calories"), s.get("spo2_auto"))
            for ts, s in series.items()
        ]
        self.db.executemany("INSERT OR REPLACE INTO intraday VALUES (?, ?, ?, ?, ?)", rows)
        return len(rows)
