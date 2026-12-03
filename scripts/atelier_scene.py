"""Build the Plum Atelier character in Blender 4.5 from the prepared glTF base."""
import argparse
import json
from pathlib import Path
import sys
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from atelier_accessories import add_accessories,add_brush
from atelier_motion import animate,brush_grip
from atelier_stage import set_stage
from atelier_inkwell import add_inkwell
from atelier_controls import install_controls
from atelier_tassel import bind_tassel
from atelier_gltf import promote_skin_meshes

parser=argparse.ArgumentParser()
parser.add_argument('source',type=Path)
parser.add_argument('destination',type=Path)
parser.add_argument('--draft',action='store_true')
args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
dest=args.destination.resolve()
dest.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_homefile(use_empty=True)
sc=bpy.context.scene
bpy.ops.import_scene.gltf(filepath=str(args.source),import_pack_images=True,merge_vertices=True)
arm=next(o for o in sc.objects if o.type=='ARMATURE')
arm.name='Plum Atelier • performance rig'
arm.show_in_front=False
bones=json.loads((args.source.parent/'bones.json').read_text())
face=bpy.data.objects['Face']
body=bpy.data.objects['Body']
base_meshes=[o for o in sc.objects if o.type=='MESH' and any(m.type=='ARMATURE' for m in o.modifiers)]
base_objects=[arm]+base_meshes
for obj in list(sc.objects):
    if obj not in base_objects:
        bpy.data.objects.remove(obj,do_unlink=True)


def bind(obj,key):
    # Bring geometry constructed in today's pose back into the bone's bind space.
    # A single-weight skin can then be edited/exported just like the character's skin.
    bone=bones.get(key,key)
    w=arm.matrix_world
    rest_from_pose=w @ arm.data.bones[bone].matrix_local @ arm.pose.bones[bone].matrix.inverted() @ w.inverted()
    if obj.type=='MESH':
        obj.data.transform(rest_from_pose @ obj.matrix_world)
    obj.parent=arm
    obj.matrix_parent_inverse=w.inverted()
    group=obj.vertex_groups.new(name=bone)
    group.add(list(range(len(obj.data.vertices))),1,'REPLACE')
    mod=obj.modifiers.new('Follow '+bone,'ARMATURE');mod.object=arm
    base_objects.append(obj)


