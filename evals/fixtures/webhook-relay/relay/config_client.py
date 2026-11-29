from __future__ import annotations

import json
import urllib.request


def fetch_rules(config_url: str, timeout: float = 5.0) -> dict[str, dict[str, str]]:
    """Fetch tenant routing rules from the control-plane config service."""
    with urllib.request.urlopen(config_url, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("tenants", {})
