export const TERMINAL = new Set(["completed", "failed", "cancelled", "interrupted"]);
export const BACKEND_STATUS = Object.freeze({
  queued: "queued", processing: "processing", post_processing: "post_processing",
  done: "completed", error: "failed", cancelled: "cancelled", interrupted: "interrupted",
});

export function mapBackendStatus(status) {
  return BACKEND_STATUS[status] || "interrupted";
}

export function nextSubmittable(jobs, capacity) {
  if (capacity <= 0) return null;
  return jobs
    .filter((job) => job.status === "pending" && (!job.nextAttemptAt || job.nextAttemptAt <= Date.now()))
    .sort((a, b) => a.priority - b.priority || a.createdAt - b.createdAt)[0] || null;
}

export function sanitizeFilename(value) {
  return String(value || "model").normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "").replace(/[^a-zA-Z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "").slice(0, 80) || "model";
}
