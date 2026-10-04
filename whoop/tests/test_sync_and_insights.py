from datetime import datetime, timedelta, timezone

from whoop_plus.client import WhoopClient
from whoop_plus.insights import build_report, strain_target
from whoop_plus.sync import sync_all

NOW = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)
HOUR_MS = 3_600_000


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def make_dataset(sick_today: bool = True):
    cycles, recoveries, sleeps, workouts = [], [], [], []
    for i in range(30, -1, -1):
        day = NOW - timedelta(days=i)
        start = day.replace(hour=6)
        today = i == 0
        cycles.append({"id": 1000 + i, "start": iso(start), "end": None if today else iso(start + timedelta(days=1)),
                       "score_state": "SCORED",
                       # Last 7 days much harder than the prior baseline -> high ACWR.
                       "score": {"strain": 18.0 if i < 7 else 8.0, "kilojoule": 9000, "average_heart_rate": 70,
                                 "max_heart_rate": 170}})
        sleep_id = f"s-{i}"
        sick = today and sick_today
        sleeps.append({"id": sleep_id, "start": iso(start - timedelta(hours=8)), "end": iso(start), "nap": False,
                       "score_state": "SCORED",
                       "score": {"respiratory_rate": 17.5 if sick else 15.0 + (i % 3) * 0.1,
                                 "sleep_performance_percentage": 80, "sleep_efficiency_percentage": 90,
                                 "sleep_consistency_percentage": 70,
                                 "stage_summary": {"total_light_sleep_time_milli": 3 * HOUR_MS,
                                                   "total_slow_wave_sleep_time_milli": int(1.5 * HOUR_MS),
                                                   "total_rem_sleep_time_milli": int(1.5 * HOUR_MS)},
                                 "sleep_needed": {"baseline_milli": 8 * HOUR_MS, "need_from_sleep_debt_milli": 0,
                                                  "need_from_recent_strain_milli": 0,
                                                  "need_from_recent_nap_milli": 0}}})
        recoveries.append({"cycle_id": 1000 + i, "sleep_id": sleep_id, "created_at": iso(start),
                           "score_state": "SCORED",
                           "score": {"user_calibrating": False,
                                     "recovery_score": 25 if sick else 60,
                                     "resting_heart_rate": 60 if sick else 52 + (i % 2),
                                     "hrv_rmssd_milli": 40 if sick else 70 + (i % 4),
                                     "spo2_percentage": 93.0 if sick else 97.0,
                                     "skin_temp_celsius": 34.2 if sick else 33.5 + (i % 2) * 0.1}})
    workouts.append({"id": "w-1", "start": iso(NOW - timedelta(days=1)), "end": iso(NOW - timedelta(days=1, hours=-1)),
                     "sport_name": "running",
                     "score": {"strain": 12.0, "average_heart_rate": 150, "max_heart_rate": 180, "kilojoule": 2500,
                               "zone_durations": {"zone_zero_milli": 0, "zone_one_milli": 600_000,
                                                  "zone_two_milli": 1_200_000, "zone_three_milli": 1_200_000,
                                                  "zone_four_milli": 600_000, "zone_five_milli": 0}}})
    return cycles, recoveries, sleeps, workouts


def route(transport, dataset):
    for path, records in zip(("cycle", "recovery", "activity/sleep", "activity/workout"), dataset):
        transport.add("GET", f"/developer/v2/{path}", (200, {"records": records, "next_token": None}))


def test_sync_then_report_flags_illness(settings, tokens, transport, store):
    route(transport, make_dataset())
    result = sync_all(WhoopClient(settings, tokens, transport), store, now=NOW)
    assert result.counts == {"cycles": 31, "recoveries": 31, "sleeps": 31, "workouts": 1}

    report = build_report(store, now=NOW)
    alerts = {a.kind: a for a in report["alerts"]}
    assert alerts["illness"].severity == "urgent"
    assert len(report["illness_signals"]) == 4
    assert "spo2" in alerts and "load" in alerts and "sleep" in alerts
    assert report["sleep_debt_h"] == 14.0  # 2h short x 7 nights
    assert report["zone_minutes_week"] == 50
    assert report["strain_target"].startswith("under 10")
    assert report["training_load"]["acwr"] > 1.5


def test_healthy_day_has_no_illness_alert(settings, tokens, transport, store):
    route(transport, make_dataset(sick_today=False))
    sync_all(WhoopClient(settings, tokens, transport), store, now=NOW)
    report = build_report(store, now=NOW)
    assert report["illness_signals"] == []
    assert "illness" not in {a.kind for a in report["alerts"]}


def test_incremental_window(settings, tokens, transport, store):
    client = WhoopClient(settings, tokens, transport)
    sync_all(client, store, now=NOW)
    transport.calls.clear()
    sync_all(client, store, now=NOW + timedelta(hours=1))
    assert transport.calls[0][2]["start"] == iso(NOW - timedelta(days=3))


def test_empty_store_report(store):
    report = build_report(store, now=NOW)
    assert report["strain_target"] is None and report["illness_signals"] == []


def test_strain_bands():
    assert strain_target(80).startswith("14-18")
    assert strain_target(50).startswith("10-14")
    assert strain_target(None) is None
