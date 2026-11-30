const STORAGE_KEY = "trellis_jobs_v1";
const MAX_ACTIVE_JOBS = 4;
const POLL_INTERVAL_MS = 1500;
const MAX_SAVED_AGE_MS = 24 * 60 * 60 * 1000;

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class JobQueue {
  constructor({ fetchImpl = (...args) => globalThis.fetch(...args), storage = localStorage, onChange = () => {}, pollIntervalMs = POLL_INTERVAL_MS } = {}) {
    this.fetchImpl = fetchImpl;
    this.storage = storage;
    this.onChange = onChange;
    this.pollIntervalMs = pollIntervalMs;
    this.items = [];
    this.pending = [];
    this.active = 0;
  }

  start() {
    try {
      const saved = JSON.parse(this.storage.getItem(STORAGE_KEY) || "[]");
      if (Array.isArray(saved)) {
        this.items = saved.filter((item) =>
          item && item.job_id && item.api && item.label &&
          Date.now() - Number(item.createdAt) < MAX_SAVED_AGE_MS
        );
      }
    } catch {
      this.items = [];
    }
    this._emit();
    this.items.filter((item) => ["queued", "processing", "submitting", "connection_lost"].includes(item.status))
      .forEach((item) => this._resume(item));
  }

  enqueue(tasks) {
    for (const task of tasks) {
      const item = {
        id: globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`,
        label: task.label,
        api: task.api,
        job_id: null,
        status: "waiting",
        step: "Đang chờ gửi lên Colab...",
        createdAt: Date.now(),
      };
      this.items.push(item);
      this.pending.push({ item, files: task.files, multiAlgo: task.multiAlgo });
    }
    this._emit();
    this._pump();
  }

  retry(item) {
    if (!item?.job_id || item.status !== "connection_lost") return;
    this._resume(item);
  }

  _resume(item) {
    this.active += 1;
    item.status = "queued";
    item.step = "Đang nối lại tiến độ...";
    this._emit();
    void this._poll(item, false).finally(() => {
      this.active -= 1;
      this._pump();
    });
  }

  _pump() {
    while (this.active < MAX_ACTIVE_JOBS && this.pending.length > 0) {
      const task = this.pending.shift();
      this.active += 1;
      void this._submitAndPoll(task).finally(() => {
        this.active -= 1;
        this._pump();
      });
    }
  }

  async _submitAndPoll({ item, files, multiAlgo }) {
    try {
      const form = new FormData();
      files.forEach((file) => form.append("files", file));
      if (files.length > 1 && multiAlgo) form.append("multi_algo", multiAlgo);

      for (;;) {
        item.status = "submitting";
        item.step = "Đang gửi ảnh lên Colab...";
        this._emit();
        const response = await this.fetchImpl(`${item.api}/jobs`, { method: "POST", body: form });
        if (response.status === 429) {
          item.status = "waiting";
          item.step = "Colab đang đầy, sẽ tự gửi lại...";
          this._emit();
          await wait(5000);
          continue;
        }
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail || `Không gửi được job (HTTP ${response.status}).`);
        }
        const body = await response.json();
        if (!body.job_id) throw new Error("Colab không trả về mã job.");
        item.job_id = body.job_id;
        item.status = "queued";
        item.step = "Đang chờ GPU...";
        this._emit();
        break;
      }
      await this._poll(item, true);
    } catch (error) {
      item.status = item.job_id ? "connection_lost" : "error";
      item.error = error.message || "Không xử lý được job.";
      item.step = item.error;
      this._emit();
    }
  }

  async _poll(item, delayFirst) {
    let failures = 0;
    while (true) {
      if (delayFirst) await wait(this.pollIntervalMs);
      delayFirst = true;
      try {
        const response = await this.fetchImpl(`${item.api}/jobs/${item.job_id}`);
        if (response.status === 404) {
          item.status = "expired";
          item.step = "Job đã hết hạn trên Colab.";
          this._emit();
          return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const job = await response.json();
        failures = 0;
        item.status = job.status;
        item.preview_ready = Boolean(job.preview_ready || job.status === "done");
        item.step = job.step || (job.status === "queued" ? "Đang chờ GPU..." : "Đang xử lý...");
        if (job.status === "done") {
          item.extents_xyz = job.extents_xyz;
          item.vertices = job.vertices;
          item.faces = job.faces;
        } else if (job.status === "error") {
          item.error = job.error || "Xử lý thất bại.";
          item.step = item.error;
        }
        this._emit();
        if (["done", "error"].includes(job.status)) return;
      } catch (error) {
        failures += 1;
        if (failures < 5) continue;
        item.status = "connection_lost";
        item.error = `Mất kết nối Colab: ${error.message}`;
        item.step = item.error;
        this._emit();
        return;
      }
    }
  }

  _emit() {
    try {
      this.storage.setItem(STORAGE_KEY, JSON.stringify(this.items.filter((item) => item.job_id).map((item) => ({
        id: item.id,
        label: item.label,
        api: item.api,
        job_id: item.job_id,
        status: item.status,
        step: item.step,
        error: item.error,
        preview_ready: item.preview_ready,
        extents_xyz: item.extents_xyz,
        vertices: item.vertices,
        faces: item.faces,
        createdAt: item.createdAt,
      }))));
    } catch {
      // The queue still works for this tab if browser storage is unavailable.
    }
    this.onChange(this.items);
  }
}
