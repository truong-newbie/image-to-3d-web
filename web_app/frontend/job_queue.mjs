const STORAGE_KEY = "trellis_jobs_v1";
const MAX_ACTIVE_JOBS = 4;
const POLL_INTERVAL_MS = 1500;
const MAX_SAVED_AGE_MS = 24 * 60 * 60 * 1000;

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class JobQueue {
  constructor({ fetchImpl = (...args) => globalThis.fetch(...args), storage = localStorage, onChange = () => {}, onError = () => {}, pollIntervalMs = POLL_INTERVAL_MS } = {}) {
    this.fetchImpl = fetchImpl;
    this.storage = storage;
    this.onChange = onChange;
    this.onError = onError;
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
    this.items.filter((item) => ["queued", "processing", "submitting", "connection_lost", "cancelling"].includes(item.status))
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
      this.pending.push({
        item,
        files: task.files,
        multiAlgo: task.multiAlgo,
        extraFields: task.extraFields || null,
      });
    }
    this._emit();
    this._pump();
  }

  retry(item) {
    if (!item?.job_id || item.removed || item.status !== "connection_lost") return;
    this._resume(item);
  }

  async _deleteRemote(item, jobId = item.job_id) {
    const response = await this.fetchImpl(`${item.api}/jobs/${jobId}`, { method: "DELETE" });
    if (response.status === 404) return { status: "deleted" };
    if (!response.ok) throw new Error(`Colab chưa xóa được job (HTTP ${response.status}). Hãy chạy lại Cell 3.`);
    return response.json();
  }

  async remove(item) {
    const index = this.items.indexOf(item);
    if (index < 0) return;
    item.removed = true;
    this.items.splice(index, 1);
    this.pending = this.pending.filter((task) => task.item !== item);
    this._emit();
    if (item.job_id && item.status !== "cancelled") await this._deleteRemote(item);
  }

  async cancel(item) {
    if (!this.items.includes(item) || item.removed || ["done", "error", "expired", "cancelled", "cancelling"].includes(item.status)) return;
    const previousStatus = item.status;
    item.cancelRequested = true;
    this.pending = this.pending.filter((task) => task.item !== item);
    item.status = item.job_id || previousStatus === "submitting" ? "cancelling" : "cancelled";
    item.step = item.status === "cancelling" ? "Đang hủy trên Colab..." : "Đã hủy.";
    this._emit();
    if (!item.job_id) return;
    try {
      const result = await this._deleteRemote(item);
      if (item.status === "cancelled") return;
      item.status = result.status === "cancel_requested" ? "cancelling" : "cancelled";
      item.step = item.status === "cancelling" ? "Đợi lượt xử lý GPU hiện tại kết thúc để hủy..." : "Đã hủy.";
      this._emit();
      if (item.status === "cancelling" && previousStatus === "connection_lost") this._resume(item);
    } catch (error) {
      item.cancelRequested = false;
      item.status = previousStatus;
      item.step = error.message;
      this._emit();
      throw error;
    }
  }

  async rename(item, name) {
    const next = String(name || "").trim();
    if (!next || next.length > 120) throw new Error("Tên job phải có 1–120 ký tự.");
    if (!this.items.includes(item)) return;
    if (item.job_id && !["expired", "cancelled", "cancelling"].includes(item.status)) {
      const response = await this.fetchImpl(`${item.api}/jobs/${item.job_id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: next }),
      });
      if (!response.ok) throw new Error(`Không đổi được tên job trên Colab (HTTP ${response.status}).`);
      item.label = (await response.json()).name || next;
    } else {
      item.label = next;
    }
    this._emit();
  }

  async reorder(source, target) {
    if (!source || !target || !this.items.includes(source) || !this.items.includes(target) || source === target || source.api !== target.api || source.status !== target.status || !["waiting", "queued"].includes(source.status)) return;
    const before = [...this.items];
    const movingDown = this.items.indexOf(source) < this.items.indexOf(target);
    this.items.splice(this.items.indexOf(source), 1);
    this.items.splice(this.items.indexOf(target) + Number(movingDown), 0, source);
    this.pending.sort((a, b) => this.items.indexOf(a.item) - this.items.indexOf(b.item));
    this._emit();
    if (source.status !== "queued") return;
    const jobIds = this.items.filter((item) => item.api === source.api && item.status === "queued" && item.job_id).map((item) => item.job_id);
    try {
      const response = await this.fetchImpl(`${source.api}/jobs/order`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ job_ids: jobIds }),
      });
      if (!response.ok) throw new Error(`Colab chưa đổi được thứ tự (HTTP ${response.status}). Hãy chạy lại Cell 3.`);
      const result = await response.json();
      if (!result.job_ids?.includes(source.job_id) || !result.job_ids.includes(target.job_id)) {
        throw new Error("Một job đã bắt đầu xử lý nên không thể đổi thứ tự.");
      }
    } catch (error) {
      this.items = before;
      this._emit();
      throw error;
    }
  }

  _resume(item) {
    this.active += 1;
    if (!item.cancelRequested) {
      item.status = "queued";
      item.step = "Đang nối lại tiến độ...";
    }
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

  async _submitAndPoll({ item, files, multiAlgo, extraFields }) {
    try {
      for (;;) {
        if (item.removed || item.cancelRequested) return;
        const form = new FormData();
        files.forEach((file) => form.append("files", file));
        form.append("name", item.label);
        if (files.length > 1 && multiAlgo) form.append("multi_algo", multiAlgo);
        if (extraFields && typeof extraFields === "object") {
          Object.entries(extraFields).forEach(([key, value]) => {
            if (value !== undefined && value !== null && value !== "") {
              form.append(key, String(value));
            }
          });
        }
        item.status = "submitting";
        item.step = "Đang gửi ảnh lên Colab...";
        this._emit();
        const response = await this.fetchImpl(`${item.api}/jobs`, { method: "POST", body: form });
        if (response.status === 429) {
          if (item.removed) return;
          if (item.cancelRequested) {
            item.status = "cancelled";
            item.step = "Đã hủy.";
            this._emit();
            return;
          }
          item.status = "waiting";
          item.step = "Colab đang đầy, sẽ tự gửi lại...";
          this._emit();
          for (let elapsed = 0; elapsed < 5000 && !item.removed && !item.cancelRequested; elapsed += 250) await wait(250);
          continue;
        }
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(body.detail || `Không gửi được job (HTTP ${response.status}).`);
        }
        const body = await response.json();
        if (!body.job_id) throw new Error("Colab không trả về mã job.");
        item.job_id = body.job_id;
        if (item.removed || item.cancelRequested) {
          try {
            const result = await this._deleteRemote(item);
            if (!item.removed) {
              item.status = result.status === "cancel_requested" ? "cancelling" : "cancelled";
              item.step = item.status === "cancelling" ? "Đợi lượt xử lý GPU hiện tại kết thúc để hủy..." : "Đã hủy.";
              this._emit();
              if (item.status === "cancelling") await this._poll(item, true);
            }
          } catch (error) {
            this.onError(error);
          }
          return;
        }
        if (body.name && body.name !== item.label) await this.rename(item, item.label);
        item.status = "queued";
        item.step = "Đang chờ GPU...";
        this._emit();
        break;
      }
      await this._poll(item, true);
    } catch (error) {
      if (item.removed) return;
      if (item.cancelRequested) {
        item.status = "cancelled";
        item.step = "Đã hủy.";
        this._emit();
        return;
      }
      item.status = item.job_id ? "connection_lost" : "error";
      item.error = error.message || "Không xử lý được job.";
      item.step = item.error;
      this._emit();
    }
  }

  async _poll(item, delayFirst) {
    let failures = 0;
    while (true) {
      if (item.removed || item.status === "cancelled") return;
      if (delayFirst) await wait(this.pollIntervalMs);
      if (item.removed || item.status === "cancelled") return;
      delayFirst = true;
      try {
        const response = await this.fetchImpl(`${item.api}/jobs/${item.job_id}`);
        if (item.removed) return;
        if (response.status === 404) {
          item.status = item.cancelRequested ? "cancelled" : "expired";
          item.step = item.cancelRequested ? "Đã hủy." : "Job đã hết hạn trên Colab.";
          this._emit();
          return;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const job = await response.json();
        failures = 0;
        if (item.cancelRequested) {
          item.status = "cancelling";
          item.step = "Đợi lượt xử lý GPU hiện tại kết thúc để hủy...";
          this._emit();
          continue;
        }
        item.status = job.status;
        if (job.name) item.label = job.name;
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
        if (item.removed) return;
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
        cancelRequested: item.cancelRequested,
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
