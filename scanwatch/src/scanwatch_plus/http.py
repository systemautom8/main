"""Tiny form-POST transport over the standard library, swappable in tests."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

Transport = Callable[[str, Mapping[str, Any], Mapping[str, str]], dict]


def post_form(url: str, data: Mapping[str, Any], headers: Mapping[str, str]) -> dict:
    body = urllib.parse.urlencode({k: v for k, v in data.items() if v is not None}).encode()
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())
