"""Rebuild two gait clips and the Blender tracking preview from Character.blend."""
from pathlib import Path
import sys

import bpy

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path[:0] = [str(HERE), str(PROJECT.parent / 'scripts')]
from atelier_controls import install_controls
from atelier_gltf import promote_skin_meshes
from expression import add_expression
from mocap_retarget import build_gaits
from studio import studio_setup
from transition import distance_at, ground_transition, guide_hands, map_frames, native_actions, phase_strips


def bone_names(arm):
    names = {}
    for bone in arm.data.bones:
        if bone.name.startswith('mixamorig:'):
            label = bone.name.split(':')[1]
            names[label[0].lower() + label[1:]] = bone.name
    for side in ('left', 'right'):
        for role, joint in [('UpperArm', 'Arm'), ('LowerArm', 'ForeArm'),
                            ('UpperLeg', 'UpLeg'), ('LowerLeg', 'Leg')]:
            names[side + role] = 'mixamorig:' + side.title() + joint
    return names


def make_strip(ad, name, clip, start):
    action = clip['action']
    ad.action = action
    slot = ad.action_slot
    ad.action = None
    track = ad.nla_tracks.new()
    track.name = name
    strip = track.strips.new(name, start, action)
    strip.action_slot = slot
    strip.extrapolation = 'NOTHING'
    return track, strip


def export_clips(destination, arm, character, clips):
    ad = arm.animation_data
    scene = bpy.context.scene
    native_fps = scene.render.fps
    # Match the subframe mocap bake while keeping both clips in real time.
    for name, clip in clips.items():
        track, strip = make_strip(ad, name, clip, 1)
        strip.scale = 4
        track.mute = True
    scene.render.fps = native_fps * 4
    bpy.ops.object.select_all(action='DESELECT')
    for obj in (arm, character):
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm
    target = destination / 'Character.glb'
    bpy.ops.export_scene.gltf(
        filepath=str(target), export_format='GLB', use_selection=True,
        export_animation_mode='NLA_TRACKS', export_merge_animation='NLA_TRACK',
        export_frame_range=False, export_anim_slide_to_zero=True, export_skins=True,
        export_force_sampling=True, export_all_influences=False, export_morph=True,
        export_morph_normal=True, export_morph_animation=False, export_image_format='AUTO',
        export_texcoords=True, export_normals=True)
    scene.render.fps = native_fps
    metadata = {name: {'speedMps': clip['speed'], 'rightStrike': clip['contacts']['rightStrike'],
                       'stance': clip['contacts']['stance']} for name, clip in clips.items()}
    promote_skin_meshes(target, target, animation_extras=metadata)
    for track in list(ad.nla_tracks):
        ad.nla_tracks.remove(track)


def tracking_preview(scene, arm, character, clips):
    native_actions(scene, clips)
    first, second = clips['Walk'], clips['Run']
    walk_frames, run_frames = first['frames'], second['frames']
    start = 1 + 3*walk_frames
    # One accelerating stride begins and ends on the left heel. Both actions
    # share the intermediate right strike as the cadence increases.
    length = round(2*walk_frames*run_frames/(walk_frames+run_frames))
    scene.frame_start = 1
    scene.frame_end = start + length + 4*run_frames - 1
    scene.timeline_markers.clear()
    scene.timeline_markers.new('Walk', frame=1)
    scene.timeline_markers.new('Accelerate', frame=start)
    scene.timeline_markers.new('Run', frame=start+length)
    ad = arm.animation_data
    _, walk = make_strip(ad, 'Walk', first, 1)
    walk.frame_end = start + length
    _, run = make_strip(ad, 'Run', second, start)
    run.frame_end = scene.frame_end + 1
    phase_strips(walk, run, start, length, scene.frame_end, clips)
    travel = bpy.data.objects.new('Travel · forward distance', None)
    scene.collection.objects.link(travel)
    travel.empty_display_size = .06
    travel['walkSpeedMps'] = first['speed']
    travel['runSpeedMps'] = second['speed']
    arm.parent = travel
    # The long linear segments need only their endpoints; subframe samples
    # describe the integrated acceleration across the change of gait.
    frames = [1] + [start+i*.5 for i in range(2*length+1)] + [scene.frame_end+1]
    path = [(frame, -distance_at(frame, start, length, first['speed'], second['speed'], scene.render.fps))
            for frame in frames]
    map_frames(travel.driver_add('location', 1), path)
    ground_transition(scene, arm, character, start, length, clips)
    guide_hands(scene, arm, character, start, length)
    return travel


def organize(scene, name, objects):
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    for obj in objects:
        for old in list(obj.users_collection):
            old.objects.unlink(obj)
        collection.objects.link(obj)


def build(destination):
    scene = bpy.context.scene
    bpy.context.preferences.filepaths.save_version = 0
    arm, character, clips = build_gaits(scene)
    add_expression(character)
    export_clips(destination, arm, character, clips)
    for obj in list(scene.objects):
        if obj.type in ('LIGHT', 'CAMERA'):
            bpy.data.objects.remove(obj, do_unlink=True)
    travel = tracking_preview(scene, arm, character, clips)
    subjects = (arm, character, travel)
    organize(scene, '01 · Character', subjects)
    studio_setup(scene, travel)
    organize(scene, '02 · Tracking studio', [obj for obj in scene.objects if obj not in subjects])
    scene.frame_set(1)
    bpy.context.view_layer.update()
    install_controls(arm, bone_names(arm))
    scene.sync_mode = 'FRAME_DROP'
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 960
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.filepath = '//Full Figure.png'
    scene.use_nodes = False
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -.28
    scene['Motion capture'] = 'Carnegie Mellon Graphics Lab · subject 35 · Walk 35_04 / Run 35_18 · NSF EIA-0196217'
    scene['Source'] = 'Character.blend · original mesh, UVs and packed 4096 px image'
    bpy.ops.object.select_all(action='DESELECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                space = area.spaces.active
                space.region_3d.view_perspective = 'CAMERA'
                space.region_3d.view_camera_zoom = 0
                space.overlay.show_overlays = False
                space.shading.type = 'SOLID'
                space.shading.light = 'STUDIO'
                space.shading.show_shadows = True
                space.shading.color_type = 'TEXTURE'
    text = bpy.data.texts.new('사용 안내')
    text.write((PROJECT / '사용 안내.md').read_text())
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(destination / 'Character - Performance.blend'), compress=True)


if Path(bpy.data.filepath).name != 'Character.blend':
    raise ValueError('Open the supplied source/Character.blend to rebuild the character.')
destination = Path(sys.argv[sys.argv.index('--') + 1]) if '--' in sys.argv else PROJECT
destination.mkdir(exist_ok=True, parents=True)
build(destination)
