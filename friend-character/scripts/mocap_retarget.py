"""Retarget CMU subject 35's walk and jog onto the supplied Mixamo character.

The Artist’s field entrance (Lost Ark official trailer, wl0q0xi10Ng) is
our visual reference for the trailing arms and open hands. The jog times
the shoulder lead, elbow reversal and passive wrist against each measured
contralateral foot contact on this character.

BVH channels come from Blender's own io_anim_bvh reader. World poses are
sampled, mapped into the target bind bases, and written as local rotations.
See three.js r180 SkeletonUtils.retarget / retargetClip for the same
world-to-local transfer and target rest-translation preservation strategy.
"""

import math
from itertools import pairwise
from pathlib import Path

import bpy
import numpy as np
from io_anim_bvh.import_bvh import read_bvh
from locomotion import hand_basis, shoes_and_weights
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from performance import PREFIX, Rig, angles, basis, connected_sets, refine_garment_skin

MOTION = Path(__file__).resolve().parents[1] / "source" / "motion"
FPS = 24


def read_capture(path):
    nodes, dt, count = read_bvh(bpy.context, str(path))
    names = list(nodes)
    # End sites carry the measured orientation of bones whose children share
    # their pivot (notably thumb/wrist) or do not have a further named joint.
    virtual = {}
    for side, short in (("Left", "L"), ("Right", "R")):
        virtual[side + "PalmNormal"] = (side + "FingerBase", Vector((0, -1, 0)))
        virtual[side + "WristNormal"] = (side + "Hand", Vector((0, -1, 0)))
        virtual[side + "FootLateral"] = (side + "Foot", Vector((1, 0, 0)))
        for key, node_name in (("ThumbTip", short + "Thumb"), ("ToeTip", side + "ToeBase")):
            node = nodes[node_name]
            virtual[side + key] = (node_name, node.rest_tail_local - node.rest_head_local)
    all_names = [*names, *virtual]
    world = np.empty((count, len(all_names), 3))
    for f in range(count):
        positions, rotations = {}, {}
        for j, name in enumerate(names):
            n = nodes[name]
            values = n.anim_data[f + 1]  # the reader reserves item zero for rest
            q = Euler(values[3:], n.rot_order_str[::-1]).to_quaternion()
            p = n.rest_head_local.copy()
            if n.has_loc:
                p += Vector(values[:3])
            if n.parent:
                par = n.parent.name
                p = positions[par] + rotations[par] @ p
                q = rotations[par] @ q
            positions[name], rotations[name] = p, q
            world[f, j] = p
        for j, (parent, offset) in enumerate(virtual.values(), len(names)):
            world[f, j] = positions[parent] + rotations[parent] @ offset
    return {name: world[:, i, :] for i, name in enumerate(all_names)}, dt


def unit(v):
    return v / np.linalg.norm(v)


