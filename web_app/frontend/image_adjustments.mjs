const clamp = (value) => Math.max(0, Math.min(255, value));

export function adjustPixels(data, settings) {
  const { brightness = 0, contrast = 0, gamma = 1, saturation = 0, temperature = 0 } = settings;
  const c = (259 * (contrast + 255)) / (255 * (259 - contrast));
  for (let i = 0; i < data.length; i += 4) {
    let r = clamp(c * (data[i] - 128) + 128 + brightness + temperature * 0.45);
    let g = clamp(c * (data[i + 1] - 128) + 128 + brightness);
    let b = clamp(c * (data[i + 2] - 128) + 128 + brightness - temperature * 0.45);
    r = 255 * (r / 255) ** (1 / gamma);
    g = 255 * (g / 255) ** (1 / gamma);
    b = 255 * (b / 255) ** (1 / gamma);
    const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    const sat = 1 + saturation / 100;
    data[i] = clamp(luma + (r - luma) * sat);
    data[i + 1] = clamp(luma + (g - luma) * sat);
    data[i + 2] = clamp(luma + (b - luma) * sat);
  }
  return data;
}

export function sharpenPixels(data, width, height, amount) {
  if (!amount) return data;
  const source = new Uint8ClampedArray(data);
  for (let y = 1; y < height - 1; y += 1) for (let x = 1; x < width - 1; x += 1) {
    const i = (y * width + x) * 4;
    for (let channel = 0; channel < 3; channel += 1) {
      const center = source[i + channel];
      const neighbors = source[i - 4 + channel] + source[i + 4 + channel]
        + source[i - width * 4 + channel] + source[i + width * 4 + channel];
      data[i + channel] = clamp(center + amount * (4 * center - neighbors) / 4);
    }
  }
  return data;
}

export async function enhanceFile(file, settings, previewMaxEdge = 0) {
  const image = await createImageBitmap(file);
  try {
    const maxEdge = previewMaxEdge || settings.maxEdge || Math.max(image.width, image.height);
    const ratio = Math.min(1, maxEdge / Math.max(image.width, image.height));
    const quarter = ((settings.rotate || 0) / 90) % 2 !== 0;
    const w = Math.max(1, Math.round(image.width * ratio));
    const h = Math.max(1, Math.round(image.height * ratio));
    const canvas = document.createElement("canvas");
    canvas.width = quarter ? h : w;
    canvas.height = quarter ? w : h;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((settings.rotate || 0) * Math.PI / 180);
    ctx.scale(settings.flipX ? -1 : 1, settings.flipY ? -1 : 1);
    ctx.drawImage(image, -w / 2, -h / 2, w, h);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
    adjustPixels(pixels.data, settings);
    sharpenPixels(pixels.data, canvas.width, canvas.height, settings.sharpen || 0);
    ctx.putImageData(pixels, 0, 0);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("Không xuất được ảnh đã chỉnh.");
    return new File([blob], file.name.replace(/\.[^.]+$/, "") + "_enhanced.png", { type: "image/png" });
  } finally {
    image.close();
  }
}
