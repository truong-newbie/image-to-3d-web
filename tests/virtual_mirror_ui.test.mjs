import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_HAIR_PRESETS,
  captureVideoFrameToBlob,
  computeCoverCropRect,
  formatCountdownText,
  isCameraSupported,
} from "../web_app/frontend/camera_capture.mjs";

test("computeCoverCropRect center-crops widescreen and portrait streams to 3:4", () => {
  const landscape = computeCoverCropRect(1920, 1080, 0.75);
  assert.deepEqual(landscape, { sx: 555, sy: 0, sw: 810, sh: 1080 });

  const portrait = computeCoverCropRect(720, 1280, 0.75);
  assert.deepEqual(portrait, { sx: 0, sy: 160, sw: 720, sh: 960 });
});

test("formatCountdownText and isCameraSupported behave predictably", () => {
  assert.equal(formatCountdownText(3), "Giữ nguyên dáng đứng: 3s");
  assert.equal(formatCountdownText(0), "Đang chụp ảnh...");
  assert.equal(isCameraSupported({ mediaDevices: { getUserMedia: () => {} } }), true);
  assert.equal(isCameraSupported({}), false);
});

test("DEFAULT_HAIR_PRESETS keeps 'keep' first and declares 6 entries", () => {
  assert.equal(DEFAULT_HAIR_PRESETS[0].id, "keep");
  assert.equal(DEFAULT_HAIR_PRESETS.length, 6);
});

test("captureVideoFrameToBlob rejects when video dimensions are not ready", async () => {
  await assert.rejects(
    () => captureVideoFrameToBlob({ videoWidth: 0, videoHeight: 0 }, {}),
    /Camera chưa sẵn sàng/,
  );
});
