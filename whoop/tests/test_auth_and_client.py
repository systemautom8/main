import os
import time
import urllib.parse

import pytest

from whoop_plus import auth, webhooks
from whoop_plus.auth import Tokens, WhoopError
from whoop_plus.client import WhoopClient

TOKEN_PATH = "/oauth/oauth2/token"
NEW_TOKEN = (200, {"access_token": "access-2", "refresh_token": "refresh-2", "expires_in": 3600, "scope": "offline"})


def test_authorize_url_requests_offline_and_long_state(settings):
    url, state = auth.authorize_url(settings)
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert "offline" in query["scope"][0].split()
    assert len(state) >= 8 and query["state"] == [state]


def test_exchange_code_and_save(settings, transport):
    transport.add("POST", TOKEN_PATH, NEW_TOKEN)
    tokens = auth.exchange_code(settings, "code-1", transport)
    method, _, params, _ = transport.calls[0]
    assert method == "POST" and params["grant_type"] == "authorization_code"
    tokens.save(settings.token_path)
    assert oct(os.stat(settings.token_path).st_mode & 0o777) == "0o600"
    assert Tokens.load(settings.token_path) == tokens


def test_token_error_raises(settings, transport):
    transport.add("POST", TOKEN_PATH, (400, {"error": "invalid_grant"}))
    with pytest.raises(WhoopError):
        auth.exchange_code(settings, "bad", transport)


def test_refresh_keeps_old_refresh_token_if_none_returned(settings, tokens, transport):
    transport.add("POST", TOKEN_PATH, (200, {"access_token": "a2", "expires_in": 3600}))
    assert auth.refresh(settings, tokens, transport).refresh_token == "refresh-1"


def test_pagination_with_next_token(settings, tokens, transport):
    transport.add("GET", "/developer/v2/cycle",
                  (200, {"records": [{"id": 1}], "next_token": "abc"}),
                  (200, {"records": [{"id": 2}], "next_token": None}))
    client = WhoopClient(settings, tokens, transport)
    assert [c["id"] for c in client.cycles(start="s")] == [1, 2]
    assert transport.calls[1][2]["nextToken"] == "abc"
    assert transport.calls[0][2]["limit"] == 25
    assert transport.calls[0][3]["Authorization"] == "Bearer access-1"


def test_401_refreshes_and_retries(settings, tokens, transport):
    saved = []
    transport.add("GET", "/developer/v2/user/profile/basic", (401, None), (200, {"user_id": 7}))
    transport.add("POST", TOKEN_PATH, NEW_TOKEN)
    client = WhoopClient(settings, tokens, transport, on_refresh=saved.append)
    assert client.profile() == {"user_id": 7}
    assert saved[0].refresh_token == "refresh-2"
    assert transport.calls[-1][3]["Authorization"] == "Bearer access-2"


def test_429_backs_off_then_raises(settings, tokens, transport):
    slept = []
    transport.add("GET", "/developer/v2/user/profile/basic", (429, None))
    client = WhoopClient(settings, tokens, transport, sleep=slept.append)
    with pytest.raises(WhoopError) as exc:
        client.profile()
    assert exc.value.status == 429 and slept == [10, 20, 40]


def test_expired_token_refreshed_before_call(settings, transport):
    transport.add("POST", TOKEN_PATH, NEW_TOKEN)
    client = WhoopClient(settings, Tokens("old", "r", time.time() - 1), transport)
    client.body_measurement()
    assert transport.calls[0][0] == "POST"


def test_webhook_signature():
    body, ts = b'{"type":"recovery.updated"}', "1700000000000"
    sig = webhooks.sign(body, ts, "secret")
    assert webhooks.verify(body, ts, sig, "secret", now_ms=1700000001000)
    assert not webhooks.verify(body + b" ", ts, sig, "secret", now_ms=1700000001000)
    assert not webhooks.verify(body, ts, sig, "secret", now_ms=1700000000000 + 10 * 60 * 1000)
    assert not webhooks.verify(body, "nope", sig, "secret")
