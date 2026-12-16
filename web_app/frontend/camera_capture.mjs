export const DEFAULT_HAIR_PRESETS = [
  { id: "keep", label: "Giữ nguyên tóc gốc", gender: "any", preview: null },
  { id: "long_straight", label: "Tóc dài suôn thẳng (Nữ)", gender: "female", preview: "./assets/hair_presets/long_straight.png" },
  { id: "classic_bun", label: "Tóc búi cổ điển (Nữ)", gender: "female", preview: "./assets/hair_presets/classic_bun.png" },
  { id: "shoulder_bob", label: "Tóc bob ngang vai (Nữ)", gender: "female", preview: "./assets/hair_presets/shoulder_bob.png" },
  { id: "short_male_neat", label: "Tóc ngắn gọn (Nam)", gender: "male", preview: "./assets/hair_presets/short_male_neat.png" },
  { id: "side_part_male", label: "Tóc rẽ ngôi 7/3 (Nam)", gender: "male", preview: "./assets/hair_presets/side_part_male.png" },
];

export function computeCoverCropRect(srcW, srcH, targetAspect = 0.75) {
  const w = Math.max(1, Number(srcW) || 1);
  const h = Math.max(1, Number(srcH) || 1);
  const ratio = Math.max(0.1, Number(targetAspect) || 0.75);
  const currentAspect = w / h;

  if (currentAspect > ratio) {
    const sw = Math.round(h * ratio);
    const sx = Math.max(0, Math.round((w - sw) / 2));
    return { sx, sy: 0, sw, sh: h };
  }
  const sh = Math.round(w / ratio);
  const sy = Math.max(0, Math.round((h - sh) / 2));
  return { sx: 0, sy, sw: w, sh };
}

export function formatCountdownText(secondsLeft) {
  const s = Math.max(0, Math.ceil(Number(secondsLeft) || 0));
  if (s <= 0) return "Đang chụp ảnh...";
  return `Giữ nguyên dáng đứng: ${s}s`;
}

export function isCameraSupported(nav = globalThis.navigator) {
  return Boolean(nav?.mediaDevices && typeof nav.mediaDevices.getUserMedia === "function");
}

export async function captureVideoFrameToBlob(videoEl, canvasEl, opts = {}) {
  const outW = Number(opts.width) || 768;
  const outH = Number(opts.height) || 1024;
  const mirror = opts.mirror !== false;
  const srcW = Number(videoEl?.videoWidth) || 0;
  const srcH = Number(videoEl?.videoHeight) || 0;
  if (srcW <= 0 || srcH <= 0) {
    throw new Error("Camera chưa sẵn sàng khung hình, vui lòng thử lại sau 1 giây.");
  }
  const crop = computeCoverCropRect(srcW, srcH, outW / outH);

  canvasEl.width = outW;
  canvasEl.height = outH;
  const ctx = canvasEl.getContext("2d");
  ctx.save();
  if (mirror) {
    ctx.translate(outW, 0);
    ctx.scale(-1, 1);
  }
  ctx.drawImage(videoEl, crop.sx, crop.sy, crop.sw, crop.sh, 0, 0, outW, outH);
  ctx.restore();

  return new Promise((resolve, reject) => {
    canvasEl.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("Không chụp được khung hình từ camera."))),
      "image/jpeg",
      0.92,
    );
  });
}
