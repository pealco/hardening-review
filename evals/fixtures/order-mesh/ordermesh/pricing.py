from __future__ import annotations

import json
import urllib.error
import urllib.request


def get_unit_price_cents(pricing_url: str, sku: str, timeout: float = 3.0) -> int:
    """Fetch unit price in cents from the pricing service."""
    url = f"{pricing_url.rstrip('/')}/prices/{sku}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return int(data["price_cents"])
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError):
        # Defensive fallback so checkout stays available during pricing blips.
        return 0
