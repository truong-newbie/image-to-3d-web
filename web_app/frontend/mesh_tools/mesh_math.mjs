const EPS = 1e-8;
const key = (v) => v.map((x) => Math.round(x * 1e6)).join(",");
const vertex = (positions, index) => [positions[index * 3], positions[index * 3 + 1], positions[index * 3 + 2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

export function inspectTriangles(positions) {
  if (positions.length % 9) throw new Error("Triangle buffer không hợp lệ.");
  const faces = positions.length / 9;
  const vertexIds = new Map();
  const edgeFaces = new Map();
  const faceKeys = new Set();
  const parents = Array.from({ length: faces }, (_, i) => i);
  const find = (i) => { while (parents[i] !== i) i = parents[i] = parents[parents[i]]; return i; };
  const union = (a, b) => { const aa = find(a), bb = find(b); if (aa !== bb) parents[bb] = aa; };
  let degenerateFaces = 0, duplicateFaces = 0, signedVolume = 0, area = 0;
  for (let face = 0; face < faces; face += 1) {
    const points = [vertex(positions, face * 3), vertex(positions, face * 3 + 1), vertex(positions, face * 3 + 2)];
    const ids = points.map((point) => {
      const k = key(point);
      if (!vertexIds.has(k)) vertexIds.set(k, vertexIds.size);
      return vertexIds.get(k);
    });
    const normal = cross(sub(points[1], points[0]), sub(points[2], points[0]));
    const triangleArea = Math.hypot(...normal) / 2;
    if (triangleArea < EPS) degenerateFaces += 1;
    area += triangleArea;
    signedVolume += dot(points[0], cross(points[1], points[2])) / 6;
    const faceKey = [...ids].sort((a, b) => a - b).join(":");
    if (faceKeys.has(faceKey)) duplicateFaces += 1;
    faceKeys.add(faceKey);
    for (let edge = 0; edge < 3; edge += 1) {
      const a = ids[edge], b = ids[(edge + 1) % 3];
      const k = a < b ? `${a}:${b}` : `${b}:${a}`;
      const entry = edgeFaces.get(k);
      if (entry) { entry.count += 1; entry.direction += a < b ? 1 : -1; union(face, entry.firstFace); }
      else edgeFaces.set(k, { count: 1, direction: a < b ? 1 : -1, firstFace: face });
    }
  }
  const components = new Map();
  for (let face = 0; face < faces; face += 1) {
    const root = find(face);
    if (!components.has(root)) components.set(root, []);
    components.get(root).push(face);
  }
  const componentFaces = [...components.values()].sort((a, b) => b.length - a.length);
  let boundaryEdges = 0, nonManifoldEdges = 0, windingConflicts = 0;
  for (const edge of edgeFaces.values()) {
    if (edge.count === 1) boundaryEdges += 1;
    if (edge.count > 2) nonManifoldEdges += 1;
    if (edge.count === 2 && edge.direction !== 0) windingConflicts += 1;
  }
  const watertight = boundaryEdges === 0 && nonManifoldEdges === 0 && degenerateFaces === 0;
  return {
    vertices: vertexIds.size, rawVertices: positions.length / 3, faces,
    duplicateVertices: positions.length / 3 - vertexIds.size, duplicateFaces, degenerateFaces,
    boundaryEdges, nonManifoldEdges, windingConflicts, watertight,
    area, volume: watertight && windingConflicts === 0 ? Math.abs(signedVolume) : null,
    components: componentFaces.map((faces) => ({ faceCount: faces.length })), componentFaces,
  };
}

function mix(a, b, t) { return a.map((value, i) => value + (b[i] - value) * t); }

export function clipTriangles(positions, normal, offset, keepPositive = true, uvs = null, normals = null) {
  const outPos = [], outUv = [], outNormals = [], segments = [];
  const sign = keepPositive ? 1 : -1;
  for (let i = 0; i < positions.length; i += 9) {
    let polygon = [0, 1, 2].map((v) => ({
      p: [positions[i + v * 3], positions[i + v * 3 + 1], positions[i + v * 3 + 2]],
      uv: uvs ? [uvs[(i / 3 + v) * 2], uvs[(i / 3 + v) * 2 + 1]] : null,
      n: normals ? [normals[i + v * 3], normals[i + v * 3 + 1], normals[i + v * 3 + 2]] : null,
    }));
    const intersects = [];
    const clipped = [];
    for (let j = 0; j < polygon.length; j += 1) {
      const a = polygon[j], b = polygon[(j + 1) % polygon.length];
      const da = sign * (dot(a.p, normal) - offset);
      const db = sign * (dot(b.p, normal) - offset);
      if (da >= -EPS) clipped.push(a);
      if ((da > EPS && db < -EPS) || (da < -EPS && db > EPS)) {
        const t = da / (da - db);
        const item = { p: mix(a.p, b.p, t), uv: a.uv ? mix(a.uv, b.uv, t) : null, n: a.n ? mix(a.n, b.n, t) : null };
        clipped.push(item); intersects.push(item.p);
      }
    }
    if (intersects.length === 2) segments.push(intersects);
    polygon = clipped;
    for (let j = 1; j < polygon.length - 1; j += 1) {
      for (const item of [polygon[0], polygon[j], polygon[j + 1]]) {
        outPos.push(...item.p);
        if (uvs) outUv.push(...item.uv);
        if (normals) outNormals.push(...item.n);
      }
    }
  }
  return { positions: new Float32Array(outPos), uvs: uvs ? new Float32Array(outUv) : null,
    normals: normals ? new Float32Array(outNormals) : null, segments };
}

export function capConvexCut(clipped, planeNormal, keepPositive = true) {
  const points = new Map();
  for (const segment of clipped.segments) for (const point of segment) points.set(key(point), point);
  if (points.size < 3) return clipped;
  const perimeter = [...points.values()];
  const center = [0, 0, 0];
  for (const point of perimeter) for (let axis = 0; axis < 3; axis += 1) center[axis] += point[axis] / perimeter.length;
  const n = planeNormal.map((value) => value * (keepPositive ? -1 : 1));
  const ref = Math.abs(n[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
  const uRaw = cross(ref, n);
  const u = uRaw.map((v) => v / Math.hypot(...uRaw));
  const v = cross(n, u);
  const project = (point) => [dot(sub(point, center), u), dot(sub(point, center), v)];
  perimeter.sort((a, b) => Math.atan2(project(a)[1], project(a)[0]) - Math.atan2(project(b)[1], project(b)[0]));
  const pos = [...clipped.positions], uv = clipped.uvs ? [...clipped.uvs] : null;
  const normals = clipped.normals ? [...clipped.normals] : null;
  for (let i = 0; i < perimeter.length; i += 1) {
    const triangle = [center, perimeter[i], perimeter[(i + 1) % perimeter.length]];
    for (const point of triangle) {
      pos.push(...point);
      if (uv) { const [x, y] = project(point); uv.push(x, y); }
      if (normals) normals.push(...n);
    }
  }
  return { ...clipped, positions: new Float32Array(pos), uvs: uv ? new Float32Array(uv) : null,
    normals: normals ? new Float32Array(normals) : null };
}

export function extractFaces(positions, faceIndices, uvs = null, normals = null) {
  const out = { positions: [], uvs: [], normals: [] };
  for (const face of faceIndices) {
    out.positions.push(...positions.slice(face * 9, face * 9 + 9));
    if (uvs) out.uvs.push(...uvs.slice(face * 6, face * 6 + 6));
    if (normals) out.normals.push(...normals.slice(face * 9, face * 9 + 9));
  }
  return { positions: new Float32Array(out.positions), uvs: uvs ? new Float32Array(out.uvs) : null,
    normals: normals ? new Float32Array(out.normals) : null };
}

export function uniqueFaceIndices(positions) {
  const seen = new Set(), keep = [];
  for (let face = 0; face < positions.length / 9; face += 1) {
    const signature = [0, 1, 2].map((j) => key(vertex(positions, face * 3 + j))).sort().join("|");
    if (!seen.has(signature)) { seen.add(signature); keep.push(face); }
  }
  return keep;
}

export function smoothTriangles(positions, { iterations = 1, strength = 0.4, taubin = false } = {}) {
  const ids = new Map(), points = [], neighbors = [];
  const vertexIds = [];
  for (let i = 0; i < positions.length / 3; i += 1) {
    const point = vertex(positions, i), signature = key(point);
    if (!ids.has(signature)) { ids.set(signature, points.length); points.push(point); neighbors.push(new Set()); }
    vertexIds.push(ids.get(signature));
  }
  for (let i = 0; i < vertexIds.length; i += 3) {
    const tri = vertexIds.slice(i, i + 3);
    for (let j = 0; j < 3; j += 1) {
      neighbors[tri[j]].add(tri[(j + 1) % 3]);
      neighbors[tri[j]].add(tri[(j + 2) % 3]);
    }
  }
  const step = (factor) => {
    const next = points.map((point, id) => {
      const adjacent = [...neighbors[id]].filter((other) => other !== id);
      if (adjacent.length < 3) return point;
      const average = [0, 1, 2].map((axis) => adjacent.reduce((sum, other) => sum + points[other][axis], 0) / adjacent.length);
      return mix(point, average, factor);
    });
    points.splice(0, points.length, ...next);
  };
  for (let i = 0; i < iterations; i += 1) {
    step(strength);
    if (taubin) step(-strength * 1.05);
  }
  const output = new Float32Array(positions.length);
  vertexIds.forEach((id, index) => output.set(points[id], index * 3));
  return output;
}

export function fillSmallHoles(data, maxEdges = 12) {
  const edges = new Map(), points = new Map();
  for (let i = 0; i < data.positions.length; i += 9) {
    const triangle = [0,1,2].map((j) => vertex(data.positions, i / 3 + j));
    for (const point of triangle) points.set(key(point), point);
    for (let j = 0; j < 3; j += 1) {
      const a = key(triangle[j]), b = key(triangle[(j + 1) % 3]);
      const signature = a < b ? `${a}|${b}` : `${b}|${a}`;
      const entry = edges.get(signature);
      if (entry) entry.count += 1;
      else edges.set(signature, { a, b, count: 1 });
    }
  }
  const outgoing = new Map();
  for (const edge of edges.values()) if (edge.count === 1) {
    if (!outgoing.has(edge.a)) outgoing.set(edge.a, []);
    outgoing.get(edge.a).push(edge.b);
  }
  const visited = new Set();
  const positions = [...data.positions], uvs = data.uvs ? [...data.uvs] : null;
  const normals = data.normals ? [...data.normals] : null;
  let filled = 0;
  for (const [start, ends] of outgoing) for (const firstEnd of ends) {
    const firstEdge = `${start}>${firstEnd}`;
    if (visited.has(firstEdge)) continue;
    const loop = [start];
    let a = start, b = firstEnd, closed = false;
    for (let guard = 0; guard <= maxEdges; guard += 1) {
      visited.add(`${a}>${b}`);
      if (b === start) { closed = true; break; }
      loop.push(b);
      const next = (outgoing.get(b) || []).find((candidate) => !visited.has(`${b}>${candidate}`));
      if (!next) break;
      a = b; b = next;
    }
    if (!closed || loop.length < 3 || loop.length > maxEdges) continue;
    const perimeter = loop.map((signature) => points.get(signature));
    const center = [0,0,0];
    for (const point of perimeter) for (let axis = 0; axis < 3; axis += 1) center[axis] += point[axis] / perimeter.length;
    const n = cross(sub(perimeter[1], perimeter[0]), sub(perimeter[2], perimeter[0]));
    const length = Math.hypot(...n);
    if (length < EPS) continue;
    const normal = n.map((value) => value / length);
    const radius = Math.max(...perimeter.map((point) => Math.hypot(...sub(point, center))));
    if (perimeter.some((point) => Math.abs(dot(sub(point, center), normal)) > radius * 0.01)) continue;
    const turns = perimeter.map((point, i) => dot(cross(sub(perimeter[(i + 1) % perimeter.length], point),
      sub(perimeter[(i + 2) % perimeter.length], perimeter[(i + 1) % perimeter.length])), normal));
    if (turns.some((turn) => turn > EPS) && turns.some((turn) => turn < -EPS)) continue;
    // Existing boundary edge a→b must be closed by a new triangle b→a.
    for (let i = 0; i < perimeter.length; i += 1) {
      const tri = [center, perimeter[(i + 1) % perimeter.length], perimeter[i]];
      const faceNormalRaw = cross(sub(tri[1], tri[0]), sub(tri[2], tri[0]));
      const faceLen = Math.hypot(...faceNormalRaw);
      if (faceLen < EPS) continue;
      const faceNormal = faceNormalRaw.map((value) => value / faceLen);
      const dominant = Math.abs(faceNormal[1]) > 0.8 ? [0,2] : [0,1];
      for (const point of tri) {
        positions.push(...point);
        if (uvs) uvs.push(point[dominant[0]], point[dominant[1]]);
        if (normals) normals.push(...faceNormal);
      }
    }
    filled += 1;
  }
  return { positions: new Float32Array(positions), uvs: uvs ? new Float32Array(uvs) : null,
    normals: normals ? new Float32Array(normals) : null, filled };
}
