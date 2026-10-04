"""Derived insights and alerts beyond what the WHOOP app shows.

These are wellness heuristics, not medical diagnoses.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .store import Store


@dataclass(frozen=True)
class Thresholds:
    # Illness / overreaching early-warning signals, relative to your own baseline.
    rhr_rise_bpm: float = 3.0
    hrv_drop_sd: float = 1.5
    skin_temp_rise_c: float = 0.5
    resp_rate_rise: float = 1.0
    # WHOOP SpO2 is a nightly average, so the threshold sits higher than a spot-check one.
    spo2_low_pct: float = 94.0
    acwr_high: float = 1.5
    acwr_low: float = 0.8
    sleep_debt_h: float = 5.0
    weekly_zone_min: int = 150


@dataclass(frozen=True)
class Alert:
    kind: str
    message: str
    severity: str = "warning"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _mean(xs: list[float]) -> float | None:
    return statistics.fmean(xs) if xs else None


def _recoveries(store: Store, since: datetime) -> list[dict]:
    """Scored recoveries with the date of their cycle and the respiratory rate of their sleep, oldest first."""
    rows = store.db.execute(
        """
        SELECT COALESCE(c.start, r.created_at) AS day, r.recovery_score, r.resting_heart_rate,
               r.hrv_rmssd_milli, r.spo2_percentage, r.skin_temp_celsius, s.respiratory_rate
        FROM recoveries r
        LEFT JOIN cycles c ON c.id = r.cycle_id
        LEFT JOIN sleeps s ON s.id = r.sleep_id
        WHERE r.score_state = 'SCORED' AND r.user_calibrating = 0 AND COALESCE(c.start, r.created_at) >= ?
        ORDER BY day
        """,
        (_iso(since),),
    ).fetchall()
    return [dict(r) for r in rows]


def _baseline(rows: list[dict], key: str) -> tuple[float | None, float | None]:
    values = [r[key] for r in rows if r[key] is not None]
    if len(values) < 2:
        return _mean(values), None
    return statistics.fmean(values), statistics.stdev(values)


def illness_signals(store: Store, now: datetime, t: Thresholds) -> dict:
    """Compare the latest recovery to the prior 30 days on RHR, HRV, skin temp and respiratory rate."""
    rows = _recoveries(store, now - timedelta(days=31))
    if len(rows) < 8:
        return {"latest": rows[-1] if rows else None, "signals": [], "enough_baseline": False}
    latest, history = rows[-1], rows[:-1]
    signals = []

    rhr_mean, _ = _baseline(history, "resting_heart_rate")
    if latest["resting_heart_rate"] is not None and rhr_mean is not None:
        delta = latest["resting_heart_rate"] - rhr_mean
        if delta >= t.rhr_rise_bpm:
            signals.append(f"resting HR +{delta:.0f} bpm")

    hrv_mean, hrv_sd = _baseline(history, "hrv_rmssd_milli")
    if latest["hrv_rmssd_milli"] is not None and hrv_mean is not None and hrv_sd:
        z = (latest["hrv_rmssd_milli"] - hrv_mean) / hrv_sd
        if z <= -t.hrv_drop_sd:
            signals.append(f"HRV {z:.1f} SD below baseline")

    temp_mean, _ = _baseline(history, "skin_temp_celsius")
    if latest["skin_temp_celsius"] is not None and temp_mean is not None:
        delta = latest["skin_temp_celsius"] - temp_mean
        if delta >= t.skin_temp_rise_c:
            signals.append(f"skin temp +{delta:.1f} °C")

    rr_mean, _ = _baseline(history, "respiratory_rate")
    if latest["respiratory_rate"] is not None and rr_mean is not None:
        delta = latest["respiratory_rate"] - rr_mean
        if delta >= t.resp_rate_rise:
            signals.append(f"respiratory rate +{delta:.1f} br/min")

    return {"latest": latest, "signals": signals, "enough_baseline": True}


def hrv_trend(store: Store, now: datetime) -> dict:
    rows = _recoveries(store, now - timedelta(days=37))
    cutoff = _iso(now - timedelta(days=7))
    recent = [r["hrv_rmssd_milli"] for r in rows if r["day"] >= cutoff and r["hrv_rmssd_milli"] is not None]
    base = [r["hrv_rmssd_milli"] for r in rows if r["day"] < cutoff and r["hrv_rmssd_milli"] is not None]
    recent_avg, base_avg = _mean(recent), _mean(base)
    pct = (recent_avg / base_avg - 1) * 100 if recent_avg is not None and base_avg else None
    return {"recent_avg_ms": recent_avg, "baseline_avg_ms": base_avg, "change_pct": pct}


def training_load(store: Store, now: datetime) -> dict:
    """Acute:chronic workload ratio using daily cycle strain (7-day mean / 28-day mean)."""
    def avg_strain(days: int) -> float | None:
        row = store.db.execute(
            "SELECT AVG(strain) FROM cycles WHERE strain IS NOT NULL AND start >= ?",
            (_iso(now - timedelta(days=days)),),
        ).fetchone()
        return row[0]

    acute, chronic = avg_strain(7), avg_strain(28)
    acwr = acute / chronic if acute is not None and chronic else None
    return {"acute": acute, "chronic": chronic, "acwr": acwr}


def sleep_debt_hours(store: Store, now: datetime) -> float | None:
    """Sum of (sleep need - time asleep) over main sleeps in the last 7 days, naps credited."""
    rows = store.db.execute(
        "SELECT nap, asleep_milli, need_milli FROM sleeps WHERE score_state = 'SCORED' AND start >= ?",
        (_iso(now - timedelta(days=7)),),
    ).fetchall()
    main = [r for r in rows if not r["nap"] and r["asleep_milli"] is not None and r["need_milli"] is not None]
    if not main:
        return None
    debt = sum(r["need_milli"] - r["asleep_milli"] for r in main)
    debt -= sum(r["asleep_milli"] or 0 for r in rows if r["nap"])
    return max(debt, 0) / 3_600_000


def zone_minutes_week(store: Store, now: datetime) -> int:
    """Minutes in HR zones 2-5 across workouts in the last 7 days."""
    total_ms = 0
    for (data,) in store.db.execute("SELECT data FROM workouts WHERE start >= ?", (_iso(now - timedelta(days=7)),)):
        zones = (json.loads(data).get("score") or {}).get("zone_durations") or {}
        total_ms += sum(zones.get(f"zone_{n}_milli") or 0 for n in ("two", "three", "four", "five"))
    return int(total_ms // 60_000)


def strain_target(recovery_score: float | None) -> str | None:
    """Day-strain range suggestion by recovery band (green / yellow / red)."""
    if recovery_score is None:
        return None
    if recovery_score >= 67:
        return "14-18 (green: good day to push)"
    if recovery_score >= 34:
        return "10-14 (yellow: moderate)"
    return "under 10 (red: prioritise rest)"


def build_report(store: Store, t: Thresholds = Thresholds(), now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ill = illness_signals(store, now, t)
    hrv = hrv_trend(store, now)
    load = training_load(store, now)
    debt = sleep_debt_hours(store, now)
    zones = zone_minutes_week(store, now)
    latest = ill["latest"] or {}
    target = strain_target(latest.get("recovery_score"))

    alerts: list[Alert] = []
    if len(ill["signals"]) >= 2:
        severity = "urgent" if len(ill["signals"]) >= 3 else "warning"
        alerts.append(Alert("illness", "Possible illness or overreaching: " + ", ".join(ill["signals"])
                                        + ". Consider an easy day.", severity))
    elif len(ill["signals"]) == 1:
        alerts.append(Alert("illness", f"One early-warning signal: {ill['signals'][0]}.", "info"))
    spo2 = latest.get("spo2_percentage")
    if spo2 is not None and spo2 < t.spo2_low_pct:
        alerts.append(Alert("spo2", f"Last night's average SpO2 was {spo2:.1f}% (below {t.spo2_low_pct:.0f}%)."))
    if load["acwr"] is not None and load["acwr"] > t.acwr_high:
        alerts.append(Alert("load", f"Training load ratio {load['acwr']:.2f}: strain is ramping up fast "
                                    "(injury risk rises above 1.5)."))
    elif load["acwr"] is not None and load["acwr"] < t.acwr_low:
        alerts.append(Alert("load", f"Training load ratio {load['acwr']:.2f}: well below your usual load.", "info"))
    if debt is not None and debt >= t.sleep_debt_h:
        alerts.append(Alert("sleep", f"{debt:.1f} h of sleep debt over the last 7 days."))
    if zones < t.weekly_zone_min:
        alerts.append(Alert("activity", f"{zones} min in HR zones 2-5 this week vs a {t.weekly_zone_min} min goal.",
                            "info"))

    return {
        "latest_recovery": latest,
        "strain_target": target,
        "illness_signals": ill["signals"],
        "hrv": hrv,
        "training_load": load,
        "sleep_debt_h": debt,
        "zone_minutes_week": zones,
        "alerts": alerts,
    }
