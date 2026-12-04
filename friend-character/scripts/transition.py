"""Protect the leading shoe during the native NLA crossfade, while leaving both source Actions usable independently."""
import math

import bpy
import numpy as np
from mathutils import Quaternion, Vector


def map_frames(curve, samples):
    for modifier in list(curve.modifiers):
        curve.modifiers.remove(modifier)
    curve.driver.expression = 'frame'
    for frame, value in samples:
        key = curve.keyframe_points.insert(frame, float(value), options={'FAST'})
        key.interpolation = 'LINEAR'
    curve.extrapolation = 'CONSTANT'
    curve.update()



def mapped_driver(owner, axis, samples):
    map_frames(owner.driver_add('delta_location', axis), samples)


def guide_left_arm(scene, arm, first, length):
    """Route the wrist around the skirt as the loose walk arm bends for the run."""
    peak = first + .4 * length
    half_width = 1.125 * length
    scene.frame_set(int(peak), subframe=peak % 1)
    upper = arm.pose.bones['mixamorig:LeftArm']
    hand = arm.pose.bones['mixamorig:LeftHand']
    axis = (hand.head - upper.head).cross(Vector((1, 0, 0))).normalized()
    axis = upper.matrix.to_quaternion().inverted() @ axis
    # A local additive shoulder rotation leaves the elbow bend and arm length intact.
    guide = bpy.data.objects.new('Left shoulder · gait change', None)
    scene.collection.objects.link(guide)
    guide.empty_display_size = .008
    guide.hide_render = True
    guide.hide_set(True)
    guide.rotation_mode = 'QUATERNION'
    guide.rotation_quaternion = Quaternion(axis, math.radians(7.5))
    arc = upper.constraints.new('COPY_ROTATION')
    arc.name = 'Skirt clearance · gait change'
    arc.target = guide
    arc.target_space = 'WORLD'
    arc.owner_space = 'LOCAL'
    arc.mix_mode = 'AFTER'
    samples = [(peak + half_width * u, math.cos(.5 * math.pi * u) ** 2)
               for u in np.linspace(-1., 1., 41)]
    samples[0] = (samples[0][0], 0.)
    samples[-1] = (samples[-1][0], 0.)
    map_frames(arc.driver_add('influence'), samples)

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
    guide_left_arm(scene, arm, first, length)
    scene.frame_set(scene.frame_start)
