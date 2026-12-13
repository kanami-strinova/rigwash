"""Scan PMX records, changing only bone names, count and bone index fields."""
from array import array
import math
import struct

from .names import MMD, normalized, plan

INDEX = {size: struct.Struct("<" + code) for size, code in [(1, "b"), (2, "h"), (4, "i")]}


class Reader:
    def __init__(self, data):
        self.data = bytearray(data)
        self.pos = 0
        self.refs = array("Q")
        self.used = set()
        if self.take(4) != b"PMX ":
            raise ValueError("missing PMX signature")
        ver = self.number("f")
        if not math.isfinite(ver) or min(abs(ver - v) for v in (2, 2.1)) > 0.0001:
            raise ValueError("expected PMX 2.0 or 2.1")
        self.version = round(ver, 1)
        if self.number() != 8:
            raise ValueError("expected eight PMX globals")
        enc, self.uv, self.vertex, self.texture, self.material, bone, self.morph, body = self.take(8)
        if enc > 1 or self.uv > 4:
            raise ValueError("invalid encoding or UV count")
        self.encoding = ("utf-16le", "utf-8")[enc]
        if any(i not in INDEX for i in (self.vertex, self.texture, self.material, bone, self.morph, body)):
            raise ValueError("invalid index width")
        self.bone = INDEX[bone]
        self.body = INDEX[body]

    def skip(self, size):
        offset = self.pos
        self.pos += size
        if size < 0 or self.pos > len(self.data):
            raise ValueError(f"truncated PMX record at byte {offset}")
        return offset

    def take(self, size):
        return self.data[self.skip(size):self.pos]

    def number(self, fmt="B"):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]

    def vector(self):
        return struct.unpack("<3f", self.take(12))

    def count(self):
        n = self.number("i")
        if n < 0 or n > len(self.data) - self.pos:
            raise ValueError(f"invalid count at byte {self.pos - 4}")
        return n

    def string(self):
        return self.take(self.count()).decode(self.encoding)

    def bone_ref(self):
        offset = self.skip(self.bone.size)
        index = self.bone.unpack_from(self.data, offset)[0]
        if index < -1:
            raise ValueError(f"invalid bone index at byte {offset}")
        if index >= 0:
            self.used.add(index)
            self.refs.append(offset)
        return index

    def geometry(self):
        for _ in range(4):
            self.string()
        for _ in range(self.count()):
            self.skip(32 + self.uv * 16)
            kind = self.number()
            if kind > 4:
                raise ValueError("unsupported weight type")
            for _ in range((1, 2, 4, 2, 4)[kind]):
                self.bone_ref()
            self.skip((0, 4, 16, 40, 16)[kind] + 4)
        self.skip(self.count() * self.vertex)
        for _ in range(self.count()):
            self.string()
        for _ in range(self.count()):
            self.string()
            self.string()
            self.skip(65 + self.texture * 2 + 1)
            shared = self.number()
            if shared > 1:
                raise ValueError("invalid shared toon flag")
            self.skip(1 if shared else self.texture)
            self.string()
            self.skip(4)

    def skeleton(self):
        records = []
        for _ in range(self.count()):
            start = self.pos
            local, universal = self.string(), self.string()
            after_names = self.pos
            self.skip(12)
            parent = self.bone_ref()
            self.skip(4)
            flags = self.number("H")
            if flags & 1:
                self.bone_ref()
            else:
                self.skip(12)
            if flags & 0x300:
                self.bone_ref()
                self.skip(4)
            if flags & 0x400:
                self.skip(12)
            if flags & 0x800:
                self.skip(24)
            if flags & 0x2000:
                self.skip(4)
            if flags & 0x20:
                self.bone_ref()
                self.skip(8)
                for _ in range(self.count()):
                    self.bone_ref()
                    limited = self.number()
                    if limited > 1:
                        raise ValueError("invalid IK limit flag")
                    if limited:
                        self.skip(24)
            # Keep roots, visible or interactive controls, IK and inherited transforms.
            if parent == -1 or flags & (0x38 | 0x300 | 0x2000):
                self.used.add(len(records))
            records.append((local, universal, start, after_names, self.pos))
        return records

    def controls(self):
        sizes = (self.morph + 4, self.vertex + 12, None, *([self.vertex + 16] * 5),
                 self.material + 113, self.morph + 4, self.body.size + 25)
        for _ in range(self.count()):
            self.string()
            self.string()
            self.skip(1)
            kind, n = self.number(), self.count()
            if kind >= len(sizes):
                raise ValueError("invalid morph type")
            if kind == 2:
                for _ in range(n):
                    self.bone_ref()
                    self.skip(28)
            else:
                self.skip(sizes[kind] * n)
        for _ in range(self.count()):
            self.string()
            self.string()
            self.skip(1)
            for _ in range(self.count()):
                kind = self.number()
                if kind == 0:
                    self.bone_ref()
                elif kind == 1:
                    self.skip(self.morph)
                else:
                    raise ValueError("invalid display frame target")

    def physics(self, warnings):
        bodies, joints = [], []
        for _ in range(self.count()):
            name = self.string()
            self.string()
            index, group, excluded, shape = self.bone_ref(), self.number(), self.number("H"), self.number()
            size, position, rotation = self.vector(), self.vector(), self.vector()
            mass, linear, angular, bounce, friction, mode = struct.unpack("<5fB", self.take(21))
            if shape > 2 or mode > 2 or group > 15:
                raise ValueError("invalid rigid body shape, mode or collision group")
            bodies.append(dict(name=name, bone_index=index, layer=1 << group, mask=65535 ^ excluded,
                               shape=shape, size=size, position=position, rotation=rotation,
                               mass=mass, linear_damp=linear, angular_damp=angular,
                               bounce=bounce, friction=friction, mode=mode))
        for _ in range(self.count()):
            name = self.string()
            self.string()
            kind = self.number()
            a, b = (self.body.unpack(self.take(self.body.size))[0] for _ in range(2))
            if min(a, b) < -1 or max(a, b) >= len(bodies):
                raise ValueError("joint references missing body")
            if kind > 1 or min(a, b) < 0 or a == b:
                warnings.append(f"Both engines skip unsupported or incomplete joint {name!r}")
            joints.append(dict(name=name, kind=kind, a=a, b=b, position=self.vector(), rotation=self.vector(),
                               linear_min=self.vector(), linear_max=self.vector(),
                               angular_min=self.vector(), angular_max=self.vector(),
                               linear_spring=self.vector(), angular_spring=self.vector()))
        if self.version == 2.1 and self.pos < len(self.data):
            soft_count = self.count()
            if soft_count:
                warnings.append("PMX soft bodies are preserved but omitted in both engines")
            for _ in range(soft_count):
                self.string()
                self.string()
                self.skip(125 + self.material)
                self.skip(self.count() * (self.vertex + self.body.size + 1))
                self.skip(self.count() * self.vertex)
        if self.pos != len(self.data):
            raise ValueError("unexpected trailing PMX data")
        return dict(bodies=bodies, joints=joints)

    def rewrite(self, records, start, end, bones, removed):
        if removed:
            mapping = {}
            for i in range(len(bones)):
                if i not in removed:
                    mapping[i] = len(mapping)
            for offset in self.refs:
                old = self.bone.unpack_from(self.data, offset)[0]
                self.bone.pack_into(self.data, offset, mapping[old])
        out = self.data[:start]
        out.extend(struct.pack("<i", len(bones) - len(removed)))
        for b, (local, _, before, after, stop) in zip(bones, records):
            if b["removed"]:
                continue
            if b["name"] != local:
                text = b["name"].encode(self.encoding)
                out.extend((struct.pack("<i", len(text)) + text) * 2)
                before = after
            out.extend(self.data[before:stop])
        out.extend(self.data[end:])
        return out


def convert(data, args):
    doc = Reader(data)
    doc.geometry()
    start = doc.pos
    records = doc.skeleton()
    end = doc.pos
    doc.controls()
    warnings = []
    physics = doc.physics(warnings)
    if doc.used and max(doc.used) >= len(records):
        raise ValueError("missing bone referenced in PMX")
    names = [r[0] for r in records]
    canonical = set(MMD.values())
    roles = {}
    for i, (local, universal, *_) in enumerate(records):
        if normalized(local) in MMD:
            roles[i] = MMD[normalized(local)]
        elif local in canonical or universal in canonical:
            roles[i] = local if local in canonical else universal
    removed = set(range(len(names))) - doc.used - roles.keys() if args.prune else set()
    bones = plan(names, roles, removed, args.keep_names)
    for body in physics["bodies"]:
        i = body["bone_index"]
        body["bone"] = bones[i]["name"] if i >= 0 else ""
    physics["scale"] = args.scale
    if any(b["mode"] == 2 for b in physics["bodies"]):
        warnings.append("Both engines approximate mode 2 using dynamic bodies")
    model = doc.rewrite(records, start, end, bones, removed)
    return model, dict(format=f"PMX {doc.version}", bones=bones, physics=physics, warnings=warnings)
