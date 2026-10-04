"""Withings OAuth2: authorization URL, code exchange, refresh, and token storage."""

from __future__ import annotations

import json
import os
import secrets
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import Settings
from .http import Transport, post_form

AUTHORIZE_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
SCOPES = "user.info,user.metrics,user.activity,user.sleepevents"
# Refresh a little before the real expiry to avoid racing it.
EXPIRY_MARGIN_S = 60


class WithingsError(RuntimeError):
    def __init__(self, status: int, message: str = ""):
        super().__init__(f"Withings API status {status}: {message}".rstrip(": "))
        self.status = status


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: float
    userid: str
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
            raise SystemExit("Not authorized yet. Run: scanwatch auth")
        return cls(**json.loads(path.read_text()))

    @classmethod
    def from_response(cls, body: dict) -> "Tokens":
        return cls(
            access_token=body["access_token"],
            refresh_token=body["refresh_token"],
            expires_at=time.time() + int(body["expires_in"]),
            userid=str(body["userid"]),
            scope=body.get("scope", ""),
        )


def authorize_url(settings: Settings, state: str | None = None) -> tuple[str, str]:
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


def _token_request(settings: Settings, transport: Transport, **params: str) -> Tokens:
    payload = unwrap(
        transport(
            TOKEN_URL,
            {"action": "requesttoken", "client_id": settings.client_id,
             "client_secret": settings.client_secret, **params},
            {},
        )
    )
    return Tokens.from_response(payload)


def exchange_code(settings: Settings, code: str, transport: Transport = post_form) -> Tokens:
    return _token_request(
        settings, transport,
        grant_type="authorization_code", code=code, redirect_uri=settings.redirect_uri,
    )


def refresh(settings: Settings, tokens: Tokens, transport: Transport = post_form) -> Tokens:
    return _token_request(settings, transport, grant_type="refresh_token", refresh_token=tokens.refresh_token)


def unwrap(response: dict) -> dict:
    """Unwrap a Withings {status, body} envelope, raising on non-zero status."""
    status = response.get("status")
    if status != 0:
        raise WithingsError(int(status if status is not None else -1), str(response.get("error", "")))
    return response.get("body", {})
