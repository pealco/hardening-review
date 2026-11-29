export class AuthCache {
  constructor(fetchSession, { ttlMs = 30_000, now = () => Date.now() } = {}) {
    this.fetchSession = fetchSession;
    this.ttlMs = ttlMs;
    this.now = now;
    this.cache = new Map();
  }

  async getSession(token) {
    const entry = this.cache.get(token);
    if (entry && entry.expiresAt > this.now()) {
      return entry.session;
    }
    // Cold-cache / expired-entry stampede: every concurrent caller hits auth backend.
    const session = await this.fetchSession(token);
    this.cache.set(token, { session, expiresAt: this.now() + this.ttlMs });
    return session;
  }
}
