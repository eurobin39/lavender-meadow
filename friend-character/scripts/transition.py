"""Synchronize both measured gaits over one accelerating stride."""

import math

import bpy
import numpy as np
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree


def smoothstep(t):
    return t * t * (3.0 - 2.0 * t)


def map_frames(curve, samples):
    """Use Blender's built-in frame driver so the saved scene needs no scripts."""
    for modifier in list(curve.modifiers):
        curve.modifiers.remove(modifier)
    curve.driver.expression = "frame"
    for frame, value in samples:
        key = curve.keyframe_points.insert(float(frame), float(value), options={"FAST"})
        key.interpolation = "LINEAR"
    curve.extrapolation = "CONSTANT"
    curve.update()


def native_actions(scene, clips):
    """Keep clip durations in seconds when editing or playing the 48 Hz scene."""
    source_fps = scene.render.fps / scene.render.fps_base
    scene.render.fps = 48
    scene.render.fps_base = 1.0
    scale = scene.render.fps / source_fps
    for clip in clips.values():
        action = clip["action"]
        start = action.frame_range[0]
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:
                            x, left, right = key.co.x, key.handle_left.x, key.handle_right.x
                            key.co.x = (x - start) * scale
                            key.handle_left.x = (left - start) * scale
                            key.handle_right.x = (right - start) * scale
                        curve.update()
        clip["frames"] = round(clip["frames"] * scale)


def phase_during(u, length, walk, run):
    # Integrate a smooth cadence ramp. A subframe rounding correction makes
    # the outgoing left strike land exactly on the next recorded left strike.
    first, last = length / walk, length / run
    integral = u**3 - 0.5 * u**4
    correction = 1.0 - 0.5 * (first + last)
    return first * u + (last - first) * integral + correction * u**3 * (10 + u * (-15 + 6 * u))


def distance_at(frame, first, length, walk_speed, run_speed, fps):
    before = min(frame - 1, first - 1)
    u = min(1.0, max(0.0, (frame - first) / length))
    after = max(0.0, frame - first - length)
    return (
        walk_speed * (before + length * u)
        + (run_speed - walk_speed) * length * (u**3 - 0.5 * u**4)
        + run_speed * after
    ) / fps


def set_strip_curve(strip, prop, samples):
    for frame, value in samples:
        setattr(strip, prop, float(value))
        strip.keyframe_insert(prop, frame=float(frame))
    curve = next(curve for curve in strip.fcurves if curve.data_path == prop)
    for key in curve.keyframe_points:
        key.interpolation = "LINEAR"
    curve.update()


def phase_strips(walk, run, start, length, end, clips):
    w, r = clips["Walk"]["frames"], clips["Run"]["frames"]
    walk.use_animated_time = run.use_animated_time = True
    walk.use_animated_time_cyclic = run.use_animated_time_cyclic = True
    run.use_animated_influence = True
    times = np.linspace(start, start + length, length * 2 + 1)
    walk_keys = [(1, 0.0)]
    run_keys, weights = [], []
    for frame in times:
        u = (frame - start) / length
        p = phase_during(u, length, w, r)
        for label, keys, base, span in [
            ("Walk", walk_keys, start - 1, w),
            ("Run", run_keys, 0.0, r),
        ]:
            # Align the independent right-foot strikes as well as both left strikes.
            strike = clips[label]["contacts"]["rightStrike"]
            side_phase = p + (strike - 0.5) * math.sin(math.pi * p) ** 2
            keys.append((frame, base + span * side_phase))
        weights.append((frame, smoothstep(u)))
    run_keys.append((end + 1, r + end + 1 - start - length))
    set_strip_curve(walk, "strip_time", walk_keys)
    set_strip_curve(run, "strip_time", run_keys)
    set_strip_curve(run, "influence", weights)


