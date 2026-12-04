"""Looping FK walk and run, authored on the supplied 1 m Mixamo character.

Coordinates are metres, Z is up and forward is -Y. The clips play in place.
Advancing the scene at each clip's speed fixes its supporting sole to the ground.
"""

from bisect import bisect_right
from dataclasses import dataclass
from math import cos, sin, pi, radians, sqrt

import bpy
from mathutils import Quaternion, Vector
from performance import Rig, angles, basis, smooth, refine_garment_skin, PREFIX

FPS = 24
TAU = 2 * pi


@dataclass(frozen=True)
class Gait:
    name: str
    frames: int
    speed: float
    stance: float
    pitch: tuple
    running: bool = False


WALK = Gait(
    "Walk",
    24,
    0.68,
    0.62,
    (
        (0, -15),
        (0.105, 0),
        (0.30, 0),
        (0.43, 3),
        (0.53, 16),
        (0.62, 36),
        (0.69, 28),
        (0.78, 8),
        (0.86, -4),
        (0.94, -13),
        (1, -15),
    ),
)
RUN = Gait(
    "Run",
    16,
    1.65,
    0.36,
    (
        (0, -4),
        (0.10, -1),
        (0.17, 4),
        (0.26, 18),
        (0.36, 43),
        (0.48, 62),
        (0.56, 59),
        (0.67, 39),
        (0.77, 18),
        (0.87, 2),
        (0.95, -5),
        (1, -4),
    ),
    True,
)


def curve(knots, t):
    """Periodic cubic with slope-limited tangents at the authored extrema."""
    t %= 1.0
    times = [k[0] for k in knots]
    i = bisect_right(times, t) - 1

    def point(j):
        n = len(knots) - 1
        period, idx = divmod(j, n)
        return knots[idx][0] + period, knots[idx][1]

    def tangent(j):
        xa, a = point(j - 1)
        xb, b = point(j)
        xc, c = point(j + 1)
        p, q = (b - a) / (xb - xa), (c - b) / (xc - xb)
        return 2 * p * q / (p + q) if p * q > 0.0 else 0.0

    x, a = point(i)
    y, b = point(i + 1)
    v = (t - x) / (y - x)
    return (1 - v) ** 2 * ((1 + 2 * v) * a + v * (y - x) * tangent(i)) + v * v * (
        (3 - 2 * v) * b + (v - 1) * (y - x) * tangent(i + 1)
    )


