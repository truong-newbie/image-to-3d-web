function makeCanvas(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

async function loadImage(file) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return image;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export class MultiMaskEditor {
  constructor(canvas, onChange = () => {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onChange = onChange;
    this.files = new WeakMap();
    this.file = null;
    this.state = null;
    this.tool = "rectangle";
    this.brushSize = 18;
    this.drag = null;
    this.polygon = [];
    this.zoom = 1;
    this.pan = { x: 0, y: 0 };
    this.view = { scale: 1, x: 0, y: 0 };
    this.bind();
  }

  async setFile(file) {
    this.file = file;
    if (!file) { this.state = null; this.render(); return; }
    let state = this.files.get(file);
    if (!state) {
      const image = await loadImage(file);
      const ratio = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight));
      state = { image, width: Math.round(image.naturalWidth * ratio), height: Math.round(image.naturalHeight * ratio), masks: [], activeId: null };
      this.files.set(file, state);
    }
    if (this.file !== file) return;
    this.state = state;
    this.zoom = 1;
    this.pan = { x: 0, y: 0 };
    this.render();
    this.onChange();
  }

  get masks() { return this.state?.masks || []; }
  get active() { return this.masks.find((mask) => mask.id === this.state?.activeId) || null; }

  addMask(name = `Vùng ${this.masks.length + 1}`) {
    if (!this.state) throw new Error("Hãy chọn ảnh trước.");
    const canvas = makeCanvas(this.state.width, this.state.height);
    const mask = { id: crypto.randomUUID(), name, color: "#ef4444", visible: true, canvas, history: [canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height)], index: 0 };
    this.state.masks.push(mask);
    this.state.activeId = mask.id;
    this.render();
    this.onChange();
    return mask;
  }

  select(id) {
    if (!this.state) return;
    this.state.activeId = id;
    this.polygon = [];
    this.render();
    this.onChange();
  }

  setTool(tool) { this.tool = tool; this.polygon = []; this.render(); }

  snapshot() {
    const mask = this.active;
    if (!mask) return;
    mask.history = mask.history.slice(0, mask.index + 1);
    mask.history.push(mask.canvas.getContext("2d").getImageData(0, 0, mask.canvas.width, mask.canvas.height));
    if (mask.history.length > 12) mask.history.shift();
    mask.index = mask.history.length - 1;
    mask.tintCanvas = null;
    this.render();
    this.onChange();
  }

  undo() { this.restore(-1); }
  redo() { this.restore(1); }
  restore(delta) {
    const mask = this.active;
    if (!mask) return;
    const index = Math.max(0, Math.min(mask.history.length - 1, mask.index + delta));
    if (index === mask.index) return;
    mask.index = index;
    mask.canvas.getContext("2d").putImageData(mask.history[index], 0, 0);
    mask.tintCanvas = null;
    this.render();
  }

  reset() {
    const mask = this.active;
    if (!mask) return;
    mask.canvas.getContext("2d").clearRect(0, 0, mask.canvas.width, mask.canvas.height);
    this.snapshot();
  }

  invert() {
    const mask = this.active;
    if (!mask) return;
    const ctx = mask.canvas.getContext("2d");
    const data = ctx.getImageData(0, 0, mask.canvas.width, mask.canvas.height);
    for (let i = 3; i < data.data.length; i += 4) data.data[i] = 255 - data.data[i];
    ctx.putImageData(data, 0, 0);
    this.snapshot();
  }

  morphology(direction, radius = 3) {
    const mask = this.active;
    if (!mask) return;
    const ctx = mask.canvas.getContext("2d");
    const image = ctx.getImageData(0, 0, mask.canvas.width, mask.canvas.height);
    const src = new Uint8Array(mask.canvas.width * mask.canvas.height);
    for (let i = 0; i < src.length; i += 1) src[i] = image.data[i * 4 + 3];
    const w = mask.canvas.width, h = mask.canvas.height;
    for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) {
      let value = direction === "expand" ? 0 : 255;
      for (let dy = -radius; dy <= radius; dy += 1) for (let dx = -radius; dx <= radius; dx += 1) {
        const xx = Math.max(0, Math.min(w - 1, x + dx));
        const yy = Math.max(0, Math.min(h - 1, y + dy));
        value = direction === "expand" ? Math.max(value, src[yy * w + xx]) : Math.min(value, src[yy * w + xx]);
      }
      image.data[(y * w + x) * 4 + 3] = value;
    }
    ctx.putImageData(image, 0, 0);
    this.snapshot();
  }

  feather(radius = 4) {
    const mask = this.active;
    if (!mask) return;
    const copy = makeCanvas(mask.canvas.width, mask.canvas.height);
    copy.getContext("2d").drawImage(mask.canvas, 0, 0);
    const ctx = mask.canvas.getContext("2d");
    ctx.clearRect(0, 0, mask.canvas.width, mask.canvas.height);
    ctx.filter = `blur(${radius}px)`;
    ctx.drawImage(copy, 0, 0);
    ctx.filter = "none";
    this.snapshot();
  }

  point(event) {
    const rect = this.canvas.getBoundingClientRect();
    const x = (event.clientX - rect.left) * this.canvas.width / rect.width;
    const y = (event.clientY - rect.top) * this.canvas.height / rect.height;
    return { x: (x - this.view.x) / this.view.scale, y: (y - this.view.y) / this.view.scale };
  }

  bind() {
    this.canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      this.zoom = Math.max(0.5, Math.min(8, this.zoom * (event.deltaY < 0 ? 1.15 : 1 / 1.15)));
      this.render();
    }, { passive: false });
    this.canvas.addEventListener("pointerdown", (event) => {
      if (!this.state) return;
      this.canvas.setPointerCapture(event.pointerId);
      if (event.button === 1 || event.altKey) {
        this.drag = { type: "pan", x: event.clientX, y: event.clientY, pan: { ...this.pan } };
        return;
      }
      const mask = this.active || this.addMask();
      const point = this.point(event);
      if (this.tool === "polygon") { this.polygon.push(point); this.render(); return; }
      this.drag = { type: this.tool, start: point, last: point, points: [point] };
      if (this.tool === "brush" || this.tool === "erase") this.paint(mask, point, point);
    });
    this.canvas.addEventListener("pointermove", (event) => {
      if (!this.drag) return;
      if (this.drag.type === "pan") {
        this.pan.x = this.drag.pan.x + event.clientX - this.drag.x;
        this.pan.y = this.drag.pan.y + event.clientY - this.drag.y;
        this.render(); return;
      }
      const point = this.point(event);
      if (this.drag.type === "brush" || this.drag.type === "erase") this.paint(this.active, this.drag.last, point);
      this.drag.last = point;
      this.drag.points.push(point);
      this.render();
    });
    this.canvas.addEventListener("pointerup", () => {
      if (!this.drag) return;
      const drag = this.drag;
      this.drag = null;
      if (drag.type === "pan") return;
      if (drag.type === "rectangle") {
        const ctx = this.active.canvas.getContext("2d");
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(Math.min(drag.start.x, drag.last.x), Math.min(drag.start.y, drag.last.y), Math.abs(drag.last.x - drag.start.x), Math.abs(drag.last.y - drag.start.y));
      }
      if (drag.type === "lasso" && drag.points.length > 2) this.fillPolygon(drag.points);
      this.snapshot();
    });
    this.canvas.addEventListener("dblclick", () => {
      if (this.tool !== "polygon" || this.polygon.length < 3) return;
      this.fillPolygon(this.polygon);
      this.polygon = [];
      this.snapshot();
    });
  }

  paint(mask, from, to) {
    const ctx = mask.canvas.getContext("2d");
    ctx.save();
    ctx.globalCompositeOperation = this.tool === "erase" ? "destination-out" : "source-over";
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = this.brushSize;
    ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(from.x, from.y); ctx.lineTo(to.x + 0.001, to.y + 0.001); ctx.stroke();
    ctx.restore();
    mask.tintCanvas = null;
  }

  fillPolygon(points) {
    const ctx = this.active.canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.beginPath(); ctx.moveTo(points[0].x, points[0].y);
    for (const point of points.slice(1)) ctx.lineTo(point.x, point.y);
    ctx.closePath(); ctx.fill();
  }

  render() {
    const width = Math.max(280, this.canvas.parentElement?.clientWidth - 20 || 400);
    if (this.canvas.width !== width || this.canvas.height !== 360) { this.canvas.width = width; this.canvas.height = 360; }
    const ctx = this.ctx;
    ctx.clearRect(0, 0, width, 360);
    if (!this.state) return;
    const { width: iw, height: ih, image } = this.state;
    const scale = Math.min((width - 20) / iw, 340 / ih) * this.zoom;
    const x = (width - iw * scale) / 2 + this.pan.x;
    const y = (360 - ih * scale) / 2 + this.pan.y;
    this.view = { scale, x, y };
    ctx.save(); ctx.setTransform(scale, 0, 0, scale, x, y);
    ctx.drawImage(image, 0, 0, iw, ih);
    for (const mask of this.masks) {
      if (!mask.visible) continue;
      if (!mask.tintCanvas) {
        const tint = makeCanvas(iw, ih);
        const tctx = tint.getContext("2d");
        tctx.fillStyle = mask.color;
        tctx.fillRect(0, 0, iw, ih);
        tctx.globalCompositeOperation = "destination-in";
        tctx.drawImage(mask.canvas, 0, 0);
        mask.tintCanvas = tint;
      }
      ctx.globalAlpha = mask === this.active ? 0.55 : 0.3;
      ctx.drawImage(mask.tintCanvas, 0, 0);
      ctx.globalAlpha = 1;
    }
    const points = this.polygon.length ? this.polygon : this.drag?.type === "lasso" ? this.drag.points : [];
    if (points.length) {
      ctx.strokeStyle = "#facc15"; ctx.lineWidth = 2 / scale;
      ctx.beginPath(); ctx.moveTo(points[0].x, points[0].y);
      points.slice(1).forEach((point) => ctx.lineTo(point.x, point.y)); ctx.stroke();
    }
    if (this.drag?.type === "rectangle") {
      const { start, last } = this.drag;
      ctx.strokeStyle = "#facc15"; ctx.lineWidth = 2 / scale;
      ctx.strokeRect(start.x, start.y, last.x - start.x, last.y - start.y);
    }
    ctx.restore();
  }

  async exportMaskFile(mask = this.active, crop = false) {
    if (!mask || !this.state) throw new Error("Chưa chọn mask.");
    const { width, height, image } = this.state;
    const out = makeCanvas(width, height);
    const ctx = out.getContext("2d");
    ctx.drawImage(image, 0, 0, width, height);
    ctx.globalCompositeOperation = "destination-in";
    ctx.drawImage(mask.canvas, 0, 0);
    ctx.globalCompositeOperation = "source-over";
    let target = out;
    if (crop) {
      const alpha = mask.canvas.getContext("2d").getImageData(0, 0, width, height).data;
      let minX = width, minY = height, maxX = -1, maxY = -1;
      for (let y = 0; y < height; y += 1) for (let x = 0; x < width; x += 1) if (alpha[(y * width + x) * 4 + 3] > 0) {
        minX = Math.min(minX, x); minY = Math.min(minY, y); maxX = Math.max(maxX, x); maxY = Math.max(maxY, y);
      }
      if (maxX < minX) throw new Error("Mask đang trống.");
      target = makeCanvas(maxX - minX + 1, maxY - minY + 1);
      target.getContext("2d").drawImage(out, minX, minY, target.width, target.height, 0, 0, target.width, target.height);
    }
    const blob = await new Promise((resolve) => target.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("Không xuất được PNG mask.");
    return new File([blob], `${mask.name.replace(/[^\p{L}\p{N}_-]+/gu, "_")}.png`, { type: "image/png" });
  }

  async exportForFile(file) {
    const state = this.files.get(file);
    const mask = state?.masks.find((item) => item.id === state.activeId);
    if (!mask) return null;
    const oldState = this.state;
    this.state = state;
    try { return await this.exportMaskFile(mask, true); }
    finally { this.state = oldState; }
  }

  async restoreMask(file, blob, metadata) {
    await this.setFile(file);
    const mask = this.addMask(metadata.name);
    mask.color = metadata.color || "#ef4444";
    mask.visible = metadata.visible !== false;
    const bitmap = await createImageBitmap(blob);
    mask.canvas.getContext("2d").drawImage(bitmap, 0, 0, mask.canvas.width, mask.canvas.height);
    bitmap.close();
    this.snapshot();
    return mask;
  }

  async importAlpha(blob) {
    if (!this.state) throw new Error("Hãy chọn ảnh trước.");
    const bitmap = await createImageBitmap(blob);
    const source = makeCanvas(this.state.width, this.state.height);
    const sctx = source.getContext("2d", { willReadFrequently: true });
    sctx.drawImage(bitmap, 0, 0, source.width, source.height);
    bitmap.close();
    const mask = this.active || this.addMask("Nền tự động");
    const image = sctx.getImageData(0, 0, source.width, source.height);
    for (let i = 0; i < image.data.length; i += 4) {
      image.data[i] = 255; image.data[i + 1] = 255; image.data[i + 2] = 255;
    }
    mask.canvas.getContext("2d").putImageData(image, 0, 0);
    this.snapshot();
  }
}
