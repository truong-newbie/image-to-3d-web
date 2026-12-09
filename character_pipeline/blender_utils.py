"""Shared Blender headless helpers that clear scenes without wiping user-enabled addons."""

from __future__ import annotations

import importlib
from typing import Iterable, List, Tuple


def clear_scene_preserving_addons() -> None:
    """Removes all scene objects/collections without calling read_factory_settings().

    Calling `bpy.ops.wm.read_factory_settings()` resets `bpy.context.preferences`
    in memory and unloads previously enabled addons such as MPFB2 and VRM Add-on.
    """
    import bpy  # type: ignore

    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    for col in list(scene.collection.children):
        scene.collection.children.unlink(col)

    for col in list(bpy.data.collections):
        if col != scene.collection and col.users == 0:
            bpy.data.collections.remove(col)

    for datablock in (
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.materials,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.actions,
        bpy.data.images,
    ):
        for item in list(datablock):
            if item.users == 0:
                datablock.remove(item)


def ensure_addons_enabled(*keywords: str) -> List[str]:
    """Ensures installed addons/extensions matching keywords are enabled in this Blender session."""
    import addon_utils  # type: ignore
    import bpy  # type: ignore

    enabled: List[str] = []
    lowered = tuple(k.lower() for k in keywords)
    active = set(bpy.context.preferences.addons.keys())

    for mod in addon_utils.modules():
        mod_name = getattr(mod, "__name__", "")
        if not mod_name:
            continue
        low = mod_name.lower()
        if any(k in low for k in lowered):
            if mod_name not in active:
                try:
                    addon_utils.enable(mod_name, default_set=False, persistent=False)
                except Exception:
                    try:
                        bpy.ops.preferences.addon_enable(module=mod_name)
                    except Exception:
                        continue
            enabled.append(mod_name)
    return enabled


def import_mpfb_services() -> Tuple[object, object]:
    """Locates and imports MPFB2 HumanService & TargetService across legacy/4.2 Extension paths."""
    import bpy  # type: ignore

    discovered = ensure_addons_enabled("mpfb", "vrm")
    candidates: List[str] = ["mpfb"]
    for name in list(bpy.context.preferences.addons.keys()) + discovered:
        if "mpfb" in name.lower() and name not in candidates:
            candidates.append(name)

    errors: List[str] = []
    for pkg in candidates:
        try:
            hs_mod = importlib.import_module(f"{pkg}.services.humanservice")
            ts_mod = importlib.import_module(f"{pkg}.services.targetservice")
            return hs_mod.HumanService, ts_mod.TargetService
        except Exception as exc:
            errors.append(f"{pkg}: {exc}")
            continue

    raise RuntimeError(
        "Không tìm thấy addon MPFB2 (hoặc bl_ext.*.mpfb) trong Blender. "
        f"Candidates tried={candidates}; errors={errors}. Hãy chạy setup_blender_colab.sh trước."
    )
