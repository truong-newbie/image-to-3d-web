import { Studio } from "./studio.js";
import * as THREE from "three";
import { ImageRegionEditor } from "./image_editor.js";
import { buildFramedArtwork } from "./frame_builder.js";
import { buildSolidFromCanvases } from "./solid_builder.js";
import { SOLID_PRESETS } from "./solid_math.mjs";
import { GenerationQueue } from "./generation/queue.js";
import { QueueUI } from "./generation/queue_ui.js";
import { MultiMaskEditor } from "./mask_editor.js";
import { enhanceFile } from "./image_adjustments.mjs";
import { createZip } from "./generation/zip.mjs";
import { readStoredZip } from "./generation/zip_reader.mjs";
import { sanitizeFilename } from "./generation/queue_core.mjs";

const STORAGE_KEY = "trellis_api_url";
const MAX_IMAGES = 100;
const MAX_FILE_BYTES = 10 * 1024 * 1024;

const apiUrlInput = document.getElementById("apiUrlInput");
const checkServerBtn = document.getElementById("checkServerBtn");
const copyShareBtn = document.getElementById("copyShareBtn");
const statusDot = document.getElementById("statusDot");
const statusText = document.getElementById("statusText");

const dropzone = document.getElementById("dropzone");
const imageInput = document.getElementById("imageInput");
const dropzonePlaceholder = document.getElementById("dropzonePlaceholder");
const thumbGrid = document.getElementById("thumbGrid");
const imageActions = document.getElementById("imageActions");
const addMoreBtn = document.getElementById("addMoreBtn");
const clearAllBtn = document.getElementById("clearAllBtn");
const fileInfo = document.getElementById("fileInfo");
const workflowBox = document.getElementById("workflowBox");
const workflowInputs = document.querySelectorAll('input[name="workflowType"]');
const solidPresetBox = document.getElementById("solidPresetBox");
const solidPresetInputs = document.querySelectorAll('input[name="solidPreset"]');
const solidParamsBox = document.getElementById("solidParamsBox");
const topRatioRow = document.getElementById("topRatioRow");
const topRatioInput = document.getElementById("topRatioInput");
const topRatioVal = document.getElementById("topRatioVal");
const depthRatioInput = document.getElementById("depthRatioInput");
const depthRatioVal = document.getElementById("depthRatioVal");
const solidFaceHint = document.getElementById("solidFaceHint");
const regionEditorBox = document.getElementById("regionEditorBox");
const regionEditorTitle = document.getElementById("regionEditorTitle");
const regionEditorHint = document.getElementById("regionEditorHint");
const resetRegionBtn = document.getElementById("resetRegionBtn");
const regionCanvas = document.getElementById("regionCanvas");
const modeBox = document.getElementById("modeBox");
const processModeInputs = document.querySelectorAll('input[name="processMode"]');
const multiAlgoBox = document.getElementById("multiAlgoBox");

const processBtn = document.getElementById("processBtn");
const progressBox = document.getElementById("progressBox");
const progressText = document.getElementById("progressText");
const errorBox = document.getElementById("errorBox");

const batchTabs = document.getElementById("batchTabs");
const studioCanvas = document.getElementById("studioCanvas");
const viewerEmpty = document.getElementById("viewerEmpty");
const autoRotateToggle = document.getElementById("autoRotateToggle");
const resultSection = document.getElementById("resultSection");
const meshStats = document.getElementById("meshStats");
const studioToolbar = document.getElementById("studioToolbar");
const toolButtons = document.querySelectorAll("[data-tool]");
const undoBtn = document.getElementById("undoBtn");
const redoBtn = document.getElementById("redoBtn");
const fitViewBtn = document.getElementById("fitViewBtn");
const openGlbBtn = document.getElementById("openGlbBtn");
const openGlbInput = document.getElementById("openGlbInput");
const sampleBtn = document.getElementById("sampleBtn");
const widthMmInput = document.getElementById("widthMmInput");
const heightMmInput = document.getElementById("heightMmInput");
const depthMmInput = document.getElementById("depthMmInput");
const dimensionInputs = [widthMmInput, heightMmInput, depthMmInput];
const lockRatioInput = document.getElementById("lockRatioInput");
const exportGlbBtn = document.getElementById("exportGlbBtn");
const exportStlBtn = document.getElementById("exportStlBtn");
const originalDownloads = document.getElementById("originalDownloads");
const downloadBtns = document.querySelectorAll(".btn-download");

let selectedFiles = [];
let activeInputIndex = 0;
let previewUrls = [];
let batchResults = []; // [{ label, job_id, status, step, extents_xyz, vertices, faces, error }]
let activeResultIndex = -1;
let isProcessing = false;
let selectionToken = 0;
const enhancements = new WeakMap();
const viewLabels = new WeakMap();
let enhancementPreviewUrls = [];
const studio = new Studio(studioCanvas, updateStudioPanel);
const regionEditor = new ImageRegionEditor(regionCanvas, updateEditorLabels);
const maskEditor = new MultiMaskEditor(document.getElementById("maskCanvas"), renderMaskControls);
const generationQueue = new GenerationQueue(getApiBase, () => {
  queueUI?.render();
  if (getApiBase() && !isNotebookLink(getApiBase())) {
    if (generationQueue.connected && generationQueue.health?.model_loaded) setStatus("online", `Sẵn sàng (${generationQueue.health.gpu})`);
    else if (generationQueue.connected) setStatus("", "Đang tải model...");
    else setStatus("offline", "Mất kết nối backend");
  }
});
let queueUI = null;

