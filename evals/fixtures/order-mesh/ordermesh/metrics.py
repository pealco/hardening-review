from __future__ import annotations


def emit(name: str, **tags: object) -> None:
    """Best-effort stats emitter (harmless decoy)."""
    try:
        _ = (name, tags)
    except Exception:
        pass