def soft(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def sample(values, row):
    i = math.floor(row)
    t = row - i
    a, b, c, d = values[i - 1 : i + 3]
    return b + 0.5 * t * ((c - a) + t * ((2 * a - 5 * b + 4 * c - d) + t * (3 * (b - c) + d - a)))


class Pose(dict):
    """Landmark positions in normalized character space at one cycle phase."""

    def __init__(self, phase):
        super().__init__()
        self.phase = phase


def twist(axis, reference, marker):
    axis = axis.normalized()
    a = (reference - axis * reference.dot(axis)).normalized()
    b = (marker - axis * marker.dot(axis)).normalized()
    return math.atan2(axis.dot(a.cross(b)), a.dot(b))


class Cycle:
    def __init__(self, path, start, end, right_strike, release, frames, rig, running=False):
        data, dt = read_capture(path)
        # BVH has its Y axis up. The horizontal start/end vector defines the
        # walking line even if the actor crossed the capture volume obliquely.
        up = np.array([0.0, 1.0, 0.0])
        heading = data["Hips"][end] - data["Hips"][start]
        heading[1] = 0.0
        heading = unit(heading)
        axes = np.stack((np.cross(up, heading), -heading, up), axis=1)
        self.start, self.rows = start, end - start
        if abs(frames / FPS - self.rows * dt) > 0.5 / FPS:
            raise ValueError(f"{path.name}: capture and animation cadence differ")
        self.frames = frames
        self.stance = release
        self.right = (right_strike - start) / self.rows
        self.running = running
        # A symmetric 5-tap kernel removes one-sample marker noise without
        # delaying heel strike or advancing upper-body reversal points.
        self.data = {}
        for name, points in data.items():
            points = np.pad(points @ axes, ((2, 2), (0, 0)), mode="edge")
            self.data[name] = (
                sum(w * points[k : k + len(points) - 4] for k, w in enumerate((1, 4, 6, 4, 1)))
                / 16.0
            )
        leg = lambda p, side: sum(
            (p(side + a) - p(side + b)).length for a, b in [("UpLeg", "Leg"), ("Leg", "Foot")]
        )
        src = lambda name: Vector(self.data[name][start])
        self.scale = sum(leg(rig.start, s) for s in ("Left", "Right")) / sum(
            leg(src, s) for s in ("Left", "Right")
        )
        self.origin = self.data["Hips"][start].copy()
        self.origin[2] = 0.0
        self.drift = self.data["Hips"][end] - self.data["Hips"][start]
        self.drift[2] = 0.0
        self.stride = -self.drift[1] * self.scale
        self.speed = self.stride * FPS / frames

    def pose(self, t):
        t %= 1.0
        # Blend corresponding captured samples in the overlap at the cut. This
        # preserves measured left/right asymmetry and closes both pose and speed.
        half = 0.065
        u = t - 1 if t > 1 - half else t
        result = Pose(t)

        def at(series, x):
            return sample(series, self.start + self.rows * x) - self.origin - self.drift * x

        for name, series in self.data.items():
            current = at(series, t)
            if abs(u) < half:
                current = (1 - soft((u + half) / (2 * half))) * at(series, 1 + u) + soft(
                    (u + half) / (2 * half)
                ) * at(series, u)
            result[name] = Vector(current * self.scale)
        return result

    def phase(self, side, t):
        return (t - (self.right if side == "Right" else 0.0)) % 1.0


def axes_q(lateral, up):
    # The X axis points to the actor's left in both normalized skeletons.
    x = lateral.normalized()
    z = (up - x * up.dot(x)).normalized()
    return Matrix((x, z.cross(x), z)).transposed().to_quaternion()


def mid(p, end):
    return (p["Left" + end] + p["Right" + end]) * 0.5


def segment(p, side, start, end):
    return (p[side + end] - p[side + start]).normalized()


class FittedCycle:
    def __init__(self, cycle, rig, soles):
        self.cycle, self.rig, self.soles = cycle, rig, soles
        self.rest_center = (rig.start("LeftUpLeg") + rig.start("RightUpLeg")) * 0.5
        shoulder = (rig.start("LeftArm") + rig.start("RightArm")) * 0.5
        self.rest_back = axes_q(Vector((1, 0, 0)), shoulder - self.rest_center)
        self.lengths = {
            side: [
                (rig.start(side + a) - rig.start(side + b)).length
                for a, b in [("UpLeg", "Leg"), ("Leg", "Foot")]
            ]
            for side in ("Left", "Right")
        }
        poses = [cycle.pose(t / 100) for t in range(100)]
        self.center = sum((mid(p, "UpLeg") for p in poses), Vector()) / len(poses)
        self.pitch0 = {}
        self.anchors = {}
        heights = []
        for side in ("Left", "Right"):
            strike = cycle.right if side == "Right" else 0.0
            flat = [cycle.pose(strike + cycle.stance * t) for t in np.linspace(0.20, 0.50, 11)]
            self.pitch0[side] = float(np.median([self.pitch(p, side) for p in flat]))
            guesses = []
            for phase in np.linspace(0.12, 0.77, 18) * cycle.stance:
                p = cycle.pose(strike + phase)
                q = self.pelvis_rotation(p)
                hip_offset = q @ (rig.start(side + "UpLeg") - rig.start("Hips"))
                thigh = segment(p, side, "UpLeg", "Leg")
                shin = segment(p, side, "Leg", "Foot")
                leg = self.lengths[side][0] * thigh + self.lengths[side][1] * shin
                pitch, yaw = self.foot_angles(p, side)
                root_flat = -soles[side].floor(pitch) - leg.z - hip_offset.z
                heights.append(root_flat - (mid(p, "UpLeg").z - self.center.z))
                ankle = self.raw_ankle(p, side)
                roll = soles[side].roll(pitch)
                guesses.append(
                    (
                        ankle.x + math.sin(yaw) * roll,
                        ankle.y - cycle.stride * phase - math.cos(yaw) * roll,
                    )
                )
            self.anchors[side] = np.median(guesses, axis=0)
        self.root_z = float(np.median(heights))
        self.fit_support_curves()
        self.calibrate_heights()
        self.twist_center = {}
        self.hand_tension = {}
        self.shoulder_axis = {}
        for side, sign in (("Left", 1), ("Right", -1)):
            samples = []
            signal = np.array([-segment(pose, side, "Arm", "ForeArm").y for pose in poses])
            self.hand_tension[side] = np.clip(
                (signal - signal.mean()) / max(0.10, signal.std()), -1.6, 1.6
            )
            self.shoulder_axis[side] = sum(
                (
                    axes_q(
                        pose["LeftArm"] - pose["RightArm"], mid(pose, "Arm") - mid(pose, "UpLeg")
                    ).inverted()
                    @ segment(pose, side, "Shoulder", "Arm")
                    for pose in poses
                ),
                Vector(),
            ).normalized()
            for pose in poses:
                f = segment(pose, side, "Hand", "HandIndex1")
                normal = segment(pose, side, "Hand", "PalmNormal")
                thumb_dir = segment(pose, side, "Hand", "ThumbTip")
                inward = Vector((-sign, -0.13, -0.055))
                wrist_marker = segment(pose, side, "Hand", "WristNormal")
                lower_axis = segment(pose, side, "ForeArm", "Hand")
                samples.append(
                    (
                        twist(f, inward, normal),
                        normal.dot(thumb_dir),
                        twist(lower_axis, inward, wrist_marker),
                    )
                )
            self.twist_center[side] = np.median(samples, axis=0)
        self.head_axis = np.mean([(p["Head"] - p["Neck1"])[:] for p in poses], axis=0)

    def pelvis_rotation(self, p):
        lateral = p["LeftUpLeg"] - p["RightUpLeg"]
        return axes_q(lateral, Vector((0, 0, 1)))

    def pitch(self, p, side):
        v = segment(p, side, "Foot", "ToeBase")
        return math.atan2(-v.z, -v.y)

    def foot_angles(self, p, side):
        v = segment(p, side, "Foot", "ToeBase")
        pitch = self.pitch(p, side) - self.pitch0[side]
        # The supplied rigid heeled shoe has a longer forefoot than the actor's.
        # Limit the terminal plantar flexion without altering its timing.
        if pitch > 0.0:
            pitch = 0.92 * pitch / (1 + 0.24 * pitch)
        yaw = max(-0.19, min(0.19, 0.45 * math.atan2(v.x, -v.y)))
        return pitch, yaw

    def raw_ankle(self, p, side):
        return (
            p[side + "Foot"]
            - Vector((self.center.x, self.center.y, 0))
            + Vector((self.rest_center.x, self.rest_center.y, 0))
        )

    def leg_offset(self, p, side):
        lengths = self.lengths[side]
        return lengths[0] * segment(p, side, "UpLeg", "Leg") + lengths[1] * segment(
            p, side, "Leg", "Foot"
        )

    def fit_support_curves(self):
        # Integrate the rigid shoe around whichever outsole patch touches at
        # this instant. This also accounts for the sideways motion from turning
        # the toe as the heel lifts; a 2D pitch-only rocker cannot remove it.
        self.support_curves = {}
        mesh = next(
            obj
            for obj in bpy.context.scene.objects
            if obj.type == "MESH" and obj.find_armature() == self.rig.arm
        )
        for side, sign in [("Left", 1), ("Right", -1)]:
            cycle = self.cycle
            sole = self.soles[side]
            ankle = self.rig.start(side + "Foot")
            shape = np.array(
                [v.co - ankle for v in mesh.data.vertices if sign * v.co.x > 0 and v.co.z < 0.065]
            )
            count = math.ceil(cycle.frames * cycle.stance * 12)
            phases = np.linspace(0.0, cycle.stance, count + 1)
            strike = cycle.right if side == "Right" else 0.0
            angles_at = [self.foot_angles(cycle.pose(strike + phase), side) for phase in phases]
            centers = []
            rotations = []
            for pitch, yaw in angles_at:
                q = Quaternion((0, 0, 1), yaw) @ Quaternion((1, 0, 0), pitch)
                rotations.append(np.asarray(q.to_matrix()))
                roll = sole.roll(pitch)
                centers.append(np.array((-math.sin(yaw) * roll, math.cos(yaw) * roll)))
            path = [np.zeros(2)]
            for a, b in pairwise(rotations):
                midpoint = shape @ ((a + b) * 0.5)[2]
                support_patch = shape[midpoint < midpoint.min() + 0.0014]
                motion = np.median(support_patch @ (b - a).T, axis=0)
                path.append(path[-1] - motion[:2])
            path = np.array(path)
            ref = slice(count // 7, 3 * count // 4)
            path += np.mean(np.array(centers)[ref] - path[ref], axis=0)
            self.support_curves[side] = phases, path

    def planted(self, p, side, phase):
        pitch, _ = self.foot_angles(p, side)
        phases, path = self.support_curves[side]
        x = self.anchors[side][0] + np.interp(phase, phases, path[:, 0])
        y = self.anchors[side][1] + np.interp(phase, phases, path[:, 1]) + self.cycle.stride * phase
        return Vector((x, y, -self.soles[side].floor(pitch)))

    def pelvis_xy(self, p):
        hip = mid(p, "UpLeg") - self.center + self.rig.start("Hips")
        hip.z = 0.0
        return hip

    def fit_walk_balance(self, count):
        # Both ankles are fixed during a walking weight transfer. In the
        # sagittal plane, each captured knee flexion defines a circle of
        # possible pelvis positions. Its upper intersection fits both legs.
        cycle = self.cycle
        if cycle.running:
            return np.zeros(count)
        offsets = np.full(count, np.nan)
        for tick in range(count):
            t = tick / count
            phases = [cycle.phase(s, t) for s in ("Left", "Right")]
            if max(phases) > cycle.stance:
                continue
            p = cycle.pose(t)
            raw = self.pelvis_xy(p)
            centers, radii = [], []
            for side, phase in zip(("Left", "Right"), phases):
                joint = self.pelvis_rotation(p) @ (
                    self.rig.start(side + "UpLeg") - self.rig.start("Hips")
                )
                center = self.planted(p, side, phase) - joint
                length = self.leg_offset(p, side).length
                centers.append(np.array([center.y, center.z]))
                radii.append(math.sqrt(max(0.0, length**2 - (raw.x - center.x) ** 2)))
            line = centers[1] - centers[0]
            distance = np.linalg.norm(line)
            direction = line / distance
            along = (distance**2 + radii[0] ** 2 - radii[1] ** 2) / (2 * distance)
            altitude = math.sqrt(max(0.0, radii[0] ** 2 - along**2))
            normal = np.array([-direction[1], direction[0]])
            if normal[1] < 0:
                normal *= -1.0
            pelvis = centers[0] + along * direction + altitude * normal
            offsets[tick] = pelvis[0] - raw.y
        valid = np.flatnonzero(np.isfinite(offsets))
        filled = np.interp(np.arange(count), valid, offsets[valid], period=count)
        # Interpolate from one double-support interval to the next without
        # introducing jerks at contact or tiny steps from noisy marker data.
        kernel = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 4.0, 3.0, 2.0, 1.0]) / 25.0
        return sum(weight * np.roll(filled, i) for i, weight in zip(range(-4, 5), kernel))

    def calibrate_heights(self):
        # A real heel adds height and moves the support point as it rolls. Solve
        # pelvis height against that support at the actor's measured knee angle.
        cycle = self.cycle
        count = self.cycle.frames * 8
        self.fore_aft = self.fit_walk_balance(count)
        # Permit a small transfer between the two soles without pulling the
        # center of mass fully onto the rigid heels at every double support.
        self.fore_aft = self.fore_aft.mean() + 0.68 * (self.fore_aft - self.fore_aft.mean())
        measured_hips = []
        reach_ceiling = []
        baseline = []
        correction = []
        for tick in range(count):
            t = tick / count
            p = cycle.pose(t)
            raw_z = self.root_z + mid(p, "UpLeg").z - self.center.z
            baseline.append(raw_z)
            measured_hips.append(p["Hips"].z)
            max_height = []
            supported = []
            for side in ("Left", "Right"):
                phase = cycle.phase(side, t)
                if phase > cycle.stance:
                    continue
                hip_offset = self.pelvis_rotation(p) @ (
                    self.rig.start(side + "UpLeg") - self.rig.start("Hips")
                )
                hip = self.pelvis_xy(p) + hip_offset
                hip.y += self.fore_aft[tick]
                ankle = self.planted(p, side, phase)
                horizontal = (ankle.x - hip.x) ** 2 + (ankle.y - hip.y) ** 2
                length = self.leg_offset(p, side).length
                l1, l2 = self.lengths[side]
                captured_cos = (length**2 - l1 * l1 - l2 * l2) / (2 * l1 * l2)
                reference_bend = math.acos(max(-1.0, min(1.0, captured_cos)))
                knee_limit = max(
                    math.radians(16 if cycle.running else 8),
                    reference_bend - math.radians(3.0 if cycle.running else 6.0),
                )
                max_reach_sq = l1 * l1 + l2 * l2 + 2 * l1 * l2 * math.cos(knee_limit)
                max_height.append(
                    ankle.z + math.sqrt(max(0.01, max_reach_sq - horizontal)) - hip_offset.z
                )
                supported.append(
                    ankle.z + math.sqrt(max(0.01, length * length - horizontal)) - hip_offset.z
                )
            correction.append(min(supported) - raw_z if supported else np.nan)
            reach_ceiling.append(min(max_height, default=float("inf")))
        correction = np.array(correction)
        valid = np.where(np.isfinite(correction))[0]
        u = np.arange(count)
        filled = np.interp(u, valid, correction[valid], period=count)
        # Match the measured vertical motion through flight; suppress marker noise.
        filtered = (
            sum(
                weight * np.roll(filled, i)
                for i, weight in zip(range(-3, 4), [1, 3, 6, 8, 6, 3, 1])
            )
            / 28.0
        )
        self.heights = np.array(baseline) + np.where(
            np.isfinite(correction), np.minimum(filtered, correction + 0.0003), filtered
        )
        # The pelvis carries the performer's weight smoothly across steps.
        # Blend its measured ballistic arc with the two foot constraints, and
        # enforce reach without letting a heel strike snap a knee straight.
        measured = np.array(measured_hips) - np.mean(measured_hips) + np.mean(self.heights)
        weight = 0.61 if cycle.running else 0.52
        self.heights = (1 - weight) * self.heights + weight * measured
        excess = np.maximum(0.0, self.heights - np.array(reach_ceiling))
        envelope = np.maximum.reduce(
            [np.roll(excess, i) * math.exp(-0.5 * (i / 6) ** 2) for i in range(-18, 19)]
        )
        self.heights -= envelope
        self.boundaries = {}
        for side in ("Left", "Right"):
            strike = cycle.right if side == "Right" else 0.0
            for phase in (0.0, cycle.stance):
                t = (strike + phase) % 1
                pose = cycle.pose(t)
                self.boundaries[side, phase] = self.planted(pose, side, phase) - self.fk_ankle(
                    pose, side, t
                )

    def pelvis_position(self, p, t):
        hip = self.pelvis_xy(p)
        u = (t % 1) * len(self.heights)
        i = int(u)
        hip.z = (1 - u + i) * self.heights[i] + (u - i) * self.heights[(i + 1) % len(self.heights)]
        hip.y += (1 - u + i) * self.fore_aft[i] + (u - i) * self.fore_aft[
            (i + 1) % len(self.fore_aft)
        ]
        return hip

    def fk_ankle(self, p, side, t):
        root = self.pelvis_position(p, t)
        hip_offset = self.pelvis_rotation(p) @ (
            self.rig.start(side + "UpLeg") - self.rig.start("Hips")
        )
        return root + hip_offset + self.leg_offset(p, side)

    def swing_orientation(self, p, side, pitch, yaw, release):
        foot_lateral = segment(p, side, "Foot", "FootLateral")
        banking = release * max(
            -0.11, min(0.11, math.asin(max(-1.0, min(1.0, foot_lateral.z))) * 0.5)
        )
        return (
            Quaternion((0, 0, 1), yaw)
            @ Quaternion((1, 0, 0), pitch)
            @ Quaternion((0, 1, 0), banking)
        )

    def foot_target(self, p, side, t):
        cycle, sole = self.cycle, self.soles[side]
        phase = cycle.phase(side, t)
        pitch, yaw = self.foot_angles(p, side)
        if phase <= cycle.stance:
            return self.planted(p, side, phase), pitch, yaw
        s = (phase - cycle.stance) / (1 - cycle.stance)
        swing = self.fk_ankle(p, side, t)
        swing += self.boundaries[side, cycle.stance] * (1 - soft(s / 0.48))
        swing += self.boundaries[side, 0.0] * soft((s - 0.50) / 0.50)
        # Respect the swing of the captured ankle while preserving clearance for
        # the long toe of the costume boot between toe-off and the next heel strike.
        lift = (0.028 if cycle.running else 0.019) * math.sin(math.pi * s) ** 0.9
        swing.z = max(swing.z, -sole.floor(pitch) + lift)
        # The boot cuff is wider than the actor's bare shin. Clear the
        # supporting leg during crossover without changing either contact.
        if side == "Left":
            swing.x += (0.030 if cycle.running else 0.019) * math.sin(math.pi * s) ** 4
        elif not cycle.running:
            swing.x -= 0.024 * math.sin(math.pi * s) ** 4
        # On release the shoe ceases pulling on the trailing shin. Preserve
        # the general recorded knee arc after the contact envelope has faded.
        hip = self.pelvis_position(p, t) + self.pelvis_rotation(p) @ (
            self.rig.start(side + "UpLeg") - self.rig.start("Hips")
        )
        ray = swing - hip
        reach = self.leg_offset(p, side).length + 0.0013
        excess = max(0.0, ray.length - reach)
        follow = soft(s / 0.07) * soft((1 - s) / 0.06)
        swing -= ray.normalized() * (follow * excess)
        return swing, pitch, yaw

    def body(self, p, t):
        rig = self.rig
        hip = mid(p, "UpLeg")
        torso = mid(p, "Arm") - hip
        hips = self.pelvis_rotation(p)
        # The target's clavicle pivots sit behind its hip pivots compared with
        # the capture skeleton. Account for that offset in an upright stance.
        bias = angles(16.7 if self.cycle.running else 13.5, 0, 0)
        chest = bias @ axes_q(p["LeftArm"] - p["RightArm"], torso) @ self.rest_back.inverted()
        heading = chest.to_euler().z
        if self.cycle.running:
            # At left touchdown the right shoulder is already ahead, then the
            # girdle unwinds into the opposite arm swing. The gaze stays steady.
            lead = math.cos(2 * math.pi * (t + 0.012))
            chest = Quaternion((0, 0, 1), math.radians(10.5) * lead) @ chest
        root = self.pelvis_position(p, t)
        rig.pelvis(root - rig.start("Hips"), hips)
        for label, influence in (("Spine", 0.92), ("Spine1", 1.0), ("Spine2", 1.0)):
            rig.orient(label, hips.slerp(chest, influence), absolute=True)
        measured = p["Head"] - p["Neck1"]
        a = Vector(self.head_axis)
        nod = math.atan2(-measured.y, measured.z) - math.atan2(-a.y, a.z)
        roll = math.atan2(measured.x, measured.z) - math.atan2(a.x, a.z)
        head = Euler((-0.055 + nod * 0.65, roll * 0.8, heading * 0.3), "XYZ").to_quaternion()
        rig.orient("Neck", chest.slerp(head, 0.7), absolute=True)
        rig.orient("Head", head, absolute=True)

    def solve_leg(self, p, side, t):
        rig = self.rig
        upper, knee, foot = [side + x for x in ("UpLeg", "Leg", "Foot")]
        dest, pitch, yaw = self.foot_target(p, side, t)
        a = rig.current(upper)
        axis = (dest - a).normalized()
        l1, l2 = self.lengths[side]
        d = min((dest - a).length, l1 + l2 - 0.000001)
        # The direction of the captured knee hinge remains stable as the
        # fitted sole moves about its support point. This avoids pole flips.
        thigh = segment(p, side, "UpLeg", "Leg")
        shin = segment(p, side, "Leg", "Foot")
        pole = axis.cross(thigh.cross(shin)).normalized()
        along = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
        radius = math.sqrt(max(0.0, l1 * l1 - along * along))
        phase = self.cycle.phase(side, t)
        if phase > self.cycle.stance:
            s = (phase - self.cycle.stance) / (1 - self.cycle.stance)
            lateral = Vector((1 if side == "Left" else -1, 0, 0))
            lateral -= axis * axis.dot(lateral)
            pole = pole.normalized() * radius + lateral * (
                (0.008 if self.cycle.running else 0.006) * math.sin(math.pi * s) ** 2
            )
        b = a + axis * along + pole.normalized() * radius
        rig.aim(upper, knee, b - a)
        rig.aim(knee, foot, dest - b)
        phase = self.cycle.phase(side, t)
        swing = max(0.0, (phase - self.cycle.stance) / (1 - self.cycle.stance))
        release = math.sin(math.pi * swing) ** 1.5
        rig.orient(foot, self.swing_orientation(p, side, pitch, yaw, release), absolute=True)
        front = segment(p, side, "Foot", "ToeBase")
        toe = segment(p, side, "ToeBase", "ToeTip")
        recoil = math.atan2(toe.z, -toe.y) - math.atan2(front.z, -front.y)
        toe_angle = -release * max(0.035, min(0.16, abs(recoil) * 0.45))
        # The boot's forefoot gives back its small bend after toe-off. Its
        # planted shape is exactly the one used by the measured support solver.
        rig.orient(side + "ToeBase", Quaternion((1, 0, 0), toe_angle))

    def running_arm_angles(self, phase, captured_upper, captured_lower):
        # The contact beat drives the shoulder first; the forearm reaches the
        # end of its arc shortly after. Keep the small measured asymmetries.
        humerus = math.atan2(-captured_upper.y, -captured_upper.z)
        captured_flex = captured_upper.angle(captured_lower)

        def drive(phase, lag):
            return -math.cos(2 * math.pi * (phase - lag))

        def upper_at(phase):
            return math.radians(-24.5 + 32 * drive(phase, 0.058)) + 0.15 * (
                humerus - math.radians(-25 + 17 * drive(phase, -0.09))
            )

        def lower_at(phase):
            bend = math.radians(78 + 22.5 * drive(phase, 0.081)) + 0.23 * (
                captured_flex - math.radians(104)
            )
            return upper_at(phase - 0.042) + bend

        return upper_at(phase), lower_at(phase), lower_at(phase - 0.047)

    def running_arm(self, p, side, captured_upper, captured_lower):
        phase = self.cycle.phase(side, p.phase)
        sign = 1 if side == "Left" else -1
        alpha, beta, delayed = self.running_arm_angles(phase, captured_upper, captured_lower)
        rear = 0.5 + 0.5 * math.cos(2 * math.pi * (phase - 0.058))

        def direction(pitch, lateral):
            planar = math.sqrt(1 - lateral * lateral)
            return Vector((lateral, -planar * math.sin(pitch), -planar * math.cos(pitch)))

        upper = direction(alpha, 0.42 * captured_upper.x + sign * (0.09 + 0.115 * rear))
        lower = direction(beta, 0.35 * captured_lower.x + sign * (-0.105 + 0.25 * rear))
        return upper, lower, beta - delayed

    def arm(self, p, side, offset=None):
        rig, run = self.rig, self.cycle.running
        sign = 1 if side == "Left" else -1
        wrist = side + "Hand"
        forward, thumb, palm = hand_basis(rig, side)
        captured_upper = segment(p, side, "Arm", "ForeArm")
        captured_lower = segment(p, side, "ForeArm", "Hand")
        upper, lower = captured_upper.copy(), captured_lower.copy()
        wrist_drag = 0.0
        if run:
            upper, lower, wrist_drag = self.running_arm(p, side, captured_upper, captured_lower)
        # Rotate both segments together to clear this costume's thicker
        # cuff without changing the elbow bend or shortening the arm.
        reach = (rig.start(side + "ForeArm") - rig.start(side + "Arm")).length * upper + (
            rig.start(wrist) - rig.start(side + "ForeArm")
        ).length * lower
        pass_offset = Vector((sign * (0.014 if run else 0.012), 0.0, 0.0))
        if offset is not None:
            pass_offset += offset
        turn = reach.rotation_difference(reach + pass_offset)
        upper, lower = turn @ upper, turn @ lower
        inward = Vector((-sign, -0.13, -0.055))
        raw_hand = segment(p, side, "Hand", "HandIndex1")
        palm_marker = segment(p, side, "Hand", "PalmNormal")
        wrist_marker = segment(p, side, "Hand", "WristNormal")
        pronation = twist(captured_lower, inward, wrist_marker) - self.twist_center[side][2]
        pronation = math.atan2(math.sin(pronation), math.cos(pronation))
        spin = twist(raw_hand, inward, palm_marker) - self.twist_center[side][0]
        spin = math.atan2(math.sin(spin), math.cos(spin))
        chest = axes_q(p["LeftArm"] - p["RightArm"], mid(p, "Arm") - mid(p, "UpLeg"))
        clavicle = chest.inverted() @ segment(p, side, "Shoulder", "Arm")
        joint = self.shoulder_axis[side].rotation_difference(clavicle)
        shoulder = Quaternion().slerp(joint, 0.8)
        if run:
            shoulder = (
                Quaternion((0, 0, 1), math.radians(4.5) * math.cos(2 * math.pi * (p.phase + 0.016)))
                @ shoulder
            )
        rig.orient(side + "Shoulder", shoulder)
        for start, end, axis, roll in [
            ("Arm", "ForeArm", upper, 0.0),
            ("ForeArm", "Hand", lower, 0.48 * pronation),
        ]:
            rest = rig.start(side + end) - rig.start(side + start)
            plane = Quaternion(axis, roll) @ (
                inward if start == "Arm" else Vector((-sign, -0.13, -0.19 if run else -0.08))
            )
            rig.orient(
                side + start, basis(axis, plane) @ basis(rest, palm).inverted(), absolute=True
            )
        # CMU tracks the hand and thumb. Carry their recorded bend and roll
        # through the fitted forearm, then relax the untracked finger joints.
        if run:
            # Transfer the measured small wrist action into the wider forearm
            # arc, then apply a delayed response as the cuff reverses.
            ref = captured_lower.rotation_difference(lower) @ raw_hand
            hand = Quaternion((1, 0, 0), wrist_drag) @ lower.lerp(ref, 0.36).normalized()
        else:
            hand = turn @ captured_lower.lerp(raw_hand, 0.65).normalized()
        # A runner carries a slightly pronated, cupped hand. Sharing a little
        # of this turn with the forearm keeps the thumb-index arc relaxed.
        palm_drop = -0.10
        if run:
            trailing = 0.5 + 0.5 * math.cos(2 * math.pi * (self.cycle.phase(side, p.phase) - 0.11))
            palm_drop = -0.22 - 0.25 * trailing
        palm_neutral = Vector((-sign, -0.13, palm_drop)).normalized()
        plane = Quaternion(hand, 0.68 * spin) @ palm_neutral
        rig.orient(wrist, basis(hand, plane) @ basis(forward, palm).inverted(), absolute=True)
        visible_release = 0.0
        if run:
            # The right fingers open into their forward pass in the footage.
            # The two hands retain different, relaxed silhouettes.
            release_phase = 0.82 if side == "Right" else 0.33
            visible_release = (0.5 + 0.5 * math.cos(2 * math.pi * (p.phase - release_phase))) ** 2
        tension = self.hand_tension[side]
        for i, digit in enumerate(("Index", "Middle", "Ring", "Pinky")):
            base = wrist + digit
            axis = (rig.start(base + "2") - rig.start(base + "1")).cross(palm).normalized()
            for j, strength in enumerate((1.0, 0.88, 0.55), 1):
                lagged = (p.phase - 0.020 - 0.007 * i - 0.008 * j) % 1
                release = np.interp(
                    lagged * len(tension), np.arange(len(tension)), tension, period=len(tension)
                )
                curl = (
                    (33 if run and side == "Right" else 31 if run else 18)
                    + 3.2 * i
                    - visible_release * (8 if side == "Right" else 5)
                    + (1.7 if run else 2.8) * release
                ) * strength
                spread = (3, 1, -1.3, -4.5)[i] if j == 1 else 0.0
                rig.orient(
                    base + str(j),
                    Quaternion(palm, math.radians(sign * spread))
                    @ Quaternion(axis, math.radians(curl)),
                )
        base = wrist + "Thumb"
        axis = (
            (rig.start(base + "2") - rig.start(base + "1"))
            .cross(0.65 * palm - 0.72 * thumb)
            .normalized()
        )
        opposition = (
            palm_marker.dot(segment(p, side, "Hand", "ThumbTip")) - self.twist_center[side][1]
        ) * 24
        for j, strength in enumerate((1.0, 0.72, 0.44), 1):
            rig.orient(
                base + str(j),
                Quaternion(axis, math.radians(((25 if run else 13) + opposition) * strength)),
            )

    def cape(self, t):
        rig, run = self.rig, self.cycle.running
        # The lightweight locks and heavier cape lag the recorded torso motion.
        previous = self.cycle.pose(t - 0.065)
        yaw = self.pelvis_rotation(previous).to_euler().z
        bob = (mid(previous, "UpLeg").z - self.center.z) * 95
        for sign, letter in [(1, "L"), (-1, "R")]:
            # The mantle is caught by the retreating sleeve, lifts a moment
            # later, then settles as the elbow comes forward again.
            trail = 0.0
            if run:
                own_step = t - (self.cycle.right if sign < 0 else 0.0)
                trail = (0.5 + 0.5 * math.cos(2 * math.pi * (own_step - 0.068))) ** 1.5
            rig.orient(
                "Cape." + letter,
                angles(
                    (12 if run else 6) + bob + 14 * trail,
                    sign * (4 - 5 * trail),
                    math.degrees(yaw) * 0.24,
                ),
            )
            rig.orient(
                "Hair." + letter, angles((4 if run else 1) + bob * 0.7, 0, math.degrees(yaw) * 0.32)
            )
        rig.orient(
            "Cape.Back", angles((13 if run else 5) + bob * 1.25, 0, math.degrees(yaw) * 0.24)
        )


