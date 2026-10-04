"""Withings API client covering the endpoints a ScanWatch populates."""

from __future__ import annotations

from typing import Any, Callable, Iterable, Iterator

from .auth import Tokens, WithingsError, refresh, unwrap
from .config import Settings
from .http import Transport, post_form
from .measures import SCANWATCH_TYPES, MeasureType

API = "https://wbsapi.withings.net"
INVALID_TOKEN_STATUS = 401

ACTIVITY_FIELDS = (
    "steps,distance,elevation,soft,moderate,intense,active,calories,totalcalories,"
    "hr_average,hr_min,hr_max,hr_zone_0,hr_zone_1,hr_zone_2,hr_zone_3"
)
SLEEP_FIELDS = (
    "sleep_score,total_sleep_time,total_timeinbed,sleep_efficiency,sleep_latency,"
    "deepsleepduration,lightsleepduration,remsleepduration,wakeupcount,wakeupduration,"
    "hr_average,hr_min,hr_max,rr_average,rr_min,rr_max,breathing_disturbances_intensity"
)
INTRADAY_FIELDS = "heart_rate,steps,calories,spo2_auto"


class WithingsClient:
    def __init__(
        self,
        settings: Settings,
        tokens: Tokens,
        transport: Transport = post_form,
        on_refresh: Callable[[Tokens], None] | None = None,
    ):
        self.settings = settings
        self.tokens = tokens
        self.transport = transport
        self.on_refresh = on_refresh

    def _refresh(self) -> None:
        self.tokens = refresh(self.settings, self.tokens, self.transport)
        if self.on_refresh:
            self.on_refresh(self.tokens)

    def call(self, path: str, action: str, **params: Any) -> dict:
        if self.tokens.expired:
            self._refresh()
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {self.tokens.access_token}"}
            response = self.transport(f"{API}{path}", {"action": action, **params}, headers)
            try:
                return unwrap(response)
            except WithingsError as err:
                if err.status == INVALID_TOKEN_STATUS and attempt == 0:
                    self._refresh()
                    continue
                raise
        raise AssertionError("unreachable")

    def _paged(self, path: str, action: str, key: str, **params: Any) -> Iterator[dict]:
        offset = None
        while True:
            body = self.call(path, action, offset=offset, **params)
            yield from body.get(key, [])
            if not body.get("more"):
                return
            offset = body.get("offset")

    def measure_groups(
        self,
        types: Iterable[MeasureType] = SCANWATCH_TYPES,
        lastupdate: int | None = None,
        startdate: int | None = None,
        enddate: int | None = None,
    ) -> Iterator[dict]:
        return self._paged(
            "/measure", "getmeas", "measuregrps",
            meastypes=",".join(str(int(t)) for t in types),
            category=1, lastupdate=lastupdate, startdate=startdate, enddate=enddate,
        )

    def activities(self, startdateymd: str, enddateymd: str) -> Iterator[dict]:
        return self._paged(
            "/v2/measure", "getactivity", "activities",
            startdateymd=startdateymd, enddateymd=enddateymd, data_fields=ACTIVITY_FIELDS,
        )

    def sleep_summaries(self, startdateymd: str, enddateymd: str) -> Iterator[dict]:
        return self._paged(
            "/v2/sleep", "getsummary", "series",
            startdateymd=startdateymd, enddateymd=enddateymd, data_fields=SLEEP_FIELDS,
        )

    def ecgs(self, startdate: int, enddate: int) -> Iterator[dict]:
        return self._paged("/v2/heart", "list", "series", startdate=startdate, enddate=enddate)

    def intraday(self, startdate: int, enddate: int) -> dict[str, dict]:
        """Minute-level samples keyed by unix timestamp. Withings caps a call at 24h."""
        body = self.call(
            "/v2/measure", "getintradayactivity",
            startdate=startdate, enddate=enddate, data_fields=INTRADAY_FIELDS,
        )
        series = body.get("series", {})
        return series if isinstance(series, dict) else {}
