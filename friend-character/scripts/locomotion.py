"""Source-character shoe geometry, skin weights and relaxed palm axes."""
from math import cos, sin

from performance import PREFIX, smooth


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


def hand_basis(rig, side):
    name = side + "Hand"
    forward = (rig.start(name + "Middle1") - rig.start(name)).normalized()
    thumb = (rig.start(name + "Index1") - rig.start(name + "Pinky1")).normalized()
    palm = forward.cross(thumb).normalized()
    if palm.z > 0:
        palm.negate()
    return forward, thumb, palm
