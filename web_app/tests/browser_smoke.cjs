/* Run with a local static server; playwright-core is a test-only dependency. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { chromium } = require(process.argv[2] || "playwright-core");

const chrome = process.argv[3] || undefined;
const base = process.argv[4] || "http://127.0.0.1:5500/";

(async () => {
  const browser = await chromium.launch({ executablePath: chrome, headless: true });
  try {
    const page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1600, height: 1000 } });
    const errors = [];
    page.on("pageerror", (error) => errors.push(String(error)));
    let posted = 0;
    let firstKey = null;
    let retryKey = null;
    const polls = new Map();
    await page.route("http://mock.test/**", async (route) => {
      const url = new URL(route.request().url());
      const headers = { "access-control-allow-origin": "*", "content-type": "application/json" };
      const reply = (status, data) => route.fulfill({ status, headers, body: JSON.stringify(data) });
      if (url.pathname === "/health") return reply(200, { status: "ok", model_loaded: true, gpu: "mock", queue_capacity: 8, session_id: "mock-session" });
      if (url.pathname === "/jobs" && route.request().method() === "POST") {
        const body = route.request().postData() || "";
        const key = body.match(/name="client_request_id"\r\n\r\n([^\r]+)/)?.[1];
        if (posted++ === 0) { firstKey = key; return reply(429, { detail: "Queue full" }); }
        if (posted === 2) return reply(400, { detail: "Invalid upload" });
        if (key === firstKey) retryKey = key;
        const id = `job${posted}`;
        polls.set(id, 0);
        return reply(200, { job_id: id, status: "queued" });
      }
      const match = url.pathname.match(/^\/jobs\/(job\d+)$/);
      if (match) {
        const count = (polls.get(match[1]) || 0) + 1;
        polls.set(match[1], count);
        return reply(200, { job_id: match[1], status: count > 1 ? "done" : "processing",
          step: count > 1 ? "Hoàn tất" : "Đang sinh", vertices: 8, faces: 12,
          finished_at: Date.now() / 1000, downloads: { glb: `/jobs/${match[1]}/download/glb` } });
      }
      return reply(404, { detail: "Not found" });
    });

    await page.goto(`${base}?api=http%3A%2F%2Fmock.test`, { waitUntil: "networkidle" });
    assert.equal(await page.locator('[data-workspace="studio"]').getAttribute("aria-current"), "page");
    await page.locator('[data-workspace="image"]').click();
    assert.equal(await page.locator("#maskEditorPanel").evaluate((element) => element.open), true);
    await page.locator('[data-workspace="generate"]').click();
    assert.equal(await page.locator("#inputPanel").isVisible(), true);
    const png = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 32;
      canvas.getContext("2d").fillRect(0, 0, 32, 32);
      return canvas.toDataURL("image/png").split(",")[1];
    });
    await page.locator("#imageInput").setInputFiles(Array.from({ length: 20 }, (_, i) => ({
      name: `image_${i}.png`, mimeType: "image/png", buffer: Buffer.from(png, "base64"),
    })));
    await page.locator('input[name="processMode"][value="batch"]').check();
    await page.locator("#addQueueBtn").click();
    await page.waitForFunction(() => document.querySelectorAll(".queue-row").length === 20);
    await page.locator('.queue-row [data-action="cancel"]').first().click();
    await page.waitForFunction(() => document.querySelectorAll(".status-cancelled").length === 1);
    await page.locator('.status-cancelled [data-action="retry"]').click();
    await page.waitForFunction(() => document.querySelectorAll(".status-pending").length === 20);
    await page.locator("#primitivePanel").evaluate((element) => { element.open = true; });
    await page.locator("#addPrimitiveBtn").click();
    await page.locator('[data-workspace="studio"]').click();
    assert.equal(await page.locator("#inputPanel").isVisible(), false);
    await page.locator("#queueStartBtn").click();
    await page.waitForFunction(() => document.querySelectorAll(".status-failed").length > 0, null, { timeout: 15000 });
    await page.locator('.status-failed [data-action="retry"]').first().click();
    await page.waitForFunction(() => document.querySelectorAll(".status-completed").length > 0, null, { timeout: 20000 });
    assert.equal(await page.locator("#objectList .object-row").count(), 1, "queue must not replace Studio object");
    for (let attempt = 0; attempt < 12 && !retryKey; attempt += 1) await page.waitForTimeout(1000);
    assert.equal(firstKey, retryKey, "429 retry must reuse idempotency key");
    await page.reload({ waitUntil: "networkidle" });
    assert.equal(await page.locator(".queue-row").count(), 20, "IndexedDB must restore all jobs");

    const studio = await browser.newPage({ acceptDownloads: true, viewport: { width: 1600, height: 1000 } });
    studio.on("pageerror", (error) => errors.push(String(error)));
    await studio.goto(base, { waitUntil: "networkidle" });
    await studio.locator("#primitivePanel").evaluate((element) => { element.open = true; });
    for (let i = 0; i < 5; i += 1) await studio.locator("#addPrimitiveBtn").click();
    assert.equal(await studio.locator("#objectList .object-row").count(), 5);
    await studio.locator("#referenceInput").setInputFiles({ name: "reference.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") });
    assert.equal(await studio.locator("#referencePreview").isVisible(), true);
    assert.equal(await studio.locator("#referenceOverlay").isVisible(), false, "reference must not cover viewport by default");
    await studio.locator("#referenceOverlayToggle").evaluate((element) => { element.closest("details").open = true; });
    await studio.locator("#referenceOverlayToggle").check();
    assert.equal(await studio.locator("#referenceOverlay").isVisible(), true);
    await studio.locator("#referenceOverlayToggle").uncheck();
    await studio.locator('[data-workspace="doctor"]').click();
    assert.equal(await studio.locator("#meshDoctorPanel").evaluate((element) => element.open), true);
    await studio.locator("#meshSelectionMode").evaluate((element) => { element.closest("details").open = true; });
    const viewport = await studio.locator("#studioCanvas canvas").boundingBox();
    const point = { x: viewport.width * 0.4, y: viewport.height * 0.4 };
    await studio.locator("#meshSelectionMode").selectOption("vertex");
    await studio.locator("#studioCanvas canvas").click({ position: point });
    assert.match(await studio.locator("#meshSelectionInfo").textContent(), /Vertex/);
    await studio.locator("#meshSelectionMode").selectOption("edge");
    await studio.locator("#studioCanvas canvas").click({ position: point });
    assert.match(await studio.locator("#meshSelectionInfo").textContent(), /Edge/);
    await studio.locator("#meshSelectionMode").selectOption("object");
    await studio.locator("#cutApplyBtn").evaluate((element) => { element.closest("details").open = true; });
    await studio.locator("#cutCap").check();
    await studio.locator("#cutApplyBtn").click();
    await studio.locator("#meshInspectBtn").evaluate((element) => { element.closest("details").open = true; });
    await studio.locator("#meshInspectBtn").click();
    assert.match(await studio.locator("#meshReport").textContent(), /Watertight: true/);
    await studio.locator("#undoBtn").click();
    await studio.locator("#meshInspectBtn").click();
    assert.match(await studio.locator("#meshReport").textContent(), /12 faces/);
    await studio.locator("#meshNormalsBtn").click();
    assert.equal(await studio.locator("#objectList .object-row").count(), 6, "repair must preserve original by default");
    await studio.locator("#undoBtn").click();
    assert.equal(await studio.locator("#objectList .object-row").count(), 5);
    await studio.locator("#meshTargetFaces").fill("8");
    await studio.locator("#meshSimplifyBtn").click();
    assert.equal(await studio.locator("#objectList .object-row").count(), 6);
    assert.match(await studio.locator("#meshComparison").textContent(), /Original 12 faces → Optimized/);
    await studio.locator("#undoBtn").click();
    assert.equal(await studio.locator("#objectList .object-row").count(), 5, "simplify copy should undo in one step");
    await studio.locator("#textureApplyBtn").evaluate((element) => { element.closest("details").open = true; });
    const texturePng = await studio.evaluate(() => {
      const canvas = document.createElement("canvas"); canvas.width = 1024; canvas.height = 512;
      const context = canvas.getContext("2d"); context.fillStyle = "#be8c55"; context.fillRect(0, 0, 1024, 512);
      return canvas.toDataURL("image/png").split(",")[1];
    });
    await studio.locator("#textureInput").setInputFiles({ name: "texture.png", mimeType: "image/png", buffer: Buffer.from(texturePng, "base64") });
    await studio.locator("#textureFace").selectOption("planar-z");
    await studio.locator("#materialTextureSize").selectOption("512");
    await studio.locator("#textureApplyBtn").click();
    await studio.locator("#meshInspectBtn").click();
    assert.match(await studio.locator("#meshReport").textContent(), /UV: true; Texture: true/);
    await studio.locator("#fileMenu").evaluate((element) => { element.open = true; });
    const [glb] = await Promise.all([studio.waitForEvent("download"), studio.locator("#exportSceneBtn").click()]);
    const glbBytes = fs.readFileSync(await glb.path());
    assert.equal(glbBytes.subarray(0, 4).toString(), "glTF");
    assert.match(glbBytes.toString("utf8", 20, 20 + glbBytes.readUInt32LE(12)), /"images"/);
    const [stl] = await Promise.all([studio.waitForEvent("download"), studio.locator("#exportStlBtn").click()]);
    const stlBytes = fs.readFileSync(await stl.path());
    assert.equal(stlBytes.length, 84 + 50 * stlBytes.readUInt32LE(80));
    await studio.locator("#fileMenu").evaluate((element) => { element.open = true; });
    const [zip] = await Promise.all([studio.waitForEvent("download"), studio.locator("#saveProjectBtn").click()]);
    await studio.locator("#openProjectInput").setInputFiles(await zip.path());
    await studio.waitForTimeout(500);
    assert.equal(await studio.locator("#objectList .object-row").count(), 5, "project must restore scene hierarchy");
    const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
    mobile.on("pageerror", (error) => errors.push(String(error)));
    await mobile.goto(base, { waitUntil: "networkidle" });
    assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await mobile.locator("#primitivePanel").evaluate((element) => { element.open = true; });
    await mobile.locator("#addPrimitiveBtn").click();
    await mobile.locator("#sceneObjectsPanel summary").click();
    assert.equal(await mobile.locator("#objectList").isVisible(), true, "mobile must keep scene list accessible");
    await mobile.close();
    assert.deepEqual(errors, []);
    console.log("Browser smoke OK: 20 jobs, layout/navigation, reference, mobile, Studio 5 objects, cut/undo, texture, project ZIP");
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