function initializeWorkbenchLayout() {
  const sidebar = document.querySelector(".workbench-sidebar");
  const transformPanel = document.getElementById("transformPanel");
  document.getElementById("navSceneHost").appendChild(document.getElementById("sceneObjectsPanel"));
  if (window.matchMedia("(max-width: 900px)").matches) document.getElementById("sceneObjectsPanel").open = false;
  const quickTransform = document.createElement("section");
  quickTransform.className = "quick-transform";
  quickTransform.innerHTML = '<h3>Transform</h3><div class="quick-transform-fields"></div>';
  for (const axis of ["x", "y", "z"]) {
    const field = transformPanel.querySelector(`.transform-number[data-transform="position"][data-axis="${axis}"]`);
    field.disabled = true;
    field.placeholder = "—";
    quickTransform.lastElementChild.appendChild(field.closest("label"));
  }
  sidebar.insertBefore(quickTransform, document.getElementById("primitivePanel"));
  sidebar.insertBefore(resultSection, document.getElementById("primitivePanel"));
  document.getElementById("primitivePanel").open = false;

  const selectWorkspace = (name) => {
    const drawer = name === "generate" || name === "image";
    const navName = name === "view" ? "studio" : name;
    document.body.classList.toggle("drawer-open", drawer);
    document.querySelectorAll("[data-workspace]").forEach((button) => {
      const active = button.dataset.workspace === navName;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    if (name === "image") document.getElementById("maskEditorPanel").open = true;
    if (name === "doctor") document.getElementById("meshDoctorPanel").open = true;
    if (name === "materials") document.getElementById("materialPanel").open = true;
    if (name === "view") document.getElementById("transformPanel").open = true;
    if (name === "projects") document.getElementById("fileMenu").open = true;
    if (name !== "projects") document.getElementById("fileMenu").open = false;
    const destination = { doctor: "meshDoctorPanel", materials: "materialPanel", view: "transformPanel" }[name];
    if (destination) document.getElementById(destination).scrollIntoView({ block: "nearest" });
    if (name === "studio" && window.matchMedia("(max-width: 900px)").matches)
      document.querySelector(".viewer-panel").scrollIntoView({ block: "start" });
    requestAnimationFrame(() => studio.resize());
  };
  document.querySelectorAll("[data-workspace]").forEach((button) =>
    button.addEventListener("click", () => selectWorkspace(button.dataset.workspace)));
  document.querySelectorAll("[data-workspace-menu]").forEach((button) =>
    button.addEventListener("click", () => selectWorkspace(button.dataset.workspaceMenu)));
  document.getElementById("closeInputPanel").addEventListener("click", () => selectWorkspace("studio"));
  document.getElementById("referenceGenerateBtn").addEventListener("click", () => selectWorkspace("generate"));
  document.getElementById("referenceChooseBtn").addEventListener("click", () => document.getElementById("referenceInput").click());
  document.addEventListener("pointerdown", (event) => {
    const menu = document.getElementById("fileMenu");
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
}
initializeWorkbenchLayout();

function getApiBase() {
  return apiUrlInput.value.trim().replace(/\/+$/, "");
}

function isNotebookLink(url) {
  try {
    return new URL(url).hostname === "colab.research.google.com";
  } catch {
    return false;
  }
}

function getCheckedValue(name, fallback) {
  const checked = document.querySelector(`input[name="${name}"]:checked`);
  return checked ? checked.value : fallback;
}

const getWorkflowType = () => getCheckedValue("workflowType", "trellis");
const getSolidPreset = () => getCheckedValue("solidPreset", "frame");
const getSelectedMode = () => getCheckedValue("processMode", "multi_view");
const getMultiAlgo = () => getCheckedValue("multiAlgo", "stochastic");

function syncSolidControlLabels() {
  topRatioVal.textContent = `${topRatioInput.value}%`;
  depthRatioVal.textContent = `${depthRatioInput.value}%`;
}

function setStatus(state, text) {
  statusDot.className = "dot" + (state ? ` ${state}` : "");
  statusText.textContent = text;
}

function showError(msg) {
  errorBox.textContent = typeof msg === "string" ? msg : msg instanceof Error ? msg.message : JSON.stringify(msg);
  errorBox.classList.remove("hidden");
}

function hideError() {
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

function updateProcessBtnState() {
  document.getElementById("addQueueBtn").disabled = isProcessing || selectedFiles.length === 0 || getWorkflowType() === "frame";
  const workflow = getWorkflowType();
  if (workflow === "frame") {
    const preset = getSolidPreset();
    const labelMap = {
      frame: "Tạo khung tranh 3D (không cần Colab)",
      pyramid: "Tạo khối chóp 4 mặt 3D (không cần Colab)",
      box: "Tạo khối hộp / bia 3D (không cần Colab)",
    };
    processBtn.textContent = labelMap[preset] || labelMap.frame;
    processBtn.disabled = isProcessing || selectedFiles.length === 0;
    return;
  }
  const api = getApiBase();
  processBtn.textContent = "Process (Tạo mô hình 3D)";
  processBtn.disabled = isProcessing || selectedFiles.length === 0 || !api || isNotebookLink(api);
}

function updateEditorLabels() {
  if (selectedFiles.length === 0) return;
  const activeFile = selectedFiles[activeInputIndex];
  const workflow = getWorkflowType();
  if (workflow !== "frame") {
    const croppedNote = regionEditor.isCropped(activeFile) ? " • Đã cắt vùng" : "";
    regionEditorTitle.textContent =
      selectedFiles.length > 1
        ? `Cắt vùng ảnh ${activeInputIndex + 1}${croppedNote}`
        : `Cắt vùng hiện vật (tùy chọn)${croppedNote}`;
    regionEditorHint.textContent =
      "Kéo 4 góc xanh để cắt bỏ vỏ tủ kính hoặc nền thừa xung quanh hiện vật trước khi bấm Process.";
    return;
  }

  const preset = getSolidPreset();
  if (preset === "frame") {
    regionEditorTitle.textContent =
      selectedFiles.length > 1
        ? `Kéo 4 góc cho ảnh ${activeInputIndex + 1} (${activeFile.name})`
        : "Kéo 4 góc quanh bức tranh";
    regionEditorHint.textContent =
      "Kéo 4 điểm 1 (Trên-Trái) → 2 (Trên-Phải) → 3 (Dưới-Phải) → 4 (Dưới-Trái) khớp mép tranh để nắn phẳng.";
    return;
  }

  const usedCount = Math.min(4, selectedFiles.length);
  const faceNames = ["Trước", "Phải", "Sau", "Trái"];
  const faceTag =
    activeInputIndex < 4 ? `Mặt ${faceNames[activeInputIndex]}` : "Ngoài 4 ảnh đầu (không ghép)";
  const solidLabel = preset === "pyramid" ? "Khối chóp" : "Khối hộp";
  regionEditorTitle.textContent = `${solidLabel} • Ảnh ${activeInputIndex + 1}/${selectedFiles.length} (${faceTag})`;
  regionEditorHint.textContent =
    activeInputIndex < 4
      ? `Kéo 4 góc quanh mặt ${faceNames[activeInputIndex].toLowerCase()} (1 Trên-Trái → 2 Trên-Phải → 3 Dưới-Phải → 4 Dưới-Trái). Đã dùng ${usedCount}/4 mặt.`
      : "Chế độ này chỉ ghép 4 ảnh đầu tiên (ảnh 1–4); hãy chọn ảnh 1–4 ở trên để chỉnh góc.";
}

function syncSolidVisibility() {
  const workflow = getWorkflowType();
  const preset = getSolidPreset();
  const isOffline = workflow === "frame";
  const isMultiFaceSolid = isOffline && (preset === "pyramid" || preset === "box");

  solidPresetBox.classList.toggle("hidden", !isOffline);
  solidParamsBox.classList.toggle("hidden", !isMultiFaceSolid);
  topRatioRow.classList.toggle("hidden", preset !== "pyramid");
  syncSolidControlLabels();

  if (!isMultiFaceSolid) return;
  if (selectedFiles.length > 4) {
    solidFaceHint.textContent =
      "Đang có hơn 4 ảnh: hệ thống sẽ ghép 4 ảnh đầu tiên (Trước → Phải → Sau → Trái).";
    return;
  }
  const missing = Math.max(0, 4 - selectedFiles.length);
  solidFaceHint.textContent =
    missing > 0
      ? `Dùng ${selectedFiles.length} ảnh (còn ${missing} mặt sẽ tự lặp lại từ ảnh đã có). Bấm từng ảnh ở trên để kéo 4 góc.`
      : "Dùng đủ 4 ảnh (Trước → Phải → Sau → Trái). Bấm từng ảnh ở trên để kéo 4 góc từng mặt.";
}

function syncEditorView() {
  const hasFiles = selectedFiles.length > 0;
  document.getElementById("viewLabelRow").classList.toggle("hidden", !hasFiles);
  workflowBox.classList.toggle("hidden", !hasFiles);
  regionEditorBox.classList.toggle("hidden", !hasFiles);
  if (!hasFiles) {
    solidPresetBox.classList.add("hidden");
    modeBox.classList.add("hidden");
    regionEditor.setTarget(null, "crop");
    maskEditor.setFile(null);
    updateProcessBtnState();
    return;
  }

  activeInputIndex = Math.max(0, Math.min(activeInputIndex, selectedFiles.length - 1));
  document.getElementById("viewLabelSelect").value = viewLabels.get(selectedFiles[activeInputIndex]) || "unlabeled";
  const workflow = getWorkflowType();
  const editorMode = workflow === "frame" ? "quad" : "crop";
  const showMultiBox = workflow === "trellis" && selectedFiles.length >= 2;
  modeBox.classList.toggle("hidden", !showMultiBox);
  multiAlgoBox.classList.toggle("hidden", !showMultiBox || getSelectedMode() !== "multi_view");
  syncSolidVisibility();
  updateEditorLabels();
  updateProcessBtnState();
  regionEditor.setTarget(selectedFiles[activeInputIndex], editorMode).catch((err) => {
    showError(err.message || "Không tải được ảnh vào trình chỉnh vùng.");
  });
  maskEditor.setFile(selectedFiles[activeInputIndex]).catch((err) => showError(err.message));
  syncEnhancementControls();
}

const ENH_FIELDS = ["Brightness", "Contrast", "Gamma", "Saturation", "Temperature", "Sharpen", "MaxEdge", "Rotate", "FlipX", "FlipY"];
function readEnhancementControls() {
  return Object.fromEntries(ENH_FIELDS.map((name) => {
    const input = document.getElementById(`enh${name}`);
    return [name[0].toLowerCase() + name.slice(1), input.type === "checkbox" ? input.checked : Number(input.value)];
  }));
}
function syncEnhancementControls() {
  const settings = enhancements.get(selectedFiles[activeInputIndex]);
  for (const name of ENH_FIELDS) {
    const input = document.getElementById(`enh${name}`);
    const key = name[0].toLowerCase() + name.slice(1);
    const value = settings?.[key] ?? (name === "Gamma" ? 1 : name.startsWith("Flip") ? false : 0);
    if (input.type === "checkbox") input.checked = value;
    else input.value = value;
  }
}
async function prepareInputFile(file) {
  const masked = await maskEditor.exportForFile(file);
  const prepared = masked || await regionEditor.exportCroppedFile(file);
  const settings = enhancements.get(file);
  if (!settings || Object.entries(settings).every(([key, value]) => value === 0 || value === false || (key === "gamma" && value === 1))) return prepared;
  return enhanceFile(prepared, settings);
}

function renderMaskControls() {
  const select = document.getElementById("maskSelect");
  select.replaceChildren();
  for (const mask of maskEditor.masks) {
    const option = document.createElement("option");
    option.value = mask.id;
    option.textContent = mask.name;
    select.appendChild(option);
  }
  select.value = maskEditor.active?.id || "";
  document.getElementById("maskNameInput").value = maskEditor.active?.name || "";
  document.getElementById("maskColorInput").value = maskEditor.active?.color || "#ef4444";
}

function renderThumbnails() {
  previewUrls.forEach((url) => URL.revokeObjectURL(url));
  previewUrls = [];
  thumbGrid.innerHTML = "";

  if (selectedFiles.length === 0) {
    activeInputIndex = 0;
    thumbGrid.classList.add("hidden");
    thumbGrid.classList.remove("single");
    dropzonePlaceholder.classList.remove("hidden");
    imageActions.classList.add("hidden");
    fileInfo.classList.add("hidden");
    syncEditorView();
    syncReferencePreview();
    return;
  }

  activeInputIndex = Math.max(0, Math.min(activeInputIndex, selectedFiles.length - 1));
  dropzonePlaceholder.classList.add("hidden");
  thumbGrid.classList.remove("hidden");
  thumbGrid.classList.toggle("single", selectedFiles.length === 1);
  imageActions.classList.remove("hidden");

  let totalKb = 0;
  selectedFiles.forEach((file, idx) => {
    totalKb += file.size / 1024;
    const url = URL.createObjectURL(file);
    previewUrls.push(url);

    const item = document.createElement("div");
    item.className = "thumb-item" + (selectedFiles.length > 1 && idx === activeInputIndex ? " active" : "");
    item.draggable = true;
    item.ondragstart = (event) => event.dataTransfer.setData("text/plain", String(idx));
    item.ondragover = (event) => event.preventDefault();
    item.ondrop = (event) => {
      event.preventDefault(); event.stopPropagation();
      const from = Number(event.dataTransfer.getData("text/plain"));
      if (!Number.isInteger(from) || from < 0 || from >= selectedFiles.length) return;
      const activeFile = selectedFiles[activeInputIndex];
      const [moved] = selectedFiles.splice(from, 1);
      selectedFiles.splice(idx, 0, moved);
      activeInputIndex = selectedFiles.indexOf(activeFile);
      renderThumbnails();
    };

    const img = document.createElement("img");
    img.src = url;
    img.alt = file.name;

    item.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      activeInputIndex = idx;
      renderThumbnails();
    });

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "thumb-remove";
    removeBtn.title = "Xóa ảnh này";
    removeBtn.textContent = "×";
    removeBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      selectedFiles.splice(idx, 1);
      if (activeInputIndex >= selectedFiles.length) {
        activeInputIndex = Math.max(0, selectedFiles.length - 1);
      }
      renderThumbnails();
    });

    item.appendChild(img);
    const label = document.createElement("small");
    label.textContent = viewLabels.get(file) || `${idx + 1}`;
    item.appendChild(label);
    item.appendChild(removeBtn);
    thumbGrid.appendChild(item);
  });

  if (selectedFiles.length === 1) {
    fileInfo.textContent = `Đã chọn: ${selectedFiles[0].name} (${totalKb.toFixed(1)} KB)`;
  } else {
    fileInfo.textContent = `Đã chọn ${selectedFiles.length} ảnh (tổng ${totalKb.toFixed(1)} KB) • Bấm từng ảnh để cắt/chọn góc`;
  }
  fileInfo.classList.remove("hidden");
  syncEditorView();
  syncReferencePreview();
}

function syncReferencePreview() {
  const preview = document.getElementById("referencePreview");
  const caption = document.getElementById("referenceCaption");
  const source = referenceUrl || previewUrls[activeInputIndex];
  preview.classList.toggle("hidden", !source);
  document.getElementById("referencePlaceholder").classList.toggle("hidden", Boolean(source));
  if (source) preview.src = source;
  else preview.removeAttribute("src");
  caption.textContent = referenceUrl
    ? (document.getElementById("referenceInput").files[0]?.name || "Ảnh tham chiếu")
    : (selectedFiles[activeInputIndex]?.name || "Chưa có ảnh tham chiếu");
}

function addFiles(fileList) {
  const incoming = Array.from(fileList || []).filter((f) => f.type.startsWith("image/"));
  if (incoming.length === 0) {
    showError("Vui lòng chọn file ảnh (PNG, JPG, WEBP).");
    return;
  }
  const oversized = incoming.find((f) => f.size > MAX_FILE_BYTES);
  if (oversized) {
    showError(`Ảnh ${oversized.name} vượt quá giới hạn 10 MB.`);
    return;
  }
  hideError();
  const spaceLeft = MAX_IMAGES - selectedFiles.length;
  if (spaceLeft <= 0) {
    showError(`Chỉ chọn tối đa ${MAX_IMAGES} ảnh cùng lúc.`);
    return;
  }
  selectedFiles.push(...incoming.slice(0, spaceLeft));
  if (incoming.length > spaceLeft) {
    showError(`Đã lấy ${spaceLeft} ảnh đầu tiên (giới hạn chọn ${MAX_IMAGES} ảnh cùng lúc).`);
  }
  renderThumbnails();
}

async function checkServer() {
  const api = getApiBase();
  if (!api) {
    setStatus("offline", "Chưa nhập link API");
    return false;
  }
  if (isNotebookLink(api)) {
    setStatus("offline", "Cần link API từ Cell 3");
    showError("Hãy chạy Cell 3 trong Colab rồi dán link https://...trycloudflare.com, không dán link trang notebook.");
    return false;
  }
  localStorage.setItem(STORAGE_KEY, api);
  setStatus("", "Đang kiểm tra...");

  try {
    const res = await fetch(`${api}/health`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (data.model_loaded) {
      setStatus("online", `Sẵn sàng (${data.gpu})`);
      return true;
    }
    setStatus("", `Đang tải model trên ${data.gpu}...`);
    return false;
  } catch (err) {
    setStatus("offline", "Không kết nối được server");
    return false;
  }
}

function updateStudioPanel() {
  renderObjectList();
  document.querySelectorAll(".quick-transform .transform-number").forEach((input) => {
    input.disabled = !studio.getSelected();
  });
  const dimensions = studio.getDimensionsMm();
  studioToolbar.classList.toggle("hidden", !studio.hasModel() && !studio.canUndo());
  undoBtn.disabled = !studio.canUndo();
  redoBtn.disabled = !studio.canRedo();
  if (!dimensions) return;
  dimensionInputs.forEach((input, axis) => {
    if (document.activeElement !== input) input.value = dimensions[axis].toFixed(1);
  });
  toolButtons.forEach((button) => {
    button.classList.toggle("active", button.dataset.tool === studio.mode);
  });
  const object = studio.getSelected();
  if (object) {
    document.getElementById("objectNameInput").value = object.name;
    for (const input of document.querySelectorAll(".transform-number")) {
      if (document.activeElement === input) continue;
      const { transform, axis } = input.dataset;
      const value = object[transform][axis];
      input.value = transform === "position" ? (value * 1000).toFixed(1)
        : transform === "rotation" ? (value * 180 / Math.PI).toFixed(1) : value.toFixed(3);
    }
    const size = new THREE.Box3().setFromObject(object).getSize(new THREE.Vector3()).multiplyScalar(1000);
    document.getElementById("measurements").textContent = `Bounding box: ${size.x.toFixed(1)} × ${size.y.toFixed(1)} × ${size.z.toFixed(1)} mm`;
  }
}

function renderObjectList() {
  const list = document.getElementById("objectList");
  list.replaceChildren();
  for (const object of studio.getObjects()) {
    const row = document.createElement("div");
    row.className = "object-row" + (studio.selectedIds.has(object.userData.workbenchId) ? " active" : "");
    let depth = 0, parent = object.parent;
    while (parent && parent !== studio.root) { if (parent.userData.workbenchId) depth += 1; parent = parent.parent; }
    row.style.paddingLeft = `${5 + depth * 16}px`;
    const visibility = document.createElement("button");
    visibility.textContent = object.visible ? "👁" : "○";
    visibility.title = "Ẩn / hiện";
    visibility.onclick = (event) => { event.stopPropagation(); studio.select(object.userData.workbenchId); studio.setSelectedVisible(!object.visible); };
    const lock = document.createElement("button");
    lock.textContent = object.userData.locked ? "🔒" : "🔓";
    lock.title = "Khóa / mở";
    lock.onclick = (event) => { event.stopPropagation(); studio.select(object.userData.workbenchId); studio.setSelectedLocked(!object.userData.locked); };
    const name = document.createElement("span"); name.textContent = object.name;
    row.append(visibility, lock, name);
    row.onclick = (event) => studio.select(object.userData.workbenchId, event.ctrlKey || event.metaKey);
    list.appendChild(row);
  }
}

function renderBatchTabs() {
  if (batchResults.length <= 1) {
    batchTabs.classList.add("hidden");
    batchTabs.innerHTML = "";
    return;
  }
  batchTabs.classList.remove("hidden");
  batchTabs.innerHTML = "";

  batchResults.forEach((item, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "batch-tab" + (idx === activeResultIndex ? " active" : "") + (item.status === "error" ? " error" : "");
    const icon = item.status === "done" ? "✅" : item.status === "error" ? "❌" : "⏳";
    btn.textContent = `${icon} ${item.label}`;
    btn.disabled = item.status !== "done";
    btn.addEventListener("click", () => selectResult(idx));
    batchTabs.appendChild(btn);
  });
}

async function selectResult(idx) {
  const item = batchResults[idx];
  if (!item || item.status !== "done") return;
  if (activeResultIndex >= 0 && studio.hasModel()) {
    batchResults[activeResultIndex].editorState = studio.getProjectState();
  }
  activeResultIndex = idx;
  const requestId = ++selectionToken;
  renderBatchTabs();
  studio.clear();
  viewerEmpty.textContent = "Đang mở mô hình trong Studio...";
  viewerEmpty.classList.remove("hidden");
  resultSection.classList.add("hidden");

  const api = item.api || getApiBase();
  try {
    const loaded = await studio.loadFromUrl(`${api}/jobs/${item.job_id}/download/glb`, {
      name: item.label,
      initialHeightMm: 100,
    });
    if (!loaded || requestId !== selectionToken) return;
    if (item.editorState) studio.restoreProjectState(item.editorState);
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.remove("hidden");
    meshStats.textContent = `${item.label} • ${item.vertices.toLocaleString()} đỉnh • ${item.faces.toLocaleString()} mặt`;
    updateStudioPanel();
  } catch (error) {
    if (requestId !== selectionToken) return;
    viewerEmpty.textContent = "Không mở được GLB. Hãy kiểm tra API hoặc tải lại mô hình.";
    showError(error.message || "Không mở được mô hình 3D.");
  }
}

function leaveCurrentResult() {
  if (activeResultIndex >= 0 && studio.hasModel()) {
    batchResults[activeResultIndex].editorState = studio.getProjectState();
  }
  activeResultIndex = -1;
  renderBatchTabs();
}

async function openLocalGlb(file) {
  leaveCurrentResult();
  const requestId = ++selectionToken;
  viewerEmpty.textContent = "Đang mở file GLB...";
  viewerEmpty.classList.remove("hidden");
  try {
    const loaded = await studio.loadFromFile(file);
    if (!loaded || requestId !== selectionToken) return;
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = `File từ máy: ${file.name}`;
    updateStudioPanel();
  } catch (error) {
    if (requestId !== selectionToken) return;
    viewerEmpty.textContent = "Không mở được file GLB.";
    showError(error.message || "File GLB không hợp lệ.");
  }
}

function openSample() {
  leaveCurrentResult();
  selectionToken += 1;
  studio.loadSample();
  viewerEmpty.classList.add("hidden");
  resultSection.classList.remove("hidden");
  originalDownloads.classList.add("hidden");
  meshStats.textContent = "Mẫu thử 3D • không cần kết nối Colab";
  updateStudioPanel();
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function createOfflineSolidModel() {
  const preset = getSolidPreset();
  const activeFile = selectedFiles[activeInputIndex];
  if (!activeFile) return;

  leaveCurrentResult();
  const requestId = ++selectionToken;
  hideError();
  isProcessing = true;
  updateProcessBtnState();
  progressBox.classList.remove("hidden");

  try {
    let modelGroup;
    let statsLabel;
    let modelName = activeFile.name;

    if (preset === "frame") {
      progressText.textContent = "Đang nắn phẳng tranh & dựng khung 3D...";
      await sleep(0);
      if (requestId !== selectionToken) return;
      const warpedCanvas = await regionEditor.exportWarpedCanvas(activeFile);
      if (requestId !== selectionToken) return;
      modelGroup = buildFramedArtwork(warpedCanvas);
      statsLabel = `Khung tranh 3D (${warpedCanvas.width}×${warpedCanvas.height} px) • chạy trên trình duyệt`;
    } else {
      const faceFiles = selectedFiles.slice(0, 4);
      const warpedCanvases = [];
      for (let i = 0; i < faceFiles.length; i += 1) {
        if (requestId !== selectionToken) return;
        progressText.textContent = `Đang nắn phẳng mặt ${i + 1}/${faceFiles.length}...`;
        await sleep(0);
        if (requestId !== selectionToken) return;
        warpedCanvases.push(await regionEditor.exportWarpedCanvas(faceFiles[i]));
      }
      if (requestId !== selectionToken) return;
      const topRatio =
        preset === "box" ? SOLID_PRESETS.box.topRatio : Number(topRatioInput.value) / 100;
      const depthRatio = Number(depthRatioInput.value) / 100;
      modelGroup = buildSolidFromCanvases(warpedCanvases, { preset, topRatio, depthRatio });
      const title = preset === "pyramid" ? "Khối chóp 4 mặt" : "Khối hộp / Bia 3D";
      statsLabel = `${title} (${warpedCanvases.length} ảnh mặt) • chạy trên trình duyệt`;
      modelName = faceFiles.length > 1 ? `${preset}_${faceFiles.length}_faces` : faceFiles[0].name;
    }

    if (requestId !== selectionToken) return;
    studio.loadObject(modelGroup, { name: modelName, initialHeightMm: 100 });
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = statsLabel;
    updateStudioPanel();
  } catch (err) {
    showError(err.message || "Không tạo được khối 3D trên trình duyệt.");
  } finally {
    isProcessing = false;
    progressBox.classList.add("hidden");
    updateProcessBtnState();
  }
}

async function startProcess() {
  if (selectedFiles.length === 0 || isProcessing) return;
  if (getWorkflowType() === "frame") {
    await createOfflineSolidModel();
    return;
  }
  await addSelectedToQueue(true);
}

function generationConfig() {
  const value = (id) => document.getElementById(id).value;
  const optional = (id) => value(id) === "" ? null : Number(value(id));
  const preset = value("generationPreset");
  const presets = { fast: [8, 8], high: [30, 30], balanced: [null, null], custom: [null, null] };
  const [defaultSparse, defaultSlat] = presets[preset];
  return {
    multiAlgo: getMultiAlgo(), seed: Number(value("seedInput")),
    randomSeed: document.getElementById("randomSeedInput").checked,
    textureSize: Number(value("textureSizeInput")), simplify: Number(value("simplifyInput")),
    sparseSteps: optional("sparseStepsInput") ?? defaultSparse,
    sparseGuidance: optional("sparseGuidanceInput"),
    slatSteps: optional("slatStepsInput") ?? defaultSlat,
    slatGuidance: optional("slatGuidanceInput"),
    retentionHours: Number(value("retentionInput")),
  };
}

async function addSelectedToQueue(start = false) {
  if (isProcessing || getWorkflowType() !== "trellis" || !selectedFiles.length) return;
  isProcessing = true;
  updateProcessBtnState();
  hideError();
  progressBox.classList.remove("hidden");
  progressText.textContent = "Đang lưu ảnh đã cắt vào hàng đợi...";
  try {
    const files = await Promise.all(selectedFiles.map(prepareInputFile));
    const oversized = files.find((file) => file.size > MAX_FILE_BYTES);
    if (oversized) throw new Error(`${oversized.name} vượt quá 10 MB sau khi cắt.`);
    const config = generationConfig();
    const name = document.getElementById("artifactNameInput").value.trim();
    const batch = files.length > 1 && getSelectedMode() === "batch";
    if (!batch && files.length > 12) throw new Error("Multi-view hỗ trợ tối đa 12 ảnh mỗi job. Chọn Batch để tạo job riêng.");
    const count = Math.max(1, Math.min(8, Number(document.getElementById("bestOfInput").value) || 1));
    for (let n = 0; n < count; n += 1) {
      const seed = config.randomSeed ? crypto.getRandomValues(new Uint32Array(1))[0] : config.seed + n;
      if (batch) {
        for (let i = 0; i < files.length; i += 1) await generationQueue.add(name || files[i].name.replace(/\.[^.]+$/, ""), [files[i]], { ...config, seed, viewLabels: [viewLabels.get(selectedFiles[i]) || "unlabeled"] });
      } else {
        await generationQueue.add(`${name || files[0].name.replace(/\.[^.]+$/, "")}${count > 1 ? ` seed ${seed}` : ""}`, files, { ...config, seed, viewLabels: selectedFiles.map((file) => viewLabels.get(file) || "unlabeled") });
      }
    }
    if (start) await generationQueue.start();
    document.getElementById("queuePanel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (error) {
    showError(error.message || "Không thêm được job vào queue.");
  } finally {
    progressBox.classList.add("hidden");
    isProcessing = false;
    updateProcessBtnState();
  }
}

async function openQueueResult(job) {
  leaveCurrentResult();
  const url = `${job.api}/jobs/${job.backendId}/download/glb`;
  if (job.localResults?.glb) {
    await studio.loadFromFile(new File([job.localResults.glb], `${job.name}.glb`), { name: job.name, initialHeightMm: 100 });
  } else {
    await studio.loadFromUrl(url, { name: job.name, initialHeightMm: 100, add: true });
  }
  batchResults = [{ label: job.name, job_id: job.backendId, api: job.api, status: "done" }];
  activeResultIndex = 0;
  viewerEmpty.classList.add("hidden");
  resultSection.classList.remove("hidden");
  originalDownloads.classList.toggle("hidden", !job.backendId || !job.api);
  meshStats.textContent = `${job.name} • ${job.vertices || "?"} đỉnh • ${job.faces || "?"} mặt`;
  updateStudioPanel();
}

function downloadFormat(fmt) {
  const item = batchResults[activeResultIndex];
  if (!item || !item.job_id) return;
  const api = item.api || getApiBase();
  const url = `${api}/jobs/${item.job_id}/download/${fmt}`;

  const a = document.createElement("a");
  a.href = url;
  a.download = `trellis_${item.job_id}.${fmt}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
function recordExport(format, blob) {
  if (blob) document.getElementById("exportInfo").textContent = `${format}: ${(blob.size / 1024).toFixed(1)} KB thực tế`;
}

async function saveProject() {
  const entries = [];
  const manifest = { version: 1, createdAt: new Date().toISOString(), images: [], masks: [], jobs: [], scene: studio.hasModel() ? "scene.glb" : null };
  if (studio.hasModel()) entries.push({ name: "scene.glb", data: await studio.sceneGlb() });
  for (let i = 0; i < selectedFiles.length; i += 1) {
    const file = selectedFiles[i];
    const path = `images/${i}_${sanitizeFilename(file.name)}`;
    entries.push({ name: path, data: file });
    manifest.images.push({ path, name: file.name, type: file.type, enhancement: enhancements.get(file) || null,
      viewLabel: viewLabels.get(file) || "unlabeled", region: regionEditor.getState(file) });
    const state = maskEditor.files.get(file);
    if (state) for (let j = 0; j < state.masks.length; j += 1) {
      const mask = state.masks[j];
      const maskPath = `masks/${i}_${j}.png`;
      const blob = await new Promise((resolve) => mask.canvas.toBlob(resolve, "image/png"));
      entries.push({ name: maskPath, data: blob });
      manifest.masks.push({ imageIndex: i, path: maskPath, name: mask.name, color: mask.color, visible: mask.visible });
    }
  }
  for (const job of generationQueue.jobs) {
    const record = { id: job.id, name: job.name, status: job.status, mode: job.mode, multiAlgo: job.multiAlgo,
      seed: job.seed, textureSize: job.textureSize, simplify: job.simplify, sparseSteps: job.sparseSteps,
      sparseGuidance: job.sparseGuidance, slatSteps: job.slatSteps, slatGuidance: job.slatGuidance,
      retentionHours: job.retentionHours, outputs: [], files: [] };
    for (let i = 0; i < job.files.length; i += 1) {
      const file = job.files[i];
      const path = `jobs/${job.id}/input_${i}.png`;
      entries.push({ name: path, data: file });
      record.files.push({ path, name: file.name, type: file.type });
    }
    if (job.status === "completed") for (const format of job.outputs) {
      try {
        const path = `jobs/${job.id}/model.${format}`;
        entries.push({ name: path, data: await generationQueue.download(job.id, format) });
        record.outputs.push({ path, format });
      } catch (error) {
        record.outputWarning = `Không tải được ${format}: ${error.message}`;
      }
    }
    manifest.jobs.push(record);
  }
  entries.unshift({ name: "manifest.json", data: new Blob([JSON.stringify(manifest, null, 2)], { type: "application/json" }) });
  const zip = await createZip(entries);
  saveBlob(zip, "image-to-3d-project.zip");
  try { await generationQueue.store.setting("lastProject", zip); }
  catch (error) { showError(`ZIP đã tải xuống nhưng IndexedDB không đủ chỗ: ${error.message}`); }
}

async function openProject(file) {
  await generationQueue.pause();
  const entries = await readStoredZip(file);
  const manifest = JSON.parse(await entries.get("manifest.json").text());
  if (manifest.version !== 1) throw new Error("Phiên bản project chưa hỗ trợ.");
  if (manifest.scene && entries.has(manifest.scene)) {
    await studio.loadSceneGlb(entries.get(manifest.scene));
    viewerEmpty.classList.add("hidden"); resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden"); updateStudioPanel();
  }
  selectedFiles = manifest.images.map((image) => {
    const blob = entries.get(image.path);
    if (!blob) throw new Error(`Thiếu ảnh ${image.path}`);
    return new File([blob], image.name, { type: image.type });
  });
  manifest.images.forEach((image, index) => {
    if (image.enhancement) enhancements.set(selectedFiles[index], image.enhancement);
    viewLabels.set(selectedFiles[index], image.viewLabel || "unlabeled");
    if (image.region) Object.assign(regionEditor.getState(selectedFiles[index]), image.region);
  });
  renderThumbnails();
  for (const mask of manifest.masks || []) {
    const blob = entries.get(mask.path);
    if (blob) await maskEditor.restoreMask(selectedFiles[mask.imageIndex], blob, mask);
  }
  await maskEditor.setFile(selectedFiles[activeInputIndex] || null);
  for (const saved of manifest.jobs || []) {
    if (generationQueue.jobs.some((job) => job.id === saved.id || job.sourceProjectId === saved.id)) continue;
    const files = saved.files.map((item) => {
      const blob = entries.get(item.path);
      if (!blob) throw new Error(`Thiếu ảnh job: ${item.path}`);
      return new File([blob], item.name, { type: item.type });
    });
    const job = await generationQueue.add(saved.name, files, saved);
    await generationQueue.update(job.id, { sourceProjectId: saved.id });
    const localResults = {};
    for (const item of saved.outputs) localResults[item.format] = entries.get(item.path);
    if (saved.status === "completed" && localResults.glb) {
      await generationQueue.update(job.id, { status: "completed", step: "Khôi phục từ project ZIP", outputs: Object.keys(localResults), localResults, finishedAt: Date.now() });
    } else if (saved.status !== "pending") {
      await generationQueue.update(job.id, { status: "interrupted", step: "Cần gửi lại từ ảnh đã lưu", error: saved.outputWarning || null });
    }
  }
}

// Event listeners
apiUrlInput.addEventListener("input", updateProcessBtnState);
checkServerBtn.addEventListener("click", checkServer);
copyShareBtn.addEventListener("click", async () => {
  const api = getApiBase();
  if (!api || isNotebookLink(api)) return showError("Hãy nhập link API từ Cell 3 trước khi copy link chia sẻ.");
  const shareUrl = `${window.location.origin}${window.location.pathname}?api=${encodeURIComponent(api)}`;
  try {
    await navigator.clipboard.writeText(shareUrl);
    const oldText = copyShareBtn.textContent;
    copyShareBtn.textContent = "Đã copy!";
    setTimeout(() => {
      copyShareBtn.textContent = oldText;
    }, 1500);
  } catch {
    prompt("Copy link chia sẻ bên dưới:", shareUrl);
  }
});

imageInput.addEventListener("change", (e) => {
  addFiles(e.target.files);
  imageInput.value = "";
});
document.getElementById("viewLabelSelect").addEventListener("change", (event) => {
  const file = selectedFiles[activeInputIndex];
  if (file) { viewLabels.set(file, event.target.value); renderThumbnails(); }
});
addMoreBtn.addEventListener("click", () => imageInput.click());
clearAllBtn.addEventListener("click", () => {
  selectedFiles = [];
  activeInputIndex = 0;
  renderThumbnails();
});
workflowInputs.forEach((input) => {
  input.addEventListener("change", () => syncEditorView());
});
solidPresetInputs.forEach((input) => {
  input.addEventListener("change", () => {
    const preset = getSolidPreset();
    const defaults = SOLID_PRESETS[preset];
    if (defaults) {
      if (preset === "pyramid") {
        topRatioInput.value = String(Math.round(defaults.topRatio * 100));
      }
      depthRatioInput.value = String(Math.round(defaults.depthRatio * 100));
    }
    syncSolidVisibility();
    updateEditorLabels();
    updateProcessBtnState();
  });
});
topRatioInput.addEventListener("input", syncSolidControlLabels);
depthRatioInput.addEventListener("input", syncSolidControlLabels);
processModeInputs.forEach((input) => {
  input.addEventListener("change", () => syncEditorView());
});
resetRegionBtn.addEventListener("click", () => regionEditor.resetActive());
document.getElementById("maskNewBtn").addEventListener("click", () => {
  try { maskEditor.addMask(); } catch (error) { showError(error.message); }
});
document.getElementById("maskSelect").addEventListener("change", (event) => maskEditor.select(event.target.value));
document.getElementById("maskNameInput").addEventListener("change", (event) => {
  if (maskEditor.active) { maskEditor.active.name = event.target.value.trim() || "Vùng"; renderMaskControls(); }
});
document.getElementById("maskColorInput").addEventListener("input", (event) => {
  if (maskEditor.active) { maskEditor.active.color = event.target.value; maskEditor.active.tintCanvas = null; maskEditor.render(); }
});
document.querySelectorAll("[data-mask-tool]").forEach((button) => button.addEventListener("click", () => {
  maskEditor.setTool(button.dataset.maskTool);
  document.querySelectorAll("[data-mask-tool]").forEach((item) => item.classList.toggle("btn-secondary", item === button));
}));
document.getElementById("maskBrushSize").addEventListener("input", (event) => { maskEditor.brushSize = Number(event.target.value); });
for (const [id, method] of [["maskInvertBtn", "invert"], ["maskFeatherBtn", "feather"], ["maskExpandBtn", "morphology"], ["maskShrinkBtn", "morphology"], ["maskUndoBtn", "undo"], ["maskRedoBtn", "redo"], ["maskResetBtn", "reset"]]) {
  document.getElementById(id).addEventListener("click", () => {
    if (method === "morphology") maskEditor.morphology(id === "maskExpandBtn" ? "expand" : "shrink", 1);
    else maskEditor[method]();
  });
}
document.getElementById("maskExportBtn").addEventListener("click", async () => {
  try {
    const file = await maskEditor.exportMaskFile(maskEditor.active, true);
    const url = URL.createObjectURL(file);
    const a = document.createElement("a"); a.href = url; a.download = file.name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  } catch (error) { showError(error.message); }
});
document.getElementById("maskQueueBtn").addEventListener("click", async () => {
  try {
    const mask = maskEditor.active;
    const file = await maskEditor.exportMaskFile(mask, true);
    await generationQueue.add(mask.name, [file], { ...generationConfig(), mask: { id: mask.id, name: mask.name, source: maskEditor.file?.name } });
    document.getElementById("queuePanel").scrollIntoView({ behavior: "smooth" });
  } catch (error) { showError(error.message); }
});
let rembgPreview = null;
let rembgPreviewUrl = null;
document.getElementById("rembgPreviewBtn").addEventListener("click", async () => {
  const file = selectedFiles[activeInputIndex];
  const api = getApiBase();
  if (!file || !api || isNotebookLink(api)) return showError("Hãy chọn ảnh và kết nối API Colab trước.");
  const button = document.getElementById("rembgPreviewBtn");
  button.disabled = true;
  try {
    const form = new FormData(); form.append("file", file);
    const response = await fetch(`${api}/images/remove-background`, { method: "POST", body: form, signal: AbortSignal.timeout(180000) });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(typeof detail.detail === "string" ? detail.detail : JSON.stringify(detail.detail || detail) || `HTTP ${response.status}`);
    }
    rembgPreview = { file, blob: await response.blob() };
    if (rembgPreviewUrl) URL.revokeObjectURL(rembgPreviewUrl);
    rembgPreviewUrl = URL.createObjectURL(rembgPreview.blob);
    const image = document.getElementById("rembgPreviewImage"); image.src = rembgPreviewUrl; image.classList.remove("hidden");
    document.getElementById("rembgApplyBtn").disabled = false;
  } catch (error) { showError(error.message); }
  finally { button.disabled = false; }
});
document.getElementById("rembgApplyBtn").addEventListener("click", async () => {
  try {
    if (!rembgPreview || rembgPreview.file !== selectedFiles[activeInputIndex]) throw new Error("Hãy xem trước mask cho ảnh đang chọn.");
    await maskEditor.importAlpha(rembgPreview.blob);
  } catch (error) { showError(error.message); }
});
for (const name of ENH_FIELDS) document.getElementById(`enh${name}`).addEventListener("input", () => {
  const file = selectedFiles[activeInputIndex];
  if (file) enhancements.set(file, readEnhancementControls());
});
document.getElementById("enhPreviewBtn").addEventListener("click", async () => {
  const file = selectedFiles[activeInputIndex];
  if (!file) return showError("Hãy chọn ảnh trước.");
  try {
    enhancementPreviewUrls.forEach((url) => URL.revokeObjectURL(url));
    const before = URL.createObjectURL(file);
    const after = URL.createObjectURL(await enhanceFile(file, readEnhancementControls(), 600));
    enhancementPreviewUrls = [before, after];
    const panel = document.getElementById("enhPreview");
    panel.replaceChildren();
    for (const [label, url] of [["Before", before], ["After", after]]) {
      const item = document.createElement("figure");
      const img = document.createElement("img"); img.src = url; img.alt = label;
      const caption = document.createElement("figcaption"); caption.textContent = label;
      item.append(img, caption); panel.appendChild(item);
    }
  } catch (error) { showError(error.message); }
});
window.addEventListener("resize", () => regionEditor.render());
window.addEventListener("resize", () => maskEditor.render());
processBtn.addEventListener("click", startProcess);
document.getElementById("addQueueBtn").addEventListener("click", () => addSelectedToQueue(false));
openGlbBtn.addEventListener("click", () => openGlbInput.click());
openGlbInput.addEventListener("change", async (event) => {
  for (const file of event.target.files) await openLocalGlb(file);
  openGlbInput.value = "";
});
sampleBtn.addEventListener("click", openSample);
toolButtons.forEach((button) => {
  button.addEventListener("click", () => studio.setMode(button.dataset.tool));
});
undoBtn.addEventListener("click", () => studio.undo());
redoBtn.addEventListener("click", () => studio.redo());
fitViewBtn.addEventListener("click", () => studio.fitView());
dimensionInputs.forEach((input) => {
  input.addEventListener("change", () => {
    try {
      studio.setDimension(Number(input.dataset.axis), Number(input.value), lockRatioInput.checked);
      hideError();
    } catch (error) {
      showError(error.message);
      input.value = studio.getDimensionsMm()[Number(input.dataset.axis)].toFixed(1);
    }
    updateStudioPanel();
  });
});
exportGlbBtn.addEventListener("click", async () => {
  try {
    recordExport("GLB", await studio.exportGlb());
  } catch (error) {
    showError(`Không xuất được GLB: ${error.message}`);
  }
});
exportStlBtn.addEventListener("click", () => {
  try {
    recordExport("STL", studio.exportStl());
  } catch (error) {
    showError(`Không xuất được STL: ${error.message}`);
  }
});
document.getElementById("exportObjBtn").addEventListener("click", () => {
  try { recordExport("OBJ", studio.exportObj()); } catch (error) { showError(error.message); }
});
document.getElementById("exportSceneBtn").addEventListener("click", async () => {
  try { const blob = await studio.sceneGlb(); saveBlob(blob, "workbench_scene.glb"); recordExport("Scene GLB", blob); }
  catch (error) { showError(error.message); }
});
document.getElementById("exportSelectedBtn").addEventListener("click", async () => {
  try { const blob = await studio.sceneGlb(true); saveBlob(blob, `${sanitizeFilename(studio.getSelected()?.name)}.glb`); recordExport("Selected GLB", blob); }
  catch (error) { showError(error.message); }
});
document.getElementById("exportScreenshotBtn").addEventListener("click", async () => {
  try { const blob = await studio.screenshot(); saveBlob(blob, "workbench_view.png"); recordExport("Screenshot", blob); }
  catch (error) { showError(error.message); }
});
document.getElementById("saveProjectBtn").addEventListener("click", () => saveProject().catch((error) => showError(error.message)));
document.getElementById("openProjectBtn").addEventListener("click", () => document.getElementById("openProjectInput").click());
document.getElementById("restoreProjectBtn").addEventListener("click", async () => {
  try {
    const zip = await generationQueue.store.setting("lastProject");
    if (!zip) throw new Error("Chưa có project lưu local. Hãy dùng Save Project ZIP trước.");
    await openProject(zip);
  } catch (error) { showError(error.message); }
});
document.getElementById("openProjectInput").addEventListener("change", (event) => {
  const file = event.target.files[0];
  if (file) openProject(file).catch((error) => showError(error.message));
  event.target.value = "";
});
document.getElementById("studioFullscreenBtn").addEventListener("click", () => {
  document.querySelector(".viewer-wrap").requestFullscreen().catch((error) => showError(error.message));
});
for (const [id, method] of [["objectDuplicateBtn", "duplicateSelected"], ["objectDeleteBtn", "deleteSelected"],
  ["objectGroupBtn", "groupSelected"], ["objectUngroupBtn", "ungroupSelected"], ["objectIsolateBtn", "isolateSelected"],
  ["objectFocusBtn", "fitView"], ["autoCenterBtn", "autoCenter"], ["dropGroundBtn", "dropToGround"],
  ["resetTransformBtn", "resetTransform"], ["resetOriginBtn", "resetOrigin"]]) {
  document.getElementById(id).addEventListener("click", () => {
    try { studio[method](); } catch (error) { showError(error.message); }
  });
}
document.getElementById("objectNameInput").addEventListener("change", (event) => studio.renameSelected(event.target.value));
document.getElementById("addPrimitiveBtn").addEventListener("click", () => {
  try {
    studio.addPrimitive(document.getElementById("primitiveType").value, {
      width: document.getElementById("primitiveWidth").value,
      height: document.getElementById("primitiveHeight").value,
      depth: document.getElementById("primitiveDepth").value,
      segments: document.getElementById("primitiveSegments").value,
      color: document.getElementById("primitiveColor").value,
    });
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = "Primitive trên trình duyệt • không cần Colab";
  } catch (error) { showError(error.message); }
});
for (const input of document.querySelectorAll(".transform-number")) input.addEventListener("change", () => {
  const object = studio.getSelected();
  if (!object) return;
  const { transform, axis } = input.dataset;
  const value = Number(input.value);
  if (!Number.isFinite(value)) return showError("Giá trị transform không hợp lệ.");
  object[transform][axis] = transform === "position" ? value / 1000 : transform === "rotation" ? value * Math.PI / 180 : value;
  studio.pushHistory();
});
document.getElementById("transformSpace").addEventListener("change", (event) => studio.setSpace(event.target.value));
for (const id of ["gridSnapInput", "rotationSnapInput"]) document.getElementById(id).addEventListener("change", () =>
  studio.setSnap(Number(document.getElementById("gridSnapInput").value), Number(document.getElementById("rotationSnapInput").value)));
document.querySelectorAll("[data-align]").forEach((button) => button.addEventListener("click", () => studio.alignSelected(button.dataset.align)));
document.getElementById("cameraMode").addEventListener("change", (event) => studio.setCameraMode(event.target.value));
document.getElementById("cameraView").addEventListener("change", (event) => studio.setView(event.target.value));
document.getElementById("displayMode").addEventListener("change", (event) => studio.setDisplayMode(event.target.value));
document.getElementById("gridToggle").addEventListener("change", (event) => studio.setGridVisible(event.target.checked));
let referenceUrl = null;
function updateReferenceOverlay() {
  const split = document.getElementById("referenceSplit").checked;
  const visible = Boolean(referenceUrl) && (split || document.getElementById("referenceOverlayToggle").checked);
  document.getElementById("referenceOverlay").classList.toggle("hidden", !visible);
  document.querySelector(".viewer-wrap").classList.toggle("split-reference", Boolean(referenceUrl) && split);
  studio.resize();
}
document.getElementById("referenceInput").addEventListener("change", (event) => {
  if (referenceUrl) URL.revokeObjectURL(referenceUrl);
  referenceUrl = null;
  const file = event.target.files[0];
  if (!file) {
    document.getElementById("referenceOverlay").removeAttribute("src");
    updateReferenceOverlay(); syncReferencePreview();
    return;
  }
  referenceUrl = URL.createObjectURL(file);
  const image = document.getElementById("referenceOverlay");
  image.src = referenceUrl;
  updateReferenceOverlay();
  syncReferencePreview();
});
document.getElementById("referenceOpacity").addEventListener("input", (event) => {
  document.getElementById("referenceOverlay").style.opacity = String(Number(event.target.value) / 100);
});
document.getElementById("referenceSplit").addEventListener("change", (event) => {
  updateReferenceOverlay();
});
document.getElementById("referenceOverlayToggle").addEventListener("change", updateReferenceOverlay);
document.getElementById("measureDistanceBtn").addEventListener("click", () => {
  studio.setMeasureMode("distance", ({ distanceMm }) => {
    document.getElementById("measurements").textContent = `Khoảng cách: ${distanceMm.toFixed(1)} mm`;
  });
});
document.getElementById("measureAngleBtn").addEventListener("click", () => {
  studio.setMeasureMode("angle", ({ angleDeg }) => {
    document.getElementById("measurements").textContent = `Góc: ${angleDeg.toFixed(1)}°`;
  });
});
document.getElementById("referenceScaleBtn").addEventListener("click", () => {
  const actual = Number(document.getElementById("referenceDistanceInput").value);
  if (!studio.getSelected() || !Number.isFinite(actual) || actual <= 0) return showError("Hãy chọn object và nhập khoảng cách thật hợp lệ.");
  studio.setMeasureMode("scale", ({ distanceMm, actualMm }) => {
    document.getElementById("measurements").textContent = `Đã scale theo ${actualMm} mm (đo trước: ${distanceMm.toFixed(1)} mm)`;
  }, actual);
});
let analyzedComponents = [];
const cutRotation = () => ["X", "Y", "Z"].map((axis) => Number(document.getElementById(`cutRotate${axis}`).value));
document.getElementById("cutPreviewBtn").addEventListener("click", () => studio.previewCut(
  document.getElementById("cutAxis").value, Number(document.getElementById("cutOffset").value), document.getElementById("cutSide").value, cutRotation()));
document.getElementById("cutApplyBtn").addEventListener("click", () => {
  try {
    studio.clearCutPreview();
    studio.cutSelected(document.getElementById("cutAxis").value, Number(document.getElementById("cutOffset").value),
      document.getElementById("cutSide").value, document.getElementById("cutCap").checked, cutRotation());
  } catch (error) { showError(error.message); }
});
document.getElementById("boxCutBtn").addEventListener("click", () => {
  try {
    studio.boxCropSelected(Object.fromEntries(["x", "y", "z"].flatMap((axis) => [
      [`min${axis}`, Number(document.getElementById(`boxMin${axis.toUpperCase()}`).value)],
      [`max${axis}`, Number(document.getElementById(`boxMax${axis.toUpperCase()}`).value)],
    ])), document.getElementById("cutCap").checked);
  } catch (error) { showError(error.message); }
});
document.getElementById("meshSelectionMode").addEventListener("change", (event) => studio.setSelectionMode(event.target.value));
document.getElementById("meshDeleteFacesBtn").addEventListener("click", () => {
  try { studio.deleteSelectedFaces(); } catch (error) { showError(error.message); }
});
document.getElementById("componentAnalyzeBtn").addEventListener("click", () => {
  try {
    analyzedComponents = studio.listComponents();
    const list = document.getElementById("componentList"); list.replaceChildren();
    analyzedComponents.forEach((component, index) => {
      const label = document.createElement("label"); label.className = "object-row";
      const radio = document.createElement("input"); radio.type = "radio"; radio.name = "componentChoice"; radio.value = index;
      radio.onchange = () => studio.highlightFaces(component.mesh, component.faces);
      const text = document.createElement("span"); text.textContent = `Component ${index + 1}: ${component.faceCount} faces`;
      label.append(radio, text); list.appendChild(label);
    });
  } catch (error) { showError(error.message); }
});
document.getElementById("componentRemoveBtn").addEventListener("click", () => {
  try {
    const chosen = document.querySelector('input[name="componentChoice"]:checked');
    if (!chosen) throw new Error("Hãy chọn component cần xóa.");
    studio.removeComponent(analyzedComponents[Number(chosen.value)]);
    document.getElementById("componentAnalyzeBtn").click();
  } catch (error) { showError(error.message); }
});
document.getElementById("componentKeepLargestBtn").addEventListener("click", () => {
  try { studio.keepLargestComponent(); document.getElementById("componentAnalyzeBtn").click(); }
  catch (error) { showError(error.message); }
});
document.getElementById("componentRemoveSmallBtn").addEventListener("click", () => {
  try { studio.removeSmallComponents(Number(document.getElementById("componentThreshold").value)); document.getElementById("componentAnalyzeBtn").click(); }
  catch (error) { showError(error.message); }
});
document.getElementById("meshInspectBtn").addEventListener("click", () => {
  try {
    const reports = studio.inspectSelected();
    const measurement = studio.getMeasurements();
    document.getElementById("meshReport").textContent = reports.map((r) =>
      `${r.mesh}: ${r.vertices} vertices / ${r.faces} faces\nComponents: ${r.components.length}; boundary edges: ${r.boundaryEdges}; non-manifold edges: ${r.nonManifoldEdges}\n` +
      `Watertight: ${r.watertight}; degenerate: ${r.degenerateFaces}; duplicate faces: ${r.duplicateFaces}; duplicate vertices (UV seams tính cả): ${r.duplicateVertices}\n` +
      `Winding conflicts: ${r.windingConflicts}; UV: ${r.hasUV}; Texture: ${r.hasTexture}; Area: ${(r.area * 1e6).toFixed(1)} mm²; Volume: ${r.volume === null ? "không xác định" : (r.volume * 1e9).toFixed(1) + " mm³"}`
    ).join("\n\n");
    document.getElementById("measurements").textContent += ` • Area ${(measurement.areaMm2).toFixed(1)} mm²`;
  } catch (error) { showError(error.message); }
});
function repairSelected(method, ...args) {
  if (!studio.model) throw new Error("Hãy chọn object trước.");
  const createVersion = document.getElementById("meshCreateVersion").checked;
  if (createVersion) studio.duplicateSelected();
  try {
    const result = studio[method](...args);
    if (createVersion) studio.mergeLastHistoryStep();
    document.getElementById("meshInspectBtn").click();
    return result;
  } catch (error) {
    if (createVersion) studio.undo();
    throw error;
  }
}
for (const [id, method] of [["meshNormalsBtn", "fixNormals"], ["meshDegenerateBtn", "removeDegenerateFaces"],
  ["meshDuplicateBtn", "removeDuplicateFaces"], ["meshMergeBtn", "mergeDuplicateVertices"]])
  document.getElementById(id).addEventListener("click", () => {
    try { repairSelected(method); }
    catch (error) { showError(error.message); }
  });
for (const [id, taubin] of [["meshSmoothBtn", false], ["meshTaubinBtn", true]])
  document.getElementById(id).addEventListener("click", () => {
    try { repairSelected("smoothSelected", taubin); }
    catch (error) { showError(error.message); }
  });
document.getElementById("meshFillHolesBtn").addEventListener("click", () => {
  try {
    const filled = repairSelected("fillSmallHoles", document.getElementById("meshHoleEdges").value);
    document.getElementById("meshReport").textContent += `\nĐã vá ${filled} lỗ nhỏ. Hãy kiểm tra mesh trước khi xuất.`;
  } catch (error) { showError(error.message); }
});
document.getElementById("meshSimplifyBtn").addEventListener("click", () => {
  try {
    const original = studio.model;
    if (!original) throw new Error("Hãy chọn object trước.");
    const originalFaces = studio.inspectSelected().reduce((sum, report) => sum + report.faces, 0);
    const target = Number(document.getElementById("meshTargetFaces").value);
    const reduction = target > 0 ? (1 - target / originalFaces) * 100 : Number(document.getElementById("meshReduction").value);
    studio.duplicateSelected();
    try { studio.simplifySelected(reduction); }
    catch (error) { studio.undo(); throw error; }
    studio.model.name = `${studio.model.name} optimized`;
    studio.model.userData.optimizedFromId = original.userData.workbenchId;
    const widthMm = studio.getMeasurements().sizeMm[0];
    studio.model.position.x += Math.max(widthMm / 1000 * 1.2, 0.02);
    studio.pushHistory();
    studio.mergeLastHistoryStep();
    studio.mergeLastHistoryStep();
    studio.fitView(studio.root);
    const optimizedFaces = studio.inspectSelected().reduce((sum, report) => sum + report.faces, 0);
    document.getElementById("meshComparison").textContent =
      `Cùng một viewport/camera: Original ${originalFaces} faces → Optimized ${optimizedFaces} faces. ` +
      `Xuất từng bản để xem dung lượng file thực tế bên dưới.`;
    document.getElementById("meshInspectBtn").click();
  } catch (error) { showError(error.message); }
});
const MATERIAL_PRESETS = {
  bronze: ["#8a5a32", 0.45, 0.85], stone: ["#a7a39c", 0.9, 0], marble: ["#e6dfd1", 0.25, 0],
  wood: ["#805533", 0.75, 0], ceramic: ["#e2d5bc", 0.18, 0], gold: ["#d6ad4e", 0.25, 1],
};
document.getElementById("materialPreset").addEventListener("change", (event) => {
  const preset = MATERIAL_PRESETS[event.target.value];
  if (!preset) return;
  document.getElementById("materialColor").value = preset[0];
  document.getElementById("materialRoughness").value = preset[1] * 100;
  document.getElementById("materialMetalness").value = preset[2] * 100;
});
document.getElementById("materialApplyBtn").addEventListener("click", () => studio.applyMaterial({
  color: document.getElementById("materialColor").value,
  roughness: Number(document.getElementById("materialRoughness").value) / 100,
  metalness: Number(document.getElementById("materialMetalness").value) / 100,
  opacity: Number(document.getElementById("materialOpacity").value) / 100,
}));
document.getElementById("textureApplyBtn").addEventListener("click", async () => {
  try { await studio.applyTexture(document.getElementById("textureInput").files[0], document.getElementById("textureFace").value, Number(document.getElementById("materialTextureSize").value)); }
  catch (error) { showError(error.message); }
});
document.getElementById("textureTransformBtn").addEventListener("click", () => {
  try { studio.transformTexture({
    rotation: document.getElementById("textureRotation").value,
    scale: document.getElementById("textureScale").value,
    offsetU: document.getElementById("textureOffsetU").value,
    offsetV: document.getElementById("textureOffsetV").value,
  }); } catch (error) { showError(error.message); }
});
const syncSculpt = () => studio.setSculpt({
  mode: document.getElementById("sculptMode").value,
  radiusMm: Number(document.getElementById("sculptRadius").value),
  strength: Number(document.getElementById("sculptStrength").value),
  symmetry: document.getElementById("sculptSymmetry").checked,
});
for (const id of ["sculptMode", "sculptRadius", "sculptStrength", "sculptSymmetry"])
  document.getElementById(id).addEventListener("change", syncSculpt);
window.addEventListener("studio-error", (event) => showError(event.detail));
autoRotateToggle.addEventListener("change", (event) => {
  studio.setAutoRotate(event.target.checked);
});
window.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("drawer-open")) {
    document.querySelector('[data-workspace="studio"]').click();
    return;
  }
  if (event.key === "Escape" && document.getElementById("fileMenu").open) {
    document.getElementById("fileMenu").open = false;
    return;
  }
  if (["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) studio.redo();
    else studio.undo();
  } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
    event.preventDefault();
    studio.redo();
  } else if (studio.hasModel() && !event.ctrlKey && !event.metaKey) {
    if (event.key === "Escape") {
      studio.clearCutPreview(); studio.clearMeasure(); studio.setSculpt(null); studio.setSelectionMode("object");
      document.getElementById("sculptMode").value = "off";
      document.getElementById("meshSelectionMode").value = "object";
      return;
    }
    if (event.key === "Delete") { studio.deleteSelected(); return; }
    if (event.key.toLowerCase() === "f") { studio.fitView(); return; }
    const shortcuts = { w: "translate", e: "rotate", r: "scale" };
    const mode = shortcuts[event.key.toLowerCase()];
    if (mode) studio.setMode(mode);
  }
});

dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files.length > 0) {
    addFiles(e.dataTransfer.files);
  }
});

downloadBtns.forEach((btn) => {
  btn.addEventListener("click", () => downloadFormat(btn.dataset.fmt));
});

// Ưu tiên ?api= trên URL, sau đó tới localStorage
const urlParamApi = new URLSearchParams(window.location.search).get("api");
const initialApi = urlParamApi || localStorage.getItem(STORAGE_KEY) || "";
if (initialApi) {
  apiUrlInput.value = initialApi;
  updateProcessBtnState();
  checkServer();
}
queueUI = new QueueUI(generationQueue, { openResult: openQueueResult, showError: (error) => showError(error?.message || String(error)) });
generationQueue.init().catch((error) => showError(`Không mở được IndexedDB: ${error.message}`));
