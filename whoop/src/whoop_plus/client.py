"""WHOOP developer API (v2) client."""

from __future__ import annotations

import time
from typing import Any, Callable, Iterator

from .auth import Tokens, WhoopError, refresh
from .config import Settings
from .http import Transport, request

API = "https://api.prod.whoop.com/developer"
PAGE_LIMIT = 25  # WHOOP's maximum page size
MAX_RATE_LIMIT_RETRIES = 3


class WhoopClient:
    def __init__(
        self,
        settings: Settings,
        tokens: Tokens,
        transport: Transport = request,
        on_refresh: Callable[[Tokens], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.settings = settings
        self.tokens = tokens
        self.transport = transport
        self.on_refresh = on_refresh
        self.sleep = sleep

    def _refresh(self) -> None:
        self.tokens = refresh(self.settings, self.tokens, self.transport)
        if self.on_refresh:
            self.on_refresh(self.tokens)

    def get(self, path: str, **params: Any) -> Any:
        if self.tokens.expired:
            self._refresh()
        refreshed = False
        rate_limited = 0
        while True:
            headers = {"Authorization": f"Bearer {self.tokens.access_token}"}
            status, body = self.transport("GET", f"{API}{path}", params, headers)
            if status == 200:
                return body
            if status == 401 and not refreshed:
                self._refresh()
                refreshed = True
                continue
            if status == 429 and rate_limited < MAX_RATE_LIMIT_RETRIES:
                rate_limited += 1
                self.sleep(2 ** rate_limited * 5)
                continue
            raise WhoopError(status, body)

    def _collection(self, path: str, start: str | None, end: str | None) -> Iterator[dict]:
        next_token = None
        while True:
            body = self.get(path, limit=PAGE_LIMIT, start=start, end=end, nextToken=next_token) or {}
            yield from body.get("records", [])
            next_token = body.get("next_token")
            if not next_token:
                return

    def profile(self) -> dict:
        return self.get("/v2/user/profile/basic")

    def body_measurement(self) -> dict:
        return self.get("/v2/user/measurement/body")

    def cycles(self, start: str | None = None, end: str | None = None) -> Iterator[dict]:
        return self._collection("/v2/cycle", start, end)

    def recoveries(self, start: str | None = None, end: str | None = None) -> Iterator[dict]:
        return self._collection("/v2/recovery", start, end)

    def sleeps(self, start: str | None = None, end: str | None = None) -> Iterator[dict]:
        return self._collection("/v2/activity/sleep", start, end)

    def workouts(self, start: str | None = None, end: str | None = None) -> Iterator[dict]:
        return self._collection("/v2/activity/workout", start, end)
