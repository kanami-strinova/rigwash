extends SceneTree

const RigWash = preload("res://rigwash.gd")


func _initialize():
	call_deferred("_test")


func _test():
	var skeleton := Skeleton3D.new()
	root.add_child(skeleton)
	for label in ["Hips", "Head", "髪", "Hair_end"]:
		var i := skeleton.add_bone(label)
		skeleton.set_bone_parent(i, i - 1)
		skeleton.set_bone_rest(i, Transform3D(Basis.IDENTITY, Vector3.UP * 0.16))
	skeleton.reset_bone_poses()
	var rigid := RigWash.attach(skeleton, "res://pmx.json")
	assert(rigid.get_child_count() == 3)
	assert(rigid.get_child(0).freeze)
	assert(is_equal_approx(rigid.get_child(1).position.y, 0.16))
	assert(rigid.get_child(2) is Generic6DOFJoint3D)
	assert(is_equal_approx(rigid.get_child(2).get("angular_spring_y/stiffness"), 5))
	var sim := RigWash.attach(skeleton, "res://vrm.json") as SpringBoneSimulator3D
	assert(sim.get_setting_count() == 1)
	assert(sim.get_joint_count(0) >= 1)
	assert(sim.get_collision_count(0) == 1)
	assert(sim.get_child(0) is SpringBoneCollisionCapsule3D)
	assert(is_equal_approx(sim.get_joint_stiffness(0, 0), 2.5))
	await physics_frame
	print("Rigwash engine test passed")
	quit()
