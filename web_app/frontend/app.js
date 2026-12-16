import { Studio } from "./studio.js?v=queue-manage-1";
import { ImageRegionEditor } from "./image_editor.js";
import { buildFramedArtwork } from "./frame_builder.js";
import { buildSolidFromCanvases } from "./solid_builder.js";
import { SOLID_PRESETS } from "./solid_math.mjs";
import { JobQueue } from "./job_queue.mjs?v=mirror2d-3";
import { GlbCache } from "./glb_cache.mjs?v=queue-manage-1";
import {
  DEFAULT_HAIR_PRESETS,
  captureVideoFrameToBlob,
  formatCountdownText,
  isCameraSupported,
} from "./camera_capture.mjs?v=mirror2d-3";
import { clearDriveToken, requestDriveToken, uploadStlToDrive, validGoogleClientId } from "./drive_client.mjs?v=queue-fetch-1";
import {
  artifactFileUrl,
  deleteArtifact,
  probeAndListArtifacts,
  renameArtifact,
  saveArtifactToLibrary,
} from "./library_client.js";

const STORAGE_KEY = "trellis_api_url";
const DRIVE_CLIENT_KEY = "trellis_drive_client_id";
const MAX_IMAGES = 12;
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
const jobQueueCount = document.getElementById("jobQueueCount");
const jobQueueEmpty = document.getElementById("jobQueueEmpty");
const jobQueueList = document.getElementById("jobQueueList");
const finishedJobCount = document.getElementById("finishedJobCount");
const finishedJobsEmpty = document.getElementById("finishedJobsEmpty");
const finishedJobsList = document.getElementById("finishedJobsList");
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
const exportDriveBtn = document.getElementById("exportDriveBtn");
const driveConfigDetails = document.getElementById("driveConfigDetails");
const driveClientIdInput = document.getElementById("driveClientIdInput");
const switchDriveAccountBtn = document.getElementById("switchDriveAccountBtn");
const driveExportStatus = document.getElementById("driveExportStatus");
const driveLinkBox = document.getElementById("driveLinkBox");
const driveFileLink = document.getElementById("driveFileLink");
const copyDriveLinkBtn = document.getElementById("copyDriveLinkBtn");
const originalDownloads = document.getElementById("originalDownloads");
const downloadBtns = document.querySelectorAll(".btn-download");
const librarySaveBar = document.getElementById("librarySaveBar");
const openSaveFormBtn = document.getElementById("openSaveFormBtn");
const updateSavedBtn = document.getElementById("updateSavedBtn");
const saveAsNewBtn = document.getElementById("saveAsNewBtn");
const saveArtifactForm = document.getElementById("saveArtifactForm");
const artifactNameInput = document.getElementById("artifactNameInput");
const artifactNoteInput = document.getElementById("artifactNoteInput");
const confirmSaveBtn = document.getElementById("confirmSaveBtn");
const cancelSaveBtn = document.getElementById("cancelSaveBtn");
const librarySaveMsg = document.getElementById("librarySaveMsg");
const librarySection = document.getElementById("librarySection");
const refreshLibraryBtn = document.getElementById("refreshLibraryBtn");
const libraryUnavailableMsg = document.getElementById("libraryUnavailableMsg");
const libraryEmptyMsg = document.getElementById("libraryEmptyMsg");
const libraryGrid = document.getElementById("libraryGrid");
const garment3dBox = document.getElementById("garment3dBox");
const garmentGenderSelect = document.getElementById("garmentGenderSelect");
const garmentCategorySelect = document.getElementById("garmentCategorySelect");
const garmentEngineSelect = document.getElementById("garmentEngineSelect");
const previewHunyuanSampleBtn = document.getElementById("previewHunyuanSampleBtn");
const previewTrellisMvSampleBtn = document.getElementById("previewTrellisMvSampleBtn");
const studioHunyuanSampleBtn = document.getElementById("studioHunyuanSampleBtn");
const studioTrellisMvSampleBtn = document.getElementById("studioTrellisMvSampleBtn");
const quickMirrorDemoBtn = document.getElementById("quickMirrorDemoBtn");
const mirror2dBox = document.getElementById("mirror2dBox");
const mirrorPersonInput = document.getElementById("mirrorPersonInput");
const mirrorUploadPersonBtn = document.getElementById("mirrorUploadPersonBtn");
const mirrorOpenCamBtn = document.getElementById("mirrorOpenCamBtn");
const mirrorSnapBtn = document.getElementById("mirrorSnapBtn");
const mirrorCloseCamBtn = document.getElementById("mirrorCloseCamBtn");
const mirrorClearPersonBtn = document.getElementById("mirrorClearPersonBtn");
const mirrorCameraStage = document.getElementById("mirrorCameraStage");
const mirrorVideo = document.getElementById("mirrorVideo");
const mirrorCountdown = document.getElementById("mirrorCountdown");
const mirrorSnapCanvas = document.getElementById("mirrorSnapCanvas");
const mirrorPersonThumb = document.getElementById("mirrorPersonThumb");
const mirrorPersonStatus = document.getElementById("mirrorPersonStatus");
const mirrorGenderSelect = document.getElementById("mirrorGenderSelect");
const mirrorCategorySelect = document.getElementById("mirrorCategorySelect");
const mirrorHairGrid = document.getElementById("mirrorHairGrid");
const mirrorResultCard = document.getElementById("mirrorResultCard");
const mirrorResultMeta = document.getElementById("mirrorResultMeta");
const mirrorResultImg = document.getElementById("mirrorResultImg");
const mirrorDownload2dLink = document.getElementById("mirrorDownload2dLink");
const mirrorTo3dBtn = document.getElementById("mirrorTo3dBtn");

let mirrorPersonFile = null;
let mirrorPersonThumbUrl = null;
let mirrorCameraStream = null;
let mirrorCountdownTimer = null;
let selectedHairId = "keep";
let hairPresetsList = DEFAULT_HAIR_PRESETS;
let lastMirrorState = null;
let lastMirrorObjectUrl = null;

let selectedFiles = [];
let activeInputIndex = 0;
let previewUrls = [];
let batchResults = []; // [{ label, job_id, status, step, extents_xyz, vertices, faces, error }]
let activeResultIndex = -1;
let isProcessing = false;
let selectionToken = 0;
let libraryAvailable = false;
let libraryItems = [];
let activeLibraryId = null;
let activeArtifactSource = null;
let isSavingArtifact = false;
const studio = new Studio(studioCanvas, updateStudioPanel);
const regionEditor = new ImageRegionEditor(regionCanvas, updateEditorLabels);
const glbCache = new GlbCache({ onChange: () => renderJobQueue() });
const prefetchAttempted = new Set();
let prefetchChain = Promise.resolve();
let draggedQueueItem = null;
const jobQueue = new JobQueue({ onError: (error) => showError(error.message), onChange(items) {
  batchResults = items;
  renderBatchTabs();
  renderJobQueue();
  prefetchAvailableModels(items);
} });

