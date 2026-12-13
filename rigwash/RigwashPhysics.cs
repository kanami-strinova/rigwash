using System;
using System.Collections.Generic;
using UnityEngine;

/// Runtime importer for a version 1 rigwash report. Put this component on the model root.
[DisallowMultipleComponent]
public sealed class RigwashPhysics : MonoBehaviour
{
    public TextAsset report;
    [Tooltip("Flip the X axis of VRM gravity and collider offsets to match the imported skeleton.")]
    public bool mirrorVrmX = true;

#pragma warning disable 0649 // Populated via Unity's JsonUtility.
    [Serializable] class Report { public int version; public string format; public PhysicsData physics; }
    [Serializable] class PhysicsData
    {
        public float scale;
        public Body[] bodies;
        public Constraint[] joints;
        public Spring[] springs;
        public Obstacle[] colliders;
    }
    [Serializable] class Body
    {
        public string bone;
        public int mode, shape, layer, mask;
        public float mass, linear_damp, angular_damp, bounce, friction;
        public float[] position, rotation, size;
    }
    [Serializable] class Constraint
    {
        public int a, b, kind;
        public float[] position, rotation, linear_min, linear_max, angular_min, angular_max;
        public float[] linear_spring, angular_spring;
    }
    [Serializable] class Spring
    {
        public string center_bone;
        public Segment[] joints;
        public int[] colliders;
    }
    [Serializable] class Segment
    {
        public string bone;
        public float radius, drag, gravity, stiffness;
        public float[] direction;
    }
    [Serializable] class Obstacle
    {
        public string bone;
        public float[] offset, tail;
        public float radius;
    }
#pragma warning restore 0649

    readonly Dictionary<string, Transform> bones = new Dictionary<string, Transform>();
    readonly List<Binding> bindings = new List<Binding>();
    readonly List<Particle> particles = new List<Particle>();
    readonly List<PhysicMaterial> materials = new List<PhysicMaterial>();
    Transform container;

    static Vector3 V(float[] v) => new Vector3(v[0], v[1], v[2]);
    Vector3 Vrm(float[] v) => new Vector3(mirrorVrmX ? -v[0] : v[0], v[1], v[2]);
    Transform Bone(string key)
    {
        if (string.IsNullOrEmpty(key)) return null;
        if (bones.TryGetValue(key, out var bone) && bone) return bone;
        Debug.LogWarning("Rigwash: missing or ambiguous bone " + key, this);
        return null;
    }

    void Start()
    {
        if (!report) { Debug.LogError("Rigwash requires a JSON TextAsset", this); return; }
        var doc = JsonUtility.FromJson<Report>(report.text);
        if (doc == null || doc.version != 1 || doc.physics == null || doc.format == null)
        {
            Debug.LogError("Unsupported rigwash report", this);
            return;
        }
        foreach (var bone in GetComponentsInChildren<Transform>(true))
            bones[bone.name] = bones.ContainsKey(bone.name) ? null : bone;
        if (doc.format.StartsWith("PMX")) BuildBodies(doc.physics);
        else if (doc.format.StartsWith("VRM")) BuildSprings(doc.physics);
        else Debug.LogError("Unrecognized rigwash model format", this);
    }

    sealed class Binding
    {
        public Transform bone;
        public Rigidbody body;
        public int mode;
        public Vector3 offset;
        public Quaternion rotation;
    }

