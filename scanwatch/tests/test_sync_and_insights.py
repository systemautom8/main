from datetime import date, datetime, timedelta

from scanwatch_plus.client import WithingsClient
from scanwatch_plus.insights import build_report
from scanwatch_plus.measures import MeasureType
from scanwatch_plus.sync import sync_all

NOW = int(datetime(2026, 10, 4, 12, 0).timestamp())
TODAY = date.fromtimestamp(NOW)


def _sleep_night(days_ago: int, hr_min: int, hours: float = 7.5) -> dict:
    d = TODAY - timedelta(days=days_ago)
    start = int(datetime(d.year, d.month, d.day, 0, 0).timestamp())
    return {"date": d.isoformat(), "startdate": start, "enddate": start + int(hours * 3600),
            "data": {"hr_min": hr_min, "hr_average": hr_min + 8, "total_sleep_time": int(hours * 3600),
                     "sleep_score": 80}}


def _route_full_dataset(transport):
    transport.add("/measure", "getmeas", {"status": 0, "body": {"measuregrps": [
        {"grpid": 1, "date": NOW - 3600, "deviceid": "sw",
         "measures": [{"type": int(MeasureType.SPO2), "value": 89, "unit": 0}]},
        {"grpid": 2, "date": NOW - 7200, "deviceid": "sw",
         "measures": [{"type": int(MeasureType.HEART_RATE), "value": 61, "unit": 0}]},
    ], "more": 0}})
    transport.add("/v2/measure", "getactivity", {"status": 0, "body": {"activities": [
        {"date": (TODAY - timedelta(days=1)).isoformat(), "steps": 9000, "moderate": 1800, "intense": 600},
    ], "more": 0}})
    nights = [_sleep_night(i, 50) for i in range(8, 36)] + [_sleep_night(i, 58, hours=6) for i in range(0, 7)]
    transport.add("/v2/sleep", "getsummary", {"status": 0, "body": {"series": nights, "more": 0}})
    transport.add("/v2/heart", "list", {"status": 0, "body": {"series": [
        {"timestamp": NOW - 5000, "heart_rate": 70, "ecg": {"signalid": 9, "afib": 1}},
    ], "more": 0}})
    transport.add("/v2/measure", "getintradayactivity", {"status": 0, "body": {"series": {
        str(NOW - 600): {"heart_rate": 64, "spo2_auto": 96},
    }}})


def test_sync_then_report(settings, tokens, transport, store):
    _route_full_dataset(transport)
    client = WithingsClient(settings, tokens, transport)
    result = sync_all(client, store, intraday_days=2, now=NOW)

    assert result.counts == {"measures": 2, "activity": 1, "sleep": 35, "ecg": 1, "intraday": 2}
    intraday_calls = [c for c in transport.calls if c[1]["action"] == "getintradayactivity"]
    assert len(intraday_calls) == 2  # two 24h chunks (the fake returns the same sample for each)

    report = build_report(store, now=NOW)
    kinds = {a.kind for a in report["alerts"]}
    assert report["resting_hr"]["delta"] == 8
    assert {"resting_hr", "spo2", "afib", "sleep", "activity"} <= kinds
    assert report["active_minutes_week"] == 40


def test_second_sync_is_incremental(settings, tokens, transport, store):
    _route_full_dataset(transport)
    client = WithingsClient(settings, tokens, transport)
    sync_all(client, store, now=NOW)
    transport.calls.clear()
    sync_all(client, store, now=NOW + 3600)

    meas = next(c for c in transport.calls if c[1]["action"] == "getmeas")[1]
    sleep = next(c for c in transport.calls if c[1]["action"] == "getsummary")[1]
    assert meas["lastupdate"] == NOW
    assert sleep["startdateymd"] == (TODAY - timedelta(days=3)).isoformat()


def test_report_on_empty_store_has_no_crash(store):
    report = build_report(store, now=NOW)
    assert report["resting_hr"]["delta"] is None
    assert [a.kind for a in report["alerts"]] == ["activity"]
