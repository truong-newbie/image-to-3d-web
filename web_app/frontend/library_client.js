/**
 * Thin client for the local Python artifact library API (`/api/library`).
 * Falls back cleanly (`available = false`) when served on static hosting (e.g. Cloudflare Pages).
 */

async function parseJsonOrThrow(res, fallbackMessage) {
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `${fallbackMessage} (HTTP ${res.status})`);
  }
  return res.json();
}

export function artifactFileUrl(id, relPath, cacheBust = "") {
  const suffix = cacheBust ? `?v=${encodeURIComponent(cacheBust)}` : "";
  return `/api/library/${encodeURIComponent(id)}/files/${relPath}${suffix}`;
}

export async function probeAndListArtifacts() {
  try {
    const res = await fetch("/api/library", { cache: "no-store" });
    if (!res.ok) return { available: false, items: [] };
    const data = await res.json();
    if (!Array.isArray(data.items)) return { available: false, items: [] };
    return { available: true, items: data.items };
  } catch {
    return { available: false, items: [] };
  }
}

async function uploadBinaryFile(id, relPath, blobOrFile) {
  const res = await fetch(artifactFileUrl(id, relPath), {
    method: "PUT",
    headers: { "Content-Type": blobOrFile.type || "application/octet-stream" },
    body: blobOrFile,
  });
  await parseJsonOrThrow(res, `Không tải lên được tệp ${relPath}`);
}

export async function saveArtifactToLibrary({
  existingId = null,
  meta,
  glbBlob,
  thumbBlob,
  inputFiles = [],
}) {
  const isUpdate = Boolean(existingId);
  const endpoint = isUpdate ? `/api/library/${encodeURIComponent(existingId)}` : "/api/library";
  const method = isUpdate ? "PUT" : "POST";

  const metaRes = await fetch(endpoint, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(meta),
  });
  const saved = await parseJsonOrThrow(metaRes, "Không lưu được thông tin hiện vật");
  const artifactId = saved.id || saved.item?.id || existingId;

  if (glbBlob) {
    await uploadBinaryFile(artifactId, "model.glb", glbBlob);
  }
  if (thumbBlob) {
    await uploadBinaryFile(artifactId, "thumb.png", thumbBlob);
  }
  for (const entry of inputFiles) {
    await uploadBinaryFile(artifactId, `inputs/${entry.filename}`, entry.file);
  }

  const finalRes = await fetch(`/api/library/${encodeURIComponent(artifactId)}`, {
    cache: "no-store",
  });
  const finalData = await parseJsonOrThrow(finalRes, "Không đọc lại được hiện vật đã lưu");
  return finalData.item;
}

export async function renameArtifact(id, { name, note }) {
  const res = await fetch(`/api/library/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, note }),
  });
  const data = await parseJsonOrThrow(res, "Không cập nhật được tên/ghi chú");
  return data.item;
}

export async function deleteArtifact(id) {
  const res = await fetch(`/api/library/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  await parseJsonOrThrow(res, "Không xóa được hiện vật");
}
