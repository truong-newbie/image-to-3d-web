const MAX_CACHED_BYTES = 96 * 1024 * 1024;

export class GlbCache {
  constructor({ fetchImpl = (...args) => globalThis.fetch(...args), onChange = () => {}, maxBytes = MAX_CACHED_BYTES } = {}) {
    this.fetchImpl = fetchImpl;
    this.onChange = onChange;
    this.maxBytes = maxBytes;
    this.entries = new Map();
  }

  status(key) {
    return this.entries.get(key)?.status || "idle";
  }

  delete(key) {
    this.entries.delete(key);
    this.onChange();
  }

  load(key, url) {
    const existing = this.entries.get(key);
    if (existing) {
      this.entries.delete(key);
      this.entries.set(key, existing);
      return existing.promise;
    }

    const entry = { status: "loading", buffer: null, promise: null };
    entry.promise = (async () => {
      const response = await this.fetchImpl(url);
      if (!response.ok) throw new Error(`Không tải được GLB (HTTP ${response.status}).`);
      const buffer = await response.arrayBuffer();
      entry.buffer = buffer;
      entry.status = "ready";
      this.evictOldEntries(key);
      this.onChange();
      return buffer;
    })().catch((error) => {
      if (this.entries.get(key) === entry) this.entries.delete(key);
      this.onChange();
      throw error;
    });
    this.entries.set(key, entry);
    this.onChange();
    return entry.promise;
  }

  prefetch(key, url) {
    void this.load(key, url).catch(() => {});
  }

  evictOldEntries(keepKey) {
    let bytes = [...this.entries.values()].reduce((sum, entry) => sum + (entry.buffer?.byteLength || 0), 0);
    for (const [key, entry] of this.entries) {
      if (bytes <= this.maxBytes) break;
      if (key === keepKey || entry.status !== "ready") continue;
      this.entries.delete(key);
      bytes -= entry.buffer.byteLength;
    }
  }
}