function modelCacheKey(item) {
  return `${item.api}|${item.job_id}`;
}

function modelGlbUrl(item) {
  return `${item.api}/jobs/${item.job_id}/download/glb`;
}

function prefetchAvailableModels(items) {
  for (const item of items.filter((entry) => (entry.status === "done" || entry.preview_ready) && entry.job_id).slice(-2)) {
    const key = modelCacheKey(item);
    if (prefetchAttempted.has(key)) continue;
    prefetchAttempted.add(key);
    prefetchChain = prefetchChain.then(async () => {
      if (!item.removed && (item.status === "done" || item.preview_ready)) await glbCache.load(key, modelGlbUrl(item));
    }).catch(() => {});
  }
}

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
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function hideError() {
  errorBox.classList.add("hidden");
  errorBox.textContent = "";
}

function updateProcessBtnState() {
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
  const labelByWorkflow = {
    garment3d: "Dựng người mặc đồ 3D (Colab L4)",
    mirror2d: isProcessing ? "Đang thử đồ & đổi tóc 2D..." : "Thử Đồ & Đổi Tóc 2D (~10–15s)",
  };
  processBtn.textContent = labelByWorkflow[workflow] || "Thêm vào hàng đợi tạo 3D";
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
  workflowBox.classList.toggle("hidden", !hasFiles);
  regionEditorBox.classList.toggle("hidden", !hasFiles);
  if (!hasFiles) {
    solidPresetBox.classList.add("hidden");
    modeBox.classList.add("hidden");
    regionEditor.setTarget(null, "crop");
    updateProcessBtnState();
    return;
  }

  activeInputIndex = Math.max(0, Math.min(activeInputIndex, selectedFiles.length - 1));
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
    syncGarment3dUi();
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
  syncGarment3dUi();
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
    showError(`Chỉ hỗ trợ tối đa ${MAX_IMAGES} ảnh.`);
    return;
  }
  selectedFiles.push(...incoming.slice(0, spaceLeft));
  if (incoming.length > spaceLeft) {
    showError(`Đã lấy ${spaceLeft} ảnh đầu tiên (giới hạn tối đa ${MAX_IMAGES} ảnh).`);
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
      void syncHairPresetsFromServer(api);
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
  const dimensions = studio.getDimensionsMm();
  studioToolbar.classList.toggle("hidden", !dimensions);
  if (!dimensions) return;
  dimensionInputs.forEach((input, axis) => {
    if (document.activeElement !== input) input.value = dimensions[axis].toFixed(1);
  });
  undoBtn.disabled = !studio.canUndo();
  redoBtn.disabled = !studio.canRedo();
  toolButtons.forEach((button) => {
    button.classList.toggle("active", button.dataset.tool === studio.mode);
  });
}

function renderBatchTabs() {
  const completed = batchResults.map((item, idx) => ({ item, idx }))
    .filter(({ item }) => item.status === "done");
  if (completed.length <= 1) {
    batchTabs.classList.add("hidden");
    batchTabs.innerHTML = "";
    return;
  }
  batchTabs.classList.remove("hidden");
  batchTabs.innerHTML = "";

  completed.forEach(({ item, idx }) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "batch-tab" + (idx === activeResultIndex ? " active" : "");
    btn.textContent = `✅ ${item.label}`;
    btn.addEventListener("click", () => selectResult(idx));
    batchTabs.appendChild(btn);
  });
}

function renderJobQueue() {
  const inQueue = batchResults.filter((item) => item.status !== "done");
  const completed = batchResults.filter((item) => item.status === "done");
  jobQueueEmpty.classList.toggle("hidden", inQueue.length > 0);
  finishedJobsEmpty.classList.toggle("hidden", completed.length > 0);
  jobQueueCount.textContent = `${inQueue.length} job`;
  finishedJobCount.textContent = `${completed.length} mô hình`;
  jobQueueList.replaceChildren();
  finishedJobsList.replaceChildren();
  batchResults.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = "job-queue-item" + (["error", "expired", "connection_lost"].includes(item.status) ? " error" : "");
    if (["waiting", "queued"].includes(item.status)) {
      row.draggable = true;
      row.title = "Kéo để đổi thứ tự với job cùng trạng thái chờ";
      row.addEventListener("dragstart", (event) => {
        draggedQueueItem = item;
        row.classList.add("dragging");
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", item.id);
      });
      row.addEventListener("dragend", () => {
        draggedQueueItem = null;
        row.classList.remove("dragging");
      });
      row.addEventListener("dragover", (event) => {
        if (!draggedQueueItem || draggedQueueItem === item || draggedQueueItem.status !== item.status || draggedQueueItem.api !== item.api) return;
        event.preventDefault();
        row.classList.add("drag-over");
      });
      row.addEventListener("dragleave", () => row.classList.remove("drag-over"));
      row.addEventListener("drop", (event) => {
        event.preventDefault();
        row.classList.remove("drag-over");
        if (draggedQueueItem) void reorderQueueJob(draggedQueueItem, item);
        draggedQueueItem = null;
      });
    }
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = `${row.draggable ? "↕ " : ""}${item.status === "done" ? "✅" : item.status === "error" ? "❌" : item.status === "cancelled" ? "⛔" : "⏳"} ${item.label}`;
    const step = document.createElement("span");
    const cached = item.status === "done" ? glbCache.status(modelCacheKey(item)) : "idle";
    step.textContent = item.status !== "done" ? item.step
      : cached === "ready" ? "Mô hình đã sẵn sàng. Bấm Mở 3D."
      : cached === "loading" ? "Hoàn tất. Đang tải sẵn mô hình để mở nhanh..."
      : "Hoàn tất. Bấm Mở 3D để xem và chỉnh sửa.";
    info.append(name, step);
    row.appendChild(info);
    const actions = document.createElement("div");
    actions.className = "job-queue-actions";
    if (item.status === "done") {
      const stl = document.createElement("button");
      stl.type = "button";
      stl.className = "btn btn-small btn-primary";
      stl.textContent = "Tải STL gốc";
      stl.addEventListener("click", () => downloadJobFormat(item, "stl"));
      const open = document.createElement("button");
      open.type = "button";
      open.className = "btn btn-small btn-secondary";
      open.textContent = "Mở 3D";
      open.addEventListener("click", () => selectResult(idx));
      actions.append(stl, open);
    } else if (item.status === "connection_lost") {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "btn btn-small btn-secondary";
      retry.textContent = "Kiểm tra lại";
      retry.addEventListener("click", () => jobQueue.retry(item));
      actions.appendChild(retry);
    }
    if (!["expired", "cancelled", "cancelling"].includes(item.status)) {
      const rename = document.createElement("button");
      rename.type = "button";
      rename.className = "btn btn-small btn-ghost";
      rename.textContent = "Đổi tên";
      rename.addEventListener("click", () => void renameQueueJob(item));
      actions.appendChild(rename);
    }
    if (["waiting", "submitting", "queued", "processing", "connection_lost"].includes(item.status)) {
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "btn btn-small btn-ghost";
      cancel.textContent = "Hủy";
      cancel.addEventListener("click", () => void cancelQueueJob(item));
      actions.appendChild(cancel);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "btn btn-small btn-ghost";
    remove.textContent = "Xóa";
    remove.title = "Xóa job và file tạm trên Colab";
    remove.addEventListener("click", () => void deleteQueueJob(item));
    actions.appendChild(remove);
    row.appendChild(actions);
    (item.status === "done" ? finishedJobsList : jobQueueList).appendChild(row);
  });
}

