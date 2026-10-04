"""WHOOP OAuth2: authorization URL, code exchange, refresh, and token storage."""

from __future__ import annotations

import json
import os
import secrets
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import Settings
from .http import Transport, request

AUTHORIZE_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
# "offline" is required to receive a refresh token.
SCOPES = "offline read:profile read:body_measurement read:cycles read:recovery read:sleep read:workout"
EXPIRY_MARGIN_S = 60


class WhoopError(RuntimeError):
    def __init__(self, status: int, detail: object = ""):
        super().__init__(f"WHOOP API HTTP {status}: {detail}")
        self.status = status


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: float
    scope: str = ""

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at - EXPIRY_MARGIN_S

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2))
        os.chmod(tmp, 0o600)
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "Tokens":
        if not path.is_file():
            raise SystemExit("Not authorized yet. Run: whoop auth")
        return cls(**json.loads(path.read_text()))

    @classmethod
    def from_response(cls, body: dict, previous_refresh: str = "") -> "Tokens":
        return cls(
            access_token=body["access_token"],
            # WHOOP rotates refresh tokens; fall back to the old one if none is returned.
            refresh_token=body.get("refresh_token") or previous_refresh,
            expires_at=time.time() + int(body["expires_in"]),
            scope=body.get("scope", ""),
        )


def authorize_url(settings: Settings, state: str | None = None) -> tuple[str, str]:
    # WHOOP requires state to be at least 8 characters.
    state = state or secrets.token_urlsafe(16)
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": settings.client_id,
            "scope": SCOPES,
            "redirect_uri": settings.redirect_uri,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}", state


def _token_request(settings: Settings, transport: Transport, previous_refresh: str = "", **params: str) -> Tokens:
    status, body = transport(
        "POST", TOKEN_URL,
        {"client_id": settings.client_id, "client_secret": settings.client_secret, **params},
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    if status != 200 or not isinstance(body, dict) or "access_token" not in body:
        raise WhoopError(status, body)
    return Tokens.from_response(body, previous_refresh)


def exchange_code(settings: Settings, code: str, transport: Transport = request) -> Tokens:
    return _token_request(
        settings, transport,
        grant_type="authorization_code", code=code, redirect_uri=settings.redirect_uri,
    )


def refresh(settings: Settings, tokens: Tokens, transport: Transport = request) -> Tokens:
    return _token_request(
        settings, transport, previous_refresh=tokens.refresh_token,
        grant_type="refresh_token", refresh_token=tokens.refresh_token, scope="offline",
    )