# A single smoothing pass rounds the coarse sleeve, skirt and shoe silhouettes.
# Bake on the rest mesh, before skinning, so the exported model has the same outline.
bpy.context.view_layer.objects.active=body
smooth=body.modifiers.new('Tailoring finish','SUBSURF')
smooth.levels=smooth.render_levels=1
smooth.boundary_smooth='PRESERVE_CORNERS'
bpy.ops.object.modifier_move_to_index(modifier=smooth.name,index=0)
bpy.ops.object.modifier_apply(modifier=smooth.name)
worldverts=[body.matrix_world@v.co for v in body.data.vertices]
tree=BVHTree.FromPolygons(worldverts,[p.vertices[:] for p in body.data.polygons])
hit,_,_,_=tree.ray_cast(Vector((0,-1,1.410)),Vector((0,1,0)))
add_accessories(.226,1.721,-.006,bind,chest=(0,hit.y-.002,hit.z) if hit else None)
from atelier_groom import add_groom
add_groom(arm,bones,bind)
add_inkwell(bind)
for m in bpy.data.materials:
    if not m.use_nodes:continue
    for bs in [n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED']:
        if 'SKIN' in m.name:
            bs.inputs['Subsurface Weight'].default_value=.085
            bs.inputs['Subsurface Scale'].default_value=.004
            bs.inputs['Subsurface Radius'].default_value=(1.0,.48,.30)
            bs.inputs['Specular IOR Level'].default_value=.27
        if 'HAIR' in m.name:
            anisotropy=bs.inputs.get('Anisotropic IOR Level') or bs.inputs.get('Anisotropic')
            if anisotropy: anisotropy.default_value=.32
            bs.inputs['Specular IOR Level'].default_value=.27
        if 'Eye' in m.name:
            bs.inputs['Specular IOR Level'].default_value=.15
        if 'CLOTH' in m.name:
            bs.inputs['Sheen Weight'].default_value=.14
            bs.inputs['Sheen Roughness'].default_value=.52
        if 'Eyelash' in m.name or 'Eyeline' in m.name:
            bs.inputs['Specular IOR Level'].default_value=.08
    if hasattr(m,'surface_render_method') and any(w in m.name for w in ('HairBack','Eyelash','Eyeline','EyeHighlight')):
        m.surface_render_method='DITHERED'
motion=animate(arm,bones,[face])
sc.frame_set(1)
start,end=brush_grip(arm,bones)
brush=add_brush(start,end,bind,'rightHand')
bind_tassel(arm,bones,brush,start,end)
sc.frame_set(80)
# Place the working mesh and the set into separate collections for an uncluttered editing file.
character=bpy.data.collections.new('01 • CHARACTER');sc.collection.children.link(character)
for ob in base_objects:
    for c in list(ob.users_collection):c.objects.unlink(ob)
    character.objects.link(ob)
cameras=set_stage(sc)
eye_focus=bpy.data.objects.new('Focus • eyes',None);bpy.context.collection.objects.link(eye_focus)
eye_focus.empty_display_size=.018
eye_focus.parent=arm;eye_focus.parent_type='BONE';eye_focus.parent_bone=bones['head']
bpy.context.view_layer.update()
# Aim the lens at the actual eye plane while allowing composition to stay independent.
pos=arm.matrix_world @ ((arm.pose.bones[bones['leftEye']].head + arm.pose.bones[bones['rightEye']].head)*.5)
mw=eye_focus.matrix_world.copy();mw.translation=pos+Vector((0,-.045,0));eye_focus.matrix_world=mw
for c in cameras.values(): c.data.dof.focus_object=eye_focus
set_collection=bpy.data.collections.new('02 • PORTRAIT STUDIO');sc.collection.children.link(set_collection)
for ob in list(sc.objects):
    if ob in base_objects:continue
    for c in list(ob.users_collection):c.objects.unlink(ob)
    set_collection.objects.link(ob)
sc.render.engine='CYCLES'
sc.cycles.samples=64
sc.render.use_persistent_data=True
sc.cycles.use_denoising=True
sc.cycles.max_bounces=6
sc.cycles.transparent_max_bounces=8
sc.cycles.use_light_tree=True
sc.render.resolution_x=1200;sc.render.resolution_y=1500;sc.render.resolution_percentage=100
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'
sc.view_settings.exposure=.20
sc.camera=cameras['portrait'];sc.frame_set(80)
sc['Performance']='Five seconds at 24 fps. Frames 1–120, with a matching closure key on 121.'
sc['Base asset']='Victoria Rubin / β AvatarSample_4 • pixiv Inc. • CC0 1.0'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.region_3d.view_perspective='CAMERA'
            space.region_3d.view_camera_zoom=0
            space.overlay.show_overlays=False
            space.shading.color_type='MATERIAL'
            space.shading.type='MATERIAL'
bpy.ops.object.select_all(action='DESELECT')
bpy.context.view_layer.objects.active=arm
sc.render.image_settings.file_format='PNG'
sc.render.image_settings.color_mode='RGB'
sc.render.film_transparent=False
sc.render.filepath='//plum-atelier-'
bpy.context.preferences.filepaths.save_version=0
bpy.ops.file.pack_all()
if not args.draft:
    for ob in base_objects:ob.select_set(True)
    sc.frame_end=121
    bpy.ops.export_scene.gltf(filepath=str(dest/'Plum Atelier.glb'),export_format='GLB',use_selection=True,
                              export_animation_mode='ACTIVE_ACTIONS',
                              export_nla_strips_merged_animation_name='Plum Atelier - Brush Greeting',
                              export_force_sampling=True,export_skins=True,export_morph=True,
                              export_frame_range=False,export_anim_slide_to_zero=True,export_texcoords=True,export_normals=True,
                              export_tangents=True,export_all_influences=False)
    promote_skin_meshes(dest/'Plum Atelier.glb',dest/'Plum Atelier.glb')
    sc.frame_end=120
    sc.frame_set(80)
    install_controls(arm,bones)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active=arm
    arm.select_set(True)
    info=bpy.data.texts.new('START HERE • 사용 안내')
    info.write((dest/'사용 안내.md').read_text() if (dest/'사용 안내.md').is_file() else 'Space plays the performance. Pose Mode for FK/IK controls.')
bpy.ops.wm.save_as_mainfile(filepath=str(dest/'Plum Atelier.blend'),compress=True)
print('ATELIER_READY',len(base_objects),motion)