async function reorderQueueJob(source, target) {
  const activeItem = batchResults[activeResultIndex];
  try {
    await jobQueue.reorder(source, target);
  } catch (error) {
    showError(error.message);
  }
  activeResultIndex = activeItem ? batchResults.indexOf(activeItem) : -1;
  renderBatchTabs();
}

async function renameQueueJob(item) {
  const next = window.prompt("Tên job (cũng là tên file khi xuất):", item.label);
  if (next === null) return;
  try {
    await jobQueue.rename(item, next);
    if (batchResults[activeResultIndex] === item) studio.setName(item.label);
    renderBatchTabs();
  } catch (error) {
    showError(error.message);
  }
}

async function cancelQueueJob(item) {
  try {
    await jobQueue.cancel(item);
  } catch (error) {
    showError(error.message);
  }
}

async function deleteQueueJob(item) {
  const activeItem = batchResults[activeResultIndex];
  if (activeItem === item) {
    selectionToken += 1;
    studio.clear();
    activeLibraryId = null;
    activeArtifactSource = null;
    viewerEmpty.textContent = "Chọn một mô hình đã hoàn thành hoặc mở file GLB để bắt đầu.";
    viewerEmpty.classList.remove("hidden");
    resultSection.classList.add("hidden");
    originalDownloads.classList.add("hidden");
    syncLibrarySaveBar();
  }
  glbCache.delete(modelCacheKey(item));
  prefetchAttempted.delete(modelCacheKey(item));
  try {
    await jobQueue.remove(item);
  } catch (error) {
    showError(error.message);
  }
  activeResultIndex = activeItem && activeItem !== item ? batchResults.indexOf(activeItem) : -1;
  renderBatchTabs();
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
  const cacheKey = modelCacheKey(item);
  viewerEmpty.textContent = glbCache.status(cacheKey) === "ready"
    ? "Đang dựng mô hình trong Studio..." : "Đang tải mô hình từ Colab...";
  viewerEmpty.classList.remove("hidden");
  resultSection.classList.add("hidden");
  studioCanvas.scrollIntoView({ behavior: "smooth", block: "center" });

  try {
    const buffer = await glbCache.load(cacheKey, modelGlbUrl(item));
    if (requestId !== selectionToken) return;
    viewerEmpty.textContent = "Đang dựng mô hình trong Studio...";
    const loaded = await studio.loadFromBuffer(buffer, {
      name: item.label,
      initialHeightMm: 100,
    });
    if (!loaded || requestId !== selectionToken) return;
    if (item.editorState) studio.restoreProjectState(item.editorState);
    activeLibraryId = null;
    activeArtifactSource = { kind: "trellis", preset: "trellis", solidParams: null, sourceFiles: [] };
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.remove("hidden");
    meshStats.textContent = `${item.label} • ${Number(item.vertices || 0).toLocaleString()} đỉnh • ${Number(item.faces || 0).toLocaleString()} mặt`;
    renderLibraryGrid();
    syncLibrarySaveBar();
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
  studio.clear();
  viewerEmpty.textContent = "Đang mở file GLB...";
  viewerEmpty.classList.remove("hidden");
  resultSection.classList.add("hidden");
  try {
    const loaded = await studio.loadFromFile(file);
    if (!loaded || requestId !== selectionToken) return;
    activeLibraryId = null;
    activeArtifactSource = { kind: "trellis", preset: "trellis", solidParams: null, sourceFiles: [] };
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = `File từ máy: ${file.name}`;
    renderLibraryGrid();
    syncLibrarySaveBar();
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
  activeLibraryId = null;
  activeArtifactSource = { kind: "trellis", preset: "trellis", solidParams: null, sourceFiles: [] };
  viewerEmpty.classList.add("hidden");
  resultSection.classList.remove("hidden");
  originalDownloads.classList.add("hidden");
  meshStats.textContent = "Mẫu thử 3D • không cần kết nối Colab";
  renderLibraryGrid();
  syncLibrarySaveBar();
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
      activeArtifactSource = {
        kind: "frame",
        preset: "frame",
        solidParams: null,
        sourceFiles: [activeFile],
      };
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
      activeArtifactSource = {
        kind: preset,
        preset,
        solidParams: { topRatio, depthRatio },
        sourceFiles: faceFiles,
      };
    }

    if (requestId !== selectionToken) return;
    studio.loadObject(modelGroup, { name: modelName, initialHeightMm: 100 });
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = statsLabel;
    syncLibrarySaveBar();
    updateStudioPanel();
  } catch (err) {
    showError(err.message || "Không tạo được khối 3D trên trình duyệt.");
  } finally {
    isProcessing = false;
    progressBox.classList.add("hidden");
    updateProcessBtnState();
  }
}

async function openStaticUrlGlb(url, label) {
  leaveCurrentResult();
  const requestId = ++selectionToken;
  studio.clear();
  viewerEmpty.textContent = `Đang tải mẫu ${label}...`;
  viewerEmpty.classList.remove("hidden");
  resultSection.classList.add("hidden");
  studioCanvas.scrollIntoView({ behavior: "smooth", block: "center" });
  try {
    const resp = await fetch(url);
    if (!resp.ok) {
      throw new Error(`Chưa có file mẫu (${resp.status}) tại ${url}.`);
    }
    const buffer = await resp.arrayBuffer();
    if (requestId !== selectionToken) return;
    const loaded = await studio.loadFromBuffer(buffer, { name: label, initialHeightMm: 170 });
    if (!loaded || requestId !== selectionToken) return;
    activeLibraryId = null;
    activeArtifactSource = { kind: "trellis", preset: "trellis", solidParams: null, sourceFiles: [] };
    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    meshStats.textContent = `Mẫu so sánh: ${label}`;
    renderLibraryGrid();
    syncLibrarySaveBar();
    updateStudioPanel();
  } catch (error) {
    if (requestId !== selectionToken) return;
    viewerEmpty.textContent = "Chưa có file mẫu hoặc không tải được GLB.";
    showError(error.message || "Không mở được mẫu 3D.");
  }
}

