from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest

from examples.make_demo import pmx as demo
from rigwash import pmx, vrm
from rigwash.__main__ import run

CLEAN = SimpleNamespace(keep_names=False, prune=True, scale=0.08)
KEEP = SimpleNamespace(keep_names=True, prune=False, scale=1)
TAIL = struct.pack("<I4s4s", 4, b"BIN\x00", b"test")


def avatar(legacy=False):
    nodes = [{"name": "base", "children": [1, 3, 4]},
             {"name": "髪", "children": [2]}, {"name": "Hair_end"},
             {"name": "unused"}, {"name": "dummy"}]
    if legacy:
        ext = {"VRM": {"humanoid": {"humanBones": [{"bone": "hips", "node": 0}]},
                       "secondaryAnimation": {
                           "boneGroups": [{"bones": [1], "stiffiness": 2.5, "colliderGroups": [0]}],
                           "colliderGroups": [{"node": 0, "colliders": [{"radius": 0.4, "offset":
                                              {"x": 0, "y": 1, "z": 0}}]}]}}}
    else:
        ext = {"VRMC_vrm": {"humanoid": {"humanBones": {"hips": {"node": 0}}}},
               "VRMC_springBone": {
                   "springs": [{"joints": [{"node": 1, "stiffness": 2.5}, {"node": 2}],
                                "center": 0, "colliderGroups": [0]}],
                   "colliders": [{"node": 0, "shape": {"capsule": {"radius": 0.4, "tail": [0, 1, 0]}}}],
                   "colliderGroups": [{"colliders": [0]}]}}
    return dict(asset=dict(version="2.0"), nodes=nodes, extensions=ext, skins=[dict(joints=[0, 4])])


class PmxTest(unittest.TestCase):
    def test_round_trip(self):
        for width in [1, 2, 4]:
            for enc in ["utf-8", "utf-16le"]:
                for v in [2.0, 2.1]:
                    data = demo(enc, width, v)
                    copied, _ = pmx.convert(data, KEEP)
                    self.assertEqual(copied, data)
                    clean, report = pmx.convert(data, CLEAN)
                    self.assertTrue(report["bones"][1]["removed"])
                    self.assertEqual(report["physics"]["bodies"][1]["bone"], "Head")
                    again, report = pmx.convert(clean, CLEAN)
                    self.assertEqual(again, clean)
                    self.assertEqual(report["physics"]["bodies"][1]["bone_index"], 1)
                    self.assertEqual([b["name"] for b in report["bones"]], ["Hips", "Head"])
                    self.assertEqual(report["physics"]["joints"][0]["angular_spring"], (4, 5, 6))

    def test_weight_protects_hidden_leaf(self):
        data = bytearray(demo())
        r = pmx.Reader(data)
        r.geometry()
        data[r.refs[0]] = 1
        _, report = pmx.convert(data, CLEAN)
        self.assertFalse(report["bones"][1]["removed"])

    def test_invalid_reference(self):
        data = bytearray(demo())
        r = pmx.Reader(data)
        r.geometry()
        data[r.refs[0]] = 7
        with self.assertRaises(ValueError):
            pmx.convert(data, CLEAN)

    def test_truncated_data(self):
        data = demo()
        for n in range(0, len(data), 7):
            with self.assertRaises(ValueError):
                pmx.convert(data[:n], CLEAN)


class VrmTest(unittest.TestCase):
    def test_versions_and_binary_preservation(self):
        for legacy in [True, False]:
            model = vrm.pack(avatar(legacy), TAIL)
            cleaned, report = vrm.convert(model, CLEAN)
            root, binary = vrm.unpack(cleaned)
            self.assertEqual(binary, TAIL)
            self.assertEqual(root["nodes"][0], {"name": "Hips", "children": [1, 4]})
            self.assertTrue(report["bones"][3]["removed"])
            self.assertEqual(report["physics"]["colliders"][0]["bone"], "Hips")
            self.assertEqual(report["physics"]["springs"][0]["joints"][0]["stiffness"], 2.5)
            self.assertEqual(vrm.convert(cleaned, CLEAN)[0], cleaned)

    def test_animated_leaf_protected(self):
        root = avatar()
        root["animations"] = [{"channels": [{"target": {"node": 3}}]}]
        _, report = vrm.convert(vrm.pack(root, TAIL), CLEAN)
        self.assertFalse(report["bones"][3]["removed"])

    def test_duplicate_name_reserves_mesh(self):
        root = avatar()
        root["nodes"][4]["name"] = "Hips"
        _, report = vrm.convert(vrm.pack(root, TAIL), CLEAN)
        self.assertEqual(report["bones"][0]["name"], "Hips_2")
        self.assertEqual(report["bones"][4]["name"], "Hips")

    def test_unknown_extension_skips_pruning(self):
        root = avatar()
        root["extensions"]["VENDOR_animation"] = {"driven": 3}
        _, report = vrm.convert(vrm.pack(root, TAIL), CLEAN)
        self.assertFalse(report["bones"][3]["removed"])
        self.assertTrue(report["warnings"])

    def test_reject_cycles_and_truncation(self):
        root = avatar()
        root["nodes"][2]["children"] = [0]
        with self.assertRaises(ValueError):
            vrm.convert(vrm.pack(root, TAIL), CLEAN)
        with self.assertRaises(ValueError):
            vrm.convert(vrm.pack(root, TAIL)[:-1], CLEAN)


class CliTest(unittest.TestCase):
    def test_preview_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as stream:
            source, dest = Path(tmp) / "src.pmx", Path(tmp) / "clean.pmx"
            source.write_bytes(demo())
            run([str(source), "--prune", "--json"])
            self.assertEqual(json.loads(stream.getvalue())["summary"]["removed"], 1)
            self.assertEqual(list(Path(tmp).iterdir()), [source])
            run([str(source), "-o", str(dest)])
            for path in (source, dest):
                with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                    run([str(source), "-o", str(path)])
            self.assertEqual(source.read_bytes(), demo())


if __name__ == "__main__":
    unittest.main()
