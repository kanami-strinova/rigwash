## Godot 4.5+. Attach at runtime using preload("res://rigwash.gd").attach(skeleton, path).
extends SkeletonModifier3D

var links: Array[Dictionary] = []


static func attach(skeleton: Skeleton3D, path: String) -> Node:
	var report = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not report is Dictionary or report.get("version") != 1 or not report.has("physics"):
		push_error("Invalid rigwash report: " + path)
		return null
	var physics: Dictionary = report.physics
	if physics.has("springs"):
		return _springs(skeleton, physics)
	var modifier = new()
	skeleton.add_child(modifier)
	modifier._rigid(skeleton, physics)
	return modifier


static func _v(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


static func _springs(skeleton: Skeleton3D, data: Dictionary) -> SpringBoneSimulator3D:
	var sim := SpringBoneSimulator3D.new()
	skeleton.add_child(sim)
	var shapes: Dictionary = {}
	for i in data.colliders.size():
		var c: Dictionary = data.colliders[i]
		var bone := skeleton.find_bone(c.bone)
		if bone < 0:
			push_warning("Missing collider bone: " + str(c.bone))
			continue
		var shape: SpringBoneCollision3D
		var offset := _v(c.offset)
		var rotation := Quaternion.IDENTITY
		if c.has("tail"):
			var capsule := SpringBoneCollisionCapsule3D.new()
			var delta := _v(c.tail) - offset
			offset += delta / 2
			if not delta.is_zero_approx():
				rotation = Quaternion(Vector3.UP, delta.normalized())
			capsule.radius = c.radius
			capsule.height = delta.length() + 2.0 * c.radius
			shape = capsule
		else:
			var sphere := SpringBoneCollisionSphere3D.new()
			sphere.radius = c.radius
			shape = sphere
		sim.add_child(shape)
		shape.bone = bone
		shape.position_offset = offset
		shape.rotation_offset = rotation
		shapes[i] = sim.get_path_to(shape)
	for spring in data.springs:
		var joints: Array = spring.joints
		if joints.size() < 2:
			continue
		var ids: Array[int] = []
		for j in joints:
			var bone := skeleton.find_bone(j.bone)
			if bone < 0 or (not ids.is_empty() and skeleton.get_bone_parent(bone) != ids.back()):
				push_warning("Missing or noncontiguous spring at " + str(j.bone))
				break
			ids.append(bone)
		if ids.size() != joints.size():
			continue
		var s := sim.get_setting_count()
		sim.set_setting_count(s + 1)
		sim.set_root_bone(s, ids.front())
		sim.set_end_bone(s, ids.back())
		sim.set_individual_config(s, true)
		var center := skeleton.find_bone(spring.center_bone)
		if center >= 0:
			sim.set_center_from(s, SpringBoneSimulator3D.CENTER_FROM_BONE)
			sim.set_center_bone(s, center)
		for k in mini(sim.get_joint_count(s), joints.size()):
			var j: Dictionary = joints[k]
			sim.set_joint_radius(s, k, maxf(0, j.radius))
			sim.set_joint_stiffness(s, k, maxf(0, j.stiffness))
			sim.set_joint_drag(s, k, clampf(j.drag, 0, 1))
			sim.set_joint_gravity(s, k, j.gravity)
			var direction := _v(j.direction)
			if not direction.is_zero_approx():
				sim.set_joint_gravity_direction(s, k, direction.normalized())
		sim.set_enable_all_child_collisions(s, false)
		var paths: Array[NodePath] = []
		for index in spring.colliders:
			if shapes.has(int(index)):
				paths.append(shapes[int(index)])
		sim.set_collision_count(s, paths.size())
		for k in paths.size():
			sim.set_collision_path(s, k, paths[k])
	return sim


static func _pose(item: Dictionary, unit: float) -> Transform3D:
	var angles := _v(item.rotation) * Vector3(-1, -1, 1)
	return Transform3D(Basis.from_euler(angles), _v(item.position) * Vector3(1, 1, -1) * unit)


static func _shape(item: Dictionary, unit: float) -> Shape3D:
	var size := (_v(item.size) * unit).max(Vector3.ONE * 0.0001)
	match int(item.shape):
		1:
			var box := BoxShape3D.new()
			box.size = size * 2
			return box
		2:
			var capsule := CapsuleShape3D.new()
			capsule.radius = size.x
			capsule.height = size.y + 2 * size.x
			return capsule
	var sphere := SphereShape3D.new()
	sphere.radius = size.x
	return sphere


func _rigid(skeleton: Skeleton3D, data: Dictionary) -> void:
	var bodies: Array[RigidBody3D] = []
	var unit: float = data.scale
	for item in data.bodies:
		var body := RigidBody3D.new()
		body.name = "Body%d" % bodies.size()
		body.freeze = item.mode == 0
		body.freeze_mode = RigidBody3D.FREEZE_MODE_KINEMATIC
		body.mass = maxf(0.001, item.mass)
		body.linear_damp = maxf(0, item.linear_damp)
		body.angular_damp = maxf(0, item.angular_damp)
		body.collision_layer = int(item.layer)
		body.collision_mask = int(item.mask)
		var material := PhysicsMaterial.new()
		material.bounce = clampf(item.bounce, 0, 1)
		material.friction = clampf(item.friction, 0, 1)
		body.physics_material_override = material
		body.transform = _pose(item, unit)
		var collider := CollisionShape3D.new()
		collider.shape = _shape(item, unit)
		body.add_child(collider)
		add_child(body)
		bodies.append(body)
		var bone := skeleton.find_bone(item.bone)
		if bone >= 0:
			var offset := skeleton.get_bone_global_rest(bone).affine_inverse() * body.transform
			links.append({"body": body, "bone": bone, "offset": offset, "mode": item.mode})
		elif item.bone:
			push_warning("Missing physics bone: " + str(item.bone))
	for item in data.joints:
		if item.kind > 1 or minf(item.a, item.b) < 0 or item.a == item.b:
			continue
		var joint := Generic6DOFJoint3D.new()
		joint.transform = _pose(item, unit)
		add_child(joint)
		joint.node_a = joint.get_path_to(bodies[int(item.a)])
		joint.node_b = joint.get_path_to(bodies[int(item.b)])
		for axis in 3:
			var letter := "xyz"[axis]
			for kind in ["linear", "angular"]:
				var sign_factor := (unit if axis != 2 else -unit) if kind == "linear" else (-1.0 if axis != 2 else 1.0)
				var low: float = item[kind + "_min"][axis] * sign_factor
				var high: float = item[kind + "_max"][axis] * sign_factor
				var suffix := "distance" if kind == "linear" else "angle"
				var prop: String = kind + "_limit_" + letter
				joint.set(prop + "/lower_" + suffix, minf(low, high))
				joint.set(prop + "/upper_" + suffix, maxf(low, high))
				var stiffness: float = item[kind + "_spring"][axis]
				if item.kind == 0 and stiffness > 0:
					joint.set(kind + "_spring_" + letter + "/enabled", true)
					joint.set(kind + "_spring_" + letter + "/stiffness", stiffness)


func _process_modification() -> void:
	var skeleton := get_skeleton()
	for link in links:
		var pose := skeleton.get_bone_global_pose(link.bone)
		if link.mode == 0:
			link.body.transform = pose * link.offset
		else:
			var target: Transform3D = link.body.transform * link.offset.affine_inverse()
			if link.mode == 2:
				target.origin = pose.origin
			skeleton.set_bone_global_pose(link.bone, target)
