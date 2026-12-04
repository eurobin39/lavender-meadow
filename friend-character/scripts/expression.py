"""Non-destructive eyelid morph for the supplied character's original mesh and UVs."""
from bisect import bisect_right
from heapq import heappop, heappush

from mathutils import Vector
from mathutils.bvhtree import BVHTree


# World-space socket profile at rest, from the inner corner to the outer corner.
# Each station records horizontal distance, upper lid height and lower lid height.
LID = (
    (.0098, .8558, .8558), (.0115, .8572, .8556), (.0129, .8592, .8552),
    (.0142, .8612, .8547), (.0156, .8624, .8543), (.0169, .8633, .8538),
    (.0183, .8637, .8536), (.0196, .8639, .8536), (.0208, .8639, .8538),
    (.0222, .8638, .8538), (.0235, .8637, .8540), (.0249, .8633, .8542),
    (.0262, .8626, .8549), (.0276, .8615, .8556), (.0290, .8605, .8567),
    (.0303, .8594, .8585), (.0320, .8590, .8590),
)
STATIONS = tuple(station[0] for station in LID)
# These two vertices belong to the separate left and right eye surfaces in Character.blend.
EYES = ((-1, 2452), (1, 7657))


def margins(x):
    j = max(1, min(len(LID) - 1, bisect_right(STATIONS, x)))
    x0, u0, l0 = LID[j - 1]
    x1, u1, l1 = LID[j]
    t = max(0., min(1., (x - x0) / (x1 - x0)))
    return u0 + (u1 - u0) * t, l0 + (l1 - l0) * t


def ease(a, b, x):
    t = max(0., min(1., (x - a) / (b - a)))
    return t * t * (3. - 2. * t)


def eye_surface(adjacency, seed):
    island = {seed}
    stack = [seed]
    while stack:
        for index, _ in adjacency[stack.pop()]:
            if index not in island:
                island.add(index)
                stack.append(index)
    return island


def neighboring_skin(adjacency, seed):
    # The hair intersects the face in projection. Restrict changes by walking
    # a short distance across real face edges from the upper lid.
    distances = {seed: 0.}
    queue = [(0., seed)]
    while queue:
        distance, index = heappop(queue)
        if distance != distances[index]:
            continue
        for other, length in adjacency[index]:
            next_distance = distance + length
            if next_distance < .043 and next_distance < distances.get(other, 1.):
                distances[other] = next_distance
                heappush(queue, (next_distance, other))
    return distances


def add_expression(mesh):
    """Build and animate Blink on the source mesh. Basis remains the friend's exact mesh."""
    data = mesh.data
    if len(data.vertices) != 11130:
        raise ValueError("The eyelid fit requires the original Character.blend vertex layout.")
    if data.shape_keys and "Blink" in data.shape_keys.key_blocks:
        return data.shape_keys.key_blocks["Blink"]
    if not data.shape_keys:
        mesh.shape_key_add(name="Basis")
    blink = mesh.shape_key_add(name="Blink", from_mix=False)
    world = mesh.matrix_world.copy()
    inverse = world.inverted()
    points = [world @ v.co for v in data.vertices]
    adjacency = [[] for _ in points]
    for edge in data.edges:
        i, j = edge.vertices
        distance = (points[i] - points[j]).length
        adjacency[i].append((j, distance))
        adjacency[j].append((i, distance))

    for sign, eye_seed in EYES:
        eye = eye_surface(adjacency, eye_seed)
        faces = [list(p.vertices) for p in data.polygons if p.vertices[0] in eye]
        sphere = BVHTree.FromPolygons(points, faces)
        guide = Vector((sign * .02130, -.07150, .86522))
        skin_seed = min((i for i in range(len(points)) if i not in eye),
                        key=lambda i: (points[i] - guide).length_squared)
        for i in neighboring_skin(adjacency, skin_seed):
            point = points[i]
            x = sign * point.x - (.00060 if sign > 0 else 0.)
            if not (.008 < x < .033 and .837 < point.z < .882 and point.y <= -.056):
                continue
            upper, lower = margins(x)
            opening = upper - lower
            if opening < .00002:
                continue
            seam = lower + .19 * opening
            if point.z > .5 * (upper + lower):
                blend = 1. - ease(.0010, .0145, point.z - upper)
                drop = -(upper - seam + .0009) * blend
            else:
                blend = 1. - ease(.0010, .0095, lower - point.z)
                drop = (seam - lower + .0005) * blend
            if not blend:
                continue
            target = point.copy()
            target.z += drop
            surface, _, _, _ = sphere.ray_cast(Vector((point.x, -.20, target.z)), Vector((0, 1, 0)))
            if surface is not None:
                target.y = min(point.y, surface.y - .00115 * blend)
            blink.data[i].co = inverse @ target

    # Six to eight frames per blink at 24 fps. The upper lid closes faster than it reopens.
    for frame, value in ((1, 0), (19, 0), (21, .85), (22, 1), (24, .40), (27, 0),
                         (85, 0), (87, .85), (88, 1), (90, .40), (93, 0), (121, 0)):
        blink.value = value
        blink.keyframe_insert(data_path="value", frame=frame, group="Eyelids")
    return blink
