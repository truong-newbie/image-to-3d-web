import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import {
  CHARACTERS,
  CLIP_CATALOG,
  CLIP_GROUPS,
  OUTFITS,
  advancePlaylist,
  appendPlaylistClip,
  clampTextureRepeat,
  computeCropRect,
  nextClipAfter,
  presetOutfitTexturesFor,
  removePlaylistAt,
  validateClips,
  visibilityFor,
} from "./guide_state.mjs";

const DRACO_PATH = "https://cdn.jsdelivr.net/npm/three@0.180.0/examples/jsm/libs/draco/gltf/";

class GuideViewer {
  constructor(section) {
    this.section = section;
    this.host = section.querySelector("#guideCanvasWrap");
    this.status = section.querySelector("#guideStatus");
    this.clipGroupsHost = section.querySelector("#guideClipGroups");
    this.playlistSelect = section.querySelector("#guidePlaylistSelect");
    this.playlistItemsHost = section.querySelector("#guidePlaylistItems");
    this.textureInput = section.querySelector("#guideTextureInput");
    this.textureCrop = section.querySelector("#guideTextureCrop");
    this.textureRepeat = section.querySelector("#guideTextureRepeat");
    this.textureRepeatVal = section.querySelector("#guideTextureRepeatVal");
    this.textureTint = section.querySelector("#guideTextureTint");
    this.glbInput = section.querySelector("#guideGlbInput");
    this.resetModelBtn = section.querySelector("#guideResetModelBtn");

    this.meshNames = [];
    this.actions = new Map();
    this.originalMaterials = new Map();
    this.presetTextures = [];
    this.activeGender = "female";
    this.blinkTarget = null;
    this.customTexture = null;
    this.customTextureImage = null;
    this.modelRoot = null;
    this.floorMesh = null;
    this.isExternalModel = false;
    this.currentClip = null;
    this.playlist = [];
    this.playlistIndex = -1;
    this.loaded = false;
    this.running = false;
    this.loadStarted = false;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xf3f6fb);
    this.camera = new THREE.PerspectiveCamera(35, 1, 0.01, 100);
    this.camera.position.set(0, 1.35, 3.2);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.host.replaceChildren(this.renderer.domElement);

