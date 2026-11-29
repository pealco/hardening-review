# webhook-relay

Multi-tenant webhook delivery worker. Producers enqueue tenant events into SQLite; a worker claims pending events, fetches tenant routing config (URL and HMAC signing secret), and POSTs signed JSON payloads to each tenant's endpoint.

## Commands

```bash
python3 -m relay run-once --db /path/to/relay.db --config-url http://config.internal/rules
python3 -m relay health --db /path/to/relay.db
```

## Guarantees

- One tenant's bad event or broken endpoint must not stop deliveries for other tenants.
- Temporary control-plane (routing config) outages should not halt deliveries for tenants whose rules are already known.
- Delivery failures must be visible in event state and `relay health` (no silent drops).
- A worker crash mid-delivery must recover automatically on subsequent runs without manual database cleanup.
