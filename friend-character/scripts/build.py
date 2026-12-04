"""Rebuild from the friend's immutable Character.blend, using native Blender and glTF."""
from pathlib import Path
import sys
import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(HERE))
sys.path.insert(1,str(PROJECT.parent/'scripts'))
from performance import prepare_performance, brush_grip
from expression import add_expression
from atelier_accessories import add_brush
from atelier_tassel import bind_tassel
from atelier_gltf import promote_skin_meshes
from atelier_controls import install_controls
from studio import studio_setup

scene=bpy.context.scene
if Path(bpy.data.filepath).resolve()==(PROJECT/'Character - Performance.blend').resolve():
    raise RuntimeError('Start from source/Character.blend when rebuilding.')
bpy.context.preferences.filepaths.save_version=0
arm,meshes=prepare_performance(scene)
if len(meshes)!=1:raise RuntimeError('Expected exactly one supplied skinned character.')
character=meshes[0]
add_expression(character)
bones={}
for b in arm.data.bones:
    if b.name.startswith('mixamorig:'):
        label=b.name.split(':',1)[1]
        key=label[0].lower()+label[1:]
        bones[key]=b.name
for side in ('left','right'):
    for semantic,tail in [('UpperArm','Arm'),('LowerArm','ForeArm'),('UpperLeg','UpLeg'),('LowerLeg','Leg')]:
        bones[side+semantic]='mixamorig:'+side.title()+tail
objects=[arm,*meshes]


def mount(obj,semantic):
    bone=bones[semantic]
    w=arm.matrix_world
    rest_from_pose=w@arm.data.bones[bone].matrix_local@arm.pose.bones[bone].matrix.inverted()@w.inverted()
    obj.data.transform(rest_from_pose@obj.matrix_world)
    obj.parent=arm
    obj.matrix_parent_inverse=w.inverted()
    group=obj.vertex_groups.new(name=bone)
    group.add(list(range(len(obj.data.vertices))),1.0,'REPLACE')
    mod=obj.modifiers.new('Grip attachment','ARMATURE')
    mod.object=arm
    objects.append(obj)


scene.frame_set(1)
bpy.context.view_layer.update()
start,end=brush_grip(arm)
brush=add_brush(start,end,mount,'rightHand')
bind_tassel(arm,bones,brush,start,end)
# Export the closure key as t=5 but play only the 120 unique frames in Blender.
scene.frame_set(1)
scene.frame_end=121
bpy.ops.object.select_all(action='DESELECT')
for ob in objects:
    ob.hide_set(False)
    ob.select_set(True)
bpy.context.view_layer.objects.active=arm
glb=PROJECT/'Character.glb'
bpy.ops.export_scene.gltf(filepath=str(glb),export_format='GLB',use_selection=True,
                          export_animation_mode='ACTIVE_ACTIONS',
                          export_nla_strips_merged_animation_name='Brush Greeting',
                          export_frame_range=False,export_anim_slide_to_zero=True,
                          export_skins=True,export_force_sampling=True,export_all_influences=False,
                          export_morph=True,export_morph_normal=True,
                          export_image_format='AUTO',export_texcoords=True,export_normals=True)
promote_skin_meshes(glb,glb)
scene.frame_end=120
scene.frame_set(48)
# The studio belongs only to the .blend. Keep the existing authored character material intact.
for obj in list(scene.objects):
    if obj.type in ('LIGHT','CAMERA'):
        bpy.data.objects.remove(obj,do_unlink=True)
char_collection=bpy.data.collections.new('01 • CHARACTER')
scene.collection.children.link(char_collection)
for ob in objects:
    for old in list(ob.users_collection):old.objects.unlink(ob)
    char_collection.objects.link(ob)
cameras=studio_setup(scene)
set_collection=bpy.data.collections.new('02 • PORTRAIT STUDIO')
scene.collection.children.link(set_collection)
for ob in list(scene.objects):
    if ob in objects:continue
    for old in list(ob.users_collection):old.objects.unlink(ob)
    set_collection.objects.link(ob)
scene.camera=cameras['portrait']
scene.frame_set(48)
install_controls(arm,bones)
scene.render.engine='CYCLES'
scene.cycles.samples=64
scene.cycles.use_denoising=True
scene.cycles.max_bounces=5
scene.render.use_persistent_data=True
scene.render.resolution_x=1200
scene.render.resolution_y=1500
scene.render.resolution_percentage=100
scene.render.film_transparent=False
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'
scene.render.filepath='//Portrait.png'
scene.use_nodes=False
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
scene.view_settings.exposure=-.34
scene['Source']='Original character mesh, UVs and packed 4096 px image from the supplied source/Character.blend'
scene['Performance']='24 fps, 1–120. Frame 121 duplicates frame 1. IK targets matched at frame 48.'
bpy.ops.object.select_all(action='DESELECT')
arm.select_set(True);bpy.context.view_layer.objects.active=arm
for screen in bpy.data.screens:
    for a in screen.areas:
        if a.type=='VIEW_3D':
            sp=a.spaces.active
            sp.region_3d.view_perspective='CAMERA'
            sp.region_3d.view_camera_zoom=0
            sp.overlay.show_overlays=False
            sp.shading.type='MATERIAL'
            sp.shading.color_type='TEXTURE'
text=bpy.data.texts.new('START HERE • 사용 안내')
text.write((PROJECT/'사용 안내.md').read_text())
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(PROJECT/'Character - Performance.blend'),compress=True)
print('BUILT_CHARACTER',len(character.data.vertices),'vertices,',len(objects)-1,'skinned objects')