function stopMirrorCamera() {
  if (mirrorCountdownTimer) {
    clearInterval(mirrorCountdownTimer);
    mirrorCountdownTimer = null;
  }
  if (mirrorCameraStream) {
    mirrorCameraStream.getTracks().forEach((t) => t.stop());
    mirrorCameraStream = null;
  }
  if (mirrorVideo) mirrorVideo.srcObject = null;
  mirrorCameraStage?.classList.add("hidden");
  mirrorCountdown?.classList.add("hidden");
  mirrorSnapBtn?.classList.add("hidden");
  mirrorCloseCamBtn?.classList.add("hidden");
  mirrorOpenCamBtn?.classList.remove("hidden");
}

function setMirrorPersonFile(file, labelText = null) {
  if (mirrorPersonThumbUrl) {
    URL.revokeObjectURL(mirrorPersonThumbUrl);
    mirrorPersonThumbUrl = null;
  }
  mirrorPersonFile = file || null;
  if (mirrorPersonFile) {
    mirrorPersonThumbUrl = URL.createObjectURL(mirrorPersonFile);
    if (mirrorPersonThumb) {
      mirrorPersonThumb.src = mirrorPersonThumbUrl;
      mirrorPersonThumb.classList.remove("hidden");
    }
    if (mirrorPersonStatus) {
      mirrorPersonStatus.textContent = labelText || `Ảnh người: ${mirrorPersonFile.name}`;
    }
    mirrorClearPersonBtn?.classList.remove("hidden");
  } else {
    mirrorPersonThumb?.classList.add("hidden");
    mirrorClearPersonBtn?.classList.add("hidden");
    if (mirrorPersonStatus) {
      const g = mirrorGenderSelect?.value === "male" ? "Nam" : "Nữ";
      mirrorPersonStatus.textContent = `Đang dùng người mẫu dựng sẵn (${g} A-pose).`;
    }
  }
}

async function syncHairPresetsFromServer(api) {
  try {
    const resp = await fetch(`${api}/hair-presets`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (Array.isArray(data.presets) && data.presets.length > 0) {
      hairPresetsList = data.presets.map((p) => {
        const preview = p.preview && p.preview.startsWith("/") ? `${api}${p.preview}` : p.preview;
        return { ...p, preview };
      });
      if (!hairPresetsList.some((p) => p.id === selectedHairId)) selectedHairId = "keep";
      renderMirrorHairGrid();
    }
  } catch {
    // Giữ nguyên danh sách preset mặc định khi backend cũ chưa hỗ trợ /hair-presets
  }
}

function renderMirrorHairGrid() {
  if (!mirrorHairGrid) return;
  mirrorHairGrid.innerHTML = "";
  hairPresetsList.forEach((preset) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "mirror-hair-card" + (preset.id === selectedHairId ? " active" : "");
    card.dataset.hairId = preset.id;
    if (preset.preview) {
      const img = document.createElement("img");
      img.src = preset.preview;
      img.alt = preset.label;
      card.appendChild(img);
    } else {
      const icon = document.createElement("div");
      icon.className = "mirror-hair-keep";
      icon.textContent = "✨";
      card.appendChild(icon);
    }
    const label = document.createElement("span");
    label.textContent = preset.label;
    card.appendChild(label);
    card.addEventListener("click", () => {
      selectedHairId = preset.id;
      renderMirrorHairGrid();
    });
    mirrorHairGrid.appendChild(card);
  });
}

async function openMirrorCamera() {
  if (!isCameraSupported()) {
    showError("Trình duyệt chưa hỗ trợ Camera (cần HTTPS hoặc localhost).");
    return;
  }
  try {
    hideError();
    mirrorCameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "user", width: { ideal: 1080 }, height: { ideal: 1440 } },
      audio: false,
    });
    mirrorVideo.srcObject = mirrorCameraStream;
    mirrorCameraStage?.classList.remove("hidden");
    mirrorSnapBtn?.classList.remove("hidden");
    mirrorCloseCamBtn?.classList.remove("hidden");
    mirrorOpenCamBtn?.classList.add("hidden");
  } catch (err) {
    showError(`Không mở được camera: ${err.message}`);
  }
}

function triggerMirrorCountdownCapture() {
  if (!mirrorCameraStream || mirrorCountdownTimer) return;
  let left = 3;
  if (mirrorCountdown) {
    mirrorCountdown.textContent = "3";
    mirrorCountdown.classList.remove("hidden");
  }
  if (mirrorPersonStatus) mirrorPersonStatus.textContent = formatCountdownText(left);
  mirrorCountdownTimer = setInterval(async () => {
    left -= 1;
    if (left > 0) {
      if (mirrorCountdown) mirrorCountdown.textContent = String(left);
      if (mirrorPersonStatus) mirrorPersonStatus.textContent = formatCountdownText(left);
      return;
    }
    clearInterval(mirrorCountdownTimer);
    mirrorCountdownTimer = null;
    try {
      const blob = await captureVideoFrameToBlob(mirrorVideo, mirrorSnapCanvas, { mirror: true });
      if (!mirrorCameraStream) return;
      const snapFile = new File([blob], `camera_${Date.now()}.jpg`, { type: "image/jpeg" });
      setMirrorPersonFile(snapFile, "Đã chụp từ Camera (tỷ lệ 3:4).");
      stopMirrorCamera();
    } catch (err) {
      mirrorCountdown?.classList.add("hidden");
      showError(err.message);
    }
  }, 1000);
}

function syncGarment3dUi() {
  const wf = getWorkflowType();
  const hasFiles = selectedFiles.length > 0;
  const isGarment = wf === "garment3d" && hasFiles;
  const isMirror = wf === "mirror2d" && hasFiles;

  garment3dBox?.classList.toggle("hidden", !isGarment);
  mirror2dBox?.classList.toggle("hidden", !isMirror);

  if (isGarment || isMirror) {
    document.getElementById("solidPresetBox")?.classList.add("hidden");
    document.getElementById("modeBox")?.classList.add("hidden");
    document.getElementById("regionEditorBox")?.classList.add("hidden");
  }
  updateProcessBtnState();
  if (!isMirror) stopMirrorCamera();
}

