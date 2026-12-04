"""Stage movement for the native Blender walk and run preview."""
import math

import bpy
import numpy as np
from mathutils import Vector

from atelier_stage import camera
from transition import map_frames


def smoothstep(t):
    t = min(1., max(0., t))
    return t * t * (3. - 2. * t)


def heading(t):
    # Start straight through the gait handoff, bank gently into the diagonal,
    # then straighten for the approach shot.
    return math.radians(20.) * smoothstep((t-.10)/.51) - math.radians(11.) * smoothstep((t-.61)/.39)


def rotation(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s], [s, c]])


def stage_course(scene, travel):
    arm = next(o for o in travel.children if o.type == 'ARMATURE')
    mesh = next(o for o in scene.objects if o.type == 'MESH' and o.find_armature() == arm)
    boots = np.array([v.index for v in mesh.data.vertices if v.co.z < .044], dtype=np.intp)
    coordinates = np.empty(3 * len(mesh.data.vertices), dtype=np.float32)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    start, end = scene.frame_start, scene.frame_end
    run = scene.timeline_markers['Run'].frame
    frames = np.arange(start, end+.01, .25)
    positions, corrections, headings = [], [], []
    previous_linear = None
    for frame in frames:
        scene.frame_set(int(frame), subframe=frame % 1)
        linear = np.array(travel.matrix_world.translation[:2])
        angle = heading((frame-run)/(end-run))
        R = rotation(angle)
        if previous_linear is None:
            moving = linear.copy()
        else:
            moving = moving + .5*(previous_R+R) @ (linear-previous_linear)
            if abs(angle-headings[-1]) > 1e-9:
                shoe = mesh.evaluated_get(depsgraph)
                shoe.data.vertices.foreach_get('co', coordinates)
                world = np.array(shoe.matrix_world)
                pts = coordinates.reshape(-1, 3)[boots] @ world[:3,:3].T + world[:3,3]
                low = pts[:,2].min()
                # Turn around the supporting outsole. During flight the hips
                # continue along the tangent, with no foot anchoring.
                if low < .004:
                    support = pts[pts[:,2] <= low+.0014,:2].mean(axis=0) - linear
                    moving -= (R-previous_R) @ support
        positions.append(moving.copy())
        corrections.append(moving-R@linear)
        headings.append(angle)
        previous_R = R
        previous_linear = linear
    course = bpy.data.objects.new('Course · running turn', None)
    scene.collection.objects.link(course)
    course.empty_display_size = .08
    travel.parent = course
    for axis in (0, 1):
        map_frames(course.driver_add('location', axis),
                   [(f, v[axis]) for f, v in zip(frames, corrections)])
    map_frames(course.driver_add('rotation_euler', 2), zip(frames, headings))
    return frames, np.array(positions), run


def directed_shot(scene, frames, positions, name, first, last, offset_in, offset_out,
                  lens, focus_height, lag, lead, ortho=0.):
    # Move the camera chiefly along the walking line. Partial following along its
    # right vector leaves world travel visible in frame, while keeping depth stable.
    center_line = np.array([.5*(np.interp(first, frames, col)+np.interp(last,frames,col))
                            for col in positions.T])
    orbit_a, orbit_b = Vector(offset_in), Vector(offset_out)
    sample_frames = list(np.arange(first, last+.01, 1.0))
    loc, rot = [], []
    for frame in sample_frames:
        progress = (frame-first)/max(1,last-first)
        relative = orbit_a.lerp(orbit_b, smoothstep(progress))
        forward = -relative.normalized()
        right = forward.cross(Vector((0,0,1))).normalized()
        actor = np.array([np.interp(frame,frames,col) for col in positions.T])
        stride = float(np.dot(actor-center_line, np.array(right[:2])))
        focus_xy = actor - np.array(right[:2]) * (lag*stride-lead)
        focus = Vector((*focus_xy, focus_height))
        loc.append(focus+relative)
        rot.append(forward.to_track_quat('-Z','Y').to_euler())
    obj = camera(name, loc[0], loc[0] - orbit_a, lens, 8)
    obj.data.dof.use_dof = False
    if ortho:
        obj.data.type = 'ORTHO'
        obj.data.ortho_scale = ortho
    for axis in range(3):
        map_frames(obj.driver_add('location',axis), [(f,v[axis]) for f,v in zip(sample_frames,loc)])
        map_frames(obj.driver_add('rotation_euler',axis), [(f,v[axis]) for f,v in zip(sample_frames,rot)])
    return obj


def stage_shots(scene, frames, positions, run):
    start, end = scene.frame_start, scene.frame_end
    profile_at = start + (run-start+1)//2
    front_at = run + round(.20*(end-run))
    high = directed_shot(scene, frames, positions, 'Walk · overhead approach', start, profile_at-1,
                         (-1.42, 1.79, 2.55), (-1.67,1.64,2.47), 63, .41, .80, .05, ortho=2.34)
    profile = directed_shot(scene, frames, positions, 'Walk · tracking camera', profile_at, front_at-1,
                            (-3.18,1.03,.47), (-3.28,.15,.46), 64, .48, .41, .06)
    front = directed_shot(scene, frames, positions, 'Run · tracking camera', front_at, end,
                          (-1.28,-3.20,.69), (-.65,-3.44,.71), 68, .48, .24, -.09)
    scene.timeline_markers['Walk'].camera = high
    scene.timeline_markers.new('Profile · crossing', frame=profile_at).camera = profile
    scene.timeline_markers.new('Front · run', frame=front_at).camera = front
    scene.camera = high
    scene.frame_set(start)
    return profile, front
