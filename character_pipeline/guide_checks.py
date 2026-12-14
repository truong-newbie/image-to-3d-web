"""Small pure-Python checks shared by guide validation and unit tests."""

import json
import struct

GLB_MAGIC = b"glTF"
JSON_CHUNK = 0x4E4F534A
MAX_GLB_BYTES = 15 * 1024 * 1024
MAX_TRIANGLES = 30_000
REQUIRED_CLIPS = ("idle", "greet", "wave", "point")


def read_glb_json(data):
    """Read the JSON chunk from a GLB v2 byte string."""
    if len(data) < 20:
        raise ValueError("GLB is shorter than its header and first chunk")
    magic, version, total_length = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC or version != 2 or total_length != len(data):
        raise ValueError("Invalid GLB v2 header or declared length")
    chunk_length, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != JSON_CHUNK or 20 + chunk_length > len(data):
        raise ValueError("GLB first chunk is not a valid JSON chunk")
    return json.loads(data[20 : 20 + chunk_length].decode("utf-8").rstrip(" \t\r\n\0"))


def validate_limits(file_size, triangles, clips):
    """Return named boolean checks for file size, triangle budget and clips."""
    clip_names = {clip.get("name") if isinstance(clip, dict) else str(clip) for clip in clips}
    return {
        "file_size": int(file_size) <= MAX_GLB_BYTES,
        "triangles": int(triangles) <= MAX_TRIANGLES,
        "clips": set(REQUIRED_CLIPS).issubset(clip_names),
    }


def mesh_primitive_count(gltf_json):
    """Count glTF triangles using primitive index counts or POSITION accessor counts."""
    accessors = gltf_json.get("accessors", [])
    total = 0
    for mesh in gltf_json.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            if primitive.get("mode", 4) != 4:
                continue
            if "indices" in primitive:
                count = accessors[primitive["indices"]]["count"]
                total += count // 3
            else:
                count = accessors[primitive["attributes"]["POSITION"]]["count"]
                total += count // 3
    return total


def skinned_mesh_skin_indices(gltf_json, mesh_names):
    """Return the skin index associated with each requested skinned mesh."""
    nodes = gltf_json.get("nodes", [])
    skins = []
    for node in nodes:
        if node.get("mesh") is None or node.get("skin") is None:
            continue
        name = node.get("name") or gltf_json.get("meshes", [])[node["mesh"]].get("name")
        if name in mesh_names:
            skins.append((name, node["skin"]))
    return skins
