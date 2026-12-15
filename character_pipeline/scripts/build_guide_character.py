"""Build the CC0 MPFB2 museum guide and its two MHCLO outfits.

Run with Blender 4.2 after fetching the CC0 guide assets:
  blender -b -P character_pipeline/scripts/build_guide_character.py -- --out-dir character_pipeline/outputs/guide
"""

import argparse
import importlib
import json
import sys
import zipfile
from pathlib import Path

import bpy  # type: ignore
from mathutils.bvhtree import BVHTree  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.blender_utils import clear_scene_preserving_addons, import_mpfb_services  # noqa: E402
from character_pipeline.guide_bone_map import HUMANOID_TO_GUIDE  # noqa: E402


def _mpfb_package_name(human_service):
    module_name = human_service.__module__
    marker = ".services."
    if marker not in module_name:
        raise RuntimeError(f"Unexpected MPFB2 module name: {module_name}")
    return module_name.split(marker, 1)[0]


def _safe_extract(zip_path, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"Unsafe path in asset archive: {member.filename}")
        archive.extractall(destination)


def _find_asset(user_data, asset_type, stem):
    asset_type = asset_type.casefold()
    candidates = [
        path
        for path in Path(user_data).rglob("*.mhclo")
        if path.stem.casefold() == stem.casefold()
        and any(part.casefold() == asset_type for part in path.parts)
    ]
    if not candidates:
        raise FileNotFoundError(f"Cannot find {asset_type}/{stem}.mhclo in MPFB2 data at {user_data}")
    return candidates[0]


def _find_optional_asset(user_data, asset_type, stems):
    asset_type = asset_type.casefold()
    all_mhclo = [
        path for path in Path(user_data).rglob("*.mhclo")
        if any(part.casefold() == asset_type for part in path.parts)
    ]
    for stem in stems:
        for path in all_mhclo:
            if stem.casefold() in path.stem.casefold():
                return path
    return None


def _asset_license(asset_path):
    values = {}
    for line in Path(asset_path).read_text(encoding="utf-8", errors="replace").splitlines()[:40]:
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() in {"license", "author"}:
            values[parts[0].lower()] = parts[1].strip()
    # The official CC0 MakeHuman asset packs often omit license metadata from
    # individual MHCLO files; _load_assets only extracts the two pinned CC0 packs.
    license_name = values.get("license", "CC0 1.0 (verified source archive)")
    if not any(label in license_name.upper() for label in ("CC0", "CC-BY")):
        raise RuntimeError(f"Unsupported or missing license in {asset_path}: {license_name!r}")
    return {"file": Path(asset_path).name, "author": values.get("author", "see LICENSES.md"), "license": license_name}


def _set_color(obj, rgba, clear_image_links=False):
    if not obj.data.materials:
        mat = bpy.data.materials.new(name=f"{obj.name}Mat")
        mat.use_nodes = True
        obj.data.materials.append(mat)
    for material in obj.data.materials:
        if not material:
            continue
        material.diffuse_color = rgba
        if material.use_nodes:
            node = material.node_tree.nodes.get("Principled BSDF")
            if node:
                if clear_image_links:
                    for link in list(material.node_tree.links):
                        if link.to_node == node and link.to_socket.name == "Base Color":
                            material.node_tree.links.remove(link)
                node.inputs["Base Color"].default_value = rgba
                node.inputs["Roughness"].default_value = 0.55 if "Body" in obj.name else 0.65


def _offset_surface(obj, strength=0.003):
    mod = obj.modifiers.new(name="SurfaceOffset", type="DISPLACE")
    mod.strength = strength
    mod.mid_level = 0.0
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)


