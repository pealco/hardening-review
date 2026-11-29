import test from "node:test";
import assert from "node:assert/strict";
import { createGateway } from "../src/gateway.js";

test("handles a single healthy request", async () => {
  const gw = createGateway({
    fetchSession: async () => ({ tenantId: "t1", userId: "u1" }),
    fetchUpstream: async () => ({ status: 200, body: { items: ["a", "b"] } }),
  });
  const res = await gw.handleRequest({ path: "/items", headers: { authorization: "tok-1" } });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.items, ["a", "b"]);
  assert.equal(gw.checkHealth().status, "ok");
});
