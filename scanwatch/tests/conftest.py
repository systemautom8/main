import time
from pathlib import Path

import pytest

from scanwatch_plus.auth import Tokens
from scanwatch_plus.config import Settings
from scanwatch_plus.store import Store


class FakeTransport:
    """Routes (url suffix, action) to queued responses and records every call."""

    def __init__(self):
        self.routes: dict[tuple[str, str], list[dict]] = {}
        self.calls: list[tuple[str, dict, dict]] = []

    def add(self, path: str, action: str, *responses: dict) -> None:
        self.routes.setdefault((path, action), []).extend(responses)

    def __call__(self, url, data, headers):
        self.calls.append((url, dict(data), dict(headers)))
        for (path, action), queue in self.routes.items():
            if url.endswith(path) and data.get("action") == action:
                return queue.pop(0) if len(queue) > 1 else queue[0]
        return {"status": 0, "body": {}}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings("cid", "secret", "http://localhost:8765/callback", tmp_path)


@pytest.fixture
def tokens() -> Tokens:
    return Tokens("access-1", "refresh-1", time.time() + 3600, "42")


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "test.db")
    yield s
    s.close()
