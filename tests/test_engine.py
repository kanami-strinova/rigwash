"""Optional Godot smoke test. Set GODOT to the engine executable path."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from examples.make_demo import pmx
from rigwash.__main__ import run
from rigwash.vrm import pack
from test_rigwash import avatar, TAIL


class UnityTest(unittest.TestCase):
    def test_export_component(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            tmp = Path(folder)
            model = tmp / "avatar.vrm"
            model.write_bytes(pack(avatar(), TAIL))
            run([str(model), "--report", str(tmp / "avatar.json"), "--unity", str(tmp)])
            component = tmp / "RigwashPhysics.cs"
            source = Path(__file__).resolve().parents[1] / "rigwash" / component.name
            self.assertEqual(component.read_bytes(), source.read_bytes())

    @unittest.skipUnless(os.environ.get("UNITY_DATA"), "set UNITY_DATA for the Unity compile test")
    def test_compile_component(self):
        data = Path(os.environ["UNITY_DATA"])
        mono = data / "MonoBleedingEdge"
        lib = mono / "lib" / "mono" / "4.5"
        managed = data / "Managed" / "UnityEngine"
        refs = [lib / "Facades" / "netstandard.dll"]
        refs += [managed / f"UnityEngine.{name}Module.dll" for name in ("Core", "Physics", "JSONSerialize")]
        src = Path(__file__).resolve().parents[1] / "rigwash" / "RigwashPhysics.cs"
        with tempfile.TemporaryDirectory() as folder:
            exe = "mono.exe" if os.name == "nt" else "mono"
            cmd = [str(mono / "bin" / exe), str(lib / "csc.exe"), "/nologo", "/target:library",
                   "/out:RigwashPhysics.dll", *[f"/r:{item}" for item in refs], str(src)]
            result = subprocess.run(cmd, cwd=folder, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((Path(folder) / "RigwashPhysics.dll").is_file())


@unittest.skipUnless(os.environ.get("GODOT"), "set GODOT to run the engine smoke test")
class EngineTest(unittest.TestCase):
    def test_import(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            tmp = Path(folder)
            shutil.copy(Path(__file__).with_name("smoke.gd"), tmp)
            (tmp / "project.godot").write_text("config_version=5\n", encoding="utf-8")
            for ext, data in [("pmx", pmx()), ("vrm", pack(avatar(), TAIL))]:
                model = tmp / f"model.{ext}"
                model.write_bytes(data)
                output = tmp / f"{ext}.json"
                args = ["--godot", str(tmp / "rigwash.gd")] if ext == "pmx" else []
                run([str(model), "--report", str(output), "--prune", *args])
            result = subprocess.run([os.environ["GODOT"], "--headless", "--path", str(tmp),
                                     "--script", "smoke.gd", "--quit-after", "20"],
                                    capture_output=True, timeout=30, encoding="utf-8", errors="replace")
            log = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, log)
            self.assertNotIn("ERROR:", log, log)
            self.assertIn("Rigwash engine test passed", log, log)
