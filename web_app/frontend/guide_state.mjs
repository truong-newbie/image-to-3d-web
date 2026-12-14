export const OUTFITS = Object.freeze({
  aodai: "Outfit_aodai",
  vest: "Outfit_vest",
});

export const CLIPS = Object.freeze(["idle", "greet", "wave", "point"]);

export const CLIP_GROUPS = Object.freeze(["Giao tiếp", "Di chuyển", "Tương tác & Khác"]);

export const CLIP_CATALOG = Object.freeze([
  { key: "idle", label: "Đứng", group: "Giao tiếp", loop: true },
  { key: "greet", label: "Nói chuyện", group: "Giao tiếp", loop: false },
  { key: "point", label: "Chỉ / Tương tác", group: "Giao tiếp", loop: false },
  { key: "sit_enter", label: "Ngồi xuống", group: "Giao tiếp", loop: false },
  { key: "sit_idle", label: "Đang ngồi", group: "Giao tiếp", loop: true },
  { key: "sit_talk", label: "Ngồi nói chuyện", group: "Giao tiếp", loop: false },
  { key: "sit_exit", label: "Đứng dậy", group: "Giao tiếp", loop: false },
  { key: "wave", label: "Đi trang trọng", group: "Di chuyển", loop: false },
  { key: "walk", label: "Đi bộ", group: "Di chuyển", loop: false },
  { key: "jog", label: "Chạy nhẹ", group: "Di chuyển", loop: false },
  { key: "crouch_idle", label: "Cúi người", group: "Di chuyển", loop: false },
  { key: "crouch_walk", label: "Đi khom", group: "Di chuyển", loop: false },
  { key: "pickup", label: "Nhặt đồ", group: "Tương tác & Khác", loop: false },
  { key: "dance", label: "Nhảy múa", group: "Tương tác & Khác", loop: false },
  { key: "jump_start", label: "Nhảy lên", group: "Tương tác & Khác", loop: false },
  { key: "jump_land", label: "Tiếp đất", group: "Tương tác & Khác", loop: false },
]);

export function visibilityFor(outfitKey, meshNames) {
  if (!Object.hasOwn(OUTFITS, outfitKey)) {
    throw new RangeError(`Unknown guide outfit: ${outfitKey}`);
  }
  const names = new Set(meshNames);
  const visible = {};
  const selectedMesh = OUTFITS[outfitKey];
  for (const name of names) {
    if (name === "Body_covered") visible[name] = false;
    else if (Object.values(OUTFITS).includes(name)) visible[name] = name === selectedMesh;
    else visible[name] = true;
  }
  return visible;
}

export function nextClipAfter(clipName) {
  return "idle";
}

export function validateClips(names) {
  const available = new Set(names);
  return CLIPS.filter((clip) => !available.has(clip));
}

export function appendPlaylistClip(list, clipKey, availableClips = null) {
  if (!clipKey || (availableClips && !availableClips.includes(clipKey))) return [...list];
  return [...list, clipKey];
}

export function removePlaylistAt(list, index) {
  if (!Number.isInteger(index) || index < 0 || index >= list.length) return [...list];
  return list.filter((_, idx) => idx !== index);
}

export function advancePlaylist(list, currentIndex) {
  const nextIndex = currentIndex + 1;
  if (!Array.isArray(list) || nextIndex < 0 || nextIndex >= list.length) {
    return { nextClip: "idle", nextIndex: -1, done: true };
  }
  return { nextClip: list[nextIndex], nextIndex, done: false };
}

export function computeCropRect(imgWidth, imgHeight, centerCrop = true) {
  const w = Math.max(1, Math.round(Number(imgWidth) || 1));
  const h = Math.max(1, Math.round(Number(imgHeight) || 1));
  if (!centerCrop) return { sx: 0, sy: 0, sw: w, sh: h };
  const side = Math.max(1, Math.round(Math.min(w, h) * 0.6));
  return {
    sx: Math.floor((w - side) / 2),
    sy: Math.floor((h - side) / 2),
    sw: side,
    sh: side,
  };
}

export function clampTextureRepeat(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return 2;
  return Math.min(8, Math.max(1, num));
}