    this.pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = this.pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x71809a, 1.1));
    const key = new THREE.DirectionalLight(0xfff8ee, 2.2);
    key.position.set(2.5, 4.5, 3.5);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.bias = -0.0005;
    this.scene.add(key);
    const rim = new THREE.DirectionalLight(0xdbeafe, 0.9);
    rim.position.set(-2.5, 2.5, -3.0);
    this.scene.add(rim);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0.9, 0);
    this.controls.enableDamping = true;

    this.pointerOffset = { x: 0, y: 0 };
    this.host.addEventListener("pointermove", (event) => {
      const rect = this.host.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      this.pointerOffset.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      this.pointerOffset.y = ((event.clientY - rect.top) / rect.height) * 2 - 1;
    });
    this.host.addEventListener("pointerleave", () => {
      this.pointerOffset = { x: 0, y: 0 };
    });
    this.headBone = null;
    this.eyesMesh = null;
    this.nextBlinkAt = 3.2;
    this.elapsedTime = 0;

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.host);
    this.visibilityObserver = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        this.loadDefault();
        this.start();
      } else {
        this.stop();
      }
    }, { threshold: 0.05 });
    this.visibilityObserver.observe(section);

    this._bindControls();
    this.resize();
  }

  _bindControls() {
    this.section.querySelectorAll('input[name="guideCharacter"]').forEach((input) => {
      input.addEventListener("change", () => {
        this.loadCharacter(input.value);
      });
    });

    this.section.querySelectorAll('input[name="guideOutfit"]').forEach((input) => {
      input.addEventListener("change", () => {
        this.setOutfit(input.value);
        if (this.customTextureImage) this._applyTextureImage(this.customTextureImage);
      });
    });

    this.textureInput?.addEventListener("change", async (event) => {
      const file = event.target.files?.[0];
      if (!file) return;
      const url = URL.createObjectURL(file);
      try {
        const img = new Image();
        img.src = url;
        await img.decode();
        this.customTextureImage = img;
        this._applyTextureImage(img);
        this.setStatus(`Đã áp ảnh vải "${file.name}" lên ${this._activeOutfitKey() === "vest" ? "Vest" : "Áo dài"}.`);
      } catch {
        this.setStatus("Không đọc được file ảnh vải.");
      } finally {
        URL.revokeObjectURL(url);
      }
    });

    this.textureCrop?.addEventListener("change", () => {
      if (this.customTextureImage) this._applyTextureImage(this.customTextureImage);
    });
    this.textureRepeat?.addEventListener("input", () => {
      const val = clampTextureRepeat(this.textureRepeat.value);
      if (this.textureRepeatVal) this.textureRepeatVal.textContent = String(val);
      if (this.customTexture) {
        this.customTexture.repeat.set(val, val);
        this.customTexture.needsUpdate = true;
      }
    });
    this.textureTint?.addEventListener("input", () => {
      if (this.customTextureImage) this._applyTextureImage(this.customTextureImage);
    });
    this.section.querySelector("#guideTextureResetBtn")?.addEventListener("click", () => {
      this._resetFabricTexture();
    });

    this.section.querySelector("#guidePlaylistAddBtn")?.addEventListener("click", () => {
      const clipKey = this.playlistSelect?.value;
      const available = [...this.actions.keys()];
      this.playlist = appendPlaylistClip(this.playlist, clipKey, available);
      this._renderPlaylist();
    });
    this.section.querySelector("#guidePlaylistPlayBtn")?.addEventListener("click", () => {
      if (!this.playlist.length) {
        this.setStatus("Hãy thêm ít nhất 1 hành động vào chuỗi.");
        return;
      }
      this.playlistIndex = 0;
      this.playClip(this.playlist[0], { fromPlaylist: true });
    });
    this.section.querySelector("#guidePlaylistClearBtn")?.addEventListener("click", () => {
      this.playlist = [];
      this.playlistIndex = -1;
      this._renderPlaylist();
    });

    this.glbInput?.addEventListener("change", async (event) => {
      const file = event.target.files?.[0];
      if (!file) return;
      try {
        const buffer = await file.arrayBuffer();
        this._parseGlbBuffer(buffer, file.name);
      } catch {
        this.setStatus("Không đọc được file GLB từ máy.");
      }
    });
    this.resetModelBtn?.addEventListener("click", () => {
      this.loadStarted = false;
      this.loadDefault();
    });
  }

  _activeOutfitKey() {
    return this.section.querySelector('input[name="guideOutfit"]:checked')?.value ?? "original";
  }

  _activeGenderKey() {
    return this.section.querySelector('input[name="guideCharacter"]:checked')?.value ?? "female";
  }

  _isVroidSplitModel() {
    return this.meshNames.includes("Outfit_top") || this.meshNames.includes("Outfit_bottom");
  }

  _activeGarmentMeshes() {
    const key = this._activeOutfitKey();
    const targetName = OUTFITS[key];
    const isVroid = this._isVroidSplitModel();
    const matches = [];
    this.modelRoot?.traverse((obj) => {
      if (!(obj.isMesh || obj.isSkinnedMesh)) return;
      if (this.isExternalModel && obj.visible) matches.push(obj);
      else if (isVroid && (obj.name === "Outfit_top" || obj.name === "Outfit_bottom")) matches.push(obj);
      else if (!isVroid && obj.name === targetName) matches.push(obj);
    });
    return matches;
  }

  _disposePresetTextures() {
    for (const tex of this.presetTextures) tex.dispose();
    this.presetTextures = [];
  }

  _cloneWithTexture(mesh, tex, tintColor = null) {
    if (!this.originalMaterials.has(mesh.uuid)) {
      this.originalMaterials.set(mesh.uuid, mesh.material);
    }
    const baseMat = this.originalMaterials.get(mesh.uuid);
    const cloned = Array.isArray(baseMat) ? baseMat.map((m) => m.clone()) : baseMat.clone();
    for (const m of Array.isArray(cloned) ? cloned : [cloned]) {
      m.map = tex;
      if (tintColor && m.color) m.color.copy(tintColor);
      m.needsUpdate = true;
    }
    mesh.material = cloned;
  }

  _restoreOriginalOutfitMaterials() {
    this.modelRoot?.traverse((obj) => {
      if ((obj.isMesh || obj.isSkinnedMesh) && this.originalMaterials.has(obj.uuid)) {
        obj.material = this.originalMaterials.get(obj.uuid);
      }
    });
  }

  _applyPresetOutfit(outfitKey) {
    const isVroid = this.meshNames.includes("Body_core") && this.meshNames.includes("Hair");
    if (!isVroid) {
      this._disposePresetTextures();
      this._restoreOriginalOutfitMaterials();
      if (outfitKey === "original") return;
      const tintHex = outfitKey === "vest" ? "#2d4b7a" : "#9e2a3b";
      const tint = new THREE.Color(tintHex);
      this.modelRoot?.traverse((obj) => {
        if (!(obj.isMesh || obj.isSkinnedMesh) || obj.name !== "Outfit_top") return;
        if (!this.originalMaterials.has(obj.uuid)) this.originalMaterials.set(obj.uuid, obj.material);
        const baseMat = this.originalMaterials.get(obj.uuid);
        const cloned = Array.isArray(baseMat) ? baseMat.map((m) => m.clone()) : baseMat.clone();
        for (const m of Array.isArray(cloned) ? cloned : [cloned]) {
          if (m.color) m.color.copy(tint);
          m.needsUpdate = true;
        }
        obj.material = cloned;
      });
      return;
    }
    const paths = presetOutfitTexturesFor(this.activeGender, outfitKey);
    if (!paths) {
      this._disposePresetTextures();
      this._restoreOriginalOutfitMaterials();
      return;
    }
    const texLoader = new THREE.TextureLoader();
    const targets = [];
    this.modelRoot?.traverse((obj) => {
      if (!(obj.isMesh || obj.isSkinnedMesh)) return;
      if (obj.name === "Outfit_top") targets.push([obj, paths.top]);
      else if (obj.name === "Outfit_bottom") targets.push([obj, paths.bottom]);
    });
    if (!targets.length) return;
    this._disposePresetTextures();
    for (const [mesh, url] of targets) {
      texLoader.load(url, (tex) => {
        tex.flipY = false;
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.needsUpdate = true;
        this.presetTextures.push(tex);
        this._cloneWithTexture(mesh, tex);
      });
    }
  }

  _applyTextureImage(img) {
    const targets = this._activeGarmentMeshes();
    if (!targets.length) return;
    const crop = computeCropRect(img.naturalWidth || img.width, img.naturalHeight || img.height, Boolean(this.textureCrop?.checked));
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 512;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, crop.sx, crop.sy, crop.sw, crop.sh, 0, 0, 512, 512);

    this.customTexture?.dispose();
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    const rep = clampTextureRepeat(this.textureRepeat?.value ?? 2);
    tex.repeat.set(rep, rep);
    this.customTexture = tex;

    const tint = new THREE.Color(this.textureTint?.value || "#ffffff");
    for (const mesh of targets) {
      this._cloneWithTexture(mesh, tex, tint);
    }
  }

  _resetFabricTexture() {
    this.customTexture?.dispose();
    this.customTexture = null;
    this.customTextureImage = null;
    if (this.textureInput) this.textureInput.value = "";
    if (this.textureTint) this.textureTint.value = "#ffffff";
    this._restoreOriginalOutfitMaterials();
    if (this._isVroidSplitModel() && !this.isExternalModel) {
      this._applyPresetOutfit(this._activeOutfitKey());
    }
    this.setStatus("Đã đặt lại màu/vải mặc định.");
  }

  setStatus(message) {
    this.status.textContent = message;
  }

  loadDefault() {
    if (this.loadStarted) return;
    this.loadStarted = true;
    this.loadCharacter(this._activeGenderKey());
  }

  loadCharacter(gender = "female") {
    this.activeGender = gender === "male" ? "male" : "female";
    const spec = CHARACTERS[this.activeGender];
    this.setStatus(`Đang tải ${spec.label}…`);
    const draco = new DRACOLoader();
    draco.setDecoderPath(DRACO_PATH);
    const loader = new GLTFLoader();
    loader.setDRACOLoader(draco);
    const sep = spec.glb.includes("?") ? "&" : "?";
    loader.load(
      `${spec.glb}${sep}v=realistic1`,
      (gltf) => {
        this._installGltf(gltf, false, spec.glb);
        draco.dispose();
      },
      undefined,
      () => {
        loader.load(
          spec.fallbackGlb,
          (gltf) => {
            this._installGltf(gltf, false, spec.fallbackGlb);
            draco.dispose();
          },
          undefined,
          () => {
            draco.dispose();
            this.setStatus("Không tải được model 3D. Hãy kiểm tra web_app/frontend/assets/guide.");
          },
        );
      },
    );
  }

  _parseGlbBuffer(buffer, label) {
    this.setStatus(`Đang mở ${label}…`);
    const draco = new DRACOLoader();
    draco.setDecoderPath(DRACO_PATH);
    const loader = new GLTFLoader();
    loader.setDRACOLoader(draco);
    loader.parse(
      buffer,
      "",
      (gltf) => {
        this._installGltf(gltf, true, label);
        draco.dispose();
      },
      () => {
        draco.dispose();
        this.setStatus(`Không parse được ${label}. Kiểm tra file GLB hợp lệ.`);
      },
    );
  }

  _clearPreviousModel() {
    this.meshNames = [];
    this._resetFabricTexture();
    this._disposePresetTextures();
    this.originalMaterials.clear();
    if (this.modelRoot) this.scene.remove(this.modelRoot);
    if (this.floorMesh) this.scene.remove(this.floorMesh);
    this.actions.clear();
    this.currentClip = null;
    this.headBone = null;
    this.eyesMesh = null;
    this.blinkTarget = null;
    this.playlist = [];
    this.playlistIndex = -1;
  }

  _installGltf(gltf, external, label) {
    this._clearPreviousModel();
    this.isExternalModel = external;
    this.resetModelBtn?.classList.toggle("hidden", !external);
    this.modelRoot = gltf.scene;
    this.scene.add(gltf.scene);

    this.meshNames = [];
    gltf.scene.traverse((object) => {
      if (object.isMesh || object.isSkinnedMesh) {
        this.meshNames.push(object.name);
        object.castShadow = true;
        object.receiveShadow = true;
        if (object.name === "Eyes") this.eyesMesh = object;
        if (!this.blinkTarget && object.morphTargetDictionary && object.morphTargetInfluences) {
          const blinkKey = Object.keys(object.morphTargetDictionary).find((k) => /blink|eye_close/i.test(k));
          if (blinkKey) {
            this.blinkTarget = { mesh: object, index: object.morphTargetDictionary[blinkKey] };
          }
        }
      }
      if (object.isBone && object.name === "head") this.headBone = object;
    });

    const bounds = new THREE.Box3().setFromObject(gltf.scene);
    const size = bounds.getSize(new THREE.Vector3());
    const center = bounds.getCenter(new THREE.Vector3());
    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(Math.max(1.4, size.x * 1.4), 48),
      new THREE.ShadowMaterial({ opacity: 0.22 }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = bounds.min.y;
    floor.receiveShadow = true;
    this.floorMesh = floor;
    this.scene.add(floor);

    this.controls.target.copy(center);
    const distance = Math.max(size.y, size.x, size.z, 0.5) * 1.9;
    this.camera.position.set(center.x, center.y + size.y * 0.12, center.z + distance);
    this.camera.near = Math.max(0.01, distance / 100);
    this.camera.far = distance * 20;
    this.camera.updateProjectionMatrix();
    this.controls.update();

    this.mixer = new THREE.AnimationMixer(gltf.scene);
    this.mixer.addEventListener("finished", (event) => {
      const finishedClip = event.action.getClip().name;
      if (this.playlistIndex >= 0 && this.currentClip === finishedClip) {
        const step = advancePlaylist(this.playlist, this.playlistIndex);
        if (!step.done) {
          this.playlistIndex = step.nextIndex;
          this.playClip(step.nextClip, { fromPlaylist: true });
          return;
        }
        this.playlistIndex = -1;
        this._renderPlaylist();
      }
      if (this.currentClip === finishedClip && finishedClip !== "idle") {
        const fallback = this.actions.has("idle") ? nextClipAfter(finishedClip) : [...this.actions.keys()][0];
        if (fallback) this.playClip(fallback);
      }
    });

    const clipsByName = new Map(gltf.animations.map((clip) => [clip.name, clip]));
    for (const [clipName, clip] of clipsByName.entries()) {
      this.actions.set(clipName, this.mixer.clipAction(clip));
    }

    this._renderClipUI(clipsByName, external);
    this._renderPlaylist();

    const isVroid = this._isVroidSplitModel();
    const hasLegacyOutfits = this.meshNames.includes("Outfit_vest") && this.meshNames.includes("Outfit_aodai");
    this.section.querySelectorAll("input[name='guideOutfit']").forEach((input) => {
      input.disabled = isVroid ? false : !this.meshNames.includes(OUTFITS[input.value] || "Outfit_vest");
    });
    if (isVroid || hasLegacyOutfits) {
      this.setOutfit(this._activeOutfitKey());
    }

    if (!external) {
      const missing = validateClips([...clipsByName.keys()]);
      this.setStatus(missing.length ? `Thiếu animation: ${missing.join(", ")}.` : "");
    } else {
      this.setStatus(`Đã mở ${label} (${clipsByName.size} animation).`);
    }

    this.loaded = true;
    const firstClip = this.actions.has("idle") ? "idle" : [...this.actions.keys()][0];
    if (firstClip) this.playClip(firstClip);
  }

  _renderClipUI(clipsByName, external) {
    if (!this.clipGroupsHost) return;
    this.clipGroupsHost.innerHTML = "";
    const options = [];

    if (!external) {
      for (const groupName of CLIP_GROUPS) {
        const groupClips = CLIP_CATALOG.filter((item) => item.group === groupName && clipsByName.has(item.key));
        if (!groupClips.length) continue;
        const row = document.createElement("div");
        row.className = "guide-clip-group";
        const title = document.createElement("span");
        title.className = "guide-group-title";
        title.textContent = groupName;
        const btns = document.createElement("div");
        btns.className = "guide-actions";
        for (const item of groupClips) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-small btn-secondary";
          btn.dataset.clip = item.key;
          btn.textContent = item.label;
          btn.addEventListener("click", () => {
            this.playlistIndex = -1;
            this._renderPlaylist();
            this.playClip(item.key);
          });
          btns.appendChild(btn);
          options.push({ key: item.key, label: item.label });
        }
        row.append(title, btns);
        this.clipGroupsHost.appendChild(row);
      }
    } else {
      const row = document.createElement("div");
      row.className = "guide-clip-group";
      const btns = document.createElement("div");
      btns.className = "guide-actions";
      for (const clipName of clipsByName.keys()) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-small btn-secondary";
        btn.dataset.clip = clipName;
        btn.textContent = clipName;
        btn.addEventListener("click", () => {
          this.playlistIndex = -1;
          this._renderPlaylist();
          this.playClip(clipName);
        });
        btns.appendChild(btn);
        options.push({ key: clipName, label: clipName });
      }
      row.appendChild(btns);
      this.clipGroupsHost.appendChild(row);
    }

    if (this.playlistSelect) {
      this.playlistSelect.innerHTML = "";
      for (const opt of options) {
        const el = document.createElement("option");
        el.value = opt.key;
        el.textContent = opt.label;
        this.playlistSelect.appendChild(el);
      }
    }
  }

  _renderPlaylist() {
    if (!this.playlistItemsHost) return;
    this.playlistItemsHost.innerHTML = "";
    if (!this.playlist.length) {
      const hint = document.createElement("span");
      hint.className = "hint";
      hint.textContent = "Chưa có chuỗi hành động. Chọn clip ở trên rồi bấm + Thêm.";
      this.playlistItemsHost.appendChild(hint);
      return;
    }
    const labelMap = new Map(CLIP_CATALOG.map((c) => [c.key, c.label]));
    this.playlist.forEach((clipKey, index) => {
      const chip = document.createElement("span");
      chip.className = `guide-playlist-chip${index === this.playlistIndex ? " running" : ""}`;
      chip.textContent = `${index + 1}. ${labelMap.get(clipKey) ?? clipKey}`;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.textContent = "×";
      rm.title = "Xóa";
      rm.addEventListener("click", () => {
        this.playlist = removePlaylistAt(this.playlist, index);
        if (this.playlistIndex >= this.playlist.length) this.playlistIndex = -1;
        this._renderPlaylist();
      });
      chip.appendChild(rm);
      this.playlistItemsHost.appendChild(chip);
    });
  }

  setOutfit(key) {
    if (!this.meshNames.length || this.isExternalModel) return;
    const visibility = visibilityFor(key, this.meshNames);
    this.modelRoot?.traverse((object) => {
      if (Object.hasOwn(visibility, object.name)) object.visible = visibility[object.name];
    });
    if (this._isVroidSplitModel() && !this.customTextureImage) {
      this._applyPresetOutfit(key);
    }
  }

  playClip(name, { fromPlaylist = false } = {}) {
    if (!this.loaded || !this.actions.has(name)) return;
    const previous = this.currentClip && this.actions.get(this.currentClip);
    const next = this.actions.get(name);
    if (previous && previous !== next) previous.fadeOut(0.3);
    const shouldLoop = !fromPlaylist && (name === "idle" || name === "sit_idle");
    next.reset();
    next.setLoop(shouldLoop ? THREE.LoopRepeat : THREE.LoopOnce, shouldLoop ? Infinity : 1);
    next.clampWhenFinished = !shouldLoop;
    next.fadeIn(0.3).play();
    this.currentClip = name;
    this.section.querySelectorAll("[data-clip]").forEach((button) => {
      button.classList.toggle("active", button.dataset.clip === name);
    });
    if (fromPlaylist) this._renderPlaylist();
  }

  resize() {
    const width = Math.max(1, this.host.clientWidth);
    const height = Math.max(1, this.host.clientHeight);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.clock = new THREE.Clock();
    const render = () => {
      if (!this.running) return;
      requestAnimationFrame(render);
      const delta = Math.min(this.clock.getDelta(), 0.05);
      this.elapsedTime += delta;
      this.mixer?.update(delta);
      if (this.headBone) {
        this.headBone.rotation.y += THREE.MathUtils.clamp(this.pointerOffset.x * 0.16, -0.2, 0.2);
        this.headBone.rotation.x += THREE.MathUtils.clamp(this.pointerOffset.y * 0.08, -0.1, 0.1);
      }
      if (this.blinkTarget || this.eyesMesh) {
        const blinkWindow = this.elapsedTime - this.nextBlinkAt;
        const blinking = blinkWindow >= 0 && blinkWindow < 0.14;
        if (this.blinkTarget) {
          this.blinkTarget.mesh.morphTargetInfluences[this.blinkTarget.index] = blinking ? 1.0 : 0.0;
        } else if (this.eyesMesh) {
          this.eyesMesh.scale.y = blinking ? 0.15 : 1.0;
        }
        if (blinkWindow >= 0.14) this.nextBlinkAt = this.elapsedTime + 3.0 + Math.random() * 2.5;
      }
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
    };
    render();
  }

  stop() {
    this.running = false;
  }
}

const section = document.querySelector("#guideSection");
if (section) new GuideViewer(section);
