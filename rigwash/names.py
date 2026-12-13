"""Exact aliases only. Preserve unknown names and resolve collisions deterministically."""
import unicodedata

MMD = {"下半身": "Hips", "上半身": "Spine", "上半身2": "Chest", "上半身3": "UpperChest",
       "首": "Neck", "頭": "Head", "あご": "Jaw", "センター": "Center", "全ての親": "Root"}
for prefix, side in (("左", "Left"), ("右", "Right")):
    for jp, en in {"目": "Eye", "肩": "Shoulder", "腕": "UpperArm", "ひじ": "LowerArm",
                   "肘": "LowerArm", "手首": "Hand", "足": "UpperLeg", "ひざ": "LowerLeg",
                   "膝": "LowerLeg", "足首": "Foot", "つま先": "Toes"}.items():
        MMD[prefix + jp] = side + en
    for finger, name in (("人指", "Index"), ("中指", "Middle"), ("薬指", "Ring"),
                         ("小指", "Little"), ("親指", "Thumb")):
        parts = ("Proximal", "Intermediate", "Distal")
        if name == "Thumb":
            parts = ("Metacarpal", "Proximal", "Distal")
        for index, part in enumerate(parts, start=int(name != "Thumb")):
            MMD[f"{prefix}{finger}{index}"] = side + name + part


def normalized(name):
    return unicodedata.normalize("NFKC", name).strip()


def plan(names, roles, removed, keep_names, active=None, reserved=None):
    """Use stable original IDs and effective output names in the export."""
    result = []
    used = set(reserved or ())
    targets = {}
    if not keep_names:
        # Reserve official roles first, then preserve ordinary names when possible.
        for i in sorted(range(len(names)), key=lambda n: (n not in roles, n)):
            if i in removed or (active is not None and i not in active):
                continue
            base = roles.get(i) or names[i].strip() or f"Bone_{i}"
            candidate = base
            n = 2
            while candidate in used:
                candidate = f"{base}_{n}"
                n += 1
            used.add(candidate)
            targets[i] = candidate
    for i, name in enumerate(names):
        result.append(dict(index=i, original=name, name=targets.get(i, name), removed=i in removed))
    return result
