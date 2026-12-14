"""Export the animated guide to Draco GLB, plain GLB and VRM 1.0."""

import argparse
import re
import sys
from pathlib import Path

import bpy  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.guide_bone_map import HUMANOID_TO_GUIDE


def _vrm_bone_property_name(humanoid_name):
    """Convert VRM JSON names to the add-on's snake_case Python properties."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", humanoid_name).lower()


def _select_guide():
    names = {"GuideArmature", "Body_core", "Body_covered", "Outfit_vest", "Outfit_aodai", "Hair", "Eyes", "Eyebrows"}
    objects = [bpy.data.objects.get(name) for name in names]
    missing = sorted(name for name, obj in zip(names, objects) if obj is None)
    if missing:
        raise RuntimeError(f"Missing guide objects: {missing}")
    shoes = bpy.data.objects.get("Shoes")
    if shoes is not None:
        objects.append(shoes)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["GuideArmature"]
    return objects


def _resize_textures(max_dimension=1024):
    for image in bpy.data.images:
        if image.source != "FILE" or not image.size[0] or not image.size[1]:
            continue
        width, height = image.size
        ratio = min(1.0, max_dimension / max(width, height))
        if ratio < 1.0:
            image.scale(max(1, round(width * ratio)), max(1, round(height * ratio)))


def _set_enum_if_supported(owner, property_name, value):
    prop = owner.bl_rna.properties.get(property_name)
    if prop and prop.type == "ENUM" and value in prop.enum_items:
        setattr(owner, property_name, value)


def _export_glb(path, draco):
    options = {
        "filepath": str(path),
        "export_format": "GLB",
        "use_selection": True,
        "export_animations": True,
        "export_animation_mode": "ACTIONS",
        "export_skins": True,
        "export_morph": False,
        "export_apply": True,
        "export_image_format": "JPEG",
        "export_yup": True,
        "export_force_sampling": True,
        "export_draco_mesh_compression_enable": bool(draco),
    }
    if draco:
        options["export_draco_mesh_compression_level"] = 6
    bpy.ops.export_scene.gltf(**options)


def export(input_blend, output_dir):
    bpy.ops.wm.open_mainfile(filepath=str(input_blend))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    objects = _select_guide()
    _resize_textures()
    _export_glb(output_dir / "guide_nodraco.glb", draco=False)
    _export_glb(output_dir / "guide.glb", draco=True)

    armature = bpy.data.objects["GuideArmature"]
    extension = getattr(armature.data, "vrm_addon_extension", None)
    if extension is None:
        raise RuntimeError("VRM Add-on is not enabled on GuideArmature.")
    extension.spec_version = "1.0"
    bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(armature_object_name=armature.name)
    human_bones = extension.vrm1.humanoid.human_bones
    for humanoid_name, bone_name in HUMANOID_TO_GUIDE.items():
        bone_slot = getattr(human_bones, _vrm_bone_property_name(humanoid_name), None)
        if bone_slot is not None and not bone_slot.node.bone_name and bone_name in armature.data.bones:
            bone_slot.node.bone_name = bone_name
    required = ("hips", "spine", "chest", "neck", "head", "leftUpperArm", "leftLowerArm", "leftHand",
                "rightUpperArm", "rightLowerArm", "rightHand", "leftUpperLeg",
                "leftLowerLeg", "leftFoot", "rightUpperLeg", "rightLowerLeg", "rightFoot")
    missing = [
        name for name in required
        if not getattr(human_bones, _vrm_bone_property_name(name)).node.bone_name
    ]
    if missing:
        raise RuntimeError(f"VRM Humanoid assignment is incomplete: {missing}")
    meta = extension.vrm1.meta
    meta.vrm_name = "Museum Guide"
    meta.version = "1.0.0"
    for author_index in range(len(meta.authors) - 1, -1, -1):
        meta.authors.remove(author_index)
    meta.authors.add().value = "TRELLIS team"
    _set_enum_if_supported(meta, "license_url", "other")
    meta.other_license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    _set_enum_if_supported(meta, "avatar_permission", "everyone")
    _set_enum_if_supported(meta, "commercial_usage", "corporation")
    meta.allow_excessively_violent_usage = False
    meta.allow_excessively_sexual_usage = False
    meta.allow_political_or_religious_usage = False
    meta.allow_antisocial_or_hate_usage = False
    _set_enum_if_supported(meta, "credit_notation", "unnecessary")
    if hasattr(meta, "allow_redistribution"):
        meta.allow_redistribution = True
    _set_enum_if_supported(meta, "modification", "allowModificationRedistribution")

    aodai = bpy.data.objects["Outfit_aodai"]
    covered = bpy.data.objects["Body_covered"]
    aodai.hide_set(True)
    aodai.hide_render = True
    covered.hide_set(True)
    covered.hide_render = True
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        if obj not in {aodai, covered}:
            obj.select_set(True)
    bpy.context.view_layer.objects.active = armature
    vrm_path = output_dir / "guide.vrm"
    if vrm_path.exists():
        vrm_path.unlink()
    result = bpy.ops.export_scene.vrm(filepath=str(vrm_path), export_only_selections=True)
    if "FINISHED" not in result or not vrm_path.is_file() or vrm_path.stat().st_size <= 100 * 1024:
        raise RuntimeError(f"VRM export failed: result={result}, exists={vrm_path.is_file()}")
    print(f"Exported guide files to {output_dir}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="input_blend", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    export(args.input_blend, args.out_dir)


if __name__ == "__main__":
    main()