async function startMirror2dProcess() {
  const api = getApiBase();
  if (!api || isNotebookLink(api)) {
    showError("Hãy nhập link API từ Cell 3 của colab_backend.ipynb để chạy Gương thử đồ 2D.");
    return;
  }
  const garmentFile = selectedFiles[activeInputIndex] || selectedFiles[0];
  if (!garmentFile) return;

  hideError();
  isProcessing = true;
  updateProcessBtnState();

  try {
    const form = new FormData();
    form.append("garment_image", garmentFile);
    if (mirrorPersonFile) form.append("person_image", mirrorPersonFile);
    form.append("model_gender", mirrorGenderSelect?.value || "female");
    form.append("garment_category", mirrorCategorySelect?.value || "one-pieces");
    form.append("hair_id", selectedHairId || "keep");

    const resp = await fetch(`${api}/tryon-2d`, { method: "POST", body: form });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Lỗi server ${resp.status}`);
    }

    const imgResp = await fetch(`${api}${data.image_url}`);
    if (!imgResp.ok) throw new Error("Không tải được ảnh kết quả 2D từ Colab.");
    const blob = await imgResp.blob();
    if (lastMirrorObjectUrl) URL.revokeObjectURL(lastMirrorObjectUrl);
    const objectUrl = URL.createObjectURL(blob);
    lastMirrorObjectUrl = objectUrl;
    const resultFile = new File([blob], `${data.mirror_id}.png`, { type: "image/png" });

    lastMirrorState = { ...data, api, resultFile, garmentName: garmentFile.name };
    if (mirrorResultImg) mirrorResultImg.src = objectUrl;
    if (mirrorDownload2dLink) mirrorDownload2dLink.href = objectUrl;
    if (mirrorResultMeta) {
      const hairNote = data.hair_applied ? `Kiểu tóc: ${data.hair_id}` : "Giữ tóc gốc";
      mirrorResultMeta.textContent = `Hoàn tất trong ${data.elapsed_s}s • ${hairNote}`;
    }
    mirrorResultCard?.classList.remove("hidden");
  } catch (err) {
    showError(err.message || "Thử đồ 2D thất bại.");
  } finally {
    isProcessing = false;
    updateProcessBtnState();
  }
}

async function startGarment3dProcess() {
  const api = getApiBase();
  if (!api || isNotebookLink(api)) {
    showError("Hãy nhập link API từ Cell 3 của colab_backend.ipynb để dựng người mặc đồ 3D.");
    return;
  }
  const garmentFile = selectedFiles[activeInputIndex] || selectedFiles[0];
  if (!garmentFile) return;
  hideError();
  const gender = garmentGenderSelect?.value || "female";
  const category = garmentCategorySelect?.value || "one-pieces";
  const engine = garmentEngineSelect?.value || "both";
  const baseName = garmentFile.name.replace(/\.[^.]+$/, "") || "garment";
  const targets = engine === "both" ? ["hunyuan", "trellis_mv"] : [engine];
  const tasks = targets.map((mode) => ({
    api,
    label: mode === "hunyuan" ? `[H1 Hunyuan3D-2] ${baseName}` : `[H3 TRELLIS-MV] ${baseName}`,
    files: [garmentFile],
    multiAlgo: "stochastic",
    extraFields: {
      garment_mode: mode,
      model_gender: gender,
      garment_category: category,
    },
  }));
  jobQueue.enqueue(tasks);
}

async function startProcess() {
  if (selectedFiles.length === 0 || isProcessing) return;
  if (getWorkflowType() === "frame") {
    await createOfflineSolidModel();
    return;
  }
  if (getWorkflowType() === "garment3d") {
    await startGarment3dProcess();
    return;
  }
  if (getWorkflowType() === "mirror2d") {
    await startMirror2dProcess();
    return;
  }

  const api = getApiBase();
  if (!api) return;
  if (isNotebookLink(api)) {
    showError("Hãy dán link API https://...trycloudflare.com từ Cell 3, không dán link notebook Colab.");
    return;
  }

  localStorage.setItem(STORAGE_KEY, api);
  hideError();
  isProcessing = true;
  updateProcessBtnState();

  const sourceFiles = selectedFiles.slice();
  const mode = sourceFiles.length === 1 ? "single" : getSelectedMode();
  const multiAlgo = getMultiAlgo();
  progressBox.classList.remove("hidden");
  progressText.textContent = "Đang chuẩn bị ảnh tải lên Colab...";

  try {
    const preparedFiles = await Promise.all(
      sourceFiles.map((file) => regionEditor.exportCroppedFile(file))
    );
    const oversized = preparedFiles.find((f) => f.size > MAX_FILE_BYTES);
    if (oversized) {
      throw new Error(`Ảnh sau khi cắt (${oversized.name}) vượt quá 10 MB.`);
    }

    let tasks;
    if (mode === "batch") {
      tasks = preparedFiles.map((file, i) => ({
        api,
        label: `${file.name || `Ảnh ${i + 1}`} (${i + 1}/${preparedFiles.length})`,
        files: [file],
      }));
    } else {
      const label = preparedFiles.length > 1 ? `Gộp ${preparedFiles.length} ảnh` : preparedFiles[0].name;
      tasks = [{ api, label, files: preparedFiles, multiAlgo }];
    }
    jobQueue.enqueue(tasks);
    selectedFiles = [];
    activeInputIndex = 0;
    renderThumbnails();
  } catch (err) {
    showError(err.message || "Không chuẩn bị được ảnh để đưa vào hàng đợi.");
  } finally {
    isProcessing = false;
    progressBox.classList.add("hidden");
    updateProcessBtnState();
  }
}

function downloadJobFormat(item, fmt) {
  if (!item || item.status !== "done" || !item.job_id) return;
  const api = item.api || getApiBase();
  const url = `${api}/jobs/${item.job_id}/download/${fmt}`;

  const a = document.createElement("a");
  a.href = url;
  a.download = `${item.label.replace(/[<>:"/\\|?*]/g, "_")}.${fmt}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function downloadFormat(fmt) {
  downloadJobFormat(batchResults[activeResultIndex], fmt);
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
addMoreBtn.addEventListener("click", () => imageInput.click());
clearAllBtn.addEventListener("click", () => {
  selectedFiles = [];
  activeInputIndex = 0;
  renderThumbnails();
});
workflowInputs.forEach((input) => {
  input.addEventListener("change", () => {
    syncEditorView();
    syncGarment3dUi();
  });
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
  input.addEventListener("change", () => {
    syncEditorView();
    syncGarment3dUi();
  });
});
resetRegionBtn.addEventListener("click", () => regionEditor.resetActive());
window.addEventListener("resize", () => regionEditor.render());
processBtn.addEventListener("click", startProcess);
openGlbBtn.addEventListener("click", () => openGlbInput.click());
openGlbInput.addEventListener("change", (event) => {
  const file = event.target.files[0];
  if (file) openLocalGlb(file);
  openGlbInput.value = "";
});
sampleBtn.addEventListener("click", openSample);
previewHunyuanSampleBtn?.addEventListener("click", () => openStaticUrlGlb("./assets/samples/static_hunyuan_aodai.glb", "Hướng 1 — Hunyuan3D-2 (Áo dài)"));
previewTrellisMvSampleBtn?.addEventListener("click", () => openStaticUrlGlb("./assets/samples/static_trellis_mv_aodai.glb", "Hướng 3 — Zero123++ + TRELLIS (Áo dài)"));
studioHunyuanSampleBtn?.addEventListener("click", () => openStaticUrlGlb("./assets/samples/static_hunyuan_aodai.glb", "Hướng 1 — Hunyuan3D-2 (Áo dài)"));
studioTrellisMvSampleBtn?.addEventListener("click", () => openStaticUrlGlb("./assets/samples/static_trellis_mv_aodai.glb", "Hướng 3 — Zero123++ + TRELLIS (Áo dài)"));

renderMirrorHairGrid();
quickMirrorDemoBtn?.addEventListener("click", async () => {
  try {
    const resp = await fetch("./assets/samples/sample_aodai_garment.png");
    if (!resp.ok) throw new Error("Không tải được ảnh áo dài mẫu.");
    const blob = await resp.blob();
    selectedFiles = [new File([blob], "sample_aodai_garment.png", { type: "image/png" })];
    activeInputIndex = 0;
    const mirrorRadio = document.querySelector('input[name="workflowType"][value="mirror2d"]');
    if (mirrorRadio) mirrorRadio.checked = true;
    renderThumbnails();
    updateProcessBtnState();
    syncGarment3dUi();
  } catch (err) {
    showError(err.message);
  }
});
mirrorUploadPersonBtn?.addEventListener("click", () => mirrorPersonInput?.click());
mirrorPersonInput?.addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (f) {
    if (!f.type.startsWith("image/")) {
      showError("Ảnh người toàn thân phải là PNG, JPG hoặc WEBP.");
    } else if (f.size > MAX_FILE_BYTES) {
      showError(`Ảnh ${f.name} vượt quá giới hạn 10 MB.`);
    } else {
      hideError();
      setMirrorPersonFile(f);
    }
  }
  mirrorPersonInput.value = "";
});
mirrorOpenCamBtn?.addEventListener("click", openMirrorCamera);
mirrorSnapBtn?.addEventListener("click", triggerMirrorCountdownCapture);
mirrorCloseCamBtn?.addEventListener("click", stopMirrorCamera);
mirrorClearPersonBtn?.addEventListener("click", () => setMirrorPersonFile(null));
mirrorGenderSelect?.addEventListener("change", () => {
  if (!mirrorPersonFile) setMirrorPersonFile(null);
});
mirrorTo3dBtn?.addEventListener("click", () => {
  if (!lastMirrorState?.mirror_id) return;
  const base = (lastMirrorState.garmentName || "mirror").replace(/\.[^.]+$/, "");
  jobQueue.enqueue([
    {
      api: lastMirrorState.api,
      label: `[Mirror 3D] ${base}`,
      files: [lastMirrorState.resultFile],
      multiAlgo: "stochastic",
      extraFields: {
        garment_mode: "trellis_mv",
        model_gender: mirrorGenderSelect?.value || "female",
        garment_category: mirrorCategorySelect?.value || "one-pieces",
        mirror_id: lastMirrorState.mirror_id,
      },
    },
  ]);
});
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
    await studio.exportGlb();
  } catch (error) {
    showError(`Không xuất được GLB: ${error.message}`);
  }
});
exportStlBtn.addEventListener("click", () => {
  try {
    studio.exportStl();
  } catch (error) {
    showError(`Không xuất được STL: ${error.message}`);
  }
});

