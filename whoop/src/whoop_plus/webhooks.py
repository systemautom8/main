"""Verify WHOOP webhook deliveries, so a receiver can trigger a sync when new data is scored.

WHOOP signs each delivery: X-WHOOP-Signature = base64(HMAC-SHA256(timestamp + raw_body, client_secret)),
with the timestamp (milliseconds) in X-WHOOP-Signature-Timestamp.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

MAX_SKEW_MS = 5 * 60 * 1000


def sign(raw_body: bytes, timestamp: str, client_secret: str) -> str:
    digest = hmac.new(client_secret.encode(), timestamp.encode() + raw_body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def verify(raw_body: bytes, timestamp: str, signature: str, client_secret: str, now_ms: int | None = None) -> bool:
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    try:
        if abs(now_ms - int(timestamp)) > MAX_SKEW_MS:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(sign(raw_body, timestamp, client_secret), signature)
