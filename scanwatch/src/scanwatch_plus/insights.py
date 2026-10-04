"""Derived insights and alerts the stock Health Mate app does not surface.

These are wellness heuristics, not medical diagnoses.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass
from datetime import date, timedelta

from .measures import MeasureType
from .store import Store

DAY_S = 86_400


@dataclass(frozen=True)
class Thresholds:
    resting_hr_rise_bpm: float = 5.0
    spo2_low_pct: float = 92.0
    skin_temp_rise_c: float = 0.8
    sleep_target_h: float = 7.0
    weekly_active_min: int = 150


@dataclass(frozen=True)
class Alert:
    kind: str
    message: str
    severity: str = "warning"


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def resting_hr_trend(store: Store, today: date) -> dict:
    """Nightly minimum HR: last 7 nights vs the 28 nights before them."""
    rows = store.db.execute(
        "SELECT date, hr_min FROM sleep WHERE hr_min IS NOT NULL AND date > ? ORDER BY date",
        ((today - timedelta(days=35)).isoformat(),),
    ).fetchall()
    cutoff = (today - timedelta(days=7)).isoformat()
    recent = [r["hr_min"] for r in rows if r["date"] > cutoff]
    baseline = [r["hr_min"] for r in rows if r["date"] <= cutoff]
    recent_avg, baseline_avg = _mean(recent), _mean(baseline)
    delta = recent_avg - baseline_avg if recent_avg is not None and baseline_avg is not None else None
    return {"recent_avg": recent_avg, "baseline_avg": baseline_avg, "delta": delta,
            "recent_nights": len(recent), "baseline_nights": len(baseline)}


def low_spo2_readings(store: Store, since_ts: int, threshold: float) -> list[tuple[int, float]]:
    spot = store.db.execute(
        "SELECT ts, value FROM measures WHERE type = ? AND ts >= ? AND value < ?",
        (int(MeasureType.SPO2), since_ts, threshold),
    ).fetchall()
    auto = store.db.execute(
        "SELECT ts, spo2 FROM intraday WHERE spo2 IS NOT NULL AND ts >= ? AND spo2 < ?",
        (since_ts, threshold),
    ).fetchall()
    return sorted([(r[0], r[1]) for r in spot] + [(r[0], r[1]) for r in auto])


def afib_flags(store: Store, since_ts: int) -> int:
    """ECG afib == 1 is a positive classification; AFIB_PPG measure value 1 likewise."""
    ecg = store.db.execute("SELECT COUNT(*) FROM ecg WHERE afib = 1 AND ts >= ?", (since_ts,)).fetchone()[0]
    ppg = store.db.execute(
        "SELECT COUNT(*) FROM measures WHERE type IN (?, ?) AND value = 1 AND ts >= ?",
        (int(MeasureType.AFIB_ECG), int(MeasureType.AFIB_PPG), since_ts),
    ).fetchone()[0]
    return ecg + ppg


def skin_temp_deviation(store: Store, now: int) -> float | None:
    """Mean skin temperature over the last 3 days minus the 28 days before."""
    def avg(start: int, end: int) -> float | None:
        row = store.db.execute(
            "SELECT AVG(value) FROM measures WHERE type = ? AND ts >= ? AND ts < ?",
            (int(MeasureType.SKIN_TEMPERATURE), start, end),
        ).fetchone()
        return row[0]

    recent = avg(now - 3 * DAY_S, now)
    baseline = avg(now - 31 * DAY_S, now - 3 * DAY_S)
    return recent - baseline if recent is not None and baseline is not None else None


def sleep_week(store: Store, today: date) -> dict:
    rows = store.db.execute(
        "SELECT total_sleep_time, sleep_score FROM sleep WHERE date > ? AND total_sleep_time IS NOT NULL",
        ((today - timedelta(days=7)).isoformat(),),
    ).fetchall()
    hours = [r["total_sleep_time"] / 3600 for r in rows]
    scores = [r["sleep_score"] for r in rows if r["sleep_score"] is not None]
    return {"nights": len(hours), "avg_hours": _mean(hours), "avg_score": _mean(scores)}


def active_minutes_week(store: Store, today: date) -> int:
    """Moderate + intense minutes over the last 7 days (Withings reports seconds)."""
    row = store.db.execute(
        "SELECT COALESCE(SUM(COALESCE(moderate, 0) + COALESCE(intense, 0)), 0) FROM activity WHERE date > ?",
        ((today - timedelta(days=7)).isoformat(),),
    ).fetchone()
    return int(row[0] // 60)


def build_report(store: Store, thresholds: Thresholds = Thresholds(), now: float | None = None) -> dict:
    now = int(now if now is not None else time.time())
    today = date.fromtimestamp(now)
    week_ago = now - 7 * DAY_S

    rhr = resting_hr_trend(store, today)
    low_spo2 = low_spo2_readings(store, week_ago, thresholds.spo2_low_pct)
    afib = afib_flags(store, week_ago)
    temp_dev = skin_temp_deviation(store, now)
    sleep = sleep_week(store, today)
    active = active_minutes_week(store, today)

    alerts: list[Alert] = []
    if rhr["delta"] is not None and rhr["delta"] >= thresholds.resting_hr_rise_bpm:
        alerts.append(Alert("resting_hr", f"Resting HR is up {rhr['delta']:.1f} bpm vs your 4-week baseline "
                                          "(often seen with illness, stress, alcohol or overtraining)."))
    if low_spo2:
        lowest = min(v for _, v in low_spo2)
        alerts.append(Alert("spo2", f"{len(low_spo2)} SpO2 readings below {thresholds.spo2_low_pct:.0f}% this week "
                                    f"(lowest {lowest:.0f}%)."))
    if afib:
        alerts.append(Alert("afib", f"{afib} possible AFib detection(s) this week. Share these with a doctor.",
                            severity="urgent"))
    if temp_dev is not None and temp_dev >= thresholds.skin_temp_rise_c:
        alerts.append(Alert("skin_temp", f"Skin temperature is {temp_dev:+.1f} °C above your baseline."))
    if sleep["avg_hours"] is not None and sleep["avg_hours"] < thresholds.sleep_target_h:
        alerts.append(Alert("sleep", f"Averaging {sleep['avg_hours']:.1f} h sleep vs a {thresholds.sleep_target_h:.0f} h "
                                     "target.", severity="info"))
    if active < thresholds.weekly_active_min:
        alerts.append(Alert("activity", f"{active} active minutes this week vs a {thresholds.weekly_active_min} min "
                                        "goal.", severity="info"))

    return {
        "resting_hr": rhr,
        "low_spo2_count": len(low_spo2),
        "afib_flags": afib,
        "skin_temp_deviation_c": temp_dev,
        "sleep": sleep,
        "active_minutes_week": active,
        "alerts": alerts,
    }