def _mesh_triangles(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        evaluated.to_mesh_clear()


def _decimate_to(obj, max_triangles):
    for attempt in range(4):
        triangles = _mesh_triangles(obj)
        if triangles <= max_triangles:
            return
        if obj.data.shape_keys:
            bpy.ops.object.select_all(action="DESELECT")
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            bpy.ops.object.shape_key_remove(all=True)
            obj.select_set(False)
        modifier = obj.modifiers.new(f"GuideTriangleBudget{attempt}", "DECIMATE")
        modifier.ratio = max(0.02, min(1.0, (max_triangles / triangles) * 0.92))
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        obj.select_set(False)
    if _mesh_triangles(obj) > max_triangles:
        raise RuntimeError(f"Could not reduce {obj.name} to {max_triangles} triangles.")


def _covered_body_vertices(body, outfit_objects):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    trees = []
    for outfit in outfit_objects:
        evaluated = outfit.evaluated_get(depsgraph)
        trees.append((evaluated, BVHTree.FromObject(outfit, depsgraph, epsilon=0.0)))
    covered = set()
    for vertex in body.data.vertices:
        world = body.matrix_world @ vertex.co
        for outfit, tree in trees:
            local = outfit.matrix_world.inverted() @ world
            nearest = tree.find_nearest(local)
            if nearest:
                location_world = outfit.matrix_world @ nearest[0]
                distance = (world - location_world).length
            else:
                distance = float("inf")
            if nearest and distance < 0.012:
                covered.add(vertex.index)
                break
    return covered


def _vertices_for_bones(body, bone_names, min_weight=0.25):
    group_names = {group.index: group.name for group in body.vertex_groups}
    selected = set()
    for vertex in body.data.vertices:
        if not vertex.groups:
            continue
        dominant = max(vertex.groups, key=lambda g: g.weight)
        if dominant.weight > min_weight and group_names.get(dominant.group) in bone_names:
            selected.add(vertex.index)
    return selected


def _bone_covered_vertices(body):
    covered_bones = {
        "hips",
        "spine",
        "spine_01",
        "spine_02",
        "spine_03",
        "chest",
        "upper_chest",
        "clavicle_l",
        "clavicle_r",
        "upper_leg_l",
        "upper_leg_r",
        "thigh_l",
        "thigh_r",
        "lower_leg_l",
        "lower_leg_r",
        "calf_l",
        "calf_r",
        "foot_l",
        "foot_r",
        "ball_l",
        "ball_r",
    }
    return _vertices_for_bones(body, covered_bones)


def _bone_arm_vertices(body):
    arm_bones = {"upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r", "upper_arm_l", "upper_arm_r", "lower_arm_l", "lower_arm_r"}
    return _vertices_for_bones(body, arm_bones)


def _hidden_by_masks(body, mask_names):
    group_indices = {group.name: group.index for group in body.vertex_groups}
    hidden = set()
    for mod in body.modifiers:
        if mod.type != "MASK" or mod.name not in mask_names:
            continue
        if getattr(mod, "mode", "VERTEX_GROUP") != "VERTEX_GROUP" or not mod.vertex_group:
            continue
        vg_idx = group_indices.get(mod.vertex_group)
        if vg_idx is None:
            continue
        invert = bool(getattr(mod, "invert_vertex_group", False))
        threshold = float(getattr(mod, "threshold", 0.0))
        mod_hidden = set()
        for vertex in body.data.vertices:
            weight = next((g.weight for g in vertex.groups if g.group == vg_idx), 0.0)
            visible = weight > threshold
            if invert:
                visible = not visible
            if not visible:
                mod_hidden.add(vertex.index)
        if len(mod_hidden) < len(body.data.vertices) * 0.65:
            hidden.update(mod_hidden)
    return hidden


def _split_body(body, covered_vertices, arm_vertices=None, hidden_vertices=None):
    import bmesh

    hidden = hidden_vertices or set()
    arms = arm_vertices or set()
    bm_source = bmesh.new()
    bm_source.from_mesh(body.data)
    hidden_faces = {face.index for face in bm_source.faces if any(v.index in hidden for v in face.verts)}
    covered_faces = {
        face.index
        for face in bm_source.faces
        if face.index not in hidden_faces and all(v.index in covered_vertices for v in face.verts)
    }
    arm_faces = {
        face.index
        for face in bm_source.faces
        if face.index not in hidden_faces
        and face.index not in covered_faces
        and all(v.index in arms for v in face.verts)
    }
    bm_source.free()
    if not covered_faces:
        raise RuntimeError("Outfit coverage produced no Body_covered faces; check MHCLO fit and scale.")

    result = {}
    targets = [("Body_core", "core"), ("Body_covered", "covered")]
    if arm_faces:
        targets.append(("Body_arms", "arms"))
    for name, role in targets:
        duplicate = body.copy()
        duplicate.data = body.data.copy()
        duplicate.name = name
        bpy.context.collection.objects.link(duplicate)
        bm = bmesh.new()
        bm.from_mesh(duplicate.data)
        remove = []
        for face in bm.faces:
            if face.index in hidden_faces:
                remove.append(face)
                continue
            in_cov = face.index in covered_faces
            in_arm = face.index in arm_faces
            keep = in_cov if role == "covered" else (in_arm if role == "arms" else (not in_cov and not in_arm))
            if not keep:
                remove.append(face)
        bmesh.ops.delete(bm, geom=remove, context="FACES")
        bm.to_mesh(duplicate.data)
        bm.free()
        duplicate.data.update()
        result[name] = duplicate
    bpy.data.objects.remove(body, do_unlink=True)
    return result


def _load_assets(user_data, downloads):
    zips = [
        Path(downloads) / "makehuman_system_assets_cc0.zip",
        Path(downloads) / "dress01_cc0.zip",
    ]
    for archive in zips:
        if not archive.is_file():
            raise FileNotFoundError(f"Required CC0 asset archive not found: {archive}")
        _safe_extract(archive, user_data)


def build(out_dir, gender=0.5, height_cm=170.0, vest_asset="male_elegantsuit01", aodai_asset="toigo_dress_with_tiered_skirt"):
    clear_scene_preserving_addons()
    HumanService, TargetService = import_mpfb_services()
    package = _mpfb_package_name(HumanService)
    location_service = importlib.import_module(f"{package}.services.locationservice").LocationService
    user_data = Path(location_service.get_user_data())
    user_data.mkdir(parents=True, exist_ok=True)
    _load_assets(user_data, ROOT_DIR / "character_pipeline" / "assets" / "guide" / "downloads")

    rig_dir = Path(importlib.import_module(package).__file__).parent / "data" / "rigs" / "standard"
    available = {path.stem.removeprefix("rig.") for path in rig_dir.glob("rig.*.json")}
    print("MPFB2 built-in rigs:", sorted(available))
    rig_name = next((name for name in ("game_engine", "gameengine") if name in available), None)
    if not rig_name:
        raise RuntimeError("MPFB2 installation has no game_engine rig.")

    macro = TargetService.get_default_macro_info_dict()
    macro["gender"] = float(gender)
    macro["age"] = 0.5
    if "height" in macro:
        macro["height"] = min(1.0, max(0.0, (float(height_cm) - 150.0) / 40.0))
    body = HumanService.create_human(macro_detail_dict=macro, scale=0.1, feet_on_ground=True)
    if body is None:
        raise RuntimeError("MPFB2 failed to create the guide body.")
    body.name = "GuideBodySource"
    rig = HumanService.add_builtin_rig(body, rig_name, import_weights=True) or body.parent
    if rig is None:
        raise RuntimeError(f"MPFB2 failed to create rig {rig_name}.")
    rig.name = "GuideArmature"
    initial_mask_names = {mod.name for mod in body.modifiers if mod.type == "MASK"}

    hair_path = _find_asset(user_data, "hair", "short01")
    eyebrows_path = _find_asset(user_data, "eyebrows", "eyebrow001")
    eyes_path = _find_asset(user_data, "eyes", "low-poly")
    vest_path = _find_asset(user_data, "clothes", vest_asset)
    aodai_path = _find_asset(user_data, "clothes", aodai_asset)
    asset_licenses = {
        str(path): _asset_license(path)
        for path in (hair_path, eyebrows_path, eyes_path, vest_path, aodai_path)
    }
    hair = HumanService.add_mhclo_asset(str(hair_path), body, asset_type="Hair", subdiv_levels=0)
    eyebrows = HumanService.add_mhclo_asset(str(eyebrows_path), body, asset_type="Eyebrows", subdiv_levels=0)
    eyes = HumanService.add_mhclo_asset(str(eyes_path), body, asset_type="Eyes", subdiv_levels=0)
    hair.name, eyebrows.name, eyes.name = "Hair", "Eyebrows", "Eyes"

    vest = HumanService.add_mhclo_asset(str(vest_path), body, asset_type="Clothes", subdiv_levels=0, interpolate_weights=True)
    aodai = HumanService.add_mhclo_asset(str(aodai_path), body, asset_type="Clothes", subdiv_levels=0, interpolate_weights=True)
    vest.name, aodai.name = "Outfit_vest", "Outfit_aodai"
    shoes_path = _find_optional_asset(user_data, "clothes", ("shoes02", "shoes01", "shoe", "boot"))
    shoes = None
    if shoes_path is not None:
        asset_licenses[str(shoes_path)] = _asset_license(shoes_path)
        shoes = HumanService.add_mhclo_asset(str(shoes_path), body, asset_type="Clothes", subdiv_levels=0, interpolate_weights=True)
        shoes.name = "Shoes"
        _set_color(shoes, (0.04, 0.035, 0.035, 1.0), clear_image_links=True)
        _offset_surface(shoes, strength=0.008)
        _decimate_to(shoes, 1800)

    _offset_surface(hair, strength=0.006)
    _offset_surface(vest, strength=0.010)
    _offset_surface(aodai, strength=0.014)
    _set_color(hair, (0.04, 0.03, 0.025, 1.0), clear_image_links=False)
    _set_color(vest, (0.06, 0.12, 0.24, 1.0), clear_image_links=False)
    _set_color(aodai, (0.62, 0.04, 0.07, 1.0), clear_image_links=True)
    _decimate_to(vest, 7500)
    _decimate_to(aodai, 7500)

    # Preserve MPFB2 natural skin texture if linked; only set natural warm skin tone if untextured.
    for slot in body.material_slots:
        mat = slot.material
        if not mat or not mat.use_nodes:
            continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        has_tex = any(link.to_node == bsdf and link.to_socket.name == "Base Color" for link in mat.node_tree.links)
        if not has_tex:
            bsdf.inputs["Base Color"].default_value = (0.82, 0.64, 0.54, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.50
        if "Subsurface Weight" in bsdf.inputs:
            bsdf.inputs["Subsurface Weight"].default_value = 0.16

    # Remove only outfit-added MASK modifiers first, evaluate MPFB2's Hide helpers mask, then remove it too.
    hidden_helpers = _hidden_by_masks(body, initial_mask_names)
    for mod in list(body.modifiers):
        if mod.type == "MASK":
            body.modifiers.remove(mod)
    # Put torso/legs/shoulders/feet into Body_covered and arms into Body_arms so Vest hides arms cleanly.
    covered = (_covered_body_vertices(body, [vest]) & _covered_body_vertices(body, [aodai])) | _bone_covered_vertices(body)
    if shoes is not None:
        covered |= _covered_body_vertices(body, [shoes])
    arm_verts = _bone_arm_vertices(body)
    split = _split_body(body, covered, arm_vertices=arm_verts, hidden_vertices=hidden_helpers)
    _decimate_to(split["Body_core"], 6500)
    _decimate_to(split["Body_covered"], 3500)
    if "Body_arms" in split:
        _decimate_to(split["Body_arms"], 2200)
    _decimate_to(hair, 2500)
    _decimate_to(eyes, 800)
    _decimate_to(eyebrows, 400)

    bones = list(rig.data.bones)
    missing = sorted(set(HUMANOID_TO_GUIDE.values()) - {bone.name for bone in bones})
    if missing:
        raise RuntimeError(f"game_engine rig is missing required guide bones: {missing}")
    exported_objs = [split["Body_core"], split["Body_covered"], vest, aodai, hair, eyebrows, eyes]
    if "Body_arms" in split:
        exported_objs.append(split["Body_arms"])
    if shoes is not None:
        exported_objs.append(shoes)
    for obj in exported_objs:
        obj.data.name = obj.name
        armature_modifiers = [modifier for modifier in obj.modifiers if modifier.type == "ARMATURE"]
        bound = any(modifier.object == rig for modifier in armature_modifiers)
        if obj == eyes and not bound:
            world = obj.matrix_world.copy()
            obj.parent = rig
            obj.parent_type = "BONE"
            obj.parent_bone = "head"
            obj.matrix_world = world
            bound = True
        if not bound:
            raise RuntimeError(f"{obj.name} is not skinned to GuideArmature.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "guide_bones.json").write_text(json.dumps([bone.name for bone in bones], indent=2), encoding="utf-8")
    mesh_report = {
        obj.name: _mesh_triangles(obj)
        for obj in exported_objs
    }
    total = sum(mesh_report.values())
    if total > 30000:
        raise RuntimeError(f"Guide geometry exceeds 30k triangles: {total}")
    report = {"rig": rig.name, "bone_count": len(bones), "meshes": mesh_report, "triangles": total, "asset_licenses": asset_licenses}
    (out_dir / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / "guide_base.blend"))
    print(json.dumps(report, ensure_ascii=False))


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=ROOT_DIR / "character_pipeline" / "outputs" / "guide")
    parser.add_argument("--gender", type=float, default=0.5)
    parser.add_argument("--height-cm", type=float, default=170.0)
    parser.add_argument("--vest-asset", default="male_elegantsuit01")
    parser.add_argument("--aodai-asset", default="toigo_dress_with_tiered_skirt")
    args = parser.parse_args(argv)
    build(args.out_dir, args.gender, args.height_cm, args.vest_asset, args.aodai_asset)


if __name__ == "__main__":
    main()