class Shoe:
    """Sagittal sole hull of the actual source shoe, relative to its ankle joint."""

    def __init__(self, vertices, ankle):
        pts = sorted({(round(v.y - ankle.y, 6), round(v.z - ankle.z, 6)) for v in vertices})
        hull = []
        for p in pts:
            while len(hull) >= 2:
                a, b = hull[-2:]
                if (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0.0:
                    break
                hull.pop()
            hull.append(p)
        self.hull = hull

    def floor(self, pitch):
        c, s = cos(pitch), sin(pitch)
        return min(y * s + z * c for y, z in self.hull)

    def roll(self, pitch):
        # Integrate the vertical lever arm. Its integral is the displacement
        # of the ankle required to rotate around the instantaneous contact.
        slices = 12
        h = pitch / slices
        return sum(self.floor((k + 0.5) * h) for k in range(slices)) * h


def shoes_and_weights(mesh, rig):
    soles = {}
    for side, sign in [("Left", 1), ("Right", -1)]:
        points = [v.co.copy() for v in mesh.data.vertices if sign * v.co.x > 0 and v.co.z < 0.065]
        soles[side] = Shoe(points, rig.start(side + "Foot"))
        foot = mesh.vertex_groups[PREFIX + side + "Foot"]
        toe = mesh.vertex_groups[PREFIX + side + "ToeBase"]
        for v in mesh.data.vertices:
            if sign * v.co.x <= 0 or v.co.z >= 0.105:
                continue
            blend = 1.0 - smooth((v.co.z - 0.055) / 0.05)
            original = [(g.group, g.weight) for g in v.groups]
            moving = sum(
                weight * blend for idx, weight in original if idx not in (foot.index, toe.index)
            )
            for idx, weight in original:
                if idx in (foot.index, toe.index):
                    continue
                if blend == 1.0:
                    mesh.vertex_groups[idx].remove([v.index])
                else:
                    mesh.vertex_groups[idx].add([v.index], weight * (1.0 - blend), "REPLACE")
            prior = next((weight for idx, weight in original if idx == foot.index), 0.0)
            foot.add([v.index], prior + moving, "REPLACE")
    return soles


def leg(rig, soles, side, sign, gait, p):
    upper, lower, foot = [side + label for label in ("UpLeg", "Leg", "Foot")]
    sole = soles[side]
    stride = gait.speed * gait.frames / FPS
    # Positive translation in +Y removes the actor's forward world travel.
    swing = max(0.0, (p - gait.stance) / (1.0 - gait.stance))
    shift = stride * (p - gait.stance * 0.5 - smooth(swing)) + 0.013
    pitch = radians(curve(gait.pitch, p))
    yaw = radians(sign * (2.5 if gait.running else 4.0))
    roll = sole.roll(pitch)
    clearance = (
        0.167 * sin(pi * swing) * (1.12 - 0.63 * swing)
        if gait.running
        else 0.047 * sin(pi * swing) ** 1.5 * (1.25 - 0.50 * swing)
    )
    ankle = rig.start(foot)
    # A small lateral arc clears the stance leg during the recovery swing.
    x = (
        ankle.x
        + sign * (-0.009 + (0.012 if gait.running else 0.006) * sin(pi * swing) ** 2)
        - sin(yaw) * roll
    )
    target = Vector((x, ankle.y + shift + cos(yaw) * roll, -sole.floor(pitch) + clearance))
    a = rig.current(upper)
    l1 = (rig.start(lower) - rig.start(upper)).length
    l2 = (rig.start(foot) - rig.start(lower)).length
    axis = (target - a).normalized()
    dist = min((target - a).length, l1 + l2 - 0.000001)
    pole = Vector((sign * 0.025, -1.0, 0.0))
    pole = (pole - axis * axis.dot(pole)).normalized()
    along = (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
    knee = a + axis * along + pole * sqrt(max(0.0, l1 * l1 - along * along))
    rig.aim(upper, lower, knee - a)
    rig.aim(lower, foot, target - knee)
    orient = Quaternion((0, 0, 1), yaw) @ Quaternion((1, 0, 0), pitch)
    rig.orient(foot, orient, absolute=True)


def hand_basis(rig, side):
    name = side + "Hand"
    forward = (rig.start(name + "Middle1") - rig.start(name)).normalized()
    thumb = (rig.start(name + "Index1") - rig.start(name + "Pinky1")).normalized()
    palm = forward.cross(thumb).normalized()
    if palm.z > 0:
        palm.negate()
    return forward, thumb, palm


def arm_swing(rig, side, sign, gait, p, twist, bounce):
    # The arm on the leading-leg side reaches its back extreme at heel strike.
    swing = cos(TAU * (p - 0.012))
    delayed = cos(TAU * (p - 0.044))
    if gait.running:
        upper = radians(7.0 + 43.0 * swing)
        flex = radians(81.0 - 13.0 * delayed)
    else:
        upper = radians(2.0 + 20.5 * swing)
        flex = radians(34.0 - 2.0 * delayed)
    elbow_lateral = 0.30 + 0.12 * (swing + 1.0) * 0.5
    fore_lateral = (-0.22 if gait.running else 0.01) + 0.18 * (swing + 1.0) * 0.5
    rear = smooth((swing + 0.25) / 1.25)
    if gait.running:
        passage = smooth((swing + 0.70) / 1.00)
        elbow_lateral += 0.11 + 0.18 * passage
        fore_lateral += 0.25 * (1.0 - rear) + 0.08 + 0.31 * passage
    else:
        elbow_lateral += 0.17
        fore_lateral += 0.20 - 0.11 * rear
    upper_dir = Vector((sign * elbow_lateral, sin(upper), -cos(upper))).normalized()
    lower_dir = Vector((sign * fore_lateral, sin(upper - flex), -cos(upper - flex))).normalized()
    twist_q = Quaternion((0, 0, 1), radians(twist))
    upper_dir = twist_q @ upper_dir
    lower_dir = twist_q @ lower_dir
    if gait.running:
        lift = -2.4 - 0.7 * bounce
    else:
        lift = -0.3 - 0.45 * bounce
    rig.orient(side + "Shoulder", angles(0, sign * lift, -sign * 3.1 * swing))
    wrist = side + "Hand"
    forward, thumb, palm = hand_basis(rig, side)
    inward = Vector((-sign, -0.10, 0.02))
    upper_name = side + "Arm"
    lower_name = side + "ForeArm"
    orig_upper = rig.start(lower_name) - rig.start(upper_name)
    orig_lower = rig.start(wrist) - rig.start(lower_name)
    rig.orient(
        upper_name, basis(upper_dir, inward) @ basis(orig_upper, palm).inverted(), absolute=True
    )
    rig.orient(
        lower_name, basis(lower_dir, inward) @ basis(orig_lower, palm).inverted(), absolute=True
    )
    flick = radians(2.2 * sin(TAU * (p - 0.055)) - (2.0 if gait.running else 5.0))
    wrist_direction = Quaternion((1, 0, 0), flick) @ lower_dir
    rig.orient(
        wrist, basis(wrist_direction, inward) @ basis(forward, palm).inverted(), absolute=True
    )
    # Fingers remain loosely curved. Extra curl on the little finger softens the silhouette.
    for i, digit in enumerate(("Index", "Middle", "Ring", "Pinky")):
        base = wrist + digit
        bone = (rig.start(base + "2") - rig.start(base + "1")).normalized()
        axis = bone.cross(palm).normalized()
        curl = (42.0 if gait.running else 21.0) + i * 3.8 + 1.6 * delayed
        for j, r in enumerate((1.0, 0.75, 0.48), 1):
            rig.orient(base + str(j), Quaternion(axis, radians(r * curl)))
    thumb_base = wrist + "Thumb"
    bone = rig.start(thumb_base + "2") - rig.start(thumb_base + "1")
    axis = bone.cross(palm * 0.65 - thumb * 0.72).normalized()
    for j, r in enumerate((1.0, 0.7, 0.45), 1):
        rig.orient(
            thumb_base + str(j), Quaternion(axis, radians(r * (22.0 if gait.running else 12.0)))
        )


def body(rig, gait, t):
    phase = TAU * t
    weight = sin(phase + 0.025)
    if gait.running:
        bob = curve(
            (
                (0, -0.041),
                (0.25, -0.079),
                (0.54, -0.055),
                (0.72, -0.028),
                (0.86, -0.018),
                (1, -0.041),
            ),
            (2 * t) % 1,
        )
        lateral = 0.009 * weight
        yaw = -7.6 * cos(phase)
        lean = 10.4
        shoulder = 7.6 * cos(phase - 0.11)
        roll = 2.1 * sin(phase + 0.42)
    else:
        bob = -0.040 - 0.016 * cos(2 * phase - 0.64)
        lateral = 0.020 * weight
        yaw = -5.2 * cos(phase)
        lean = 3.0
        shoulder = 4.4 * cos(phase - 0.16)
        roll = 3.0 * sin(phase + 0.26)
    recoil = cos(2 * phase - 0.45)
    rig.pelvis(
        (lateral, -0.006 if gait.running else 0.0, bob),
        angles(10.3 if gait.running else 7.3, roll, yaw),
    )
    rig.orient("Spine", angles(lean * 0.48 + 0.7 * recoil, -roll * 0.43, (shoulder - yaw) * 0.35))
    rig.orient("Spine1", angles(lean * 0.33 + 0.35 * recoil, -roll * 0.30, (shoulder - yaw) * 0.33))
    rig.orient("Spine2", angles(lean * 0.19 + 0.35 * recoil, -roll * 0.20, (shoulder - yaw) * 0.32))
    rig.orient("Neck", angles(-lean * 0.48 - 0.64 * recoil, -0.4 * weight, -0.47 * shoulder))
    rig.orient("Head", angles(-lean * 0.21 - 0.38 * recoil, 0.48 * weight, -0.38 * shoulder))
    return shoulder, recoil


def secondary(rig, gait, t):
    # Backward flow follows travel direction; the hem and heavy locks respond
    # to the accelerations of the shoulders a little later than the skeleton.
    phase = TAU * t
    run = gait.running
    for side, sign in [("L", 1), ("R", -1)]:
        lag = sin(phase - 0.65) * sign
        step = cos(2 * phase - 0.95)
        back = (16.0 if run else 9.0) + (4.2 if run else 1.8) * step + 2.2 * lag
        rig.orient("Cape." + side, angles(back, -sign * (4.4 + 1.3 * lag), sign * 2.7 * lag))
        rig.orient(
            "Hair." + side,
            angles(
                (7.0 if run else 2.0) + (4.0 if run else 1.4) * cos(2 * phase - 1.23),
                1.4 * sin(phase - 0.87),
                2.6 * sin(phase - 0.83),
            ),
        )
    rig.orient(
        "Cape.Back",
        angles(
            (23.0 if run else 8.0) + (4.7 if run else 2.0) * cos(2 * phase - 0.89),
            1.2 * sin(phase - 0.77),
            2.4 * sin(phase - 0.72),
        ),
    )


def build_gaits(scene):
    arm = next(
        o for o in scene.objects if o.type == "ARMATURE" and o.data.bones.get(PREFIX + "Hips")
    )
    mesh = next(o for o in scene.objects if o.type == "MESH" and o.find_armature() == arm)
    arm.hide_set(False)
    refine_garment_skin(arm, mesh)
    arm.animation_data_create()
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    clips = {}
    rig = Rig(arm)
    soles = shoes_and_weights(mesh, rig)
    for gait in (WALK, RUN):
        action = bpy.data.actions.new(gait.name)
        arm.animation_data.action = action
        rig.previous.clear()
        for sample in range(2 * gait.frames + 1):
            i = 0.5 * sample
            t = (i % gait.frames) / gait.frames
            rig.begin(i + 1)
            twist, bounce = body(rig, gait, t)
            for side, sign, p in [("Left", 1, t), ("Right", -1, (t + 0.5) % 1.0)]:
                leg(rig, soles, side, sign, gait, p)
                arm_swing(rig, side, sign, gait, p, twist, bounce)
            secondary(rig, gait, t)
        action.use_fake_user = True
        clips[gait.name] = {"action": action, "frames": gait.frames, "speed": gait.speed}
    arm.animation_data.action = clips["Walk"]["action"]
    scene.frame_start = 1
    scene.frame_end = WALK.frames
    scene.frame_set(1)
    return arm, mesh, clips
