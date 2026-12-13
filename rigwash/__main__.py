import argparse
import json
import math
import sys
from pathlib import Path

from . import pmx, vrm


def run(argv=None):
    parser = argparse.ArgumentParser(prog="rigwash", description="Inspect PMX/VRM rigs or write a cleaned copy.")
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="new model path, same extension as input")
    parser.add_argument("--report", type=Path, help="write the name map and engine physics JSON")
    parser.add_argument("--godot", type=Path, help="also copy the Godot 4.5+ importer to a new .gd file")
    parser.add_argument("--unity", type=Path, metavar="DIR", help="copy RigwashPhysics.cs to an existing folder")
    parser.add_argument("--prune", action="store_true", help="remove unreferenced helper leaves")
    parser.add_argument("--keep-names", action="store_true", help="preserve names even on duplicate bones")
    parser.add_argument("--scale", type=float, default=0.08, help="metres per PMX unit (default 0.08)")
    parser.add_argument("--json", action="store_true", help="print the complete report on stdout")
    args = parser.parse_args(argv)
    ext = args.source.suffix.lower()
    if ext not in {".pmx", ".vrm"}:
        parser.error("expected .pmx or .vrm input")
    if not math.isfinite(args.scale) or args.scale <= 0:
        parser.error("scale must be finite and positive")
    paths = []
    unity = args.unity / "RigwashPhysics.cs" if args.unity else None
    for path, suffix in ((args.output, ext), (args.report, ".json"), (args.godot, ".gd"), (unity, ".cs")):
        if path is not None:
            if path.suffix.lower() != suffix:
                parser.error(f"{path} must end in {suffix}")
            if path.exists() or path.is_symlink():
                parser.error(f"will not overwrite {path}")
            if not path.parent.is_dir():
                parser.error(f"missing folder {path.parent}")
            paths.append(path)
    module = pmx if ext == ".pmx" else vrm
    model, report = module.convert(args.source.read_bytes(), args)
    report["version"] = 1
    report["summary"] = dict(
        total=len(report["bones"]),
        renamed=sum(b["name"] != b["original"] for b in report["bones"]),
        removed=sum(b["removed"] for b in report["bones"]),
    )
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    payloads = {args.output: model, args.report: encoded.encode()}
    if args.godot:
        payloads[args.godot] = Path(__file__).with_name("rigwash.gd").read_bytes()
    if unity:
        payloads[unity] = Path(__file__).with_name("RigwashPhysics.cs").read_bytes()
    for path in paths:
        with path.open("xb") as out:
            out.write(payloads[path])
    if args.json:
        print(encoded, end="")
    else:
        mode = "cleaned" if args.output else "preview"
        print(f"{report['format']} {mode}  |  {report['summary']['total']} "
              f"bones/nodes  |  {report['summary']['renamed']} renamed  |  "
              f"{report['summary']['removed']} removed")
        physics = report["physics"]
        print("  ".join(f"{len(physics[k])} {k}" for k in ("bodies", "joints", "springs", "colliders")
                        if k in physics))
        for warning in report["warnings"]:
            print(f"warning: {warning}", file=sys.stderr)


def main():
    try:
        run()
    except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError,
            OverflowError, RecursionError) as exc:
        sys.exit(f"rigwash: {exc}")


if __name__ == "__main__":
    main()
