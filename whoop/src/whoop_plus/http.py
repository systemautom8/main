"""Tiny HTTP transport over the standard library, swappable in tests.

A transport takes (method, url, params, headers) and returns (status_code, json_body).
For GET, params go in the query string; for POST they are form-encoded.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

Transport = Callable[[str, str, Mapping[str, Any], Mapping[str, str]], tuple[int, Any]]


def request(method: str, url: str, params: Mapping[str, Any], headers: Mapping[str, str]) -> tuple[int, Any]:
    clean = {k: v for k, v in params.items() if v is not None}
    body = None
    if method == "GET":
        if clean:
            url = f"{url}?{urllib.parse.urlencode(clean)}"
    else:
        body = urllib.parse.urlencode(clean).encode()
    req = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as err:
        raw = err.read().decode()
        try:
            return err.code, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return err.code, {"error": raw}
