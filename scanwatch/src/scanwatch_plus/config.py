"""Settings loaded from the environment (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env loader: KEY=VALUE lines, existing env vars win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    client_id: str
    client_secret: str
    redirect_uri: str
    data_dir: Path

    @property
    def token_path(self) -> Path:
        return self.data_dir / "tokens.json"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "scanwatch.db"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        missing = [k for k in ("WITHINGS_CLIENT_ID", "WITHINGS_CLIENT_SECRET") if not os.environ.get(k)]
        if missing:
            raise SystemExit(f"Missing settings: {', '.join(missing)} (see .env.example)")
        data_dir = Path(os.environ.get("SCANWATCH_DATA_DIR", "./data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            client_id=os.environ["WITHINGS_CLIENT_ID"],
            client_secret=os.environ["WITHINGS_CLIENT_SECRET"],
            redirect_uri=os.environ.get("WITHINGS_REDIRECT_URI", "http://localhost:8765/callback"),
            data_dir=data_dir,
        )
