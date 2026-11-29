import { mapBackendStatus, nextSubmittable, sanitizeFilename, TERMINAL } from "./queue_core.mjs";

const DB_NAME = "image-to-3d-workbench";
const DB_VERSION = 1;

function requestResult(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export class QueueStore {
  async open() {
    if (this.db) return this.db;
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      db.createObjectStore("jobs", { keyPath: "id" });
      db.createObjectStore("settings");
    };
    this.db = await requestResult(request);
    return this.db;
  }

  async getAll() {
    const db = await this.open();
    return requestResult(db.transaction("jobs").objectStore("jobs").getAll());
  }

  async put(job) {
    const db = await this.open();
    const tx = db.transaction("jobs", "readwrite");
    tx.objectStore("jobs").put(job);
    return new Promise((resolve, reject) => {
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
  }

  async delete(id) {
    const db = await this.open();
    const tx = db.transaction("jobs", "readwrite");
    tx.objectStore("jobs").delete(id);
    return new Promise((resolve, reject) => {
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
  }

  async setting(key, value) {
    const db = await this.open();
    if (arguments.length === 1) return requestResult(db.transaction("settings").objectStore("settings").get(key));
    const tx = db.transaction("settings", "readwrite");
    tx.objectStore("settings").put(value, key);
    return new Promise((resolve, reject) => {
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error);
    });
  }
}

async function jsonOrError(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data);
    const error = new Error(detail || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return data;
}

export class GenerationQueue {
  constructor(getApi, onChange = () => {}) {
    this.getApi = getApi;
    this.onChange = onChange;
    this.store = new QueueStore();
    this.jobs = [];
    this.running = false;
    this.connected = false;
    this.health = null;
    this.busy = false;
    this.pollTimer = null;
    this.uploading = new Set();
  }

  async init() {
    this.jobs = (await this.store.getAll()).sort((a, b) => a.priority - b.priority);
    for (const job of this.jobs) {
      if (job.status === "uploading" && !job.backendId) {
        job.status = "pending";
        await this.store.put(job);
      }
    }
    this.running = Boolean(await this.store.setting("running"));
    this.onChange();
    this.pollTimer = window.setInterval(() => this.tick(), 1500);
    await this.tick();
  }

  async save(job) {
    await this.store.put(job);
    this.onChange();
  }

  async add(name, files, config = {}) {
    if (!files.length || files.length > 12) throw new Error("Mỗi job cần 1–12 ảnh.");
    const now = Date.now();
    const job = {
      id: crypto.randomUUID(), backendId: null, api: null, sessionId: null,
      name: name || files[0].name.replace(/\.[^.]+$/, ""), files: [...files],
      thumbnail: files[0], mask: config.mask || null, viewLabels: config.viewLabels || [],
      mode: files.length > 1 ? "multi_view" : "single", multiAlgo: config.multiAlgo || "stochastic",
      seed: config.seed ?? 1, randomSeed: config.randomSeed ?? false,
      textureSize: config.textureSize ?? 1024, simplify: config.simplify ?? 0.95,
      sparseSteps: config.sparseSteps ?? null, sparseGuidance: config.sparseGuidance ?? null,
      slatSteps: config.slatSteps ?? null, slatGuidance: config.slatGuidance ?? null,
      retentionHours: config.retentionHours ?? 1,
      status: "pending", step: "Chờ gửi lên backend", priority: this.jobs.length,
      createdAt: now, startedAt: null, finishedAt: null, error: null,
      retries: 0, uploadAttempts: 0, outputs: [], nextAttemptAt: 0, localResults: {},
    };
    this.jobs.push(job);
    await this.save(job);
    if (this.running) this.tick();
    return job;
  }

  async update(id, patch) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job) return;
    Object.assign(job, patch);
    await this.save(job);
    return job;
  }

  async duplicate(id) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job) return;
    return this.add(`${job.name} copy`, job.files, job);
  }

  async reorder(id, beforeId) {
    const from = this.jobs.findIndex((job) => job.id === id);
    const to = this.jobs.findIndex((job) => job.id === beforeId);
    if (from < 0 || to < 0 || from === to) return;
    const [item] = this.jobs.splice(from, 1);
    this.jobs.splice(to, 0, item);
    await Promise.all(this.jobs.map((job, index) => { job.priority = index; return this.store.put(job); }));
    this.onChange();
  }

  async remove(id) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job) return;
    if (["uploading", "processing", "post_processing"].includes(job.status)) {
      throw new Error("Job đang chạy; hãy đợi hoàn tất rồi xóa.");
    }
    if (job.status === "queued") await this.cancel(id);
    this.jobs = this.jobs.filter((item) => item.id !== id);
    await this.store.delete(id);
    this.onChange();
  }

  async clearCompleted() {
    for (const job of [...this.jobs]) if (job.status === "completed") await this.remove(job.id);
  }

  async cancel(id) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job || !["draft", "pending", "queued", "interrupted"].includes(job.status)) return;
    if (job.status === "queued" && job.backendId) {
      const response = await fetch(`${job.api}/jobs/${job.backendId}/cancel`, { method: "POST" });
      await jsonOrError(response);
    }
    await this.update(id, { status: "cancelled", step: "Đã hủy", finishedAt: Date.now() });
  }

  async retry(id) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job || !["failed", "interrupted", "cancelled"].includes(job.status)) return;
    // A new request ID is required when intentionally regenerating a finished/failed backend job.
    await this.update(id, { status: "pending", backendId: null, error: null, step: "Chờ gửi lại", retries: job.retries + 1, nextAttemptAt: 0 });
    if (this.running) this.tick();
  }

  async retryAll() {
    for (const job of this.jobs) if (job.status === "failed") await this.retry(job.id);
  }

  async start() {
    this.running = true;
    await this.store.setting("running", true);
    this.onChange();
    this.tick();
  }

  async pause() {
    this.running = false;
    await this.store.setting("running", false);
    this.onChange();
  }

  async tick() {
    if (this.busy) return;
    this.busy = true;
    const wasConnected = this.connected;
    try {
      const api = this.getApi();
      if (!api || new URL(api).hostname === "colab.research.google.com") return;
      const health = await jsonOrError(await fetch(`${api}/health`, { signal: AbortSignal.timeout(8000) }));
      this.connected = true;
      this.health = health;
      for (const job of this.jobs.filter((item) => item.backendId && !TERMINAL.has(item.status))) {
        if (job.api !== api) {
          await this.update(job.id, { status: "interrupted", error: "API đã đổi; có thể gửi lại từ ảnh đã lưu." });
          continue;
        }
        try {
          const response = await fetch(`${api}/jobs/${job.backendId}`, { signal: AbortSignal.timeout(8000) });
          if (response.status === 404) {
            await this.update(job.id, { status: "interrupted", error: "Backend không còn job này." });
            continue;
          }
          const data = await jsonOrError(response);
          const status = mapBackendStatus(data.status);
          if (status !== job.status || data.step !== job.step) {
            await this.update(job.id, {
              status, step: data.step, error: data.error || null,
              startedAt: data.started_at ? data.started_at * 1000 : job.startedAt,
              finishedAt: data.finished_at ? data.finished_at * 1000 : null,
              outputs: data.downloads ? Object.keys(data.downloads) : job.outputs,
              vertices: data.vertices, faces: data.faces, extents: data.extents_xyz,
            });
            if (status === "completed" && await this.store.setting("cacheResults")) {
              this.cacheResults(job.id).catch((error) => this.update(job.id, { error: `Không lưu được bản local: ${error.message}` }));
            }
          }
        } catch (error) {
          if (error.status === 404) continue;
          this.connected = false;
          return;
        }
      }
      if (!this.running || !health.model_loaded) return;
      const active = this.jobs.filter((job) => ["uploading", "queued", "processing", "post_processing"].includes(job.status)).length;
      const capacity = Math.max(0, (health.queue_capacity ?? 8) + 1 - active);
      const job = nextSubmittable(this.jobs, capacity);
      if (job) await this.submit(job, api, health.session_id);
    } catch {
      this.connected = false;
      this.onChange();
    } finally {
      this.busy = false;
      if (this.connected !== wasConnected) this.onChange();
    }
  }

  async submit(job, api, sessionId) {
    await this.update(job.id, { status: "uploading", step: "Đang tải ảnh lên Colab", api, sessionId });
    const data = new FormData();
    job.files.forEach((file) => data.append("files", file, file.name || "image.png"));
    data.append("client_request_id", `${job.id}:${job.retries}`);
    data.append("artifact_name", sanitizeFilename(job.name));
    data.append("multi_algo", job.multiAlgo);
    data.append("seed", String(job.seed));
    data.append("simplify", String(job.simplify));
    data.append("texture_size", String(job.textureSize));
    data.append("retention_hours", String(job.retentionHours));
    for (const [field, value] of [["sparse_steps", job.sparseSteps], ["sparse_guidance", job.sparseGuidance], ["slat_steps", job.slatSteps], ["slat_guidance", job.slatGuidance]]) {
      if (value !== null && value !== undefined && value !== "") data.append(field, String(value));
    }
    try {
      const result = await jsonOrError(await fetch(`${api}/jobs`, { method: "POST", body: data, signal: AbortSignal.timeout(120000) }));
      const reconcile = ["done", "error", "cancelled", "interrupted"].includes(result.status);
      await this.update(job.id, { backendId: result.job_id, status: reconcile ? "queued" : mapBackendStatus(result.status), step: "Đã nhận vào backend", nextAttemptAt: 0 });
    } catch (error) {
      if (error.status === 429 || !error.status || error.status >= 500) {
        const attempts = (job.uploadAttempts || 0) + 1;
        const delay = Math.min(60000, 3000 * 2 ** Math.min(attempts, 4));
        await this.update(job.id, { status: "pending", step: "Chờ thử gửi lại", error: error.message, nextAttemptAt: Date.now() + delay, uploadAttempts: attempts });
      } else {
        await this.update(job.id, { status: "failed", step: "Upload thất bại", error: error.message, finishedAt: Date.now() });
      }
    }
  }

  async download(id, format) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job || job.status !== "completed") throw new Error("Job chưa hoàn thành.");
    const cached = job.localResults?.[format];
    if (cached) return cached;
    const response = await fetch(`${job.api}/jobs/${job.backendId}/download/${format}`);
    if (!response.ok) throw new Error(`Không tải được ${format}: HTTP ${response.status}`);
    return response.blob();
  }

  async cacheResults(id) {
    const job = this.jobs.find((item) => item.id === id);
    if (!job || job.status !== "completed") return;
    const localResults = { ...job.localResults };
    for (const format of job.outputs) localResults[format] = await this.download(id, format);
    await this.update(id, { localResults });
  }
}
