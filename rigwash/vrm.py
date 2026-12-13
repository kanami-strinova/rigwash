"""Read GLB metadata while preserving every byte after the JSON chunk."""
import json
import re
import struct

from .names import plan


def unpack(data):
    if len(data) < 20:
        raise ValueError("truncated GLB")
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    if magic != b"glTF" or version != 2 or size != len(data) or kind != b"JSON":
        raise ValueError("expected a VRM in a GLB 2.0 container")
    end = 20 + length
    if length % 4 or end > size:
        raise ValueError("invalid JSON length")
    pos = end
    while pos < size:
        if pos + 8 > size:
            raise ValueError("truncated GLB chunk")
        n = struct.unpack_from("<I", data, pos)[0]
        pos += 8 + n
        if n % 4 or pos > size:
            raise ValueError("invalid GLB chunk length")
    return json.loads(data[20:end].decode()), data[end:]


def pack(root, tail):
    payload = json.dumps(root, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    payload += b" " * (-len(payload) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(payload) + len(tail),
                       len(payload), b"JSON") + payload + tail


def vector(value):
    if isinstance(value, dict):
        value = [value[k] for k in "xyz"]
    if len(value) != 3:
        raise ValueError("expected a 3D vector")
    return [float(x) for x in value]


def at(items, index):
    if type(index) is not int or not 0 <= index < len(items):
        raise ValueError(f"invalid reference {index!r}")
    return items[index]


def chain(root, nodes, warnings):
    # VRM 0.x implicitly includes descendants. Stop at forks to avoid controlling
    # the same parent joint twice in either simulator.
    path = []
    while True:
        children = at(nodes, root).get("children", [])
        path.append(root)
        if len(children) != 1:
            if children:
                warnings.append(f"VRM 0.x spring stopped at fork on node {root}")
            return path
        root = children[0]


def physics(ext, legacy, nodes, warnings):
    data = ext["VRM"].get("secondaryAnimation", {}) if legacy else ext.get("VRMC_springBone", {})
    groups, colliders, springs = [], [], []
    if legacy:
        for group in data.get("colliderGroups", []):
            group_ids = []
            for c in group.get("colliders", []):
                group_ids.append(len(colliders))
                colliders.append(dict(node=group["node"], radius=float(c["radius"]),
                                      offset=vector(c["offset"])))
            groups.append(group_ids)
    else:
        for c in data.get("colliders", []):
            shape = c["shape"]
            cfg = shape.get("sphere") or shape.get("capsule") or {}
            item = dict(node=c["node"], radius=float(cfg.get("radius", 0)),
                        offset=vector(cfg.get("offset", [0, 0, 0])))
            if "capsule" in shape:
                item["tail"] = vector(cfg.get("tail", [0, 0, 0]))
            colliders.append(item)
        groups = [g.get("colliders", []) for g in data.get("colliderGroups", [])]
    for group in data.get("boneGroups" if legacy else "springs", []):
        ids = [idx for g in group.get("colliderGroups", []) for idx in at(groups, g)]
        for i in ids:
            at(colliders, i)
        if legacy:
            paths = [[dict(group, node=i) for i in chain(r, nodes, warnings)] for r in group["bones"]]
        else:
            paths = [group["joints"]]
        for path in paths:
            joints = []
            for j in path:
                joints.append(dict(node=j["node"], radius=float(j.get("hitRadius", 0)),
                                   stiffness=float(j.get("stiffness", j.get("stiffiness", 1))),
                                   gravity=float(j.get("gravityPower", 0)),
                                   direction=vector(j.get("gravityDir", [0, -1, 0])),
                                   drag=float(j.get("dragForce", 0.5))))
            if len(joints) < 2:
                warnings.append("Spring simulation needs a chain of at least two joints")
            springs.append(dict(joints=joints, colliders=list(dict.fromkeys(ids)),
                                center=group.get("center", -1)))
    return dict(springs=springs, colliders=colliders)


def hierarchy(nodes):
    parents = {}
    for i, node in enumerate(nodes):
        for child in node.get("children", []):
            at(nodes, child)
            if child in parents:
                raise ValueError("node has multiple parents")
            parents[child] = i
    visited = set()
    for i in range(len(nodes)):
        path = set()
        while i in parents and i not in visited:
            if i in path:
                raise ValueError("cycle in VRM hierarchy")
            path.add(i)
            i = parents[i]
        visited.update(path)
    return parents


def prune(root, parents, protected, legacy, warnings):
    """Detach inert end markers only. No reindexing of nodes, joints or binary data."""
    nodes = root["nodes"]
    # An unknown extension can refer to an arbitrary node index.
    safe = {"VRM", "VRMC_vrm", "VRMC_springBone", "VRMC_materials_mtoon",
            "VRMC_node_constraint", "VRMC_materials_hdr_emissiveMultiplier",
            "KHR_lights_punctual", "KHR_texture_transform", "KHR_mesh_quantization",
            "KHR_draco_mesh_compression", "KHR_texture_basisu"}
    used = set(root.get("extensionsUsed", [])) | set(root["extensions"])
    if any(name not in safe and not name.startswith("KHR_materials_") for name in used):
        warnings.append("Skipped pruning because this VRM has unrecognized extensions")
        return set()
    for scene in root.get("scenes", []):
        protected.update(scene.get("nodes", []))
    for skin in root.get("skins", []):
        protected.update(skin["joints"])
        protected.add(skin.get("skeleton"))
    for anim in root.get("animations", []):
        protected.update(c["target"].get("node") for c in anim["channels"])
    ext = root["extensions"]
    if legacy:
        protected.add(ext["VRM"].get("firstPerson", {}).get("firstPersonBone"))
    else:
        vrm = ext["VRMC_vrm"]
        protected.update(a["node"] for a in vrm.get("firstPerson", {}).get("meshAnnotations", []))
        for group in vrm.get("expressions", {}).values():
            for expr in group.values():
                protected.update(b["node"] for b in expr.get("morphTargetBinds", []))
    for node in nodes:
        rules = node.get("extensions", {}).get("VRMC_node_constraint", {}).get("constraint", {})
        protected.update(rule.get("source") for rule in rules.values() if isinstance(rule, dict))
    removed = set()
    allowed = {"name", "translation", "rotation", "scale", "matrix"}
    for i, parent in parents.items():
        node = nodes[i]
        if i in protected or set(node) - allowed:
            continue
        if re.search(r"(?:^|[_. -])(end|dummy|unused)(?:[_. -]?\d+)?$", node.get("name", ""), re.I):
            siblings = nodes[parent]["children"]
            siblings.remove(i)
            if not siblings:
                del nodes[parent]["children"]
            removed.add(i)
    return removed


def convert(data, args):
    root, tail = unpack(data)
    ext = root.get("extensions", {})
    if "VRMC_vrm" not in ext and "VRM" not in ext:
        raise ValueError("missing VRM or VRMC_vrm extension")
    nodes = root["nodes"]
    parents = hierarchy(nodes)
    legacy = "VRMC_vrm" not in ext
    if legacy:
        pairs = [(b["bone"], b["node"]) for b in ext["VRM"]["humanoid"]["humanBones"]]
    else:
        pairs = [(k, b["node"]) for k, b in ext["VRMC_vrm"]["humanoid"]["humanBones"].items()]
    roles = {}
    for role, index in pairs:
        at(nodes, index)
        if index in roles:
            raise ValueError("conflicting humanoid roles")
        if legacy:
            role = role.replace("ThumbProximal", "ThumbMetacarpal").replace("ThumbIntermediate", "ThumbProximal")
        roles[index] = role[0].upper() + role[1:]
    warnings = []
    info = physics(ext, legacy, nodes, warnings)
    bindings = info["colliders"] + [j for s in info["springs"] for j in s["joints"]]
    active = set(roles)
    for bind in bindings:
        at(nodes, bind["node"])
        active.add(bind["node"])
    for spring in info["springs"]:
        if spring["center"] != -1:
            at(nodes, spring["center"])
            active.add(spring["center"])
    removed = prune(root, parents, active.copy(), legacy, warnings) if args.prune else set()
    names = [node.get("name", "") for node in nodes]
    # Reserve other scene node names without changing unrelated meshes/cameras.
    reserved = {name for i, name in enumerate(names) if i not in active}
    bones = plan(names, roles, removed, args.keep_names, active, reserved)
    for i in active:
        if bones[i]["name"] != names[i]:
            nodes[i]["name"] = bones[i]["name"]
    for bind in bindings:
        bind["bone"] = bones[bind["node"]]["name"]
    for spring in info["springs"]:
        i = spring["center"]
        spring["center_bone"] = bones[i]["name"] if i != -1 else ""
    return pack(root, tail), dict(format="VRM 0.x" if legacy else "VRM 1.0",
                                  bones=bones, physics=info, warnings=warnings)
