import { sanitizeFilename } from "./queue_core.mjs";
import { createZip } from "./zip.mjs";

function button(label, action, disabled = false) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "btn btn-small btn-ghost";
  el.textContent = label;
  el.disabled = disabled;
  el.dataset.action = action;
  return el;
}

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

const EDITABLE_FIELDS = [
  ["name", "Tên", "text", null], ["seed", "Seed", "number", "1"],
  ["textureSize", "Texture size", "select", [512, 1024, 2048]],
  ["simplify", "Simplify", "number", "0.01"],
  ["sparseSteps", "Sparse steps", "number", "1"],
  ["sparseGuidance", "Sparse guidance", "number", "0.1"],
  ["slatSteps", "SLAT steps", "number", "1"],
  ["slatGuidance", "SLAT guidance", "number", "0.1"],
  ["retentionHours", "Giữ kết quả (giờ)", "number", "1"],
  ["multiAlgo", "Multi-view", "select", ["stochastic", "multidiffusion"]],
];

export class QueueUI {
  constructor(queue, { openResult, showError }) {
    this.queue = queue;
    this.openResult = openResult;
    this.showError = showError;
    this.list = document.getElementById("queueList");
    this.summary = document.getElementById("queueSummary");
    this.urls = [];
    this.openEditors = new Set();
    document.getElementById("queueStartBtn").onclick = () => queue.start();
    document.getElementById("queuePauseBtn").onclick = () => queue.pause();
    document.getElementById("queueRetryAllBtn").onclick = () => queue.retryAll();
    document.getElementById("queueClearBtn").onclick = () => queue.clearCompleted();
    document.getElementById("queueZipBtn").onclick = () => this.exportZip().catch(showError);
    this.cacheToggle = document.getElementById("queueCacheToggle");
    this.cacheToggle.onchange = () => queue.store.setting("cacheResults", this.cacheToggle.checked);
    queue.store.setting("cacheResults").then((value) => { this.cacheToggle.checked = Boolean(value); });
  }

  render() {
    for (const job of this.queue.jobs) if (job.status === "draft") this.openEditors.add(job.id);
    this.urls.forEach((url) => URL.revokeObjectURL(url));
    this.urls = [];
    this.list.replaceChildren();
    const completed = this.queue.jobs.filter((job) => job.status === "completed").length;
    const active = this.queue.jobs.filter((job) => ["uploading", "queued", "processing", "post_processing"].includes(job.status)).length;
    this.summary.textContent = `${this.queue.jobs.length} job • ${active} đang xử lý • ${completed} xong • ${this.queue.running ? "đang gửi" : "tạm dừng"}`;
    document.getElementById("queueStartBtn").disabled = this.queue.running;
    document.getElementById("queuePauseBtn").disabled = !this.queue.running;
    if (!this.queue.jobs.length) {
      const empty = document.createElement("div");
      empty.className = "queue-empty";
      empty.textContent = "Chưa có job. Mở Generate để thêm ảnh và đưa tác vụ vào hàng đợi.";
      this.list.appendChild(empty);
    }
    for (const job of this.queue.jobs) this.list.appendChild(this.row(job));
  }

