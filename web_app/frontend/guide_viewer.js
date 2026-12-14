import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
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
    this.renderer.toneMappingExposure = 1.15;
    this.host.replaceChildren(this.renderer.domElement);

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x71809a, 2.1));
    const key = new THREE.DirectionalLight(0xffffff, 2.6);
    key.position.set(3, 5, 4);
    this.scene.add(key);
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
          if (object.isMesh || object.isSkinnedMesh) this.meshNames.push(object.name);
        });
        const bounds = new THREE.Box3().setFromObject(gltf.scene);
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
      this.mixer?.update(delta);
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
