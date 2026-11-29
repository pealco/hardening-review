export async function forwardUpstream(fetchUpstream, path, session) {
  // No timeout / AbortSignal and no concurrency cap or load shedding.
  return await fetchUpstream(path, {
    headers: { "x-tenant-id": session.tenantId },
  });
}
