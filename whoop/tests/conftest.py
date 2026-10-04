import time
from pathlib import Path

import pytest

from whoop_plus.auth import Tokens
from whoop_plus.config import Settings
from whoop_plus.store import Store


class FakeTransport:
    """Routes (method, url suffix) to queued (status, body) responses and records every call."""

    def __init__(self):
        self.routes: dict[tuple[str, str], list[tuple[int, object]]] = {}
        self.calls: list[tuple[str, str, dict, dict]] = []

    def add(self, method: str, path: str, *responses: tuple[int, object]) -> None:
        self.routes.setdefault((method, path), []).extend(responses)

    def __call__(self, method, url, params, headers):
        self.calls.append((method, url, dict(params), dict(headers)))
        queue = self.routes.get((method, url.split(".com", 1)[1]))
        if queue:
            return queue.pop(0) if len(queue) > 1 else queue[0]
        return 200, {"records": [], "next_token": None}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings("cid", "secret", "http://localhost:8766/callback", tmp_path)


@pytest.fixture
def tokens() -> Tokens:
    return Tokens("access-1", "refresh-1", time.time() + 3600)


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "test.db")
    yield s
    s.close()
