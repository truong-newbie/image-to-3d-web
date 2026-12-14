import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import {
  CLIPS,
  OUTFITS,
  nextClipAfter,
  validateClips,
  visibilityFor,
} from "./guide_state.mjs";

class GuideViewer {
  constructor(section) {
    this.section = section;
    this.host = section.querySelector("#guideCanvasWrap");
    this.status = section.querySelector("#guideStatus");
    this.meshNames = [];
    this.actions = new Map();
    this.currentClip = null;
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
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0.9, 0);
    this.controls.enableDamping = true;

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.host);
    this.visibilityObserver = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        this.load();
        this.start();
      } else {
        this.stop();
      }
    }, { threshold: 0.05 });
    this.visibilityObserver.observe(section);

    section.querySelectorAll('input[name="guideOutfit"]').forEach((input) => {
      input.addEventListener("change", () => this.setOutfit(input.value));
    });
    section.querySelectorAll("[data-clip]").forEach((button) => {
      button.addEventListener("click", () => this.playClip(button.dataset.clip));
    });
    this.resize();
  }

  setStatus(message) {
    this.status.textContent = message;
  }

  load() {
    if (this.loadStarted) return;
    this.loadStarted = true;
    this.setStatus("Đang tải nhân vật…");
    const draco = new DRACOLoader();
    draco.setDecoderPath("https://cdn.jsdelivr.net/npm/three@0.180.0/examples/jsm/libs/draco/gltf/");
    const loader = new GLTFLoader();
    loader.setDRACOLoader(draco);
    loader.load(
      "./assets/guide/guide.glb",
      (gltf) => {
        this.scene.add(gltf.scene);
        this.meshNames = [];
        gltf.scene.traverse((object) => {
          if (object.isMesh || object.isSkinnedMesh) {
            this.meshNames.push(object.name);
            object.castShadow = true;
            object.receiveShadow = true;
            if (object.name === "Eyes") this.eyesMesh = object;
          }
          if (object.isBone && object.name === "head") this.headBone = object;
        });
        const bounds = new THREE.Box3().setFromObject(gltf.scene);
        const floor = new THREE.Mesh(
          new THREE.CircleGeometry(1.4, 48),
          new THREE.ShadowMaterial({ opacity: 0.22 }),
        );
        floor.rotation.x = -Math.PI / 2;
        floor.position.y = bounds.min.y;
        floor.receiveShadow = true;
        this.scene.add(floor);
        const size = bounds.getSize(new THREE.Vector3());
        const center = bounds.getCenter(new THREE.Vector3());
        this.controls.target.copy(center);
        const distance = Math.max(size.y, size.x, size.z) * 1.9;
        this.camera.position.set(center.x, center.y + size.y * 0.12, center.z + distance);
        this.camera.near = Math.max(0.01, distance / 100);
        this.camera.far = distance * 20;
        this.camera.updateProjectionMatrix();
        this.controls.update();

        this.mixer = new THREE.AnimationMixer(gltf.scene);
        this.mixer.addEventListener("finished", (event) => {
          const finishedClip = event.action.getClip().name;
          if (this.currentClip === finishedClip && finishedClip !== "idle") {
            this.playClip(nextClipAfter(finishedClip));
          }
        });
        const clipsByName = new Map(gltf.animations.map((clip) => [clip.name, clip]));
        for (const clipName of CLIPS) {
          const clip = clipsByName.get(clipName);
          if (clip) this.actions.set(clipName, this.mixer.clipAction(clip));
        }
        const missing = validateClips([...clipsByName.keys()]);
        for (const button of this.section.querySelectorAll("[data-clip]")) {
          button.disabled = missing.includes(button.dataset.clip);
        }
        this.section.querySelectorAll("input[name='guideOutfit']").forEach((input) => {
          input.disabled = !this.meshNames.includes(OUTFITS[input.value]);
        });
        if (missing.length) this.setStatus(`Thiếu animation: ${missing.join(", ")}.`);
        else this.setStatus("");
        this.setOutfit(this.section.querySelector('input[name="guideOutfit"]:checked')?.value ?? "aodai");
        this.loaded = true;
        if (this.actions.has("idle")) this.playClip("idle");
        draco.dispose();
      },
      undefined,
      () => {
        draco.dispose();
        this.setStatus("Không tải được guide.glb. Hãy chạy web server và kiểm tra assets/guide.");
      },
    );
  }

  setOutfit(key) {
    if (!this.meshNames.length) return;
    const visibility = visibilityFor(key, this.meshNames);
    this.scene.traverse((object) => {
      if (Object.hasOwn(visibility, object.name)) object.visible = visibility[object.name];
    });
  }

  playClip(name) {
    if (!this.loaded || !this.actions.has(name)) return;
    const previous = this.currentClip && this.actions.get(this.currentClip);
    const next = this.actions.get(name);
    if (previous && previous !== next) previous.fadeOut(0.3);
    next.reset();
    next.setLoop(name === "idle" ? THREE.LoopRepeat : THREE.LoopOnce, name === "idle" ? Infinity : 1);
    next.clampWhenFinished = name !== "idle";
    next.fadeIn(0.3).play();
    this.currentClip = name;
    this.section.querySelectorAll("[data-clip]").forEach((button) => {
      button.classList.toggle("active", button.dataset.clip === name);
    });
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
      if (this.eyesMesh) {
        const blinkWindow = this.elapsedTime - this.nextBlinkAt;
        if (blinkWindow >= 0 && blinkWindow < 0.14) {
          this.eyesMesh.scale.y = 0.15;
        } else {
          this.eyesMesh.scale.y = 1.0;
          if (blinkWindow >= 0.14) this.nextBlinkAt = this.elapsedTime + 3.0 + Math.random() * 2.5;
        }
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
