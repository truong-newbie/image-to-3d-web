---
title: Planned Character Packaging Pipeline
date: 2026-12-09
summary: Scaffolded and validated 4-phase plan 261209-0157-character-packaging-pipeline on feat
---

# Planned Character Packaging Pipeline

## Summary

Created 4-phase implementation plan `261209-0157-character-packaging-pipeline` on branch `feat` for a self-hosted 3D character packaging and video-driven animation pipeline (`character_pipeline/`) independent from `web_app/`.

## Phases

- Phase 1: Bootstrap Blender 4.2 LTS + MPFB2 + VRM addon headless, define pure-Python `schema.py` & `motion_math.py`, and generate `canonical_human.blend`.
- Phase 2: Build sample aligned outfits (`ao_dai_sample`, `vest_sample`) and `package_character.py` (`Data Transfer` weights, skin `Mask`, 90Â°â€“150Â° pose check, `.vrm`/`.glb` export).
- Phase 3: Implement open-source video mocap extractor (`extract_motion.py` supporting `mediapipe` and `gvhmr`, `OneEuroFilter`, WAV RMS lip-sync) outputting standardized `motion.json` without `SMPL-X` body mesh licensing exposure.
- Phase 4: Implement `retarget_and_render.py` (VRM retarget + EEVEE RGBA/Depth render + FFmpeg composite), ComfyUI relighting template, and `colab_pipeline.ipynb` PoC.

> Historical work record — not durable authority. Prefer docs/specs/ADRs for current decisions.