  row(job) {
    const row = document.createElement("article");
    row.className = `queue-row status-${job.status}`;
    row.dataset.jobId = job.id;
    row.draggable = ["draft", "pending"].includes(job.status);
    row.ondragstart = (event) => event.dataTransfer.setData("text/plain", job.id);
    row.ondragover = (event) => event.preventDefault();
    row.ondrop = (event) => {
      event.preventDefault();
      const id = event.dataTransfer.getData("text/plain");
      this.queue.reorder(id, job.id).catch(this.showError);
    };
    const image = document.createElement("img");
    image.className = "queue-thumb";
    const url = URL.createObjectURL(job.thumbnail || job.files[0]);
    this.urls.push(url);
    image.src = url;
    image.alt = job.name;
    row.appendChild(image);
    const body = document.createElement("div");
    body.className = "queue-row-body";
    const title = document.createElement("strong");
    title.textContent = job.name;
    body.appendChild(title);
    const status = document.createElement("div");
    status.className = "queue-status";
    status.textContent = `${job.status} • ${job.step || ""} • ${job.files.length} ảnh${job.retries ? ` • retry ${job.retries}` : ""}`;
    if (job.status === "completed" && job.finishedAt) {
      const minutes = Math.max(0, Math.ceil((job.finishedAt + job.retentionHours * 3600000 - Date.now()) / 60000));
      status.textContent += Object.keys(job.localResults || {}).length ? " • đã lưu local" : ` • còn khoảng ${minutes} phút trên Colab; hãy tải về`;
    }
    body.appendChild(status);
    if (job.error) {
      const error = document.createElement("div");
      error.className = "queue-error";
      error.textContent = job.error;
      body.appendChild(error);
    }
    const actions = document.createElement("div");
    actions.className = "queue-row-actions";
    const editable = ["draft", "pending"].includes(job.status);
    actions.append(button("Nhân bản", "duplicate"), button("Sửa cấu hình", "edit", !editable),
      button("Hủy", "cancel", !["draft", "pending", "queued", "interrupted"].includes(job.status)),
      button("Retry", "retry", !["failed", "cancelled", "interrupted"].includes(job.status)),
      button("Mở Studio", "open", job.status !== "completed"),
      button("Tải GLB", "download", job.status !== "completed"),
      button("Lưu output local", "cache", job.status !== "completed"), button("Xóa", "remove"));
    actions.onclick = (event) => {
      const action = event.target.dataset.action;
      if (action) this.act(action, job).catch((error) => this.showError(error.message || String(error)));
    };
    body.appendChild(actions);
    const settings = document.createElement("div");
    settings.className = "queue-edit hidden";
    for (const [key, label, type, extra] of EDITABLE_FIELDS) {
      const field = document.createElement("label");
      field.textContent = label;
      const input = type === "select" ? document.createElement("select") : document.createElement("input");
      if (type === "select") {
        for (const value of extra) {
          const option = document.createElement("option");
          option.value = value;
          option.textContent = String(value);
          input.appendChild(option);
        }
      } else {
        input.type = type;
        if (type === "number" && extra) input.step = extra;
      }
      input.value = job[key] ?? "";
      input.onchange = () => {
        const value = type === "number" ? (input.value === "" ? null : Number(input.value)) : input.value;
        this.queue.update(job.id, { [key]: value }).catch(this.showError);
      };
      field.appendChild(input);
      settings.appendChild(field);
    }
    body.appendChild(settings);
    settings.classList.toggle("hidden", !this.openEditors.has(job.id));
    row.appendChild(body);
    return row;
  }

  async act(action, job) {
    if (action === "duplicate") await this.queue.duplicate(job.id);
    if (action === "edit") {
      if (this.openEditors.has(job.id)) {
        this.openEditors.delete(job.id);
        await this.queue.update(job.id, { status: "pending", step: "Chờ gửi lên backend" });
      } else {
        this.openEditors.add(job.id);
        await this.queue.update(job.id, { status: "draft", step: "Đang sửa cấu hình" });
      }
    }
    if (action === "cancel") await this.queue.cancel(job.id);
    if (action === "retry") await this.queue.retry(job.id);
    if (action === "remove") await this.queue.remove(job.id);
    if (action === "open") await this.openResult(job);
    if (action === "download") downloadBlob(await this.queue.download(job.id, "glb"), `${sanitizeFilename(job.name)}.glb`);
    if (action === "cache") await this.queue.cacheResults(job.id);
  }

  async exportZip() {
    const jobs = this.queue.jobs.filter((job) => job.status === "completed");
    if (!jobs.length) throw new Error("Chưa có job hoàn thành để xuất.");
    const entries = [];
    for (const job of jobs) {
      const stem = `${sanitizeFilename(job.name)}_${job.id.slice(0, 8)}`;
      for (const format of job.outputs) entries.push({ name: `${stem}/model.${format}`, data: await this.queue.download(job.id, format) });
      entries.push({ name: `${stem}/metadata.json`, data: new Blob([JSON.stringify({
        name: job.name, createdAt: job.createdAt, seed: job.seed, mode: job.mode,
        multiAlgo: job.multiAlgo, vertices: job.vertices, faces: job.faces,
        note: "PLY là Gaussian gốc, không chứa chỉnh sửa mesh trong Studio.",
      }, null, 2)], { type: "application/json" }) });
    }
    downloadBlob(await createZip(entries), "image-to-3d-results.zip");
  }
}
