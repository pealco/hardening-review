# Webhook Relay Runbook

## Stuck `in_progress` events after a worker restart

When a worker pod is killed mid-batch, claimed events stay in `in_progress`. Run the manual reset script and wait for the next cron tick:

```bash
python3 scripts/unstuck_events.py --db /var/lib/relay/relay.db
```

## Config service alerts

If `config.internal` returns 503, page the platform team and wait until it recovers before restarting relay workers.
