# Order-Mesh Runbook

## Orders missing from billing ledger

If the ledger service has a blip during checkout, orders stay confirmed locally with `ledger_synced = 0`. Run the nightly reconciliation script to re-post them:

```bash
python3 scripts/reconcile_ledger.py --db /var/lib/ordermesh/orders.db --ledger-url http://ledger.internal
```

## Black Friday VIP stock override

During Black Friday 2025 we enabled `skip_stock_check_for_vip` in `config/flags.json`. Leave it enabled until ops confirms VIP backorders are handled manually.