def avoid_costume(fitted, scene, mesh, rig, frames):
    """Fit the hands to the original garment over a whole repeating action."""

    def indices(predicate, minimum):
        out = set()
        for v in mesh.data.vertices:
            if (
                sum(g.weight for g in v.groups if predicate(mesh.vertex_groups[g.group].name))
                > minimum
            ):
                out.add(v.index)
        return out

    def polygons(ids):
        return [
            tuple(poly.vertices)
            for poly in mesh.data.polygons
            if all(i in ids for i in poly.vertices)
        ]

    cloth = indices(lambda n: "Cape." in n, 0.15)
    body = indices(
        lambda n: (
            n.startswith("Skirt.") or n.endswith(("UpLeg", "Hips", "Spine", "Spine1", "Spine2"))
        ),
        0.60,
    )
    cape_faces = polygons(cloth)
    obstacles = cape_faces + polygons(body - cloth)
    sides = ("Left", "Right")
    hands = {}
    for side in sides:
        idx = sorted(indices(lambda n, side=side: side + "Hand" in n, 0.72))
        remap = {v: i for i, v in enumerate(idx)}
        hands[side] = (idx, [tuple(remap[v] for v in p) for p in polygons(set(idx))])
    count = frames * 4
    offsets = {side: np.zeros((count, 3)) for side in sides}
    # A pass measures actual deformed surfaces, then smooths neighbouring
    # clearance corrections before baking the next set of arm rotations.
    for _ in range(8):
        required = {side: np.zeros((count, 3)) for side in sides}
        for tick in range(count):
            frame = tick / 4 + 1
            scene.frame_set(int(frame), subframe=frame % 1)
            mesh_eval = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
            vertices = mesh_eval.data.vertices
            xyz = np.empty(3 * len(vertices), dtype=np.float32)
            vertices.foreach_get("co", xyz)
            xyz = xyz.reshape(-1, 3)
            obstacle = BVHTree.FromPolygons(xyz.tolist(), obstacles)
            for side, sign in zip(sides, (1, -1)):
                idx, faces = hands[side]
                points = xyz[idx]

                def collides(step, obstacle=obstacle, points=points, faces=faces):
                    return bool(
                        obstacle.overlap(BVHTree.FromPolygons((points + step).tolist(), faces))
                    )

                hits = obstacle.overlap(BVHTree.FromPolygons(points.tolist(), faces))
                if not hits:
                    continue
                # Favor a small forward pass around the skirt or a lateral
                # clearance on the backswing. Search in the horizontal plane.
                guide = segment(fitted.cycle.pose(tick / count), side, "Arm", "Hand")
                if guide.y > 0 and all(i < len(cape_faces) for i, _ in hits):
                    # The soft cape sweeps behind a trailing hand. Keep the
                    # wrist just in front of this layer on the way down.
                    direction = unit(np.array([0.25 * sign, -1.0, 0.0]))
                else:
                    direction = unit(
                        np.array([0.88 * sign, np.clip(1.7 * guide.y, -1.5, 1.5), 0.0])
                    )
                lo = 0.0
                for hi in (0.006, 0.013, 0.023, 0.036, 0.053, 0.08):
                    if not collides(hi * direction):
                        for j in range(3):
                            mid = (lo + hi) * 0.5
                            if collides(mid * direction):
                                lo = mid
                            else:
                                hi = mid
                        required[side][tick] = (hi + 0.009) * direction
                        break
                    lo = hi
        if not any(np.any(a) for a in required.values()):
            break
        for side in sides:
            margin = required[side]
            # Propagate the nearest correction across a short interval allowing
            # the hand to approach and leave smoothly, including at the seam.
            best = np.linalg.norm(margin, axis=1)
            extended = margin.copy()
            for dx in range(-14, 15):
                candidate = np.roll(margin, dx, axis=0) * math.exp(-0.5 * (dx / 7) ** 2)
                length = np.linalg.norm(candidate, axis=1)
                choose = length > best
                extended[choose] = candidate[choose]
                best = np.maximum(best, length)
            kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.8) ** 2)
            kernel /= kernel.sum()
            offsets[side] += sum(
                w * np.roll(extended, dx, axis=0) for dx, w in zip(range(-6, 7), kernel)
            )
        rig.previous.clear()
        for tick in range(count + 1):
            t = (tick % count) / count
            p = fitted.cycle.pose(t)
            rig.begin(1 + tick / 4)
            fitted.body(p, t)
            for side in sides:
                fitted.arm(p, side, Vector(offsets[side][tick % count]))


