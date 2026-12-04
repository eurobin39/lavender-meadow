"""Fit the opening field gait of Lost Ark's Artist to the supplied character.

The travel at 0.25–4.85 seconds of the official trailer supplies timing and
two-view wrist trajectories (watch ID wl0q0xi10Ng). CMU subject 35 supplies
the measured foot support and the underlying human joint motion.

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
    a = math.floor(row)
    t = row - a
    return (1 - t) * values[a] + t * values[a + 1]


class Pose(dict):
    """Landmark positions in normalized character space at one cycle phase."""

    def __init__(self, phase):
        super().__init__()
        self.phase = phase


def phase_cubic(values, t):
    """Periodic cubic sampling on the eight traced eighth-stride landmarks."""
    u = (t % 1) * len(values)
    i = int(u)
    f = u - i
    a, b, c, d = (values[(i + k) % len(values)] for k in (-1, 0, 1, 2))
    return b + 0.5 * f * ((c - a) + f * ((2 * a - 5 * b + 4 * c - d) + f * (3 * (b - c) + d - a)))


# Shoulder-to-wrist unit directions fitted in character space using the two
# annotated camera projections. The camera rays disagree slightly under
# foreshortening. Preserve the observed direction and use the real rig's
# segment lengths. Far-arm peaks use the second, visible wrist trace.
RIGHT_ARM_PATH = np.array(
    [
        (-0.602, -0.564, -0.565),
        (-0.384, -0.159, -0.910),
        (-0.317, 0.426, -0.847),
        (-0.346, 0.778, -0.525),
        (-0.137, 0.368, -0.920),
        (-0.414, -0.382, -0.826),
        (-0.457, -0.679, -0.575),
        (-0.513, -0.786, -0.345),
    ]
)
LEFT_ARM_PATH = RIGHT_ARM_PATH * np.array((-1, -1, 1))
LEFT_ARM_PATH[6:] = ((0.545, 0.430, -0.720), (0.445, 0.810, -0.382))
OPEN_TIMING = (0.70, 0.31, 0.045, 0.0, 0.045, 0.44, 0.88, 1.0)


def opening(t):
    # The wrists remain low around .25-.50, then sweep wide before left
    # heel contact. The rhythm is repeated at ~1-second intervals on film.
    return float(np.clip(phase_cubic(OPEN_TIMING, t), 0, 1))


def trailer_guide(side, t, running):
    points = RIGHT_ARM_PATH if side == "Right" else LEFT_ARM_PATH
    path = Vector(phase_cubic(points, t)).normalized()
    if not running:
        # Keep the gentler walk recognizably related to the traveling run.
        path = Vector((path.x * 0.65, path.y * 0.65, path.z - 0.34)).normalized()
    return path


def turn_angle(t, running):
    return math.radians((-16 + 40 * opening(t + 0.015)) * (1.0 if running else 0.48))


def twist(axis, reference, marker):
    axis = axis.normalized()
    a = (reference - axis * reference.dot(axis)).normalized()
    b = (marker - axis * marker.dot(axis)).normalized()
    return math.atan2(axis.dot(a.cross(b)), a.dot(b))


class Cycle:
    def __init__(self, path, start, end, right_strike, release, frames, rig, running=False):
        data, _ = read_capture(path)
        # BVH has its Y axis up. The horizontal start/end vector defines the
        # walking line even if the actor crossed the capture volume obliquely.
        up = np.array([0.0, 1.0, 0.0])
        heading = data["Hips"][end] - data["Hips"][start]
        heading[1] = 0.0
        heading = unit(heading)
        axes = np.stack((np.cross(up, heading), -heading, up), axis=1)
        self.start, self.rows = start, end - start
        self.frames = frames
        self.stance = release
        self.right = (right_strike - start) / self.rows
        self.running = running
        self.data = {name: coords @ axes for name, coords in data.items()}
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
        self.kick_offsets = {}
        if cycle.running:
            self.fit_opening_kicks()
        self.twist_center = {}
        for side, sign in (("Left", 1), ("Right", -1)):
            samples = []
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
        amount = (opening(p.phase) - 0.5) * (1.0 if self.cycle.running else 0.55)
        return angles(0, -3 * amount, 6 * amount) @ axes_q(lateral, Vector((0, 0, 1)))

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
        # The opening presents the upturned front shoe ahead of the long
        # supporting leg, then uncurls it naturally during weight acceptance.
        phase = self.cycle.phase(side, p.phase)
        present = 1 - soft(phase / 0.13) if phase < 0.13 else soft((phase - 0.60) / 0.18)
        pitch = pitch * (1 - present) + math.radians(-18 if self.cycle.running else -21) * present
        # The dark toe turns outward slightly during the forward presentation.
        # The heel returns to its measured orientation as it accepts weight.
        fan = soft((phase - 0.58) / 0.20) * (1 - soft((phase - 0.84) / 0.16))
        yaw += math.radians(4 if side == "Left" else -4) * fan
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
        self.toe_tips = {}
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
            low = shape[shape[:, 2] + ankle.z < 0.04]
            self.toe_tips[side] = Vector(low[low[:, 1] < low[:, 1].min() + 0.004].mean(axis=0))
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
        hip.x -= (0.010 if self.cycle.running else 0.0045) * (opening(p.phase) - 0.5)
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
        baseline = []
        correction = []
        for tick in range(count):
            t = tick / count
            p = cycle.pose(t)
            raw_z = self.root_z + mid(p, "UpLeg").z - self.center.z
            baseline.append(raw_z)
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
                if cycle.running:
                    # In the tracking shot the rear supporting leg extends as
                    # the opposite heel comes forward around .30/.80.
                    l1, l2 = self.lengths[side]
                    long_support = math.sqrt(
                        l1 * l1 + l2 * l2 + 2 * l1 * l2 * math.cos(math.radians(16))
                    )
                    extension = 0.88 * soft((phase - 0.15) / 0.15)
                    length = (1 - extension) * length + extension * long_support
                supported.append(
                    ankle.z + math.sqrt(max(0.01, length * length - horizontal)) - hip_offset.z
                )
            correction.append(min(supported) - raw_z if supported else np.nan)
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

    def fit_opening_kicks(self):
        # Six visible toe landmarks from the trailer's elevated traveling shot.
        # Inverse-project in the measured camera, keeping each ankle within
        # reach and near its original swing plane. The closest depth along the
        # camera ray is underdetermined by the footage; prefer an extended
        # knee at the presentation and leave more flexion at the inbetweens.
        right = Vector((-0.829038, -0.559193, 0))
        down = Vector((-0.408968, 0.606320, -0.681998))
        depth = right.cross(down).normalized()
        keys = {
            "Left": ((0.36, 0.99), (1.14, -0.05), (0.83, 0.65)),
            "Right": ((0.39, 1.04), (1.29, 0.0), (0.82, 0.66)),
        }
        corrections = {}
        for side, targets in keys.items():
            offsets = [Vector()]
            sign = 1 if side == "Left" else -1
            length = sum(self.lengths[side])
            # Matched median shoulder-midpoint to hip projection on this rig.
            torso_projection = 0.329 * length
            for phase, (x, y) in zip((0.625, 0.750, 0.875), targets):
                t = (phase + (self.cycle.right if side == "Right" else 0)) % 1
                p = self.cycle.pose(t)
                root = self.pelvis_position(p, t)
                hip = root + self.pelvis_rotation(p) @ (
                    self.rig.start(side + "UpLeg") - self.rig.start("Hips")
                )
                ankle, pitch, yaw = self.foot_target(p, side, t)
                sw = (phase - self.cycle.stance) / (1 - self.cycle.stance)
                toe = (
                    self.swing_orientation(p, side, pitch, yaw, math.sin(math.pi * sw) ** 1.5)
                    @ self.toe_tips[side]
                )
                rel = ankle + toe - root
                on_ray = (
                    ankle
                    + right * (x * torso_projection - right.dot(rel))
                    + down * (y * torso_projection - down.dot(rel))
                )
                nearest = on_ray + depth * depth.dot(hip - on_ray)
                radial = nearest - hip
                radius = length - 0.002
                if radial.length > radius:
                    nearest = hip + radial.normalized() * radius
                half = math.sqrt(max(0.0, radius**2 - (nearest - hip).length_squared))
                best, minimum = None, float("inf")
                for z in np.linspace(-half, half, 151):
                    dest = nearest + depth * float(z)
                    lane = sign * (dest.x + toe.x - root.x)
                    short = max(
                        0.0, (0.86 if phase == 0.75 else 0.66) * length - (dest - hip).length
                    )
                    score = (
                        (dest - ankle).length_squared
                        + 28 * short**2
                        + 17 * (max(0.0, -0.012 - lane, lane - 0.088)) ** 2
                    )
                    if score < minimum:
                        best, minimum = dest, score
                offsets.append(best - ankle)
            corrections[side] = np.asarray([*offsets, Vector()])
        self.kick_offsets = corrections

    def kick_offset(self, side, phase):
        # Piecewise cubic offsets are zero with zero velocity at both ends;
        # the sampled optical motion and planted shoe are unchanged there.
        times = (0.44, 0.625, 0.75, 0.875, 0.994)
        if side not in self.kick_offsets or not times[0] < phase < times[-1]:
            return Vector()
        v = self.kick_offsets[side]
        i = next(i for i in range(len(times) - 1) if phase <= times[i + 1])
        h = times[i + 1] - times[i]
        f = (phase - times[i]) / h
        a = np.zeros(3) if i == 0 else (v[i + 1] - v[i - 1]) / (times[i + 1] - times[i - 1])
        b = np.zeros(3) if i == len(times) - 2 else (v[i + 2] - v[i]) / (times[i + 2] - times[i])
        return Vector(
            (1 - soft(f)) * v[i] + soft(f) * v[i + 1] + h * f * (1 - f) * ((1 - f) * a - f * b)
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
        # At both half steps the front shoe is shown ahead, with the knee
        # softly extended and the toe high. The peak anticipates heel contact;
        # the grounded history and the opening's shared cadence remain intact.
        lift_start = 0.50 if cycle.running else cycle.stance + 0.018
        present = soft((phase - lift_start) / (0.775 - lift_start)) * (
            1 - soft((phase - 0.84) / 0.16)
        )
        if present > 0:
            hip = self.pelvis_position(p, t) + self.pelvis_rotation(p) @ (
                self.rig.start(side + "UpLeg") - self.rig.start("Hips")
            )
            l1, l2 = self.lengths[side]
            flex = math.radians(17 if cycle.running else 20)
            reach = math.sqrt(l1 * l1 + l2 * l2 + 2 * l1 * l2 * math.cos(flex))
            ahead = 0.18 if cycle.running else 0.152
            lateral = swing.x - hip.x
            z = hip.z - math.sqrt(max(0.01, reach * reach - ahead * ahead - lateral * lateral))
            minimum_z = -sole.floor(pitch) + (0.025 if cycle.running else 0.014) * math.sin(
                math.pi * s
            )
            z = max(z, minimum_z)
            ahead = math.sqrt(max(0.01, reach * reach - lateral * lateral - (z - hip.z) ** 2))
            ahead = min(ahead, 0.227 if cycle.running else 0.176)
            presented = Vector((swing.x, hip.y - ahead, z))
            swing = swing.lerp(presented, present * (0.97 if cycle.running else 0.51))
        # Respect the swing of the captured ankle while preserving clearance for
        # the long toe of the costume boot between toe-off and the next heel strike.
        lift = (0.028 if cycle.running else 0.019) * math.sin(math.pi * s) ** 0.9
        swing.z = max(swing.z, -sole.floor(pitch) + lift)
        # The boot cuff is wider than the actor's bare shin. Clear the
        # supporting leg during crossover without changing either contact.
        if side == "Left":
            swing.x += (0.044 if cycle.running else 0.031) * math.sin(math.pi * s) ** 3
        else:
            swing.x -= (0.023 if cycle.running else 0.035) * math.sin(math.pi * s) ** 3
        swing += self.kick_offset(side, phase)
        if cycle.running and self.kick_offsets:
            # Clear the opposite boot on recovery. This arc ends before the
            # measured rising, presented and lowering toe landmarks.
            clearance = soft((phase - 0.445) / 0.12) * soft((0.627 - phase) / 0.035)
            if side == "Right":
                swing += Vector((-0.075, -0.09, 0)) * clearance
            else:
                swing.x += 0.011 * clearance
        swing.z = max(swing.z, -sole.floor(pitch) + lift)
        return swing, pitch, yaw

    def body(self, p, t):
        rig = self.rig
        hip = mid(p, "UpLeg")
        torso = mid(p, "Arm") - hip
        hips = self.pelvis_rotation(p)
        # The target's clavicle pivots sit behind its hip pivots compared with
        # the capture skeleton. Account for that offset in an upright stance.
        bias = angles(9.8 if self.cycle.running else 12.4, 0, 0)
        chest = bias @ axes_q(p["LeftArm"] - p["RightArm"], torso) @ self.rest_back.inverted()
        chest = Quaternion((0, 0, 1), turn_angle(t, self.cycle.running)) @ chest
        root = self.pelvis_position(p, t)
        rig.pelvis(root - rig.start("Hips"), hips)
        for label, influence in (("Spine", 0.92), ("Spine1", 1.0), ("Spine2", 1.0)):
            rig.orient(label, hips.slerp(chest, influence), absolute=True)
        measured = p["Head"] - p["Neck1"]
        a = Vector(self.head_axis)
        nod = math.atan2(-measured.y, measured.z) - math.atan2(-a.y, a.z)
        roll = math.atan2(measured.x, measured.z) - math.atan2(a.x, a.z)
        heading = chest.to_euler().z
        head = Euler(
            (
                -0.062 + nod * 0.57,
                roll * 0.64 + math.radians(1.7) * (opening(t - 0.06) - 0.5),
                heading * 0.32,
            ),
            "XYZ",
        ).to_quaternion()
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
        pole = segment(p, side, "UpLeg", "Leg")
        pole -= axis * pole.dot(axis)
        if pole.length < 0.02 or pole.y > 0.05:
            pole = Vector((0, -1, 0)) - axis * axis.dot(Vector((0, -1, 0)))
        if self.cycle.running:
            # Keep the captured knee hinge even when the drawn shoe swings
            # across its original ankle ray. Projecting the thigh itself can
            # reverse the knee at that crossing and flip a subframe pose.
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
                (0.029 if self.cycle.running else 0.017) * math.sin(math.pi * s) ** 2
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

    def arm(self, p, side, offset=None):
        rig, run = self.rig, self.cycle.running
        sign = 1 if side == "Left" else -1
        wrist = side + "Hand"
        fwd, thumb, palm = hand_basis(rig, side)
        t = p.phase
        lead = 0.012 * sign
        top = opening(t + lead)
        fore = opening(t + lead - 0.035)
        hand_open = opening(t + lead - 0.062)
        # Both arms fan outward once per full stride. The right shoulder
        # advances as the arms open; the far arm trails behind the body.
        guide = trailer_guide(side, t, run)
        source_lower = segment(p, side, "ForeArm", "Hand")
        source_upper = segment(p, side, "Arm", "ForeArm")
        # A two-bone construction preserves the front/back wrist trace on
        # both cameras. The rearward excursion on the low beat is mostly
        # hidden in the tracking view but visible in the overhead projection.
        torso = rig.deltas["Spine2"].to_euler().z
        zturn = Quaternion((0, 0, 1), torso * 0.8)
        l1 = (rig.start(side + "ForeArm") - rig.start(side + "Arm")).length
        l2 = (rig.start(wrist) - rig.start(side + "ForeArm")).length
        bend = math.radians(9 + 15 * (1 - fore) + 2.2 * source_upper.y)
        distance = math.sqrt(l1 * l1 + l2 * l2 + 2 * l1 * l2 * math.cos(bend))
        along = (l1 * l1 - l2 * l2 + distance * distance) / (2 * distance)
        pole = zturn @ Vector((sign * 0.48, 0.86, 0.06))
        pole = (pole - guide * guide.dot(pole)).normalized()
        elbow_point = guide * along + pole * math.sqrt(max(0, l1 * l1 - along * along))
        upper = elbow_point.normalized()
        lower = (guide * distance - elbow_point).normalized()
        if offset is not None and offset.length > 1e-6:
            captured = upper * l1 + lower * l2
            turn = captured.rotation_difference(captured + offset)
            upper = turn @ upper
            lower = turn @ lower
        inward = zturn @ Vector((-sign, -0.08, -0.06))
        down = Vector((0, 0, -1))
        raw_forward = segment(p, side, "Hand", "HandIndex1")
        palm_marker = segment(p, side, "Hand", "PalmNormal")
        measured = (
            twist(raw_forward, Vector((-sign, -0.13, -0.055)), palm_marker)
            - self.twist_center[side][0]
        )
        measured = math.atan2(math.sin(measured), math.cos(measured))
        rig.orient(side + "Shoulder", angles(0, -sign * (1.5 + 5.0 * top), sign * (3 - 7 * top)))
        arm_plane = inward.lerp(down, 0.32 * top)
        wrist_marker = segment(p, side, "Hand", "WristNormal")
        pronation = (
            twist(source_lower, Vector((-sign, -0.13, -0.055)), wrist_marker)
            - self.twist_center[side][2]
        )
        pronation = math.atan2(math.sin(pronation), math.cos(pronation))
        fore_plane = Quaternion(lower, 0.58 * pronation) @ inward.lerp(down, 0.85 * fore)
        for a, b, target, plane in (
            ("Arm", "ForeArm", upper, arm_plane),
            ("ForeArm", "Hand", lower, fore_plane),
        ):
            rest = rig.start(side + b) - rig.start(side + a)
            rig.orient(side + a, basis(target, plane) @ basis(rest, palm).inverted(), absolute=True)

        # Carry measured wrist bend and axial rotation into the opened arm's
        # new coordinate system. The cuff crests before the fingertips.
        align = source_lower.rotation_difference(lower)
        bent = lower.lerp(align @ raw_forward, 0.45 if run else 0.52).normalized()
        beat = math.sin(2 * math.pi * (t - 0.80 + lead))
        # During the fall after a crest, the proximal wrist reverses first
        # and the loose fingertips turn up a few frames later.
        bent.z -= 0.18 * hand_open - (0.18 if run else 0.11) * beat
        bent.normalize()
        palm_plane = Quaternion(
            bent, 0.78 * measured + sign * math.radians(12) * beat
        ) @ inward.lerp(down, 0.96 * hand_open)
        rig.orient(wrist, basis(bent, palm_plane) @ basis(fwd, palm).inverted(), absolute=True)

        for i, digit in enumerate(("Index", "Middle", "Ring", "Pinky")):
            base = wrist + digit
            shaft = rig.start(base + "2") - rig.start(base + "1")
            hinge = shaft.cross(palm).normalized()
            for j, strength in enumerate((1.0, 0.79, 0.52), 1):
                opened = opening(t + lead - 0.052 - 0.009 * i - 0.013 * j)
                curl = (5 + 0.9 * i + (12 + 1.6 * i) * (1 - opened)) * strength
                spread = (6, 1.3, -2.5, -8)[i] * (0.40 + 0.60 * opened) if j == 1 else 0.0
                q = Quaternion(palm, math.radians(sign * spread)) @ Quaternion(
                    hinge, math.radians(curl)
                )
                rig.orient(base + str(j), q)
        base = wrist + "Thumb"
        hinge = (
            (rig.start(base + "2") - rig.start(base + "1"))
            .cross(0.65 * palm - 0.72 * thumb)
            .normalized()
        )
        thumb_dir = segment(p, side, "Hand", "ThumbTip")
        opposition = (palm_marker.dot(thumb_dir) - self.twist_center[side][1]) * 26
        for j, strength in enumerate((1.0, 0.77, 0.52), 1):
            opened = opening(t + lead - 0.05 - j * 0.012)
            curl = (9 + 8 * (1 - opened) + opposition) * strength
            splay = sign * (4 + 6 * opened) if j == 1 else 0.0
            rig.orient(
                base + str(j),
                Quaternion(palm, math.radians(splay)) @ Quaternion(hinge, math.radians(curl)),
            )

    def cape(self, t):
        rig, run = self.rig, self.cycle.running
        # The lightweight locks and heavier cape lag the recorded torso motion.
        previous = self.cycle.pose(t - 0.065)
        yaw = self.pelvis_rotation(previous).to_euler().z + 0.54 * turn_angle(t - 0.06, run)
        bob = (mid(previous, "UpLeg").z - self.center.z) * 95
        for sign, letter in [(1, "L"), (-1, "R")]:
            rig.orient(
                "Cape." + letter,
                angles(
                    (10 if run else 5) + bob,
                    sign * (4 - (21 if run else 12) * opening(t - 0.071)),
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
    body = indices(lambda n: n.endswith(("UpLeg", "Hips", "Spine", "Spine1", "Spine2")), 0.60)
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
    for _ in range(6):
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
                guide = trailer_guide(side, tick / count, fitted.cycle.running)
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
                        required[side][tick] = (hi + 0.006) * direction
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
        ("Run", "35_18.bvh", 31, 125, 78, 29 / 94, 24),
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
        clips[name] = {"action": action, "frames": frames, "speed": cycle.speed}
    arm.animation_data.action = clips["Walk"]["action"]
    scene.frame_start = 1
    scene.frame_end = clips["Walk"]["frames"]
    scene.frame_set(1)
    return arm, mesh, clips
