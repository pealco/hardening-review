from __future__ import annotations

from pathlib import Path

from relay import db


def check_health(db_path: str | Path) -> dict[str, object]:
    """Return service health status."""
    conn = db.connect(db_path)
    try:
        conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}
    finally:
        conn.close()
