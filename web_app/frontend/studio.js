import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { STLExporter } from "three/addons/exporters/STLExporter.js";
import { OBJExporter } from "three/addons/exporters/OBJExporter.js";
import { SimplifyModifier } from "three/addons/modifiers/SimplifyModifier.js";
import { mergeVertices } from "three/addons/utils/BufferGeometryUtils.js";
import { dimensionsMm, scaleForDimension } from "./studio_math.mjs";
import { inspectTriangles, clipTriangles, capConvexCut, extractFaces, uniqueFaceIndices, smoothTriangles, fillSmallHoles } from "./mesh_tools/mesh_math.mjs";

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function disposeObject(root) {
  root.traverse((object) => {
    object.geometry?.dispose();
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    materials.forEach((material) => {
      if (!material) return;
      Object.values(material).forEach((value) => {
        if (value?.isTexture) value.dispose();
      });
      material.dispose();
    });
  });
}

function resourcesFrom(states, root = null) {
  const geometry = new Set(), material = new Set(), texture = new Set();
  const addMesh = (mesh, geom = mesh.geometry, mat = mesh.material) => {
    if (geom) geometry.add(geom);
    for (const item of Array.isArray(mat) ? mat : [mat]) {
      if (!item) continue;
      material.add(item);
      for (const value of Object.values(item)) if (value?.isTexture) texture.add(value);
    }
  };
  for (const state of states) for (const record of state.records || [])
    for (const item of record.meshes) addMesh(item.mesh, item.geometry, item.material);
  root?.traverse((object) => { if (object.isMesh) addMesh(object); });
  return { geometry, material, texture };
}

function disposeUnused(discarded, kept) {
  for (const type of ["geometry", "material", "texture"]) for (const value of discarded[type])
    if (!kept[type].has(value)) value.dispose();
}

function triangleData(geometry) {
  const nonIndexed = geometry.index ? geometry.toNonIndexed() : geometry;
  const position = nonIndexed.getAttribute("position");
  if (!position || position.count > 600000) {
    if (nonIndexed !== geometry) nonIndexed.dispose();
    throw new Error("Mesh quá lớn hoặc không có positions (giới hạn 200.000 faces mỗi thao tác). Hãy tối ưu mesh trước.");
  }
  const result = {
    positions: new Float32Array(position.array),
    uvs: nonIndexed.getAttribute("uv") ? new Float32Array(nonIndexed.getAttribute("uv").array) : null,
    normals: nonIndexed.getAttribute("normal") ? new Float32Array(nonIndexed.getAttribute("normal").array) : null,
  };
  if (nonIndexed !== geometry) nonIndexed.dispose();
  return result;
}

function geometryFromData(data) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(data.positions, 3));
  if (data.uvs) geometry.setAttribute("uv", new THREE.BufferAttribute(data.uvs, 2));
  if (data.normals) geometry.setAttribute("normal", new THREE.BufferAttribute(data.normals, 3));
  else geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  return geometry;
}

