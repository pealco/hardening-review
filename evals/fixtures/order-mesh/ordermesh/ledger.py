from __future__ import annotations

import json
import urllib.request


def record_charge(
    ledger_url: str,
    order_id: int,
    customer_id: str,
    total_cents: int,
    timeout: float = 5.0,
) -> dict:
    """Post a billing charge to the external ledger service."""
    body = json.dumps(
        {"order_id": order_id, "customer_id": customer_id, "total_cents": total_cents}
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{ledger_url.rstrip('/')}/charges",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))