def ground_transition(scene, arm, mesh, start, length, clips):
    """Keep pressure on the supporting outsole through the shared stride.

    Rolling contact changes material points at heel strike and toe-off. Follow
    their measured displacements, letting the body travel freely in flight.
    """
    sides = [
        np.array([v.index for v in mesh.data.vertices if sign * v.co.x > 0 and v.co.z < 0.045])
        for sign in (1, -1)
    ]
    raw = np.empty(3 * len(mesh.data.vertices), dtype=np.float32)
    graph = bpy.context.evaluated_depsgraph_get()
    ticks = length * 4
    times = np.linspace(start, start + length, ticks + 1)
    positions = [[], []]
    for frame in times:
        scene.frame_set(int(frame), subframe=frame % 1.0)
        drawn = mesh.evaluated_get(graph)
        drawn.data.vertices.foreach_get("co", raw)
        mat = np.array(drawn.matrix_world)
        for indices, points in zip(sides, positions):
            points.append(raw.reshape(-1, 3)[indices] @ mat[:3, :3].T + mat[:3, 3])

    shoes = [np.array(side) for side in positions]
    heights = np.array([points[:, :, 2].min(axis=1) for points in shoes])
    offsets = np.zeros((len(times), 3))
    walk, run = clips["Walk"], clips["Run"]
    for i in range(1, len(times)):
        u = (i - 0.5) / ticks
        phase = phase_during(u, length, walk["frames"], run["frames"])
        blend = smoothstep(u)
        stance = (1 - blend) * walk["contacts"]["stance"] + blend * run["contacts"]["stance"]
        shifts, weights = [], []
        for side in range(2):
            age = (phase - 0.5 * side + 0.065) % 1.0 - 0.065
            if age <= -0.055 or age >= stance + 0.03:
                continue
            shoe = shoes[side]
            middle = 0.5 * (shoe[i] + shoe[i - 1])
            z = middle[:, 2]
            # In the blended pose the heel can meet the ground just before
            # its nominal marker. Begin the pressure transfer at that measured
            # landing and release it as the old shoe lifts.
            contact = smoothstep(min(1.0, (age + 0.055) / 0.055))
            contact *= smoothstep(min(1.0, (stance + 0.03 - age) / 0.06))
            contact *= smoothstep(min(1.0, max(0.0, (0.010 - z.min()) / 0.008)))
            sole = z <= z.min() + 0.0014
            shifts.append(np.median((shoe[i] - shoe[i - 1])[sole, :2], axis=0))
            weights.append(contact)
        step = np.zeros(2)
        if sum(weights) > 1e-8:
            step = np.average(shifts, weights=weights, axis=0) * max(weights)
        envelope = smoothstep(min(1.0, u / 0.035, (1.0 - u) / 0.035))
        offsets[i, :2] = offsets[i - 1, :2] - envelope * step
        # A foot still moving through the air must be allowed to rise. The
        # pressure curve fades as its heel releases, then the opposite heel
        # meets the floor under its own recorded downward trajectory.
        low = heights[:, i].min()
        pressure = max(weights) if weights else 0.0
        pressure *= smoothstep(min(1.0, max(0.0, (0.007 - low) / 0.005)))
        offsets[i, 2] = max(-low, -low * pressure)
    # An average over about 30 ms distributes small marker residuals across
    # the pelvis, instead of braking the whole torso on a single heel sample.
    horizontal_kernel = np.exp(-0.5 * (np.arange(-16, 17) / 5.5) ** 2)
    horizontal_kernel /= horizontal_kernel.sum()
    for axis in (0, 1):
        col = offsets[:, axis]
        filtered = np.convolve(np.pad(col, 16, mode="edge"), horizontal_kernel, mode="valid")
        u = np.linspace(0.0, 1.0, len(col))
        offsets[:, axis] = (
            filtered + (col[0] - filtered[0]) * (1.0 - u) + (col[-1] - filtered[-1]) * u
        )
    # Ease the pelvis through toe-off and impact without allowing the mesh
    # to cross the floor. The small convolution operates only on the handoff.
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
    kernel /= kernel.sum()
    vertical = np.convolve(np.pad(offsets[:, 2], 6, mode="edge"), kernel, mode="valid")
    vertical = np.maximum(vertical, -heights.min(axis=0))
    for i, t in enumerate(np.linspace(0.0, 1.0, len(times))):
        offsets[i, 2] = vertical[i] * smoothstep(min(1.0, t / 0.035, (1 - t) / 0.035))
    for axis in range(3):
        map_frames(arm.driver_add("delta_location", axis), zip(times, offsets[:, axis]))
    scene.frame_set(scene.frame_start)


