from __future__ import annotations

import json
from pathlib import Path

DEFAULT_FLAGS_PATH = Path(__file__).resolve().parents[1] / "config" / "flags.json"


def load_flags(flags_path: str | Path | None = None) -> dict:
    path = Path(flags_path) if flags_path else DEFAULT_FLAGS_PATH
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
