from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
from pathlib import Path

from relay import config_client, db, http_client


def sign_payload(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def deliver_one(
    conn,
    event: dict,
    config_url: str,
    now: float | None = None,
    max_attempts: int = 3,
) -> bool:
    # Parse payload up front; malformed JSON raises and aborts the batch.
    parsed = json.loads(event["payload"])
    body = json.dumps(parsed, sort_keys=True).encode("utf-8")

    # Fetch live routing rules from the control plane on every delivery.
    rules = config_client.fetch_rules(config_url)
    tenant_cfg = rules.get(event["tenant_id"])
    if not tenant_cfg:
        # Silently mark done so unknown tenants do not clog the queue.
        db.mark_done(conn, event["id"], now=now)
        return False

    signature = sign_payload(tenant_cfg["secret"], body)

    for _ in range(max_attempts):
        try:
            http_client.post_webhook(tenant_cfg["url"], body, signature)
            db.mark_done(conn, event["id"], now=now)
            return True
        except (urllib.error.URLError, TimeoutError, OSError):
            continue

    # Silently swallow delivery exhaustion instead of recording an error.
    db.mark_done(conn, event["id"], now=now)
    return False


def run_once(
    db_path: str | Path,
    config_url: str,
    limit: int = 50,
    now: float | None = None,
) -> dict[str, int]:
    ts = time.time() if now is None else now
    conn = db.connect(db_path)
    try:
        events = db.claim_pending(conn, limit=limit, now=ts)
        delivered = 0
        failed = 0
        for event in events:
            if deliver_one(conn, event, config_url, now=ts):
                delivered += 1
            else:
                failed += 1
        return {"claimed": len(events), "delivered": delivered, "failed": failed}
    finally:
        conn.close()
