export const OUTFITS = Object.freeze({
  aodai: "Outfit_aodai",
  vest: "Outfit_vest",
});

export const CLIPS = Object.freeze(["idle", "greet", "wave", "point"]);

export function visibilityFor(outfitKey, meshNames) {
  if (!Object.hasOwn(OUTFITS, outfitKey)) {
    throw new RangeError(`Unknown guide outfit: ${outfitKey}`);
  }
  const names = new Set(meshNames);
  const visible = {};
  const selectedMesh = OUTFITS[outfitKey];
  for (const name of names) {
    if (name === "Body_covered") visible[name] = false;
    else if (Object.values(OUTFITS).includes(name)) visible[name] = name === selectedMesh;
    else visible[name] = true;
  }
  return visible;
}

export function nextClipAfter(clipName) {
  return "idle";
}

export function validateClips(names) {
  const available = new Set(names);
  return CLIPS.filter((clip) => !available.has(clip));
}