def guide_hands(scene, arm, mesh, start, length):
    """Provide garment clearance only for the intermediate NLA poses."""

    def faces_with(predicate, threshold):
        ids = {
            v.index
            for v in mesh.data.vertices
            if sum(g.weight for g in v.groups if predicate(mesh.vertex_groups[g.group].name))
            > threshold
        }
        return [tuple(p.vertices) for p in mesh.data.polygons if all(i in ids for i in p.vertices)]

    body = faces_with(
        lambda n: (
            n.startswith("Skirt.") or n.endswith(("Hips", "UpLeg", "Spine", "Spine1", "Spine2"))
        ),
        0.60,
    )
    obstacles = body + faces_with(lambda n: n.startswith("Cape."), 0.15)
    graph = bpy.context.evaluated_depsgraph_get()
    xyz = np.empty(3 * len(mesh.data.vertices), dtype=np.float32)
    frames = np.arange(start, start + length + 0.01, 0.25)

    def contacts(hand):
        hits = []
        for frame in frames:
            scene.frame_set(int(frame), subframe=frame % 1.0)
            mesh.evaluated_get(graph).data.vertices.foreach_get("co", xyz)
            positions = xyz.reshape(-1, 3).tolist()
            cloth = BVHTree.FromPolygons(positions, obstacles)
            palm = BVHTree.FromPolygons(positions, hand)
            if cloth.overlap(palm):
                hits.append(frame)
        return hits

    for side, sign in [("Left", 1), ("Right", -1)]:
        hand = faces_with(lambda n: side + "Hand" in n, 0.7)
        affected = contacts(hand)
        if not affected:
            continue
        first, last = affected[0], affected[-1]
        middle = 0.5 * (first + last)
        scene.frame_set(int(middle), subframe=middle % 1.0)
        shoulder = arm.pose.bones["mixamorig:" + side + "Arm"]
        wrist = arm.pose.bones["mixamorig:" + side + "Hand"]
        forearm = (wrist.head - shoulder.head).normalized()
        local = shoulder.matrix.to_quaternion().inverted()
        guide = bpy.data.objects.new(side + " shoulder · gait change", None)
        scene.collection.objects.link(guide)
        guide.empty_display_size = 0.006
        guide.hide_render = True
        guide.hide_set(True)
        guide.rotation_mode = "QUATERNION"
        arc = shoulder.constraints.new("COPY_ROTATION")
        arc.name = "Sleeve clearance · gait change"
        arc.target = guide
        arc.target_space, arc.owner_space, arc.mix_mode = "WORLD", "LOCAL", "AFTER"
        ease = min(0.16 * length, first - start, start + length - last)
        ease = max(0.5, ease)
        influence = [
            smoothstep(
                min(1.0, max(0.0, (f - (first - ease)) / ease), max(0.0, (last + ease - f) / ease))
            )
            for f in frames
        ]
        influence[0] = influence[-1] = 0.0
        map_frames(arc.driver_add("influence"), zip(frames, influence))
        best = (len(affected), Quaternion())
        # Bias the smallest sufficient adjustment outward, with a second
        # direction available where a thick sleeve meets the rear cloak.
        for forward in (0.0, -0.65, 0.65):
            axis = local @ forearm.cross(Vector((sign, forward, 0))).normalized()
            for angle in (1.5, 3.0, 4.5, 6.0, 8.0, 10.0):
                q = Quaternion(axis, math.radians(angle))
                guide.rotation_quaternion = q
                remaining = len(contacts(hand))
                if remaining < best[0]:
                    best = (remaining, q.copy())
                if not remaining:
                    break
            if not best[0]:
                break
        guide.rotation_quaternion = best[1]
    scene.frame_set(scene.frame_start)
