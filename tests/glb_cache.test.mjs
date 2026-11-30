import test from "node:test";
import assert from "node:assert/strict";
import { GlbCache } from "../web_app/frontend/glb_cache.mjs";

test("prefetch and open share one GLB download", async () => {
  let resolveFetch;
  let calls = 0;
  const cache = new GlbCache({ fetchImpl() {
    calls += 1;
    return new Promise((resolve) => { resolveFetch = resolve; });
  } });
  cache.prefetch("job-1", "https://api.example/jobs/job-1/download/glb");
  assert.equal(cache.status("job-1"), "loading");
  const opening = cache.load("job-1", "https://api.example/jobs/job-1/download/glb");
  assert.equal(calls, 1);
  resolveFetch({ ok: true, arrayBuffer: async () => new ArrayBuffer(4) });
  const buffer = await opening;
  assert.equal(buffer.byteLength, 4);
  assert.equal(cache.status("job-1"), "ready");
  assert.equal(await cache.load("job-1", "ignored"), buffer);
  assert.equal(calls, 1);
});

test("GLB cache removes older downloads when memory limit is reached", async () => {
  const cache = new GlbCache({
    maxBytes: 4,
    fetchImpl: async () => ({ ok: true, arrayBuffer: async () => new ArrayBuffer(3) }),
  });
  await cache.load("first", "first.glb");
  await cache.load("second", "second.glb");
  assert.equal(cache.status("first"), "idle");
  assert.equal(cache.status("second"), "ready");
});
