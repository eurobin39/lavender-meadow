"""Protect the leading shoe during the native NLA crossfade, while leaving both source Actions usable independently."""
import bpy
import numpy as np


def mapped_driver(owner, axis, samples):
    curve = owner.driver_add('delta_location', axis)
    for modifier in list(curve.modifiers):
        curve.modifiers.remove(modifier)
    curve.driver.expression = 'frame'
    for frame, value in samples:
        key = curve.keyframe_points.insert(frame, float(value), options={'FAST'})
        key.interpolation = 'LINEAR'
    curve.extrapolation = 'CONSTANT'
    curve.update()


def settle_transition(scene, arm, mesh, travel, first, length):
    # Ease the pose blend itself. The driver's measured offsets then have
    # a smooth approach and release at the two ends of the planted step.
    strip = arm.animation_data.nla_tracks['Run'].strips[0]
    strip.blend_in = 0
    strip.use_animated_influence = True
    for frame, influence in ((first, 0), (first+length/2, .5), (first+length, 1)):
        strip.influence = influence
        strip.keyframe_insert('influence', frame=frame)

    # The left shoe strikes as Run begins. Match the displacement of actual
    # sole material points, even as the heel contact rolls toward the toes.
    boots = [v.index for v in mesh.data.vertices if v.co.z < .045]
    left = [i for i, index in enumerate(boots) if mesh.data.vertices[index].co.x > 0]

    substeps = 8
    offsets = []
    displacement = np.zeros(2)
    previous = None
    for tick in range(length * substeps + 1):
        frame = first + tick / substeps
        scene.frame_set(int(frame), subframe=frame%1)
        evaluated = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        vertices = evaluated.data.vertices
        matrix = evaluated.matrix_world
        world = np.array([matrix @ vertices[i].co for i in boots])
        shoe = world[left]
        if previous is not None:
            height = .5 * (shoe[:, 2] + previous[:, 2])
            contact = height < height.min() + .0013
            displacement -= np.median((shoe-previous)[contact, :2], axis=0)
        previous = shoe
        vertical = -np.min(world[:, 2]) if 0 < tick < length * substeps else 0
        offsets.append((frame, float(displacement[0]), float(displacement[1]), float(vertical)))
    # The tracking set receives only a broad, smooth change of travel.
    # The skeleton takes the residual, so the lens does not follow shoe jitter.
    lead, settle = 2, 4
    left_tick = -lead * substeps
    right_tick = (length + settle) * substeps
    for axis in (0, 1):
        tracking, local = [], []
        final = offsets[-1][axis+1]
        for tick in range(left_tick, right_tick+1):
            frame = first + tick/substeps
            u = (tick-left_tick)/(right_tick-left_tick)
            follow = final * u*u*(3-2*u)
            offset = offsets[max(0,min(tick,len(offsets)-1))][axis+1]
            tracking.append((frame,follow))
            local.append((frame,offset-follow))
        mapped_driver(travel, axis, tracking)
        mapped_driver(arm, axis, local)
    # Vertical sole correction is independent of the tracking set.
    mapped_driver(arm, 2, [(row[0], row[3]) for row in offsets])
    scene.frame_set(scene.frame_start)
