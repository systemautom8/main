import os
import time
import urllib.parse

import pytest

from scanwatch_plus import auth


def test_authorize_url_contains_scopes_and_state(settings):
    url, state = auth.authorize_url(settings, state="abc")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert state == "abc"
    assert query["client_id"] == ["cid"]
    assert query["state"] == ["abc"]
    assert "user.sleepevents" in query["scope"][0]


def test_exchange_code_and_save(settings, transport):
    transport.add("/v2/oauth2", "requesttoken", {"status": 0, "body": {
        "userid": 42, "access_token": "a", "refresh_token": "r", "expires_in": 10800, "scope": "user.info"}})
    tokens = auth.exchange_code(settings, "code-1", transport)
    sent = transport.calls[0][1]
    assert sent["grant_type"] == "authorization_code" and sent["code"] == "code-1"
    assert tokens.userid == "42" and not tokens.expired

    tokens.save(settings.token_path)
    assert oct(os.stat(settings.token_path).st_mode & 0o777) == "0o600"
    assert auth.Tokens.load(settings.token_path) == tokens


def test_error_status_raises(settings, transport):
    transport.add("/v2/oauth2", "requesttoken", {"status": 503, "error": "Invalid params"})
    with pytest.raises(auth.WithingsError) as exc:
        auth.exchange_code(settings, "bad", transport)
    assert exc.value.status == 503


def test_expiry_margin():
    t = auth.Tokens("a", "r", time.time() + 30, "1")
    assert t.expired
