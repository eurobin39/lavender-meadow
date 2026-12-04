"""A continuous, straight tracking shot for inspecting ground contact."""

import numpy as np
from mathutils import Vector

from atelier_stage import camera
from transition import map_frames


def tracking_shot(scene, travel):
    curve = next(
        c for c in travel.animation_data.drivers if c.data_path == "location" and c.array_index == 1
    )
    frames = [key.co.x for key in curve.keyframe_points]
    positions = np.array([key.co.y for key in curve.keyframe_points])
    # The camera travels on a parallel rail. The actor advances across the
    # frame as the fixed studio marks pass under the two supporting shoes.
    start, end = positions[0], positions[-1]
    width = 0.62
    follow = 1.0 - width / max(1.0, abs(end - start))
    offset = Vector((-3.10, -1.32, 0.39))
    focus = Vector((0.0, -0.5 * width, 0.48))
    camera_obj = camera("Gait · three-quarter tracking", focus + offset, focus, 57, 8)
    camera_obj.data.dof.use_dof = False
    baseline_y = camera_obj.location.y
    map_frames(
        camera_obj.driver_add("location", 1),
        [
            (frame, baseline_y + follow * (position - start))
            for frame, position in zip(frames, positions)
        ],
    )
    scene.camera = camera_obj
    scene.timeline_markers["Walk"].camera = camera_obj
    scene.frame_set(scene.frame_start)
    return camera_obj