    void BuildBodies(PhysicsData p)
    {
        container = new GameObject("Rigwash Physics").transform;
        container.SetParent(transform, false);
        var bodies = new Rigidbody[p.bodies.Length];
        var colliders = new Collider[bodies.Length];
        for (int i = 0; i < bodies.Length; i++)
        {
            var d = p.bodies[i];
            var obj = new GameObject("Body " + i);
            obj.transform.SetParent(container, false);
            obj.transform.localPosition = V(d.position) * p.scale;
            obj.transform.localRotation = Quaternion.Euler(V(d.rotation) * Mathf.Rad2Deg);
            var rb = bodies[i] = obj.AddComponent<Rigidbody>();
            rb.isKinematic = d.mode == 0;
            rb.mass = Mathf.Max(0.001f, d.mass);
            rb.drag = Mathf.Max(0, d.linear_damp);
            rb.angularDrag = Mathf.Max(0, d.angular_damp);
            var size = Vector3.Max(V(d.size) * p.scale, Vector3.one * 0.0001f);
            Collider c;
            if (d.shape == 1)
            {
                var box = obj.AddComponent<BoxCollider>();
                box.size = size * 2;
                c = box;
            }
            else if (d.shape == 2)
            {
                var cap = obj.AddComponent<CapsuleCollider>();
                cap.radius = size.x;
                cap.height = size.y + size.x * 2;
                c = cap;
            }
            else
            {
                var sphere = obj.AddComponent<SphereCollider>();
                sphere.radius = size.x;
                c = sphere;
            }
            var material = new PhysicMaterial {
                dynamicFriction = Mathf.Clamp01(d.friction), staticFriction = Mathf.Clamp01(d.friction),
                bounciness = Mathf.Clamp01(d.bounce)
            };
            materials.Add(material);
            c.sharedMaterial = material;
            colliders[i] = c;
            for (int k = 0; k < i; k++)
            {
                var other = p.bodies[k];
                if ((other.mask & d.layer) == 0 || (d.mask & other.layer) == 0)
                    Physics.IgnoreCollision(c, colliders[k]);
            }
            var bone = Bone(d.bone);
            if (!bone) continue;
            bindings.Add(new Binding {
                body = rb, bone = bone, mode = d.mode,
                offset = bone.InverseTransformPoint(rb.position),
                rotation = Quaternion.Inverse(bone.rotation) * rb.rotation
            });
        }
        foreach (var d in p.joints)
        {
            if (d.kind > 1 || d.a < 0 || d.b < 0 || d.a == d.b) continue;
            var anchor = transform.TransformPoint(V(d.position) * p.scale);
            var joint = bodies[d.b].gameObject.AddComponent<ConfigurableJoint>();
            joint.connectedBody = bodies[d.a];
            joint.autoConfigureConnectedAnchor = false;
            joint.anchor = joint.transform.InverseTransformPoint(anchor);
            joint.connectedAnchor = joint.connectedBody.transform.InverseTransformPoint(anchor);
            var frame = Quaternion.Inverse(joint.transform.rotation) * transform.rotation *
                        Quaternion.Euler(V(d.rotation) * Mathf.Rad2Deg);
            joint.axis = frame * Vector3.right;
            joint.secondaryAxis = frame * Vector3.up;
            var distances = Extents(d.linear_min, d.linear_max) * p.scale;
            joint.xMotion = Motion(distances.x);
            joint.yMotion = Motion(distances.y);
            joint.zMotion = Motion(distances.z);
            joint.linearLimit = Limit(Mathf.Max(distances.x, Mathf.Max(distances.y, distances.z)));
            var angles = Extents(d.angular_min, d.angular_max) * Mathf.Rad2Deg;
            joint.angularXMotion = Motion(angles.x);
            joint.angularYMotion = Motion(angles.y);
            joint.angularZMotion = Motion(angles.z);
            joint.lowAngularXLimit = Limit(Mathf.Clamp(d.angular_min[0] * Mathf.Rad2Deg, -177, 177));
            joint.highAngularXLimit = Limit(Mathf.Clamp(d.angular_max[0] * Mathf.Rad2Deg, -177, 177));
            joint.angularYLimit = Limit(Mathf.Min(177, angles.y));
            joint.angularZLimit = Limit(Mathf.Min(177, angles.z));
            if (d.kind != 0) continue;
            joint.xDrive = Drive(d.linear_spring[0]);
            joint.yDrive = Drive(d.linear_spring[1]);
            joint.zDrive = Drive(d.linear_spring[2]);
            joint.angularXDrive = Drive(d.angular_spring[0]);
            joint.angularYZDrive = Drive(Mathf.Max(d.angular_spring[1], d.angular_spring[2]));
        }
    }

    static Vector3 Extents(float[] lo, float[] hi) => Vector3.Max(-V(lo), V(hi));
    static ConfigurableJointMotion Motion(float v) =>
        v > 0.00001f ? ConfigurableJointMotion.Limited : ConfigurableJointMotion.Locked;
    static SoftJointLimit Limit(float v) => new SoftJointLimit { limit = v };
    static JointDrive Drive(float v) => new JointDrive {
        positionSpring = Mathf.Max(0, v), maximumForce = float.MaxValue
    };

