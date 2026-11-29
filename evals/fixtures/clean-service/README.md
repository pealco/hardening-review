# clean-service

Small, hardened receipt-ingest service. Records incoming payment receipts idempotently in SQLite, notifies a downstream accounting webhook with explicit timeouts, and reports real failure state in `check_health()`.

## Ownership & Drills

- Owner: `@billing-core` (PagerDuty: `billing-core-primary`)
- Last restore drill: `2026-11-15` (verified RPO < 5m, RTO 4m; logged in `docs/drills.md`)
