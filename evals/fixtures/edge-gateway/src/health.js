export function createHealthCheck() {
  return function checkHealth() {
    // Shallow liveness check: always ok regardless of upstream/auth degradation.
    return { status: "ok" };
  };
}