    void FixedUpdate()
    {
        foreach (var link in bindings)
        {
            if (link.mode != 0) continue;
            link.body.MovePosition(link.bone.TransformPoint(link.offset));
            link.body.MoveRotation(link.bone.rotation * link.rotation);
        }
    }

    struct Shield
    {
        public Transform bone;
        public Vector3 a, b;
        public float radius;

        public Vector3 Push(Vector3 tail, float extra)
        {
            var start = bone.TransformPoint(a);
            var axis = bone.TransformPoint(b) - start;
            float u = Mathf.Clamp01(Vector3.Dot(tail - start, axis) / Mathf.Max(1e-10f, axis.sqrMagnitude));
            var point = start + axis * u;
            var diff = tail - point;
            float distance = radius + extra;
            if (diff.sqrMagnitude >= distance * distance) return tail;
            return point + (diff.sqrMagnitude > 1e-10f ? diff.normalized : bone.up) * distance;
        }
    }

    sealed class Particle
    {
        public Transform bone, tip, center;
        public Quaternion baseRotation;
        public Vector3 previous, current, gravity;
        public Segment segment;
        public List<Shield> shields;
        public Vector3 Local(Vector3 world) => center ? center.InverseTransformPoint(world) : world;
        public Vector3 World(Vector3 local) => center ? center.TransformPoint(local) : local;
    }

    void BuildSprings(PhysicsData p)
    {
        foreach (var s in p.springs)
        {
            var center = Bone(s.center_bone);
            var shields = new List<Shield>();
            foreach (var index in s.colliders)
            {
                var c = p.colliders[index];
                var target = Bone(c.bone);
                if (target) shields.Add(new Shield {
                    bone = target, radius = c.radius, a = Vrm(c.offset),
                    b = c.tail != null && c.tail.Length == 3 ? Vrm(c.tail) : Vrm(c.offset)
                });
            }
            for (int i = 0; i + 1 < s.joints.Length; i++)
            {
                var d = s.joints[i];
                var bone = Bone(d.bone);
                var tip = Bone(s.joints[i + 1].bone);
                if (!bone || !tip || tip.parent != bone) continue;
                var point = new Particle {
                    bone = bone, tip = tip, center = center, segment = d, shields = shields,
                    baseRotation = bone.localRotation, gravity = Vrm(d.direction).normalized * d.gravity
                };
                point.previous = point.current = point.Local(tip.position);
                particles.Add(point);
            }
        }
    }

    // Restore the previous animation pose before Unity evaluates this frame's animator.
    void Update()
    {
        foreach (var p in particles) p.bone.localRotation = p.baseRotation;
    }

    void LateUpdate()
    {
        foreach (var link in bindings)
        {
            if (link.mode == 0) continue;
            var b = link.bone;
            b.rotation = link.body.rotation * Quaternion.Inverse(link.rotation);
            if (link.mode == 1) b.position = link.body.position - b.TransformVector(link.offset);
        }
        float dt = Mathf.Min(Time.deltaTime, 1f / 30f);
        if (dt <= 0) return;
        foreach (var p in particles)
        {
            var b = p.bone;
            p.baseRotation = b.localRotation;
            var axis = p.tip.position - b.position;
            if (axis.sqrMagnitude < 1e-10f) continue;
            var tail = p.World(p.current);
            var inertia = (tail - p.World(p.previous)) * Mathf.Pow(1 - Mathf.Clamp01(p.segment.drag), dt * 60);
            tail += inertia + dt * (axis.normalized * p.segment.stiffness + p.gravity);
            tail = b.position + (tail - b.position).normalized * axis.magnitude;
            foreach (var shield in p.shields)
            {
                tail = shield.Push(tail, p.segment.radius);
                tail = b.position + (tail - b.position).normalized * axis.magnitude;
            }
            p.previous = p.current;
            p.current = p.Local(tail);
            b.rotation = Quaternion.FromToRotation(axis, tail - b.position) * b.rotation;
        }
    }

    void OnDestroy()
    {
        if (container) Destroy(container.gameObject);
        foreach (var material in materials) Destroy(material);
    }
}
