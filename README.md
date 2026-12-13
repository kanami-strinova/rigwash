# rigwash

Clean a PMX or VRM skeleton from the terminal and bring its physics into Godot or Unity. Preview the changes, save a separate model, and keep an index-by-index record of what changed.

**Python 3.10+** · **No third-party Python dependencies** · **Godot 4.5+** · **Unity 2022.3**

[简体中文](#中文快速上手)

## Try it on a tiny rig

Run these commands from a checkout. The example builds a triangle with two linked bodies and a hidden, unused leaf bone. You can inspect every byte of its construction in [make_demo.py](examples/make_demo.py).

```sh
python examples/make_demo.py
python -m rigwash demo.pmx --prune
```

```text
PMX 2.0 preview  |  3 bones/nodes  |  2 renamed  |  1 removed
2 bodies  1 joints
```

The preview plans to rename `下半身` to `Hips` and `頭` to `Head`. It also finds an unused bone between them in the file. Removing that bone shifts the head from index 2 to 1, so rigwash updates its skin weights, morph, display frame and rigid body references.

```sh
python -m rigwash demo.pmx --prune -o clean.pmx --report demo.rig.json --godot rigwash.gd
```

Every output path must be new. The input stays untouched. Use `python -m pip install .` for the shorter `rigwash` command.

## Clean your own rig

```sh
rigwash avatar.vrm --json
rigwash avatar.vrm -o avatar.clean.vrm --report avatar.rig.json
rigwash dancer.pmx --keep-names --prune -o dancer.clean.pmx --report dancer.rig.json
```

| Option | Behavior |
| --- | --- |
| `-o FILE` | Save a copy in the input format. With no output flags, the command only previews changes. |
| `--keep-names` | Retain original names. Useful for external motion clips that bind by name. |
| `--prune` | Opt in to one pass of conservative leaf cleanup. |
| `--json` | Print the full report to stdout for scripts. |
| `--report FILE.json` | Write the original index, before and after names, removal flag and physics data. |
| `--godot FILE.gd` | Copy the [runtime importer](rigwash/rigwash.gd) into an existing project directory. Do this once per project. |
| `--unity DIR` | Copy [RigwashPhysics.cs](rigwash/RigwashPhysics.cs) into an existing Unity scripts directory. |
| `--scale NUMBER` | Set metres per PMX unit in either engine. The default is 0.08. Match the scale used by your model importer. |

The report always describes the **planned output**. To attach physics to a model with its original names, generate the report with `--keep-names` and leave pruning off. Keep the cleaned model next to its source if it references external textures.

### How cleanup works

- **PMX 2.0 and 2.1** use exact [Japanese bone aliases](rigwash/names.py), including full-width digits and common finger names. Changed names replace both local and universal fields. Unknown names are generally retained. Empty names and collisions receive deterministic names. Pruning preserves roots, mapped humanoid bones, visible controls, IK, inheritance and every referenced bone, even a zero-weight index. Bone indices are rewritten in place within their original byte width. Mesh, textures and soft-body records stay in the model.
- **VRM 0.x and 1.0** use the file's declared humanoid roles. Rigwash normalizes humanoid and spring bindings, preserving unrelated node names. Pruning detaches unreferenced leaf markers such as `Hair_end`, `dummy` and `unused.001` from their parents. It leaves the original node table and binary chunks intact so indices stay stable. Skin joints, animated nodes, physics targets and other known bindings are protected. Unknown declared extensions disable pruning. The node count includes non-bone nodes.

Check the report before replacing an asset in your pipeline. External animations, custom metadata and engine-specific name changes cannot be inferred from a single file.

## Use the physics in Godot

Import the character with your usual PMX or VRM importer. Keep its skeleton names and rest pose consistent with the rigwash output. Disable any duplicate physics that importer created. Put the generated script and JSON in the project and call `attach` once after the skeleton enters the scene tree.

```gdscript
extends Node3D

const RigWash = preload("res://rigwash.gd")
@export var skeleton: Skeleton3D

func _ready() -> void:
    RigWash.attach(skeleton, "res://avatar.rig.json")
```

Assign the imported `Skeleton3D` in the inspector. Include `*.rig.json` in your export preset's non-resource file filter for packaged builds.

| Source | Runtime nodes and conversion |
| --- | --- |
| PMX | `RigidBody3D` with sphere, box or capsule shapes, groups, masks, damping, friction and bounce. `Generic6DOFJoint3D` receives axis limits and spring stiffness. A skeleton modifier synchronizes bodies with the matching bones. PMX positions flip Z. |
| VRM | `SpringBoneSimulator3D` with per-joint drag, stiffness, gravity, hit radius, sphere or capsule colliders and collider groups. Contiguous parent-child chains are required. |

## Use the physics in Unity

Run this from your Unity project directory after installing the Python package. Put the source model outside `Assets` to avoid importing it twice.

```sh
rigwash avatar.vrm -o Assets/clean.vrm --report Assets/avatar.rig.json --unity Assets
```

1. Import the cleaned character with your usual importer. Disable any existing physics on those chains and keep the skeleton transforms accessible.
2. Add **Rigwash Physics** to the character root. Drag the JSON TextAsset into **Report**. Start with unit scale, the original rest pose and unique bone names.
3. Enter Play mode. The component constructs the runtime simulation without modifying the prefab. For subsequent exports, omit `--unity` to reuse the script.

PMX creates child rigid bodies, collision shapes, pairwise collision exclusions and [ConfigurableJoint](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/ConfigurableJoint.html) constraints. PMX vectors use the input axes. Unity shares one distance across limited linear axes, uses symmetric Y/Z angle limits and shares Y/Z spring strength. The component approximates these with the largest corresponding extents or stiffness.

VRM uses a lightweight Verlet simulation in `LateUpdate` with gravity, drag, stiffness, optional centers, spheres and capsules. The **Mirror Vrm X** toggle reflects gravity and collider offsets for importers that flip X. Turn it off if your importer preserves those axes. Avoid enabling a second spring solver on the same bones.

### Limits for both engines

The scripts build runtime physics on an existing skeleton. They do not import mesh geometry or retarget motion. PMX mode 2 uses a dynamic body with rotation-only pose transfer. Soft bodies and joint types other than 6DOF are skipped. VRM 0.x chains stop at forks, and missing bones or gaps can skip a chain. Match your importer's orientation, especially for older VRM files. Different solvers and timestep settings can require tuning stiffness, damping and collisions.

## Tests

```sh
python -m unittest discover -s tests -v
```

Set `GODOT` to an absolute path to the Godot 4.5+ executable to include the headless engine test. Set `UNITY_DATA` to Unity's `Editor/Data` directory with the bundled Mono compiler to compile the C# component against the engine libraries. The Unity check covers compilation only. Play mode behavior still needs verification. The suite generates synthetic fixtures, checks reindexing across three PMX index sizes and two encodings, exercises both VRM versions and verifies the Godot importer against an actual skeleton. No character assets are bundled.

Format references include the [PMX layout notes](https://gist.github.com/felixjones/f8a06bd48f9da9a4539f), [VRM specifications](https://github.com/vrm-c/vrm-specification), [Godot spring simulator](https://docs.godotengine.org/en/stable/classes/class_springbonesimulator3d.html) and [Godot 6DOF joint](https://docs.godotengine.org/en/stable/classes/class_generic6dofjoint3d.html).

[MIT license](LICENSE)

## 中文快速上手

需要 Python 3.10+，在项目目录执行 `python -m pip install .`。先运行 `python examples/make_demo.py` 生成最小示例，再用 `rigwash demo.pmx --prune` 预览骨骼清理结果。以下命令会创建模型副本、索引与物理报告、Godot 导入脚本，已有文件不会被覆盖。

```sh
rigwash demo.pmx --prune -o clean.pmx --report demo.rig.json --godot rigwash.gd
```

在 Unity 项目目录可改用 `--unity Assets` 导出 C# 组件。两种引擎都需要已导入且骨骼名称对应的模型。若已有动作依赖原骨名，请加 `--keep-names`，先在副本上检查。Godot 4.5.1 已通过无头运行测试，Unity 脚本仅用团结引擎 2022.3.62t6 的程序集做过编译检查，尚未验证播放模式。
