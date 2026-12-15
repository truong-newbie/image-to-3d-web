import assert from "node:assert/strict";
import test from "node:test";
import {
  CHARACTERS,
  CLIP_CATALOG,
  CLIP_GROUPS,
  advancePlaylist,
  appendPlaylistClip,
  clampTextureRepeat,
  computeCropRect,
  nextClipAfter,
  presetOutfitTexturesFor,
  removePlaylistAt,
  validateClips,
  visibilityFor,
} from "../web_app/frontend/guide_state.mjs";

test("vest visibility hides áo dài and covered body", () => {
  assert.deepEqual(visibilityFor("vest", ["Outfit_vest", "Outfit_aodai", "Body_covered", "Body_core"]), {
    Outfit_vest: true,
    Outfit_aodai: false,
    Body_covered: false,
    Body_core: true,
  });
});

test("áo dài visibility hides vest and covered body", () => {
  assert.deepEqual(visibilityFor("aodai", ["Outfit_vest", "Outfit_aodai", "Body_covered", "Body_core"]), {
    Outfit_vest: false,
    Outfit_aodai: true,
    Body_covered: false,
    Body_core: true,
  });
});

test("one-shot clips return to idle", () => {
  assert.equal(nextClipAfter("wave"), "idle");
  assert.equal(nextClipAfter("idle"), "idle");
});

test("clip validation lists the missing clips in playback order", () => {
  assert.deepEqual(validateClips(["idle", "wave"]), ["greet", "point"]);
});

test("unknown outfits are rejected", () => {
  assert.throws(() => visibilityFor("uniform", []), RangeError);
});

test("CLIP_CATALOG provides at least 15 unique clips across known groups", () => {
  assert.ok(CLIP_CATALOG.length >= 15);
  const keys = new Set(CLIP_CATALOG.map((c) => c.key));
  assert.equal(keys.size, CLIP_CATALOG.length);
  for (const clip of CLIP_CATALOG) {
    assert.ok(CLIP_GROUPS.includes(clip.group), `Unknown group: ${clip.group}`);
  }
});

test("playlist helpers append, remove, and advance back to idle", () => {
  let list = appendPlaylistClip([], "walk", ["idle", "walk", "greet"]);
  list = appendPlaylistClip(list, "greet", ["idle", "walk", "greet"]);
  list = appendPlaylistClip(list, "missing_clip", ["idle", "walk", "greet"]);
  assert.deepEqual(list, ["walk", "greet"]);
  assert.deepEqual(advancePlaylist(list, 0), { nextClip: "greet", nextIndex: 1, done: false });
  assert.deepEqual(advancePlaylist(list, 1), { nextClip: "idle", nextIndex: -1, done: true });
  assert.deepEqual(removePlaylistAt(list, 0), ["greet"]);
});

test("computeCropRect and clampTextureRepeat sanitize fabric texture inputs", () => {
  assert.deepEqual(computeCropRect(1000, 800, true), { sx: 260, sy: 160, sw: 480, sh: 480 });
  assert.deepEqual(computeCropRect(1000, 800, false), { sx: 0, sy: 0, sw: 1000, sh: 800 });
  assert.equal(clampTextureRepeat(12), 8);
  assert.equal(clampTextureRepeat(0), 1);
  assert.equal(clampTextureRepeat("not-a-number"), 2);
});

test("CHARACTERS and presetOutfitTexturesFor resolve Male/Female VRoid outfits cleanly", () => {
  assert.equal(CHARACTERS.female.glb, "./assets/guide/guide_female.glb");
  assert.equal(CHARACTERS.male.glb, "./assets/guide/guide_male.glb");
  assert.equal(presetOutfitTexturesFor("female", "original"), null);
  assert.deepEqual(presetOutfitTexturesFor("male", "vest"), {
    top: "./assets/guide/outfits/male_vest_top.png",
    bottom: "./assets/guide/outfits/male_vest_bottom.png",
  });
  assert.deepEqual(
    visibilityFor("aodai", ["Body_core", "Outfit_top", "Outfit_bottom", "Face", "Hair", "Shoes"]),
    { Body_core: true, Outfit_top: true, Outfit_bottom: true, Face: true, Hair: true, Shoes: true },
  );
  assert.deepEqual(
    visibilityFor("vest", ["Body_core", "Body_arms", "Body_covered", "Outfit_vest", "Outfit_aodai"]),
    { Body_core: true, Body_arms: false, Body_covered: false, Outfit_vest: true, Outfit_aodai: false },
  );
  assert.deepEqual(
    visibilityFor("aodai", ["Body_core", "Body_arms", "Body_covered", "Outfit_vest", "Outfit_aodai"]),
    { Body_core: true, Body_arms: true, Body_covered: false, Outfit_vest: false, Outfit_aodai: true },
  );
});
