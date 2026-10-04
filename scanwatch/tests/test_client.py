import time

from scanwatch_plus.auth import Tokens
from scanwatch_plus.client import WithingsClient

NEW_TOKEN = {"status": 0, "body": {"userid": 42, "access_token": "access-2", "refresh_token": "refresh-2",
                                   "expires_in": 10800}}


def test_pagination_follows_more_and_offset(settings, tokens, transport):
    transport.add("/measure", "getmeas",
                  {"status": 0, "body": {"measuregrps": [{"grpid": 1}], "more": 1, "offset": 7}},
                  {"status": 0, "body": {"measuregrps": [{"grpid": 2}], "more": 0}})
    client = WithingsClient(settings, tokens, transport)
    assert [g["grpid"] for g in client.measure_groups(lastupdate=1)] == [1, 2]
    assert transport.calls[1][1]["offset"] == 7
    assert transport.calls[0][2]["Authorization"] == "Bearer access-1"


def test_refreshes_on_401_and_retries(settings, tokens, transport):
    saved = []
    transport.add("/v2/sleep", "getsummary",
                  {"status": 401, "error": "invalid token"},
                  {"status": 0, "body": {"series": [{"date": "2026-10-01"}]}})
    transport.add("/v2/oauth2", "requesttoken", NEW_TOKEN)
    client = WithingsClient(settings, tokens, transport, on_refresh=saved.append)
    assert list(client.sleep_summaries("2026-10-01", "2026-10-02")) == [{"date": "2026-10-01"}]
    assert saved and saved[0].access_token == "access-2"
    assert transport.calls[-1][2]["Authorization"] == "Bearer access-2"


def test_refreshes_expired_token_before_call(settings, transport):
    transport.add("/v2/oauth2", "requesttoken", NEW_TOKEN)
    client = WithingsClient(settings, Tokens("old", "r", time.time() - 1, "42"), transport)
    client.intraday(0, 10)
    assert transport.calls[0][1]["action"] == "requesttoken"
    assert transport.calls[1][2]["Authorization"] == "Bearer access-2"