driveClientIdInput.value = localStorage.getItem(DRIVE_CLIENT_KEY) || "";
driveClientIdInput.addEventListener("change", () => {
  localStorage.setItem(DRIVE_CLIENT_KEY, driveClientIdInput.value.trim());
});
switchDriveAccountBtn.addEventListener("click", () => {
  clearDriveToken({ selectAccount: true });
  showDriveStatus("Lần xuất tiếp theo, Google sẽ cho bạn chọn tài khoản.");
});

function showDriveStatus(message, isError = false) {
  driveExportStatus.textContent = message;
  driveExportStatus.classList.toggle("hidden", !message);
  driveExportStatus.classList.toggle("error", isError);
}

exportDriveBtn.addEventListener("click", async () => {
  if (!studio.hasModel()) return;
  const clientId = driveClientIdInput.value.trim();
  if (!validGoogleClientId(clientId)) {
    driveConfigDetails.open = true;
    driveClientIdInput.focus();
    showDriveStatus("Nhập Google OAuth Client ID rồi bấm xuất lần nữa.", true);
    return;
  }
  localStorage.setItem(DRIVE_CLIENT_KEY, clientId);
  let tokenPromise;
  try {
    tokenPromise = requestDriveToken(clientId);
  } catch (error) {
    showDriveStatus(error.message, true);
    return;
  }
  exportDriveBtn.disabled = true;
  driveLinkBox.classList.add("hidden");
  copyDriveLinkBtn.disabled = true;
  showDriveStatus("Đang đăng nhập Google...");
  try {
    const token = await tokenPromise;
    showDriveStatus("Đang xuất STL (mm) và tải lên Drive...");
    const blob = studio.toStlBlob();
    const result = await uploadStlToDrive(blob, studio.name, token);
    driveFileLink.href = result.url;
    driveFileLink.textContent = "Mở file trên Google Drive";
    copyDriveLinkBtn.disabled = false;
    driveLinkBox.classList.remove("hidden");
    showDriveStatus("Đã tải STL lên thư mục 3D_file và bật quyền xem bằng link.");
  } catch (error) {
    if (error.status === 401) {
      clearDriveToken();
      showDriveStatus("Phiên Google đã hết hạn. Bấm xuất lần nữa để đăng nhập lại.", true);
      return;
    }
    if (error.fileUrl) {
      driveFileLink.href = error.fileUrl;
      driveFileLink.textContent = "Mở file để chỉnh quyền chia sẻ";
      driveLinkBox.classList.remove("hidden");
      showDriveStatus(`File đã lên Drive nhưng chưa bật được quyền công khai: ${error.message}`, true);
    } else {
      showDriveStatus(error.message || "Không xuất được lên Google Drive.", true);
    }
  } finally {
    exportDriveBtn.disabled = false;
  }
});

