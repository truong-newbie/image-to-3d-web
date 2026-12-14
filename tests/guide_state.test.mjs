import assert from "node:assert/strict";
import test from "node:test";
import { nextClipAfter, validateClips, visibilityFor } from "../web_app/frontend/guide_state.mjs";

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