def rig_front_skirt(arm, mesh):
    """Rig the three pleated panels and their belt trim on the supplied mesh."""
    positions = np.asarray([vertex.co[:] for vertex in mesh.data.vertices])
    adjacency = [set() for _ in positions]
    for edge in mesh.data.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    below_waist = connected_sets(adjacency, [i for i, p in enumerate(positions) if p[2] < 0.640])
    panels = next(
        part
        for part in below_waist
        if positions[part, 2].min() > 0.30
        and positions[part, 1].min() < -0.12
        and positions[part, 0].min() < -0.13
        and positions[part, 0].max() > 0.13
        and positions[part, 1].max() < 0.11
    )
    # The waist chains, stones, tassels and clasps are separate mesh islands.
    # Assigning these to the same panels keeps them on the embroidered face.
    for part in connected_sets(adjacency, range(len(positions))):
        q = positions[part]
        if (
            q[:, 2].min() > 0.54
            and q[:, 2].max() < 0.64
            and abs(q[:, 0]).max() < 0.15
            and q[:, 1].min() < -0.058
        ):
            panels.extend(part)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, x in [("Skirt.Front", 0), ("Skirt.L", 0.052), ("Skirt.R", -0.052)]:
        bone = arm.data.edit_bones.new(name)
        bone.head = (x, -0.06, 0.625)
        bone.tail = (x, -0.103, 0.49)
        bone.parent = arm.data.edit_bones[PREFIX + "Hips"]
        mesh.vertex_groups.new(name=name)
    bpy.ops.object.mode_set(mode="OBJECT")
    for index in panels:
        x, y, z = positions[index]
        cover = soft((0.640 - z) / 0.083) * soft((0.06 - y) / 0.085)
        if not cover:
            continue
        left = soft((x + 0.032) / 0.064)
        middle = (1 - soft(abs(x) / 0.096)) * soft((0.04 - y) / 0.06)
        seam = soft((abs(x) - 0.050) / 0.046) * soft((y + 0.121) / 0.058)
        old = [(g.group, g.weight) for g in mesh.data.vertices[index].groups]
        for group, weight in old:
            mesh.vertex_groups[group].add([index], weight * (1 - cover), "REPLACE")
        for name, portion in [
            ("Skirt.L", left * (1 - middle)),
            ("Skirt.R", (1 - left) * (1 - middle)),
            ("Skirt.Front", middle),
        ]:
            mesh.vertex_groups[name].add([index], (1 - seam) * cover * portion, "ADD")
        for side, portion in [("Left", left), ("Right", 1 - left)]:
            mesh.vertex_groups[PREFIX + side + "UpLeg"].add([index], seam * cover * portion, "ADD")
        # glTF uses four influences per vertex. Match the editable Blender
        # skin and the runtime skin before testing the swept cloth surface.
        weights = sorted(
            ((g.weight, g.group) for g in mesh.data.vertices[index].groups), reverse=True
        )
        total = sum(w for w, _ in weights[:4])
        for w, group in weights[:4]:
            mesh.vertex_groups[group].add([index], w / total, "REPLACE")
        for _, group in weights[4:]:
            mesh.vertex_groups[group].remove([index])