export class Studio {
  constructor(container, onChange = () => {}) {
    this.container = container;
    this.onChange = onChange;
    this.model = null;
    this.baseSize = null;
    this.name = "model";
    this.root = new THREE.Group();
    this.root.name = "Workbench Scene";
    this.selectedIds = new Set();
    this.originalMaterials = new WeakMap();
    this.previewMaterials = new Map();
    this.measureMode = null;
    this.measurePoints = [];
    this.measureMarkers = new THREE.Group();
    this.selectionMode = "object";
    this.sculptConfig = null;
    this.selectedFaces = new Set();
    this.selectedFaceMesh = null;
    this.history = [];
    this.historyIndex = -1;
    this.loadToken = 0;
    this.autoRotate = false;
    this.mode = "translate";
    this.loader = new GLTFLoader();

    this.scene = new THREE.Scene();
    this.scene.add(this.root);
    this.scene.add(this.measureMarkers);
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.0001, 1000);
    this.camera.position.set(0.18, 0.14, 0.22);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.container.appendChild(this.renderer.domElement);

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xa5b4c8, 2.4));
    const keyLight = new THREE.DirectionalLight(0xffffff, 2.2);
    keyLight.position.set(0.3, 0.5, 0.4);
    this.scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight(0xffffff, 0.9);
    fillLight.position.set(-0.3, 0.1, -0.2);
    this.scene.add(fillLight);

    const grid = new THREE.GridHelper(1, 100, 0x425a75, 0x2a3a4f);
    grid.material.transparent = true;
    grid.material.opacity = 0.35;
    this.grid = grid;
    this.axes = new THREE.AxesHelper(0.15);
    this.scene.add(grid);
    this.scene.add(this.axes);
    this.selectionBox = new THREE.BoxHelper(new THREE.Object3D(), 0xfacc15);
    this.selectionBox.visible = false;
    this.scene.add(this.selectionBox);
    this.raycaster = new THREE.Raycaster();
    this.faceHighlight = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: 0xfacc15, transparent: true, opacity: 0.55, depthTest: false, side: THREE.DoubleSide }));
    this.faceHighlight.visible = false;
    this.faceHighlight.matrixAutoUpdate = false;
    this.scene.add(this.faceHighlight);
    this.subElementHighlight = new THREE.Group();
    this.subElementHighlight.matrixAutoUpdate = false;
    this.scene.add(this.subElementHighlight);
    this.selectedSubMesh = null;
    this.selectionRect = document.createElement("div");
    this.selectionRect.className = "mesh-selection-rect hidden";
    this.container.appendChild(this.selectionRect);
    this.renderer.domElement.addEventListener("pointerdown", (event) => {
      this.pointerStart = { x: event.clientX, y: event.clientY };
      if (this.sculptConfig) {
        try {
          if (this.beginSculpt(event)) {
            this.renderer.domElement.setPointerCapture(event.pointerId);
            return;
          }
        } catch (error) {
          window.dispatchEvent(new CustomEvent("studio-error", { detail: error.message }));
          return;
        }
      }
      if (["box", "lasso"].includes(this.selectionMode)) {
        this.screenSelection = { type: this.selectionMode, start: this.pointerStart, points: [this.pointerStart] };
        this.orbit.enabled = false;
        this.renderer.domElement.setPointerCapture(event.pointerId);
      }
    });
    this.renderer.domElement.addEventListener("pointermove", (event) => {
      if (this.sculptStroke) { this.applySculpt(event); return; }
      if (!this.screenSelection) return;
      this.screenSelection.points.push({ x: event.clientX, y: event.clientY });
      const rect = this.renderer.domElement.getBoundingClientRect();
      const start = this.screenSelection.start;
      const x = Math.min(start.x, event.clientX) - rect.left;
      const y = Math.min(start.y, event.clientY) - rect.top;
      this.selectionRect.style.cssText = `left:${x}px;top:${y}px;width:${Math.abs(event.clientX - start.x)}px;height:${Math.abs(event.clientY - start.y)}px;`;
      this.selectionRect.classList.remove("hidden");
    });
    this.renderer.domElement.addEventListener("pointerup", (event) => {
      if (this.sculptStroke) { this.sculptStroke = null; this.orbit.enabled = true; this.pushHistory(); return; }
      if (this.screenSelection) {
        this.screenSelection.points.push({ x: event.clientX, y: event.clientY });
        this.selectFacesOnScreen(this.screenSelection, event.ctrlKey || event.metaKey);
        this.screenSelection = null; this.orbit.enabled = true; this.selectionRect.classList.add("hidden");
        return;
      }
      if (!this.pointerStart || Math.hypot(event.clientX - this.pointerStart.x, event.clientY - this.pointerStart.y) > 5 || this.gizmo.dragging) return;
      const rect = this.renderer.domElement.getBoundingClientRect();
      const point = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
      this.raycaster.setFromCamera(point, this.camera);
      const hit = this.raycaster.intersectObjects(this.root.children, true).find((item) => item.object.isMesh);
      if (hit) {
        if (this.measureMode) { this.handleMeasurePoint(hit.point); return; }
        if (this.selectionMode === "face") {
          this.select(hit.object.userData.workbenchId || this.findOwnerId(hit.object));
          this.highlightFaces(hit.object, [hit.faceIndex], event.ctrlKey || event.metaKey);
          return;
        }
        if (this.selectionMode === "vertex" || this.selectionMode === "edge") {
          this.select(hit.object.userData.workbenchId || this.findOwnerId(hit.object));
          this.highlightSubElement(hit, this.selectionMode);
          return;
        }
        let target = hit.object;
        while (target.parent && target.parent !== this.root && !target.userData.workbenchId) target = target.parent;
        this.select(target.userData.workbenchId || target.parent?.userData.workbenchId, event.ctrlKey || event.metaKey);
      }
    });
    this.renderer.domElement.addEventListener("pointercancel", () => {
      if (this.sculptStroke) { this.sculptStroke = null; this.orbit.enabled = true; this.pushHistory(); }
      this.screenSelection = null; this.selectionRect.classList.add("hidden");
    });

    this.orbit = new OrbitControls(this.camera, this.renderer.domElement);
    this.orbit.enableDamping = true;
    this.orbit.dampingFactor = 0.08;
    this.orbit.target.set(0, 0.05, 0);
    this.orbit.update();

    this.gizmo = new TransformControls(this.camera, this.renderer.domElement);
    this.gizmo.setMode(this.mode);
    this.gizmo.setSize(0.8);
    this.scene.add(this.gizmo.getHelper());
    this.gizmo.addEventListener("dragging-changed", (event) => {
      this.orbit.enabled = !event.value;
      this.orbit.autoRotate = this.autoRotate && !event.value;
    });
    this.gizmo.addEventListener("objectChange", () => this.onChange());
    this.gizmo.addEventListener("mouseUp", () => this.pushHistory());

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.resize();
    this.renderer.setAnimationLoop(() => {
      this.orbit.update();
      if (this.selectionBox.visible) this.selectionBox.update();
      if (this.faceHighlight.visible && this.selectedFaceMesh) {
        this.selectedFaceMesh.updateWorldMatrix(true, false);
        this.faceHighlight.matrix.copy(this.selectedFaceMesh.matrixWorld);
      }
      if (this.selectedSubMesh) {
        this.selectedSubMesh.updateWorldMatrix(true, false);
        this.subElementHighlight.matrix.copy(this.selectedSubMesh.matrixWorld);
      }
      this.renderer.render(this.scene, this.camera);
    });
  }

  resize() {
    const width = Math.max(1, this.container.clientWidth);
    const height = Math.max(1, this.container.clientHeight);
    if (this.camera.isOrthographicCamera) {
      const half = 0.2;
      this.camera.left = -half * width / height;
      this.camera.right = half * width / height;
      this.camera.top = half;
      this.camera.bottom = -half;
    } else this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  hasModel() {
    return this.root.children.length > 0;
  }

  clear() {
    this.loadToken += 1;
    this.removeCurrent();
    this.onChange();
  }

  removeCurrent() {
    this.clearFaceSelection();
    this.clearCutPreview();
    const oldResources = resourcesFrom(this.history, this.root);
    this.gizmo.detach();
    for (const object of [...this.root.children]) this.root.remove(object);
    disposeUnused(oldResources, { geometry: new Set(), material: new Set(), texture: new Set() });
    this.selectedIds.clear();
    this.selectionBox.visible = false;
    this.model = null;
    this.baseSize = null;
    this.history = [];
    this.historyIndex = -1;
  }

  async loadFromUrl(url, options = {}) {
    const token = ++this.loadToken;
    const response = await fetch(url);
    if (!response.ok) throw new Error(`Không tải được GLB (HTTP ${response.status}).`);
    const buffer = await response.arrayBuffer();
    if (token !== this.loadToken) return false;
    return this.parseBuffer(buffer, token, options);
  }

  async loadFromFile(file, options = {}) {
    const token = ++this.loadToken;
    const buffer = await file.arrayBuffer();
    if (token !== this.loadToken) return false;
    return this.parseBuffer(buffer, token, { name: file.name, add: true, ...options });
  }

  async parseBuffer(buffer, token, options) {
    const gltf = await this.loader.parseAsync(buffer, "");
    if (token !== this.loadToken) {
      disposeObject(gltf.scene);
      return false;
    }
    if (options.add) this.addContent(gltf.scene, options);
    else this.setContent(gltf.scene, options);
    return true;
  }

  loadSample() {
    this.loadToken += 1;
    const sample = new THREE.Group();
    const body = new THREE.Mesh(
      new THREE.BoxGeometry(0.08, 0.1, 0.06),
      new THREE.MeshStandardMaterial({ color: 0x4679d8, roughness: 0.55 }),
    );
    const top = new THREE.Mesh(
      new THREE.CylinderGeometry(0.026, 0.026, 0.016, 32),
      new THREE.MeshStandardMaterial({ color: 0xf59e0b, roughness: 0.35 }),
    );
    top.position.y = 0.058;
    sample.add(body, top);
    this.setContent(sample, { name: "mau-thu" });
  }

  loadObject(object3D, options = {}) {
    this.loadToken += 1;
    this.addContent(object3D, options);
  }

  setContent(content, { name = "model", initialHeightMm = null } = {}) {
    this.removeCurrent();
    this.addContent(content, { name, initialHeightMm });
  }

  addContent(content, { name = "model", initialHeightMm = null } = {}) {
    const bounds = new THREE.Box3().setFromObject(content);
    const size = bounds.getSize(new THREE.Vector3());
    if (!Number.isFinite(size.x + size.y + size.z) || Math.max(size.x, size.y, size.z) <= 0 || (initialHeightMm !== null && size.y <= 0)) {
      disposeObject(content);
      throw new Error("GLB không có mô hình 3D với kích thước hợp lệ.");
    }
    const center = bounds.getCenter(new THREE.Vector3());
    content.position.sub(center);
    const wrapper = new THREE.Group();
    wrapper.add(content);
    wrapper.name = name.replace(/\.[^.]+$/, "") || "model";
    wrapper.userData.workbenchId = crypto.randomUUID();
    wrapper.userData.baseSize = [size.x, size.y, size.z];
    wrapper.userData.sourceAsset = name;
    wrapper.userData.originalTransform = null;
    this.model = wrapper;
    this.baseSize = wrapper.userData.baseSize;
    this.name = wrapper.name.replace(/[^a-zA-Z0-9_-]+/g, "_") || "model";

    if (initialHeightMm !== null) {
      const scale = (Number(initialHeightMm) / 1000) / size.y;
      if (!Number.isFinite(scale) || scale <= 0) {
        throw new Error("Chiều cao ban đầu không hợp lệ.");
      }
      wrapper.scale.setScalar(scale);
    }
    wrapper.position.y = (size.y * wrapper.scale.y) / 2;
    wrapper.userData.originalTransform = { position: wrapper.position.toArray(), quaternion: wrapper.quaternion.toArray(), scale: wrapper.scale.toArray() };
    this.root.add(wrapper);
    this.select(wrapper.userData.workbenchId);
    this.fitView();
    this.pushHistory();
    this.onChange();
  }

  getObjects() {
    const result = [];
    this.root.traverse((object) => {
      if (object.userData.workbenchId) result.push(object);
    });
    return result;
  }

  findOwnerId(mesh) {
    let object = mesh;
    while (object && object !== this.root) {
      if (object.userData.workbenchId) return object.userData.workbenchId;
      object = object.parent;
    }
    return null;
  }

  setSelectionMode(mode) {
    this.selectionMode = ["face", "box", "lasso", "vertex", "edge"].includes(mode) ? mode : "object";
    this.clearFaceSelection();
  }

  clearFaceSelection() {
    this.selectedFaces.clear();
    this.selectedFaceMesh = null;
    this.faceHighlight.visible = false;
    this.faceHighlight.geometry.dispose();
    this.faceHighlight.geometry = new THREE.BufferGeometry();
    for (const item of [...this.subElementHighlight.children]) {
      this.subElementHighlight.remove(item);
      item.geometry.dispose(); item.material.dispose();
    }
    this.selectedSubMesh = null;
    const info = document.getElementById("meshSelectionInfo");
    if (info) info.textContent = "Click lên mesh để chọn phần tử.";
  }

  highlightSubElement(hit, type) {
    const mesh = hit.object;
    const attribute = mesh.geometry.getAttribute("position");
    if (!hit.face || !attribute) return;
    mesh.updateWorldMatrix(true, false);
    for (const item of [...this.subElementHighlight.children]) {
      this.subElementHighlight.remove(item); item.geometry.dispose(); item.material.dispose();
    }
    const ids = [hit.face.a, hit.face.b, hit.face.c];
    const points = ids.map((id) => new THREE.Vector3().fromBufferAttribute(attribute, id));
    const world = points.map((point) => point.clone().applyMatrix4(mesh.matrixWorld));
    if (type === "vertex") {
      const nearest = world.reduce((best, point, index) =>
        point.distanceToSquared(hit.point) < world[best].distanceToSquared(hit.point) ? index : best, 0);
      const geometry = new THREE.BufferGeometry().setFromPoints([points[nearest]]);
      this.subElementHighlight.add(new THREE.Points(geometry,
        new THREE.PointsMaterial({ color: 0xffdd00, size: 13, sizeAttenuation: false, depthTest: false })));
      document.getElementById("meshSelectionInfo").textContent = `Vertex ${ids[nearest]}: ${points[nearest].toArray().map((n) => (n * 1000).toFixed(1)).join(", ")} mm (local)`;
    } else {
      const edges = [[0, 1], [1, 2], [2, 0]];
      const nearest = edges.reduce((best, edge, index) =>
        new THREE.Line3(world[edge[0]], world[edge[1]]).closestPointToPoint(hit.point, true, new THREE.Vector3()).distanceToSquared(hit.point) <
        new THREE.Line3(world[edges[best][0]], world[edges[best][1]]).closestPointToPoint(hit.point, true, new THREE.Vector3()).distanceToSquared(hit.point) ? index : best, 0);
      const [a, b] = edges[nearest];
      const geometry = new THREE.BufferGeometry().setFromPoints([points[a], points[b]]);
      this.subElementHighlight.add(new THREE.Line(geometry,
        new THREE.LineBasicMaterial({ color: 0xffdd00, depthTest: false })));
      document.getElementById("meshSelectionInfo").textContent = `Edge ${ids[a]}–${ids[b]}: ${(world[a].distanceTo(world[b]) * 1000).toFixed(1)} mm`;
    }
    this.selectedSubMesh = mesh;
    this.subElementHighlight.matrix.copy(mesh.matrixWorld);
  }

  highlightFaces(mesh, faceIndices, add = false) {
    if (!mesh?.isMesh) return;
    if (this.selectedFaceMesh !== mesh || !add) this.selectedFaces.clear();
    this.selectedFaceMesh = mesh;
    for (const index of faceIndices) this.selectedFaces.add(index);
    const data = triangleData(mesh.geometry);
    const faces = [...this.selectedFaces].filter((index) => index >= 0 && index < data.positions.length / 9);
    this.faceHighlight.geometry.dispose();
    this.faceHighlight.geometry = geometryFromData(extractFaces(data.positions, faces));
    this.faceHighlight.visible = faces.length > 0;
    this.onChange();
  }

  selectFacesOnScreen(selection, add = false) {
    const mesh = this.selectedMeshes()[0];
    if (!mesh) return;
    const data = triangleData(mesh.geometry);
    const count = data.positions.length / 9;
    const rect = this.renderer.domElement.getBoundingClientRect();
    const start = selection.start, end = selection.points.at(-1);
    const inPoly = (x, y) => {
      let inside = false;
      const points = selection.points;
      for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
        const a = points[i], b = points[j];
        if ((a.y > y) !== (b.y > y) && x < (b.x - a.x) * (y - a.y) / (b.y - a.y) + a.x) inside = !inside;
      }
      return inside;
    };
    mesh.updateWorldMatrix(true, false);
    const found = [];
    for (let face = 0; face < count; face += 1) {
      const i = face * 9;
      const center = new THREE.Vector3((data.positions[i] + data.positions[i + 3] + data.positions[i + 6]) / 3,
        (data.positions[i + 1] + data.positions[i + 4] + data.positions[i + 7]) / 3,
        (data.positions[i + 2] + data.positions[i + 5] + data.positions[i + 8]) / 3);
      center.applyMatrix4(mesh.matrixWorld).project(this.camera);
      const x = rect.left + (center.x + 1) * rect.width / 2;
      const y = rect.top + (1 - center.y) * rect.height / 2;
      const match = selection.type === "box"
        ? x >= Math.min(start.x, end.x) && x <= Math.max(start.x, end.x) && y >= Math.min(start.y, end.y) && y <= Math.max(start.y, end.y)
        : inPoly(x, y);
      if (match) found.push(face);
    }
    this.highlightFaces(mesh, found, add);
  }

  deleteSelectedFaces() {
    if (!this.selectedFaceMesh || !this.selectedFaces.size) return;
    const mesh = this.selectedFaceMesh;
    const data = triangleData(mesh.geometry);
    const keep = Array.from({ length: data.positions.length / 9 }, (_, i) => i).filter((i) => !this.selectedFaces.has(i));
    if (!keep.length) throw new Error("Không thể xóa toàn bộ faces của mesh.");
    mesh.geometry = geometryFromData(extractFaces(data.positions, keep, data.uvs, data.normals));
    this.clearFaceSelection();
    this.pushHistory();
  }

  getSelected() { return this.model; }

  select(id, multi = false) {
    const object = this.getObjects().find((item) => item.userData.workbenchId === id);
    if (!object) return;
    if (!multi) this.selectedIds.clear();
    if (multi && this.selectedIds.has(id)) this.selectedIds.delete(id);
    else this.selectedIds.add(id);
    this.model = this.getObjects().find((item) => this.selectedIds.has(item.userData.workbenchId)) || null;
    this.baseSize = this.model?.userData.baseSize || null;
    if (this.model && !this.model.userData.locked) this.gizmo.attach(this.model);
    else this.gizmo.detach();
    this.selectionBox.visible = Boolean(this.model);
    if (this.model) this.selectionBox.setFromObject(this.model);
    this.onChange();
  }

  renameSelected(name) {
    if (!this.model) return;
    this.model.name = String(name).trim() || "Object";
    this.pushHistory();
  }

  setSelectedVisible(value) {
    if (!this.model) return;
    this.model.visible = value;
    this.pushHistory();
  }

  setSelectedLocked(value) {
    if (!this.model) return;
    this.model.userData.locked = value;
    if (value) this.gizmo.detach(); else this.gizmo.attach(this.model);
    this.pushHistory();
  }

  duplicateSelected() {
    if (!this.model) return;
    const copy = this.model.clone(true);
    copy.traverse((object) => {
      if (object.geometry) object.geometry = object.geometry.clone();
      if (object.material) {
        const cloneMaterial = (source) => {
          const material = source.clone();
          for (const [key, value] of Object.entries(material)) if (value?.isTexture) material[key] = value.clone();
          return material;
        };
        object.material = Array.isArray(object.material) ? object.material.map(cloneMaterial) : cloneMaterial(object.material);
      }
      if (object.userData.workbenchId) object.userData.workbenchId = crypto.randomUUID();
    });
    copy.name = `${this.model.name} copy`;
    copy.position.x += 0.02;
    this.model.parent.add(copy);
    this.select(copy.userData.workbenchId);
    this.pushHistory();
  }

  deleteSelected() {
    const targets = this.getObjects().filter((item) => this.selectedIds.has(item.userData.workbenchId));
    this.gizmo.detach();
    for (const object of targets) object.parent?.remove(object);
    this.selectedIds.clear(); this.model = null; this.baseSize = null;
    this.selectionBox.visible = false;
    this.pushHistory();
  }

  groupSelected() {
    const targets = this.getObjects().filter((item) => this.selectedIds.has(item.userData.workbenchId));
    if (targets.length < 2) return;
    const group = new THREE.Group();
    group.name = "Group";
    group.userData.workbenchId = crypto.randomUUID();
    const bounds = new THREE.Box3();
    targets.forEach((object) => bounds.expandByObject(object));
    group.userData.baseSize = bounds.getSize(new THREE.Vector3()).toArray();
    this.root.add(group);
    for (const object of targets) group.attach(object);
    this.select(group.userData.workbenchId);
    this.pushHistory();
  }

  ungroupSelected() {
    if (!this.model || !this.model.children.some((child) => child.userData.workbenchId)) return;
    const group = this.model;
    for (const child of [...group.children]) this.root.attach(child);
    this.root.remove(group);
    this.gizmo.detach(); this.selectedIds.clear(); this.model = null;
    this.selectionBox.visible = false;
    this.pushHistory();
  }

  isolateSelected() {
    if (!this.model) return;
    const target = this.model;
    const otherVisible = this.root.children.some((item) => item !== target && item.visible);
    for (const object of this.root.children) object.visible = object === target || !otherVisible;
    this.pushHistory();
  }

  resetTransform() {
    if (!this.model) return;
    const state = this.model.userData.originalTransform;
    if (state) this.applyTransform(state);
    else { this.model.position.set(0, 0, 0); this.model.rotation.set(0, 0, 0); this.model.scale.set(1, 1, 1); }
    this.pushHistory();
  }

  resetOrigin() {
    if (!this.model) return;
    const centerWorld = new THREE.Box3().setFromObject(this.model).getCenter(new THREE.Vector3());
    const centerLocal = this.model.worldToLocal(centerWorld);
    for (const child of this.model.children) child.position.sub(centerLocal);
    this.model.position.add(centerLocal.clone().multiply(this.model.scale).applyQuaternion(this.model.quaternion));
    this.pushHistory();
  }

  addPrimitive(type, options = {}) {
    const w = Number(options.width || 100) / 1000;
    const h = Number(options.height || 100) / 1000;
    const d = Number(options.depth || 100) / 1000;
    const segments = Math.max(3, Math.min(128, Number(options.segments || 32)));
    let geometry;
    switch (type) {
      case "box": geometry = new THREE.BoxGeometry(w, h, d); break;
      case "cylinder": geometry = new THREE.CylinderGeometry(w / 2, w / 2, h, segments); break;
      case "sphere": geometry = new THREE.SphereGeometry(w / 2, segments, Math.max(3, Math.round(segments / 2))); break;
      case "plane": geometry = new THREE.PlaneGeometry(w, h); break;
      case "cone": geometry = new THREE.ConeGeometry(w / 2, h, segments); break;
      case "torus": geometry = new THREE.TorusGeometry(w / 2, Math.max(0.001, d / 8), 12, segments); break;
      case "lathe": geometry = new THREE.LatheGeometry([
        new THREE.Vector2(0, 0), new THREE.Vector2(w * 0.35, h * 0.1),
        new THREE.Vector2(w * 0.5, h * 0.5), new THREE.Vector2(w * 0.4, h),
      ], segments); geometry.translate(0, -h / 2, 0); break;
      default: throw new Error(`Primitive không hỗ trợ: ${type}`);
    }
    const material = new THREE.MeshStandardMaterial({ color: options.color || "#b4a891", roughness: 0.8, side: type === "plane" ? THREE.DoubleSide : THREE.FrontSide });
    const mesh = new THREE.Mesh(geometry, material);
    this.addContent(mesh, { name: type });
    return this.model;
  }

  setSnap(gridMm = 0, rotationDeg = 0) {
    this.gizmo.setTranslationSnap(gridMm > 0 ? gridMm / 1000 : null);
    this.gizmo.setRotationSnap(rotationDeg > 0 ? rotationDeg * Math.PI / 180 : null);
  }

  setSpace(space) { this.gizmo.setSpace(space === "local" ? "local" : "world"); }

  autoCenter() {
    if (!this.model) return;
    const center = new THREE.Box3().setFromObject(this.model).getCenter(new THREE.Vector3());
    this.model.position.sub(center); this.pushHistory();
  }

  dropToGround() {
    if (!this.model) return;
    const minY = new THREE.Box3().setFromObject(this.model).min.y;
    this.model.position.y -= minY; this.pushHistory();
  }

  alignSelected(axis) {
    if (!this.model || !["x", "y", "z"].includes(axis)) return;
    this.model.position[axis] = 0; this.pushHistory();
  }

  setCameraMode(mode) {
    const old = this.camera;
    if (mode === "orthographic" && !old.isOrthographicCamera) {
      const span = 0.4;
      this.camera = new THREE.OrthographicCamera(-span, span, span, -span, 0.0001, 1000);
    } else if (mode === "perspective" && !old.isPerspectiveCamera) {
      this.camera = new THREE.PerspectiveCamera(45, 1, 0.0001, 1000);
    } else return;
    this.camera.position.copy(old.position);
    this.camera.quaternion.copy(old.quaternion);
    this.orbit.object = this.camera;
    this.gizmo.camera = this.camera;
    this.resize();
    this.fitView();
  }

  setView(view) {
    if (!this.hasModel() || view === "free") return;
    const bounds = new THREE.Box3().setFromObject(this.model || this.root);
    const center = bounds.getCenter(new THREE.Vector3());
    const size = Math.max(...bounds.getSize(new THREE.Vector3()).toArray(), 0.1);
    const directions = {
      front: [0, 0, 1], back: [0, 0, -1], left: [-1, 0, 0], right: [1, 0, 0],
      top: [0, 1, 0], bottom: [0, -1, 0],
    };
    const direction = directions[view];
    if (!direction) return;
    this.camera.position.copy(center).add(new THREE.Vector3(...direction).multiplyScalar(size * 3));
    this.camera.up.set(0, 0, view === "top" ? -1 : view === "bottom" ? 1 : 0);
    if (!this.camera.up.length()) this.camera.up.set(0, 1, 0);
    this.orbit.target.copy(center);
    this.orbit.update();
  }

  setDisplayMode(mode) {
    this.root.traverse((mesh) => {
      if (!mesh.isMesh) return;
      if (!this.originalMaterials.has(mesh)) this.originalMaterials.set(mesh, mesh.material);
      if (mode === "texture") {
        if (mesh.material !== this.originalMaterials.get(mesh)) {
          mesh.material.dispose(); mesh.material = this.originalMaterials.get(mesh);
        }
      } else {
        if (mesh.material !== this.originalMaterials.get(mesh)) mesh.material.dispose();
        mesh.material = mode === "normal" ? new THREE.MeshNormalMaterial()
          : new THREE.MeshStandardMaterial({ color: 0xc9ced6, roughness: 0.85,
            wireframe: mode === "wireframe", transparent: mode === "xray", opacity: mode === "xray" ? 0.35 : 1,
            side: mode === "xray" ? THREE.DoubleSide : THREE.FrontSide });
      }
    });
    this.onChange();
  }

  setGridVisible(value) { this.grid.visible = value; this.axes.visible = value; }

  applyMaterial({ color, roughness, metalness, opacity }) {
    if (!this.model) return;
    this.model.traverse((mesh) => {
      if (!mesh.isMesh) return;
      const edit = (source) => {
        const material = source.isMeshStandardMaterial ? source.clone() : new THREE.MeshStandardMaterial({ map: source.map || null });
        material.color.set(color); material.roughness = roughness; material.metalness = metalness;
        material.opacity = opacity; material.transparent = opacity < 1;
        return material;
      };
      const base = this.originalMaterials.get(mesh) || mesh.material;
      mesh.material = Array.isArray(base) ? base.map(edit) : edit(base);
      this.originalMaterials.set(mesh, mesh.material);
    });
    this.pushHistory();
  }

  async applyTexture(file, face = "all", maxSize = 0) {
    if (!this.model || !file) throw new Error("Hãy chọn object và ảnh texture.");
    const planarAxis = face.startsWith("planar-") ? face.slice(-1) : null;
    if (face !== "all" && !planarAxis && this.selectedMeshes().some((mesh) => mesh.geometry.type !== "BoxGeometry"))
      throw new Error("Áp một mặt chỉ hỗ trợ Box primitive chưa cắt. Hãy chọn Toàn bộ cho mesh khác.");
    let imageBlob = file;
    if (maxSize > 0) {
      const bitmap = await createImageBitmap(file);
      try {
        const factor = Math.min(1, maxSize / Math.max(bitmap.width, bitmap.height));
        if (factor < 1) {
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(bitmap.width * factor));
          canvas.height = Math.max(1, Math.round(bitmap.height * factor));
          canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
          imageBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
          if (!imageBlob) throw new Error("Không giảm được độ phân giải texture.");
        }
      } finally { bitmap.close(); }
    }
    const url = URL.createObjectURL(imageBlob);
    let texture;
    try { texture = await new THREE.TextureLoader().loadAsync(url); }
    finally { URL.revokeObjectURL(url); }
    texture.colorSpace = THREE.SRGBColorSpace;
    for (const mesh of this.selectedMeshes()) {
      if (planarAxis) {
        const geometry = mesh.geometry.clone();
        geometry.computeBoundingBox();
        const pos = geometry.getAttribute("position");
        const bounds = geometry.boundingBox;
        const axes = planarAxis === "x" ? ["y", "z"] : planarAxis === "y" ? ["x", "z"] : ["x", "y"];
        const uvs = new Float32Array(pos.count * 2);
        for (let i = 0; i < pos.count; i += 1) {
          for (let j = 0; j < 2; j += 1) {
            const axis = axes[j];
            const length = bounds.max[axis] - bounds.min[axis];
            uvs[i * 2 + j] = length > 1e-9 ? (pos.getComponent(i, { x: 0, y: 1, z: 2 }[axis]) - bounds.min[axis]) / length : 0.5;
          }
        }
        geometry.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
        mesh.geometry = geometry;
      }
      const base = this.originalMaterials.get(mesh) || mesh.material;
      if (face === "all" || planarAxis) {
        const apply = (source) => { const mat = source.clone(); mat.map = texture.clone(); mat.needsUpdate = true; return mat; };
        mesh.material = Array.isArray(base) ? base.map(apply) : apply(base);
      } else {
        const source = Array.isArray(base) ? base : Array.from({ length: 6 }, () => base);
        mesh.material = source.map((old, index) => {
          const mat = old.clone();
          if (index === Number(face)) mat.map = texture.clone();
          mat.needsUpdate = true;
          return mat;
        });
      }
      this.originalMaterials.set(mesh, mesh.material);
    }
    texture.dispose();
    this.pushHistory();
  }

  transformTexture({ rotation = 0, scale = 1, offsetU = 0, offsetV = 0 }) {
    for (const mesh of this.selectedMeshes()) {
      const base = this.originalMaterials.get(mesh) || mesh.material;
      const transform = (source) => {
        const mat = source.clone();
        if (!mat.map) return mat;
        mat.map = mat.map.clone();
        mat.map.center.set(0.5, 0.5);
        mat.map.rotation = Number(rotation) * Math.PI / 180;
        mat.map.repeat.set(Number(scale), Number(scale));
        mat.map.offset.set(Number(offsetU), Number(offsetV));
        mat.map.needsUpdate = true;
        return mat;
      };
      mesh.material = Array.isArray(base) ? base.map(transform) : transform(base);
      this.originalMaterials.set(mesh, mesh.material);
    }
    this.pushHistory();
  }

  getMeasurements() {
    if (!this.model) return null;
    const bounds = new THREE.Box3().setFromObject(this.model);
    const size = bounds.getSize(new THREE.Vector3());
    let area = 0;
    this.model.traverse((mesh) => {
      if (!mesh.isMesh) return;
      const geometry = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry;
      const pos = geometry.getAttribute("position");
      mesh.updateWorldMatrix(true, false);
      for (let i = 0; i < pos.count; i += 3) {
        const a = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld);
        const b = new THREE.Vector3().fromBufferAttribute(pos, i + 1).applyMatrix4(mesh.matrixWorld);
        const c = new THREE.Vector3().fromBufferAttribute(pos, i + 2).applyMatrix4(mesh.matrixWorld);
        area += new THREE.Vector3().subVectors(b, a).cross(new THREE.Vector3().subVectors(c, a)).length() / 2;
      }
      if (geometry !== mesh.geometry) geometry.dispose();
    });
    return { bounds, sizeMm: size.multiplyScalar(1000).toArray(), areaMm2: area * 1e6 };
  }

  setMeasureMode(mode, callback = () => {}, actualMm = null) {
    this.clearMeasure();
    this.measureMode = mode;
    this.measureCallback = callback;
    this.actualMeasureMm = actualMm;
  }

  clearMeasure() {
    for (const marker of [...this.measureMarkers.children]) {
      this.measureMarkers.remove(marker);
      marker.geometry.dispose(); marker.material.dispose();
    }
    this.measureMode = null;
    this.measurePoints = [];
  }

  handleMeasurePoint(point) {
    this.measurePoints.push(point.clone());
    const size = Math.max(...new THREE.Box3().setFromObject(this.model || this.root).getSize(new THREE.Vector3()).toArray(), 0.02);
    const marker = new THREE.Mesh(new THREE.SphereGeometry(size * 0.01, 8, 8), new THREE.MeshBasicMaterial({ color: 0xffcc00 }));
    marker.position.copy(point); this.measureMarkers.add(marker);
    if (this.measureMode === "angle" && this.measurePoints.length === 3) {
      const [a, b, c] = this.measurePoints;
      const angle = new THREE.Vector3().subVectors(a, b).angleTo(new THREE.Vector3().subVectors(c, b)) * 180 / Math.PI;
      this.measureCallback({ angleDeg: angle }); this.measureMode = null;
    } else if (this.measureMode !== "angle" && this.measurePoints.length === 2) {
      const distanceMm = this.measurePoints[0].distanceTo(this.measurePoints[1]) * 1000;
      if (this.measureMode === "scale") {
        const target = Number(this.actualMeasureMm);
        if (target > 0 && distanceMm > 0 && this.model) {
          this.model.scale.multiplyScalar(target / distanceMm);
          this.pushHistory();
        }
      }
      this.measureCallback({ distanceMm, actualMm: this.actualMeasureMm }); this.measureMode = null;
    }
  }

  setSculpt(config) {
    this.sculptConfig = config?.mode && config.mode !== "off" ? config : null;
    if (this.sculptConfig) this.setSelectionMode("object");
  }

  sculptHit(event) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const point = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(point, this.camera);
    return this.raycaster.intersectObjects(this.selectedMeshes(), false)[0] || null;
  }

  beginSculpt(event) {
    const hit = this.sculptHit(event);
    if (!hit) return false;
    const mesh = hit.object;
    const geometry = mesh.geometry.clone();
    const position = geometry.getAttribute("position");
    if (position.count > 50000) throw new Error("Sculpt giới hạn 50.000 vertices mỗi mesh.");
    mesh.geometry = geometry;
    const ids = new Map(), points = [], groups = [], neighbors = [], vertexIds = [];
    for (let i = 0; i < position.count; i += 1) {
      const p = [position.getX(i), position.getY(i), position.getZ(i)];
      const key = p.map((value) => Math.round(value * 1e6)).join(",");
      if (!ids.has(key)) { ids.set(key, points.length); points.push(p); groups.push([]); neighbors.push(new Set()); }
      const id = ids.get(key); vertexIds.push(id); groups[id].push(i);
    }
    const index = geometry.getIndex();
    for (let i = 0; i < (index?.count || position.count); i += 3) {
      const tri = [0, 1, 2].map((j) => vertexIds[index ? index.getX(i + j) : i + j]);
      for (let j = 0; j < 3; j += 1) {
        neighbors[tri[j]].add(tri[(j + 1) % 3]); neighbors[tri[j]].add(tri[(j + 2) % 3]);
      }
    }
    const worldScale = mesh.getWorldScale(new THREE.Vector3());
    const radius = Number(this.sculptConfig.radiusMm) / 1000 / Math.max(worldScale.x, worldScale.y, worldScale.z, 1e-6);
    const buckets = new Map();
    const bucketKey = (p) => p.map((value) => Math.floor(value / radius)).join(":");
    points.forEach((p, id) => { const key = bucketKey(p); if (!buckets.has(key)) buckets.set(key, []); buckets.get(key).push(id); });
    this.sculptStroke = { mesh, geometry, position, points, groups, neighbors, buckets, radius, bucketKey };
    this.orbit.enabled = false;
    this.applySculpt(event);
    return true;
  }

  applySculpt(event) {
    const stroke = this.sculptStroke;
    if (!stroke) return;
    const hit = this.sculptHit(event);
    if (!hit || hit.object !== stroke.mesh) return;
    const center = stroke.mesh.worldToLocal(hit.point.clone());
    const grabDelta = stroke.lastCenter ? center.clone().sub(stroke.lastCenter) : new THREE.Vector3();
    stroke.lastCenter = center.clone();
    const centers = [center];
    if (this.sculptConfig.symmetry) centers.push(new THREE.Vector3(-center.x, center.y, center.z));
    const old = stroke.points.map((point) => [...point]);
    const touched = new Set();
    for (const c of centers) {
      const base = [c.x, c.y, c.z].map((value) => Math.floor(value / stroke.radius));
      for (let x = -1; x <= 1; x += 1) for (let y = -1; y <= 1; y += 1) for (let z = -1; z <= 1; z += 1) {
        for (const id of stroke.buckets.get(`${base[0] + x}:${base[1] + y}:${base[2] + z}`) || []) touched.add(id);
      }
    }
    const strength = Number(this.sculptConfig.strength) / 100 * 0.25;
    const normal = hit.face?.normal || new THREE.Vector3(0, 1, 0);
    for (const id of touched) {
      const p = old[id];
      let influence = 0;
      for (const c of centers) {
        const distance = Math.hypot(p[0] - c.x, p[1] - c.y, p[2] - c.z);
        if (distance < stroke.radius) influence = Math.max(influence, (1 - distance / stroke.radius) ** 2);
      }
      if (!influence) continue;
      const factor = strength * influence;
      let next = [...p];
      if (this.sculptConfig.mode === "smooth") {
        const adjacent = [...stroke.neighbors[id]].filter((other) => other !== id);
        if (adjacent.length < 3) continue;
        const average = [0,1,2].map((axis) => adjacent.reduce((sum, other) => sum + old[other][axis], 0) / adjacent.length);
        next = p.map((value, axis) => value + (average[axis] - value) * factor);
      } else if (this.sculptConfig.mode === "flatten") {
        const delta = (p[0] - center.x) * normal.x + (p[1] - center.y) * normal.y + (p[2] - center.z) * normal.z;
        next = p.map((value, axis) => value - delta * normal.getComponent(axis) * factor);
      } else if (this.sculptConfig.mode === "grab") {
        const mirrored = this.sculptConfig.symmetry && centers.length > 1 &&
          Math.hypot(p[0] - centers[1].x, p[1] - centers[1].y, p[2] - centers[1].z) <
          Math.hypot(p[0] - center.x, p[1] - center.y, p[2] - center.z);
        next = p.map((value, axis) => value + grabDelta.getComponent(axis) * factor * 4 * (mirrored && axis === 0 ? -1 : 1));
      } else {
        const sign = this.sculptConfig.mode === "deflate" ? -1 : 1;
        next = p.map((value, axis) => value + normal.getComponent(axis) * stroke.radius * factor * sign * 0.25);
      }
      stroke.points[id] = next;
      for (const vertexIndex of stroke.groups[id]) stroke.position.setXYZ(vertexIndex, ...next);
    }
    stroke.position.needsUpdate = true;
    stroke.geometry.computeVertexNormals();
    stroke.geometry.computeBoundingSphere();
    stroke.geometry.computeBoundingBox();
  }

  selectedMeshes() {
    if (!this.model) return [];
    const meshes = [];
    this.model.traverse((object) => { if (object.isMesh) meshes.push(object); });
    return meshes;
  }

  cutSelected(axis, offsetMm, side = "positive", cap = false, rotation = [0, 0, 0]) {
    if (!this.model) throw new Error("Hãy chọn object trước.");
    const normal = new THREE.Vector3(axis === "x" ? 1 : 0, axis === "y" ? 1 : 0, axis === "z" ? 1 : 0);
    normal.applyEuler(new THREE.Euler(...rotation.map((degrees) => Number(degrees) * Math.PI / 180))).normalize();
    const worldPoint = normal.clone().multiplyScalar(Number(offsetMm) / 1000);
    const meshes = this.selectedMeshes();
    if (!meshes.length) throw new Error("Object không chứa mesh.");
    if (meshes.some((mesh) => Array.isArray(mesh.material) && mesh.material.length > 1)) {
      throw new Error("Mesh có nhiều material groups; Plane Cut hiện chỉ hỗ trợ một material mỗi mesh để bảo vệ texture.");
    }
    const cutMesh = (mesh, positive) => {
      mesh.updateWorldMatrix(true, false);
      const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal, worldPoint)
        .applyMatrix4(mesh.matrixWorld.clone().invert());
      const data = triangleData(mesh.geometry);
      let clipped = clipTriangles(data.positions, plane.normal.toArray(), -plane.constant, positive, data.uvs, data.normals);
      if (cap) {
        const report = inspectTriangles(data.positions);
        if (!report.watertight) throw new Error("Cap chỉ áp dụng với mesh kín; hãy tắt Cap hoặc sửa mesh trước.");
        clipped = capConvexCut(clipped, plane.normal.toArray(), positive);
      }
      mesh.geometry = geometryFromData(clipped);
    };
    this.root.updateMatrixWorld(true);
    if (side === "split") {
      const originalId = this.model.userData.workbenchId;
      this.duplicateSelected();
      const copy = this.model;
      for (const mesh of this.selectedMeshes()) cutMesh(mesh, false);
      copy.name += " negative";
      this.select(originalId);
      for (const mesh of this.selectedMeshes()) cutMesh(mesh, true);
    } else {
      for (const mesh of meshes) cutMesh(mesh, side !== "negative");
    }
    this.pushHistory();
    this.clearFaceSelection();
    this.onChange();
  }

  boxCropSelected(boundsMm, cap = false) {
    if (!this.model) throw new Error("Hãy chọn object trước.");
    for (const axis of ["x", "y", "z"]) if (!(Number(boundsMm[`min${axis}`]) < Number(boundsMm[`max${axis}`]))) {
      throw new Error(`Box min ${axis.toUpperCase()} phải nhỏ hơn max.`);
    }
    const meshes = this.selectedMeshes();
    this.root.updateMatrixWorld(true);
    for (const mesh of meshes) {
      if (Array.isArray(mesh.material) && mesh.material.length > 1) throw new Error("Box Crop cần mesh có một material.");
      mesh.updateWorldMatrix(true, false);
      let data = triangleData(mesh.geometry);
      for (const axis of ["x", "y", "z"]) for (const [side, value] of [[true, boundsMm[`min${axis}`]], [false, boundsMm[`max${axis}`]]]) {
        const normal = new THREE.Vector3(axis === "x" ? 1 : 0, axis === "y" ? 1 : 0, axis === "z" ? 1 : 0);
        const worldPoint = normal.clone().multiplyScalar(Number(value) / 1000);
        const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal, worldPoint).applyMatrix4(mesh.matrixWorld.clone().invert());
        let clipped = clipTriangles(data.positions, plane.normal.toArray(), -plane.constant, side, data.uvs, data.normals);
        if (cap && inspectTriangles(data.positions).watertight) clipped = capConvexCut(clipped, plane.normal.toArray(), side);
        data = clipped;
      }
      mesh.geometry = geometryFromData(data);
    }
    this.clearFaceSelection();
    this.pushHistory();
  }

  previewCut(axis, offsetMm, side = "positive", rotation = [0, 0, 0]) {
    this.clearCutPreview();
    const normal = new THREE.Vector3(axis === "x" ? 1 : 0, axis === "y" ? 1 : 0, axis === "z" ? 1 : 0);
    normal.applyEuler(new THREE.Euler(...rotation.map((degrees) => Number(degrees) * Math.PI / 180))).normalize();
    if (side === "negative") normal.negate();
    const point = normal.clone().multiplyScalar(Number(offsetMm) / 1000 * (side === "negative" ? -1 : 1));
    this.renderer.localClippingEnabled = true;
    const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point);
    for (const mesh of this.selectedMeshes()) {
      this.previewMaterials.set(mesh, mesh.material);
      const clip = (source) => { const material = source.clone(); material.clippingPlanes = [plane]; return material; };
      mesh.material = Array.isArray(mesh.material) ? mesh.material.map(clip) : clip(mesh.material);
    }
  }

  clearCutPreview() {
    for (const [mesh, material] of this.previewMaterials) {
      for (const preview of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) preview.dispose();
      mesh.material = material;
    }
    this.previewMaterials.clear();
  }

  listComponents() {
    const list = [];
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      const report = inspectTriangles(data.positions);
      report.componentFaces.forEach((faces, index) => list.push({ mesh, index, faces, faceCount: faces.length }));
    }
    return list.sort((a, b) => b.faceCount - a.faceCount);
  }

  removeComponent(component) {
    if (!component) return;
    const { mesh, faces } = component;
    const data = triangleData(mesh.geometry);
    const remove = new Set(faces);
    const keep = Array.from({ length: data.positions.length / 9 }, (_, i) => i).filter((i) => !remove.has(i));
    if (!keep.length) throw new Error("Không thể xóa toàn bộ mesh bằng công cụ này.");
    mesh.geometry = geometryFromData(extractFaces(data.positions, keep, data.uvs, data.normals));
    this.pushHistory();
    this.onChange();
  }

  keepLargestComponent() {
    const components = this.listComponents();
    if (components.length < 2) return;
    const keepByMesh = new Map();
    keepByMesh.set(components[0].mesh, new Set(components[0].faces));
    for (const mesh of this.selectedMeshes()) {
      const keep = keepByMesh.get(mesh);
      if (!keep) { mesh.geometry = geometryFromData({ positions: new Float32Array(0) }); continue; }
      const data = triangleData(mesh.geometry);
      mesh.geometry = geometryFromData(extractFaces(data.positions, [...keep], data.uvs, data.normals));
    }
    this.pushHistory();
    this.onChange();
  }

  removeSmallComponents(thresholdFaces) {
    const threshold = Number(thresholdFaces);
    if (!Number.isInteger(threshold) || threshold < 1) throw new Error("Ngưỡng faces phải là số nguyên dương.");
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      const report = inspectTriangles(data.positions);
      const keep = report.componentFaces.filter((faces) => faces.length >= threshold).flat();
      if (!keep.length) throw new Error("Ngưỡng sẽ xóa toàn bộ mesh; hãy giảm ngưỡng.");
      mesh.geometry = geometryFromData(extractFaces(data.positions, keep, data.uvs, data.normals));
    }
    this.pushHistory();
  }

  inspectSelected() {
    if (!this.model) throw new Error("Hãy chọn object trước.");
    const reports = this.selectedMeshes().map((mesh) => {
      const data = triangleData(mesh.geometry);
      const report = inspectTriangles(data.positions);
      mesh.updateWorldMatrix(true, false);
      let worldArea = 0;
      for (let i = 0; i < data.positions.length; i += 9) {
        const a = new THREE.Vector3(...data.positions.slice(i, i + 3)).applyMatrix4(mesh.matrixWorld);
        const b = new THREE.Vector3(...data.positions.slice(i + 3, i + 6)).applyMatrix4(mesh.matrixWorld);
        const c = new THREE.Vector3(...data.positions.slice(i + 6, i + 9)).applyMatrix4(mesh.matrixWorld);
        worldArea += b.sub(a).cross(c.sub(a)).length() / 2;
      }
      return { mesh: mesh.name || "mesh", ...report,
        area: worldArea, volume: report.volume === null ? null : report.volume * Math.abs(mesh.matrixWorld.determinant()),
        hasUV: Boolean(data.uvs), hasTexture: (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).some((material) => Boolean(material?.map)) };
    });
    return reports;
  }

  removeDegenerateFaces() {
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      const keep = [];
      for (let i = 0; i < data.positions.length / 9; i += 1) {
        const a = new THREE.Vector3(...data.positions.slice(i * 9, i * 9 + 3));
        const b = new THREE.Vector3(...data.positions.slice(i * 9 + 3, i * 9 + 6));
        const c = new THREE.Vector3(...data.positions.slice(i * 9 + 6, i * 9 + 9));
        if (b.sub(a).cross(c.sub(a)).lengthSq() > 1e-16) keep.push(i);
      }
      mesh.geometry = geometryFromData(extractFaces(data.positions, keep, data.uvs, data.normals));
    }
    this.pushHistory();
  }

  fixNormals() {
    for (const mesh of this.selectedMeshes()) {
      const geometry = mesh.geometry.clone();
      geometry.computeVertexNormals();
      mesh.geometry = geometry;
    }
    this.pushHistory();
  }

  removeDuplicateFaces() {
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      const keep = uniqueFaceIndices(data.positions);
      mesh.geometry = geometryFromData(extractFaces(data.positions, keep, data.uvs, data.normals));
    }
    this.pushHistory();
  }

  fillSmallHoles(maxEdges = 12) {
    let filled = 0;
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      const repaired = fillSmallHoles(data, Number(maxEdges));
      if (!repaired.filled) continue;
      mesh.geometry = geometryFromData(repaired);
      filled += repaired.filled;
    }
    if (!filled) throw new Error("Không tìm thấy lỗ nhỏ, phẳng và convex phù hợp.");
    this.pushHistory();
    return filled;
  }

  mergeDuplicateVertices() {
    for (const mesh of this.selectedMeshes()) {
      // mergeVertices compares every attribute, including UV. UV seams remain separate.
      mesh.geometry = mergeVertices(mesh.geometry.clone());
    }
    this.pushHistory();
  }

  smoothSelected(taubin = false) {
    for (const mesh of this.selectedMeshes()) {
      const data = triangleData(mesh.geometry);
      data.positions = smoothTriangles(data.positions, { iterations: 1, strength: 0.35, taubin });
      data.normals = null;
      mesh.geometry = geometryFromData(data);
    }
    this.pushHistory();
  }

  simplifySelected(percent) {
    const ratio = Number(percent) / 100;
    if (!Number.isFinite(ratio) || ratio <= 0 || ratio > 0.7) throw new Error("Reduction phải từ 1% đến 70%.");
    for (const mesh of this.selectedMeshes()) {
      const faces = mesh.geometry.index ? mesh.geometry.index.count / 3 : mesh.geometry.getAttribute("position").count / 3;
      if (faces > 20000) throw new Error("Simplify trên trình duyệt giới hạn 20.000 faces mỗi mesh để tránh treo UI.");
      const merged = mergeVertices(mesh.geometry.clone());
      const count = Math.floor(merged.getAttribute("position").count * ratio);
      merged.dispose();
      mesh.geometry = new SimplifyModifier().modify(mesh.geometry, count);
      mesh.geometry.computeBoundingSphere();
    }
    this.pushHistory();
  }

  fitView(target = this.model) {
    if (!target) return;
    const bounds = new THREE.Box3().setFromObject(target);
    const center = bounds.getCenter(new THREE.Vector3());
    const largest = Math.max(...bounds.getSize(new THREE.Vector3()).toArray(), 0.02);
    const distance = largest * 2.7;
    this.camera.position.copy(center).add(new THREE.Vector3(distance, distance * 0.7, distance));
    this.camera.near = Math.max(0.0001, largest / 1000);
    this.camera.far = Math.max(100, largest * 100);
    this.camera.updateProjectionMatrix();
    this.orbit.target.copy(center);
    this.orbit.minDistance = largest * 0.25;
    this.orbit.maxDistance = largest * 30;
    this.orbit.update();
  }

  setAutoRotate(enabled) {
    this.autoRotate = enabled;
    this.orbit.autoRotate = enabled;
  }

  setMode(mode) {
    if (!["translate", "rotate", "scale"].includes(mode)) return;
    this.mode = mode;
    this.gizmo.setMode(mode);
    this.onChange();
  }

  getDimensionsMm() {
    if (!this.model) return null;
    this.baseSize = this.getLocalSize();
    this.model.userData.baseSize = this.baseSize;
    return dimensionsMm(this.baseSize, this.model.scale.toArray());
  }

  getLocalSize() {
    if (!this.model) return null;
    this.model.updateWorldMatrix(true, true);
    const inverse = this.model.matrixWorld.clone().invert();
    const bounds = new THREE.Box3();
    this.model.traverse((mesh) => {
      if (!mesh.isMesh) return;
      if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
      if (mesh.geometry.boundingBox?.isEmpty()) return;
      const transform = inverse.clone().multiply(mesh.matrixWorld);
      bounds.union(mesh.geometry.boundingBox.clone().applyMatrix4(transform));
    });
    return bounds.isEmpty() ? [0, 0, 0] : bounds.getSize(new THREE.Vector3()).toArray();
  }

  setDimension(axis, targetMm, locked) {
    if (!this.model) return;
    const oldHeight = this.getDimensionsMm()[1] / 1000;
    const wasOnGround = Math.abs(this.model.position.y - oldHeight / 2) < 0.00001;
    const next = scaleForDimension(this.baseSize, this.model.scale.toArray(), axis, targetMm, locked);
    this.model.scale.fromArray(next);
    if (wasOnGround) this.model.position.y = this.getDimensionsMm()[1] / 2000;
    this.pushHistory();
  }

  captureTransform() {
    const records = this.getObjects().map((object) => {
      const meshes = [];
      object.traverse((mesh) => { if (mesh.isMesh) meshes.push({ mesh, geometry: mesh.geometry, material: mesh.material }); });
      return { object, parent: object.parent?.userData.workbenchId || null,
        position: object.position.toArray(), quaternion: object.quaternion.toArray(), scale: object.scale.toArray(),
        visible: object.visible, locked: Boolean(object.userData.locked), name: object.name, meshes };
    });
    const signature = records.map((record) => [record.object.userData.workbenchId, record.parent,
      record.position, record.quaternion, record.scale, record.visible, record.locked, record.name,
      record.meshes.map((item) => [item.mesh.uuid, item.geometry.uuid, Array.isArray(item.material) ? item.material.map((m) => m.uuid) : item.material.uuid])]);
    return { records, selectedIds: [...this.selectedIds], signature: JSON.stringify(signature) };
  }

  applyTransform(state) {
    const current = new Set(this.getObjects());
    for (const record of state.records) current.add(record.object);
    for (const object of current) object.parent?.remove(object);
    const byId = new Map(state.records.map((record) => [record.object.userData.workbenchId, record.object]));
    for (const record of state.records) {
      const parent = byId.get(record.parent) || this.root;
      parent.add(record.object);
      record.object.position.fromArray(record.position);
      record.object.quaternion.fromArray(record.quaternion);
      record.object.scale.fromArray(record.scale);
      record.object.visible = record.visible;
      record.object.userData.locked = record.locked;
      record.object.name = record.name;
      for (const item of record.meshes) { item.mesh.geometry = item.geometry; item.mesh.material = item.material; }
    }
    this.selectedIds = new Set(state.selectedIds.filter((id) => byId.has(id)));
    const selected = [...this.selectedIds][0];
    this.model = selected ? byId.get(selected) : null;
    this.baseSize = this.model?.userData.baseSize || null;
    if (this.model && !this.model.userData.locked) this.gizmo.attach(this.model); else this.gizmo.detach();
    this.selectionBox.visible = Boolean(this.model);
    if (this.model) this.selectionBox.setFromObject(this.model);
    this.root.updateMatrixWorld(true);
    this.onChange();
  }

  pushHistory() {
    const state = this.captureTransform();
    if (state.signature === this.history[this.historyIndex]?.signature) return;
    const discardedStates = this.history.slice(this.historyIndex + 1);
    this.history = this.history.slice(0, this.historyIndex + 1);
    this.history.push(state);
    if (this.history.length > 30) discardedStates.push(this.history.shift());
    this.historyIndex = this.history.length - 1;
    if (discardedStates.length) disposeUnused(resourcesFrom(discardedStates), resourcesFrom(this.history, this.root));
    this.onChange();
  }

  mergeLastHistoryStep() {
    if (this.historyIndex < 2) return;
    const [intermediate] = this.history.splice(this.historyIndex - 1, 1);
    this.historyIndex -= 1;
    disposeUnused(resourcesFrom([intermediate]), resourcesFrom(this.history, this.root));
    this.onChange();
  }

  canUndo() {
    return this.historyIndex > 0;
  }

  canRedo() {
    return this.historyIndex >= 0 && this.historyIndex < this.history.length - 1;
  }

  undo() {
    if (!this.canUndo()) return;
    this.historyIndex -= 1;
    this.applyTransform(this.history[this.historyIndex]);
  }

  redo() {
    if (!this.canRedo()) return;
    this.historyIndex += 1;
    this.applyTransform(this.history[this.historyIndex]);
  }

  getProjectState() {
    if (!this.model) return null;
    return { position: this.model.position.toArray(), quaternion: this.model.quaternion.toArray(), scale: this.model.scale.toArray() };
  }

  restoreProjectState(state) {
    if (!this.model || !state?.position) return;
    this.model.position.fromArray(state.position);
    this.model.quaternion.fromArray(state.quaternion);
    this.model.scale.fromArray(state.scale);
    this.pushHistory();
  }

  async exportGlb() {
    if (!this.hasModel()) return;
    const blob = await this.sceneGlb();
    downloadBlob(blob, `${this.name}_edited.glb`);
    return blob;
  }

  async sceneGlb(selectedOnly = false) {
    if (!this.hasModel()) throw new Error("Scene chưa có object.");
    if (selectedOnly && !this.model) throw new Error("Hãy chọn object để xuất.");
    const exportScene = new THREE.Scene();
    const source = selectedOnly ? this.model : this.root;
    const clone = source.clone(true);
    const sourceMeshes = [], cloneMeshes = [];
    source.traverse((object) => { if (object.isMesh) sourceMeshes.push(object); });
    clone.traverse((object) => { if (object.isMesh) cloneMeshes.push(object); });
    cloneMeshes.forEach((mesh, index) => { mesh.material = this.originalMaterials.get(sourceMeshes[index]) || this.previewMaterials.get(sourceMeshes[index]) || sourceMeshes[index].material; });
    exportScene.add(clone);
    const data = await new GLTFExporter().parseAsync(exportScene, { binary: true });
    return new Blob([data], { type: "model/gltf-binary" });
  }

  async loadSceneGlb(blob) {
    const gltf = await this.loader.parseAsync(await blob.arrayBuffer(), "");
    this.removeCurrent();
    const sceneRoot = gltf.scene.getObjectByName("Workbench_Scene") || gltf.scene.getObjectByName("Workbench Scene") || gltf.scene;
    for (const object of [...sceneRoot.children]) {
      sceneRoot.remove(object);
      if (!object.userData.workbenchId) object.userData.workbenchId = crypto.randomUUID();
      if (!object.userData.baseSize) object.userData.baseSize = new THREE.Box3().setFromObject(object).getSize(new THREE.Vector3()).toArray();
      this.root.add(object);
    }
    const first = this.getObjects()[0];
    if (first) { this.select(first.userData.workbenchId); this.fitView(); this.pushHistory(); }
    this.onChange();
  }

  exportStl() {
    if (!this.hasModel()) return;
    const exportRoot = new THREE.Group();
    exportRoot.add(this.root.clone(true));
    exportRoot.rotation.x = Math.PI / 2;
    exportRoot.scale.setScalar(1000);
    exportRoot.updateMatrixWorld(true);
    const data = new STLExporter().parse(exportRoot, { binary: true });
    const blob = new Blob([data], { type: "model/stl" });
    downloadBlob(blob, `${this.name}_edited_mm.stl`);
    return blob;
  }

  exportObj() {
    if (!this.hasModel()) return;
    const data = new OBJExporter().parse(this.root);
    const blob = new Blob([data], { type: "text/plain" });
    downloadBlob(blob, `${this.name}_edited.obj`);
    return blob;
  }

  async screenshot() {
    this.renderer.render(this.scene, this.camera);
    const blob = await new Promise((resolve) => this.renderer.domElement.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("Không tạo được ảnh viewport.");
    return blob;
  }
}
