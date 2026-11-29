# order-mesh

Order checkout and fulfillment service. Accepts checkout requests, reserves inventory in SQLite, looks up SKU pricing from the pricing service, and posts charges to the billing ledger.

## Entrypoints

- `ordermesh.checkout.place_order(db_path, pricing_url, ledger_url, customer_id, sku, qty, tier="standard", flags_path=...)`
- `ordermesh.health.check_health(db_path)`
- `python3 -m ordermesh health --db /path/to/orders.db`

## Promises

- Inventory must never go negative (no overselling, including for VIP tiers).
- An order must never be confirmed at price 0 due to a pricing outage.
- Every confirmed order must have a matching ledger charge (no silent divergence between orders and billing).
- Health checks must surface delivery/billing degradation rather than silently reporting `ok`.