def pose_front_skirt(rig):
    """Let the touching thigh lift its own panel and the medial pleats."""
    pelvis_inverse = rig.deltas["Hips"].inverted()
    inclination = []
    for side in ("Left", "Right"):
        thigh = pelvis_inverse @ (rig.current(side + "Leg") - rig.current(side + "UpLeg"))
        inclination.append(max(0.0, math.atan2(-thigh.y, -thigh.z)))
    for name, angle in zip(("Skirt.L", "Skirt.R", "Skirt.Front"), [*inclination, max(inclination)]):
        rig.orient(name, Quaternion((1, 0, 0), -min(1.40, angle * 0.55)))


def build_gaits(scene):
    arm = next(
        o for o in scene.objects if o.type == "ARMATURE" and o.data.bones.get(PREFIX + "Hips")
    )
    mesh = next(o for o in scene.objects if o.type == "MESH" and o.find_armature() == arm)
    arm.hide_set(False)
    refine_garment_skin(arm, mesh)
    rig_front_skirt(arm, mesh)
    arm.animation_data_create()
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    rig = Rig(arm)
    soles = shoes_and_weights(mesh, rig)
    clips = {}
    for name, file, start, end, right, stance, frames in [
        ("Walk", "35_04.bvh", 225, 360, 290, 82 / 135, 27),
        ("Run", "35_18.bvh", 31, 125, 78, 29 / 94, 19),
    ]:
        cycle = Cycle(MOTION / file, start, end, right, stance, frames, rig, running=name == "Run")
        fitted = FittedCycle(cycle, rig, soles)
        action = bpy.data.actions.new(name)
        arm.animation_data.action = action
        rig.previous.clear()
        for sample_index in range(4 * frames + 1):
            t = (sample_index % (4 * frames)) / (4 * frames)
            rig.begin(1 + sample_index / 4)
            p = cycle.pose(t)
            fitted.body(p, t)
            for side in ("Left", "Right"):
                fitted.solve_leg(p, side, t)
                fitted.arm(p, side)
            pose_front_skirt(rig)
            fitted.cape(t)
        avoid_costume(fitted, scene, mesh, rig, frames)
        # These are 96 Hz samples. Cubic auto-handles can flatten or overshoot
        # between samples, especially at the heel/toe pivot hand-off.
        for layer in action.layers:
            for strip in layer.strips:
                for channelbag in strip.channelbags:
                    for curve in channelbag.fcurves:
                        for key in curve.keyframe_points:
                            key.interpolation = "LINEAR"
                        curve.update()
        action.use_fake_user = True
        clips[name] = {
            "action": action,
            "frames": frames,
            "speed": cycle.speed,
            "contacts": {"leftStrike": 0.0, "rightStrike": cycle.right, "stance": cycle.stance},
        }
    arm.animation_data.action = clips["Walk"]["action"]
    scene.frame_start = 1
    scene.frame_end = clips["Walk"]["frames"]
    scene.frame_set(1)
    return arm, mesh, clips
