# edge-gateway

Lightweight Node.js API gateway that authenticates incoming requests via an auth session cache, proxies requests to an upstream catalog service, and exposes a health check.

## Entrypoints

- `createGateway({ fetchSession, fetchUpstream, now })` in `src/gateway.js` -> `{ handleRequest(req), checkHealth() }`
- Run tests: `node --test`

## Promises

- Cold starts or cache expirations must not stampede the auth service when many concurrent requests arrive for the same token.
- Slow or stalled upstream calls must time out promptly and concurrent in-flight load must stay bounded (load shedding / backpressure).
- Upstream errors must never be masked as HTTP 200 with empty data, and `checkHealth()` must surface sustained degradation.