copyDriveLinkBtn.addEventListener("click", async () => {
  const link = driveFileLink.href;
  try {
    await navigator.clipboard.writeText(link);
    copyDriveLinkBtn.textContent = "Đã copy";
    setTimeout(() => { copyDriveLinkBtn.textContent = "Copy link"; }, 1500);
  } catch {
    window.prompt("Copy link Google Drive:", link);
  }
});

autoRotateToggle.addEventListener("change", (event) => {
  studio.setAutoRotate(event.target.checked);
});
window.addEventListener("keydown", (event) => {
  if (["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) studio.redo();
    else studio.undo();
  } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
    event.preventDefault();
    studio.redo();
  } else if (studio.hasModel() && !event.ctrlKey && !event.metaKey) {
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

function formatKindLabel(kind) {
  const labels = {
    trellis: "TRELLIS",
    frame: "Tranh 3D",
    pyramid: "Khối chóp",
    box: "Khối hộp",
  };
  return labels[kind] || "3D";
}

function showLibrarySaveStatus(message) {
  if (!message) {
    librarySaveMsg.classList.add("hidden");
    librarySaveMsg.textContent = "";
    return;
  }
  librarySaveMsg.textContent = message;
  librarySaveMsg.classList.remove("hidden");
}

function syncLibrarySaveBar() {
  const showBar = libraryAvailable && studio.hasModel();
  librarySaveBar.classList.toggle("hidden", !showBar);
  if (!showBar) {
    saveArtifactForm.classList.add("hidden");
    showLibrarySaveStatus("");
    return;
  }
  const hasExisting = Boolean(activeLibraryId);
  openSaveFormBtn.classList.toggle("hidden", hasExisting);
  updateSavedBtn.classList.toggle("hidden", !hasExisting);
  saveAsNewBtn.classList.toggle("hidden", !hasExisting);
  openSaveFormBtn.disabled = isSavingArtifact;
  updateSavedBtn.disabled = isSavingArtifact;
  saveAsNewBtn.disabled = isSavingArtifact;
  confirmSaveBtn.disabled = isSavingArtifact;
}

function openSaveForm(defaultName = "") {
  showLibrarySaveStatus("");
  const currentItem = activeLibraryId ? libraryItems.find((it) => it.id === activeLibraryId) : null;
  const fallbackName =
    defaultName ||
    currentItem?.name ||
    (selectedFiles[0]?.name ? selectedFiles[0].name.replace(/\.[^.]+$/, "") : "Hiện vật 3D");
  artifactNameInput.value = fallbackName;
  artifactNoteInput.value = currentItem?.note || "";
  saveArtifactForm.classList.remove("hidden");
  artifactNameInput.focus();
  artifactNameInput.select();
}

function collectSaveInputs() {
  const src = activeArtifactSource || {
    kind: "trellis",
    preset: "trellis",
    solidParams: null,
    sourceFiles: [],
  };
  if (src.kind === "trellis") {
    return { src, inputFiles: [], inputFacesMeta: [] };
  }
  const files =
    src.sourceFiles && src.sourceFiles.length > 0
      ? src.sourceFiles
      : selectedFiles.slice(0, src.kind === "frame" ? 1 : 4);

  const inputFiles = [];
  const inputFacesMeta = [];
  files.forEach((file, idx) => {
    const extMatch = (file.name || "").match(/\.(png|jpg|jpeg|webp)$/i);
    const ext = extMatch ? extMatch[0].toLowerCase() : ".png";
    const filename = `face_${idx}${ext}`;
    inputFiles.push({ filename, file });
    inputFacesMeta.push({
      filename,
      original_name: file.name || filename,
      quad: regionEditor.getQuad(file),
    });
  });
  return { src, inputFiles, inputFacesMeta };
}

async function persistArtifact({ updateExisting }) {
  if (!libraryAvailable || !studio.hasModel() || isSavingArtifact) return;
  const currentItem = updateExisting
    ? libraryItems.find((it) => it.id === activeLibraryId)
    : null;
  const name = updateExisting
    ? currentItem?.name || "Hiện vật 3D"
    : artifactNameInput.value.trim() || "Hiện vật 3D";
  const note = updateExisting ? currentItem?.note || "" : artifactNoteInput.value.trim();

  const saveToken = selectionToken;
  isSavingArtifact = true;
  syncLibrarySaveBar();
  showLibrarySaveStatus("Đang lưu mô hình vào thư viện local...");
  hideError();

  try {
    const [glbBlob, thumbBlob] = await Promise.all([
      studio.toGlbBlob(),
      studio.captureThumbnailBlob(),
    ]);
    if (saveToken !== selectionToken) return;
    const { src, inputFiles, inputFacesMeta } = collectSaveInputs();
    const saved = await saveArtifactToLibrary({
      existingId: updateExisting ? activeLibraryId : null,
      meta: {
        name,
        note,
        kind: src.kind,
        preset: src.preset,
        solid_params: src.solidParams,
        dimensions_mm: studio.getDimensionsMm(),
        input_faces: inputFacesMeta,
      },
      glbBlob,
      thumbBlob,
      inputFiles,
    });
    if (saveToken !== selectionToken) {
      await refreshLibrary();
      return;
    }
    activeLibraryId = saved.id;
    saveArtifactForm.classList.add("hidden");
    await refreshLibrary();
    showLibrarySaveStatus(
      updateExisting ? `Đã cập nhật "${saved.name}".` : `Đã lưu "${saved.name}" vào thư viện.`
    );
  } catch (err) {
    if (saveToken === selectionToken) {
      showLibrarySaveStatus("");
      showError(err.message || "Không lưu được hiện vật.");
    }
  } finally {
    isSavingArtifact = false;
    syncLibrarySaveBar();
  }
}

async function openLibraryArtifact(item) {
  leaveCurrentResult();
  const requestId = ++selectionToken;
  hideError();
  studio.clear();
  viewerEmpty.textContent = `Đang mở "${item.name}" từ thư viện...`;
  viewerEmpty.classList.remove("hidden");
  resultSection.classList.add("hidden");

  try {
    const loaded = await studio.loadFromUrl(
      artifactFileUrl(item.id, "model.glb", item.updated_at),
      { name: item.name, initialHeightMm: null }
    );
    if (!loaded || requestId !== selectionToken) return;

    if (
      item.kind !== "trellis" &&
      Array.isArray(item.input_faces) &&
      item.input_faces.length > 0
    ) {
      const loadedFiles = [];
      for (const face of item.input_faces) {
        const res = await fetch(
          artifactFileUrl(item.id, `inputs/${face.filename}`, item.updated_at),
          { cache: "no-store" }
        );
        if (!res.ok) throw new Error(`Không tải được ảnh gốc ${face.filename}.`);
        const blob = await res.blob();
        loadedFiles.push(
          new File([blob], face.original_name || face.filename, {
            type: blob.type || "image/png",
          })
        );
      }
      if (requestId !== selectionToken) return;

      activeLibraryId = item.id;
      selectedFiles = loadedFiles;
      activeInputIndex = 0;

      const wfRadio = document.querySelector('input[name="workflowType"][value="frame"]');
      if (wfRadio) wfRadio.checked = true;
      const presetVal = item.preset || item.kind;
      const presetRadio = document.querySelector(`input[name="solidPreset"][value="${presetVal}"]`);
      if (presetRadio) presetRadio.checked = true;

      if (item.solid_params) {
        if (Number.isFinite(item.solid_params.topRatio)) {
          topRatioInput.value = String(Math.round(item.solid_params.topRatio * 100));
        }
        if (Number.isFinite(item.solid_params.depthRatio)) {
          depthRatioInput.value = String(Math.round(item.solid_params.depthRatio * 100));
        }
      }

      renderThumbnails();
      loadedFiles.forEach((file, idx) => {
        const quad = item.input_faces[idx]?.quad;
        if (quad) regionEditor.setQuad(file, quad);
      });
      activeArtifactSource = {
        kind: item.kind,
        preset: presetVal,
        solidParams: item.solid_params || null,
        sourceFiles: loadedFiles,
      };
      meshStats.textContent = `Đã mở từ thư viện: ${item.name} • có thể chỉnh góc/kích thước`;
    } else {
      activeLibraryId = item.id;
      activeArtifactSource = {
        kind: "trellis",
        preset: "trellis",
        solidParams: null,
        sourceFiles: [],
      };
      meshStats.textContent = `Đã mở từ thư viện: ${item.name}`;
    }

    viewerEmpty.classList.add("hidden");
    resultSection.classList.remove("hidden");
    originalDownloads.classList.add("hidden");
    syncLibrarySaveBar();
    updateStudioPanel();
    renderLibraryGrid();
  } catch (err) {
    if (requestId !== selectionToken) return;
    viewerEmpty.textContent = "Không mở được hiện vật đã lưu.";
    showError(err.message || "Không mở được hiện vật.");
  }
}

function renderLibraryGrid() {
  libraryGrid.innerHTML = "";
  if (!libraryAvailable) {
    libraryUnavailableMsg.classList.remove("hidden");
    libraryEmptyMsg.classList.add("hidden");
    libraryGrid.classList.add("hidden");
    return;
  }

  libraryUnavailableMsg.classList.add("hidden");
  if (libraryItems.length === 0) {
    libraryEmptyMsg.classList.remove("hidden");
    libraryGrid.classList.add("hidden");
    return;
  }

  libraryEmptyMsg.classList.add("hidden");
  libraryGrid.classList.remove("hidden");

  libraryItems.forEach((item) => {
    const card = document.createElement("article");
    card.className = "library-card" + (item.id === activeLibraryId ? " active" : "");

    if (item.has_thumb) {
      const img = document.createElement("img");
      img.className = "library-thumb";
      img.alt = item.name;
      img.src = artifactFileUrl(item.id, "thumb.png", item.updated_at);
      card.appendChild(img);
    }

    const body = document.createElement("div");
    body.className = "library-card-body";

    const title = document.createElement("h3");
    title.className = "library-card-title";
    title.textContent = item.name;
    body.appendChild(title);

    const metaRow = document.createElement("div");
    metaRow.className = "library-card-meta";
    const badge = document.createElement("span");
    badge.className = "library-badge";
    badge.textContent = formatKindLabel(item.kind);
    const dateSpan = document.createElement("span");
    dateSpan.textContent = item.updated_at
      ? new Date(item.updated_at).toLocaleDateString("vi-VN")
      : "";
    metaRow.append(badge, dateSpan);
    body.appendChild(metaRow);

    if (item.note) {
      const noteP = document.createElement("p");
      noteP.className = "library-card-note";
      noteP.textContent = item.note;
      body.appendChild(noteP);
    }

    const actions = document.createElement("div");
    actions.className = "library-card-actions";

    const openBtn = document.createElement("button");
    openBtn.type = "button";
    openBtn.className = "btn btn-primary btn-small";
    openBtn.textContent = "Mở";
    openBtn.addEventListener("click", () => openLibraryArtifact(item));

    const renameBtn = document.createElement("button");
    renameBtn.type = "button";
    renameBtn.className = "btn btn-secondary btn-small";
    renameBtn.textContent = "Sửa";
    renameBtn.addEventListener("click", async () => {
      const nextName = window.prompt("Tên hiện vật:", item.name);
      if (nextName === null) return;
      const nextNote = window.prompt("Ghi chú:", item.note || "");
      if (nextNote === null) return;
      try {
        await renameArtifact(item.id, { name: nextName, note: nextNote });
        await refreshLibrary();
      } catch (err) {
        showError(err.message || "Không sửa được tên hiện vật.");
      }
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-ghost btn-small";
    delBtn.textContent = "Xóa";
    delBtn.addEventListener("click", async () => {
      if (!window.confirm(`Xóa "${item.name}" khỏi thư viện local?`)) return;
      try {
        await deleteArtifact(item.id);
        if (activeLibraryId === item.id) {
          activeLibraryId = null;
          syncLibrarySaveBar();
        }
        await refreshLibrary();
      } catch (err) {
        showError(err.message || "Không xóa được hiện vật.");
      }
    });

    actions.append(openBtn, renameBtn, delBtn);
    body.appendChild(actions);
    card.appendChild(body);
    libraryGrid.appendChild(card);
  });
}

async function refreshLibrary() {
  const result = await probeAndListArtifacts();
  libraryAvailable = result.available;
  libraryItems = result.items;
  renderLibraryGrid();
  syncLibrarySaveBar();
}

openSaveFormBtn.addEventListener("click", () => openSaveForm());
saveAsNewBtn.addEventListener("click", () => openSaveForm());
cancelSaveBtn.addEventListener("click", () => saveArtifactForm.classList.add("hidden"));
saveArtifactForm.addEventListener("submit", (e) => {
  e.preventDefault();
  persistArtifact({ updateExisting: false });
});
updateSavedBtn.addEventListener("click", () => persistArtifact({ updateExisting: true }));
refreshLibraryBtn.addEventListener("click", () => refreshLibrary());

jobQueue.start();
refreshLibrary();
