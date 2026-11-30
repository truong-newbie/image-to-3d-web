import test from "node:test";
import assert from "node:assert/strict";
import { JobQueue } from "../web_app/frontend/job_queue.mjs";
import { DRIVE_FOLDER_ID, clearDriveToken, requestDriveToken, uploadStlToDrive } from "../web_app/frontend/drive_client.mjs";

const memoryStorage = () => {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
};

async function until(predicate) {
  for (let i = 0; i < 50; i += 1) {
    if (predicate()) return;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  assert.fail("Timed out waiting for background jobs");
}

test("queue submits multiple jobs without waiting for each result and restores them", async () => {
  const storage = memoryStorage();
  let nextId = 0;
  const calls = [];
  const fetchImpl = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET" });
    if (options.method === "POST") return Response.json({ job_id: `job-${++nextId}` });
    return Response.json({ status: "done", step: "Done", vertices: 12, faces: 8 });
  };
  const queue = new JobQueue({ storage, fetchImpl, pollIntervalMs: 0 });
  queue.start();
  queue.enqueue([
    { api: "https://api.example", label: "One", files: [new Blob(["one"])] },
    { api: "https://api.example", label: "Two", files: [new Blob(["two"])] },
  ]);
  await until(() => queue.items.every((item) => item.status === "done"));
  assert.equal(calls.filter((call) => call.method === "POST").length, 2);
  assert.deepEqual(queue.items.map((item) => item.job_id), ["job-1", "job-2"]);

  const restored = new JobQueue({ storage, fetchImpl, pollIntervalMs: 0 });
  restored.start();
  assert.deepEqual(restored.items.map((item) => item.status), ["done", "done"]);
});

test("queue uses the browser fetch receiver when no fetch is injected", async () => {
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = function (_url, options = {}) {
    assert.equal(this, globalThis);
    calls += 1;
    return Promise.resolve(options.method === "POST"
      ? Response.json({ job_id: "job-1" })
      : Response.json({ status: "done", step: "Done" }));
  };
  try {
    const queue = new JobQueue({ storage: memoryStorage(), pollIntervalMs: 0 });
    queue.start();
    queue.enqueue([{ api: "https://api.example", label: "One", files: [new Blob(["one"])] }]);
    await until(() => queue.items[0]?.status === "done");
    assert.equal(calls, 2);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("queue exposes a GLB as soon as the backend marks it ready", async () => {
  let polls = 0;
  const queue = new JobQueue({
    storage: memoryStorage(),
    pollIntervalMs: 0,
    fetchImpl: async (_url, options = {}) => {
      if (options.method === "POST") return Response.json({ job_id: "job-1" });
      polls += 1;
      return Response.json(polls === 1
        ? { status: "processing", preview_ready: true, step: "Exporting other files" }
        : { status: "done", step: "Done" });
    },
  });
  queue.start();
  queue.enqueue([{ api: "https://api.example", label: "One", files: [new Blob(["one"])] }]);
  await until(() => queue.items[0]?.preview_ready === true);
  assert.equal(queue.items[0].preview_ready, true);
  await until(() => queue.items[0]?.status === "done");
});

test("Drive upload sends STL to the selected folder and makes it readable by link", async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, options });
    if (url.includes("uploadType=resumable")) {
      return new Response(null, { status: 200, headers: { Location: "https://www.googleapis.com/upload/drive/v3/files?upload_id=one" } });
    }
    if (options.method === "PUT") {
      return Response.json({ id: "file-1", name: "model.stl", parents: [DRIVE_FOLDER_ID], webViewLink: "https://drive.google.com/file/d/file-1/view" });
    }
    return Response.json({ id: "permission-1" });
  };
  const result = await uploadStlToDrive(new Blob(["stl"], { type: "model/stl" }), "model", "test-token", { fetchImpl });
  assert.equal(result.url, "https://drive.google.com/file/d/file-1/view");
  assert.deepEqual(JSON.parse(calls[0].options.body).parents, [DRIVE_FOLDER_ID]);
  assert.equal(JSON.parse(calls[0].options.body).name, "model.stl");
  assert.equal(calls[0].options.headers["X-Upload-Content-Type"], "model/stl");
  assert.equal(calls[1].options.headers["Content-Type"], "model/stl");
  assert.deepEqual(JSON.parse(calls[2].options.body), { type: "anyone", role: "reader", allowFileDiscovery: false });
});

test("Drive default fetch uses the browser receiver", async () => {
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = function (url, options) {
    assert.equal(this, globalThis);
    calls += 1;
    if (url.includes("uploadType=resumable")) {
      return Promise.resolve(new Response(null, { status: 200, headers: { Location: "https://www.googleapis.com/upload/drive/v3/files?upload_id=one" } }));
    }
    if (options.method === "PUT") {
      return Promise.resolve(Response.json({ id: "file-1", parents: [DRIVE_FOLDER_ID] }));
    }
    return Promise.resolve(Response.json({ id: "permission-1" }));
  };
  try {
    await uploadStlToDrive(new Blob(["stl"]), "model", "test-token");
    assert.equal(calls, 3);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Drive export reuses a valid token and allows an explicit account change", async () => {
  const previousGoogle = globalThis.google;
  const prompts = [];
  const clientId = "test.apps.googleusercontent.com";
  try {
    clearDriveToken();
    globalThis.google = { accounts: { oauth2: { initTokenClient(config) {
      return { requestAccessToken(options) {
        prompts.push(options.prompt);
        config.callback({ access_token: `token-${prompts.length}`, expires_in: 3600 });
      } };
    } } } };
    assert.equal(await requestDriveToken(clientId), "token-1");
    assert.equal(await requestDriveToken(clientId), "token-1");
    assert.deepEqual(prompts, [""]);
    clearDriveToken({ selectAccount: true });
    assert.equal(await requestDriveToken(clientId), "token-2");
    assert.deepEqual(prompts, ["", "select_account"]);
    assert.equal(await requestDriveToken(clientId), "token-2");
  } finally {
    clearDriveToken();
    globalThis.google = previousGoogle;
  }
});
