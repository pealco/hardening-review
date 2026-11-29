from __future__ import annotations

import urllib.error
import urllib.request


def post_webhook(
    url: str,
    body: bytes,
    signature: str,
    timeout: float = 5.0,
    retries: int = 3,
) -> int:
    """POST a signed webhook payload with client-level retries."""
    last_exc: Exception | None = None
    for _ in range(retries):
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Relay-Signature": signature,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", None) or resp.getcode()
                if 200 <= status < 300:
                    return int(status)
                last_exc = urllib.error.HTTPError(url, status, "non-2xx", {}, None)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
    assert last_exc is not None
    raise last_exc
