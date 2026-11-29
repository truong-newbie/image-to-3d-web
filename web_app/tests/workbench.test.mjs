import test from "node:test";
import assert from "node:assert/strict";
import { mapBackendStatus, nextSubmittable, sanitizeFilename } from "../frontend/generation/queue_core.mjs";
import { createZip } from "../frontend/generation/zip.mjs";
import { readStoredZip } from "../frontend/generation/zip_reader.mjs";
import { inspectTriangles, clipTriangles, capConvexCut, uniqueFaceIndices, smoothTriangles, extractFaces, fillSmallHoles } from "../frontend/mesh_tools/mesh_math.mjs";
import { dimensionsMm } from "../frontend/studio_math.mjs";
import { adjustPixels } from "../frontend/image_adjustments.mjs";

const faces = [
  [[-1,-1,1],[1,-1,1],[1,1,1]], [[-1,-1,1],[1,1,1],[-1,1,1]],
  [[1,-1,-1],[-1,-1,-1],[-1,1,-1]], [[1,-1,-1],[-1,1,-1],[1,1,-1]],
  [[1,-1,1],[1,-1,-1],[1,1,-1]], [[1,-1,1],[1,1,-1],[1,1,1]],
  [[-1,-1,-1],[-1,-1,1],[-1,1,1]], [[-1,-1,-1],[-1,1,1],[-1,1,-1]],
  [[-1,1,1],[1,1,1],[1,1,-1]], [[-1,1,1],[1,1,-1],[-1,1,-1]],
  [[-1,-1,-1],[1,-1,-1],[1,-1,1]], [[-1,-1,-1],[1,-1,1],[-1,-1,1]],
];
const cube = new Float32Array(faces.flat(2));

test("queue routes 20 local jobs without fake progress", () => {
  const now = Date.now();
  const jobs = Array.from({ length: 20 }, (_, priority) => ({ status: "pending", priority, createdAt: now + priority }));
  assert.equal(nextSubmittable(jobs, 0), null);
  assert.equal(nextSubmittable(jobs, 8), jobs[0]);
  jobs[0].status = "queued";
  assert.equal(nextSubmittable(jobs, 8), jobs[1]);
  assert.equal(mapBackendStatus("post_processing"), "post_processing");
  assert.equal(mapBackendStatus("done"), "completed");
  assert.equal(sanitizeFilename("Tượng đá / 01"), "Tuong_a_01");
});

test("project ZIP round trips with Unicode names", async () => {
  const zip = await createZip([{ name: "manifest.json", data: new Blob(['{"version":1}']) },
    { name: "masks/tượng.png", data: new Uint8Array([1,2,3]) }]);
  const files = await readStoredZip(zip);
  assert.equal(await files.get("manifest.json").text(), '{"version":1}');
  assert.deepEqual([...new Uint8Array(await files.get("masks/tượng.png").arrayBuffer())], [1,2,3]);
});

test("mesh inspection finds disconnected and degenerate faces", () => {
  const report = inspectTriangles(cube);
  assert.equal(report.faces, 12);
  assert.equal(report.components.length, 1);
  assert.equal(report.boundaryEdges, 0);
  assert.equal(report.watertight, true);
  assert.ok(Math.abs(report.volume - 8) < 1e-6);
  const two = new Float32Array([...cube, ...cube.map((value, i) => i % 3 === 0 ? value + 5 : value)]);
  assert.equal(inspectTriangles(two).components.length, 2);
  assert.equal(uniqueFaceIndices(new Float32Array([...cube, ...cube.slice(0,9)])).length, 12);
  assert.equal(inspectTriangles(new Float32Array([...cube, ...Array(9).fill(0)])).degenerateFaces, 1);
});

test("plane cut changes real triangles and convex cap closes a cube", () => {
  const clipped = clipTriangles(cube, [1,0,0], 0, true);
  assert.ok(clipped.positions.length < cube.length * 2);
  for (let i = 0; i < clipped.positions.length; i += 3) assert.ok(clipped.positions[i] >= -1e-6);
  const capped = capConvexCut(clipped, [1,0,0], true);
  const report = inspectTriangles(capped.positions);
  assert.equal(report.boundaryEdges, 0);
  assert.ok(Math.abs(report.volume - 4) < 1e-6);
});

test("small planar hole can be filled without changing other faces", () => {
  const open = extractFaces(cube, [0,1,2,3,4,5,6,7,10,11]);
  assert.equal(inspectTriangles(open.positions).boundaryEdges, 4);
  const repaired = fillSmallHoles(open, 8);
  assert.equal(repaired.filled, 1);
  assert.equal(inspectTriangles(repaired.positions).boundaryEdges, 0);
});

test("smoothing keeps buffer shape and unit conversion uses mm", () => {
  assert.equal(smoothTriangles(cube, { taubin: true }).length, cube.length);
  assert.deepEqual(dimensionsMm([0.1, 0.2, 0.3], [1, 2, 1]), [100, 400, 300]);
  const data = new Uint8ClampedArray([100,100,100,255]);
  adjustPixels(data, { brightness: 20 });
  assert.equal(data[0], 120);
  assert.equal(data[3], 255);
});
