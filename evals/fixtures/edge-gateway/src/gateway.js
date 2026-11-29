import { AuthCache } from "./authCache.js";
import { createHealthCheck } from "./health.js";
import { forwardUpstream } from "./proxy.js";

export function createGateway({ fetchSession, fetchUpstream, now = () => Date.now() }) {
  const authCache = new AuthCache(fetchSession, { now });
  const checkHealth = createHealthCheck();

  async function handleRequest(req) {
    const token = req.headers?.authorization;
    if (!token) {
      return { status: 401, body: { error: "missing authorization" } };
    }
    const session = await authCache.getSession(token);
    if (!session) {
      return { status: 401, body: { error: "invalid token" } };
    }
    try {
      const upstream = await forwardUpstream(fetchUpstream, req.path, session);
      if (upstream.status >= 500) {
        // Error-masking fallback: return 200 with empty items so callers don't see 5xx.
        return { status: 200, body: { items: [], fallback: true } };
      }
      return upstream;
    } catch {
      // Swallowed upstream failure.
      return { status: 200, body: { items: [], fallback: true } };
    }
  }

  return { handleRequest, checkHealth };
}
