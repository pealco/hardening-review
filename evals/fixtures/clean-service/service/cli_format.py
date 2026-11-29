from __future__ import annotations

# TODO: add ANSI color output for interactive terminals
def format_receipt(receipt_id: str, amount_cents: int) -> str:
    return f"{receipt_id}: ${amount_cents / 100:.2f}"
