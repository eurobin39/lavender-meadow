"""Optional native Blender IK for the Atelier character, installed after GLB export.

Call install_controls in the preferred matching pose (the published pose is at
frame 80). Armature object custom properties blend each limb independently.
"""
from math import cos, pi, sin

import bpy
from mathutils import Vector

FK = "FK • body"
FINGERS = "FK • fingers"
EYES = "FK • eyes"
SECONDARY = "Secondary • hair and costume"
IK = "IK • hand, foot and pole controls"
MECHANISM = "Mechanism • hidden"
VERSION = "Atelier IK version"

LIMBS = (
    ('right','Hand','UpperArm','LowerArm'),
    ('left','Hand','UpperArm','LowerArm'),
    ('right','Foot','UpperLeg','LowerLeg'),
    ('left','Foot','UpperLeg','LowerLeg'),
)


def identifiers(side, end):
    suffix = "R" if side=="right" else "L"
    title = "Arm" if end=="Hand" else "Leg"
    return {
        'switch': f"IK {side} {end.lower()}",
        'target': f"CTRL.{end}.{suffix}",
        'pole': f"CTRL.{title} pole.{suffix}",
        'upper': f"MCH.{title} upper.{suffix}",
        'lower': f"MCH.{title} lower.{suffix}",
        'upper_out': f"MCH.{title} upper out.{suffix}",
        'lower_out': f"MCH.{title} lower out.{suffix}",
    }


def activate(arm):
    active = bpy.context.view_layer.objects.active
    if active and active.mode!='OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active=arm


def snapshot(arm,bones):
    bpy.context.view_layer.update()
    return {key:arm.pose.bones[name].matrix.copy() for key,name in bones.items()}


def pole_position(a,b,c):
    direction = (c-a).normalized()
    off = (b-a)-direction*(b-a).dot(direction)
    if off.length < (c-a).length*.001:
        fallback=Vector((0,-1,0))
        off=fallback-direction*direction.dot(fallback)
    return b+off.normalized()*(b-a).length*.88


def add_bone(arm,name,head,tail,collection,parent=None,rotation=None):
    e=arm.data.edit_bones.new(name)
    e.head=head
    e.tail=tail
    e.use_deform=False
    if parent:
        e.parent=arm.data.edit_bones[parent]
    if rotation is not None:
        e.align_roll(rotation@Vector((0,0,1)))
    for group in list(e.collections):
        group.unassign(e)
    arm.data.collections[collection].assign(e)
    return e


def oriented_bone(arm,name,matrix,length,collection,parent=None):
    rot=matrix.to_quaternion()
    head=matrix.translation
    return add_bone(arm,name,head,head+rot@Vector((0,length,0)),collection,parent,rot)


def widgets():
    coll=bpy.data.collections.new("Atelier • control shapes")
    bpy.context.scene.collection.children.link(coll)
    coll.hide_viewport=True
    coll.hide_render=True
    ring_verts=[]
    edges=[]
    for axis in range(3):
        start=len(ring_verts)
        for i in range(20):
            angle=2*pi*i/20
            xyz=[0.,0.,0.]
            xyz[(axis+1)%3]=cos(angle)
            xyz[(axis+2)%3]=sin(angle)
            ring_verts.append(tuple(xyz))
            edges.append((start+i,start+(i+1)%20))
    pole_verts=[(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]
    pole_edges=[(i,j) for i in range(6) for j in range(i+1,6) if i//2!=j//2]
    shapes=[]
    for title,verts,lines in (("target",ring_verts,edges),("pole",pole_verts,pole_edges)):
        name="WGT.Atelier."+title
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(verts,lines,[])
        mesh.update()
        obj=bpy.data.objects.new(name,mesh)
        coll.objects.link(obj)
        shapes.append(obj)
    return shapes


def add_switch(arm,name):
    arm[name]=0.0
    arm.id_properties_ui(name).update(min=0.,max=1.,soft_min=0.,soft_max=1.,
        description="0 uses the original FK keys. 1 uses the spherical IK target and diamond pole.")


def driven_rotation(arm,source,target,prop):
    c=arm.pose.bones[source].constraints.new('COPY_ROTATION')
    c.name="Atelier • "+prop
    c.target=arm
    c.subtarget=target
    c.owner_space='POSE'
    c.target_space='POSE'
    c.influence=0.
    drv=c.driver_add('influence').driver
    drv.type='AVERAGE'
    var=drv.variables.new()
    var.name='ik_blend'
    var.type='SINGLE_PROP'
    var.targets[0].id=arm
    var.targets[0].data_path='["'+prop+'"]'


def calibrate_pole(arm,control,goal):
    """Fit Blender's bone-roll-specific pole-angle convention in the saved pose."""
    c=arm.pose.bones[control['lower']].constraints['Atelier • two-bone IK']
    pose=arm.pose.bones[control['lower']]
    best=0.
    step=pi/4
    for _ in range(6):
        base=best
        candidates=[]
        for i in (0,-1,1,-2,2,-3,3,-4,4):
            value=(base+i*step+pi)%(2*pi)-pi
            c.pole_angle=value
            bpy.context.view_layer.update()
            candidates.append(((pose.head-goal).length_squared,value))
        best=min(candidates)[1]
        step/=4
    c.pole_angle=best
    bpy.context.view_layer.update()


def organize(arm,bones):
    semantic_by_name={v:k for k,v in bones.items()}
    for group in (FK,FINGERS,EYES,SECONDARY,IK,MECHANISM):
        if not arm.data.collections.get(group):
            arm.data.collections.new(group)
    for b in arm.data.bones:
        semantic=semantic_by_name.get(b.name,'')
        if semantic.endswith('Eye'):
            group=EYES
        elif any(x in semantic for x in ('Index','Middle','Ring','Little','Thumb')):
            group=FINGERS
        elif semantic:
            group=FK
        else:
            group=SECONDARY
        for coll in list(b.collections):
            coll.unassign(b)
        arm.data.collections[group].assign(b)
    arm.data.collections[SECONDARY].is_visible=False
    arm.data.collections[FINGERS].is_visible=False
    arm.data.collections[EYES].is_visible=False
    arm.data.collections[MECHANISM].is_visible=False


def snap_controls_to_pose(arm,bones):
    """Match target positions to the current FK take before switching limbs on."""
    saved=snapshot(arm,bones)
    for side,end,upper,lower in LIMBS:
        names=identifiers(side,end)
        target=arm.pose.bones[names['target']]
        pole=arm.pose.bones[names['pole']]
        target.matrix=saved[side+end]
        m=pole.matrix.copy()
        m.translation=pole_position(*(saved[side+k].translation for k in (upper,lower,end)))
        pole.matrix=m
    bpy.context.view_layer.update()


def install_controls(arm,bones):
    """Install once, matching the current frame. Four object switches default to 0."""
    if arm.data.get(VERSION):
        return
    activate(arm)
    organize(arm,bones)
    initial=snapshot(arm,bones)
    parent_info={}
    for side,end,upper,lower in LIMBS:
        name=bones[side+upper]
        parent=arm.pose.bones[name].parent
        parent_info[side+end]=(parent.name,parent.bone.matrix_local @ parent.matrix.inverted())
        add_switch(arm,identifiers(side,end)['switch'])

    bpy.ops.object.mode_set(mode='EDIT')
    for side,end,upper,lower in LIMBS:
        n=identifiers(side,end)
        parent,correction=parent_info[side+end]
        a,b,c=(initial[side+k].translation for k in (upper,lower,end))
        ca,cb,cc=(correction@point for point in (a,b,c))
        ref=(b-a).cross(c-b)
        e=add_bone(arm,n['upper'],ca,cb,MECHANISM,parent)
        e.align_roll(correction.to_quaternion()@ref.normalized())
        e=add_bone(arm,n['lower'],cb,cc,MECHANISM,n['upper'])
        e.align_roll(correction.to_quaternion()@ref.normalized())
        e.use_connect=True
        length=(b-a).length*.25
        oriented_bone(arm,n['target'],initial[side+end],length,IK)
        at=pole_position(a,b,c)
        add_bone(arm,n['pole'],at,at+Vector((0,0,length*.75)),IK)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.update()

    # With intent-matched mechanism lengths, each wrist or ankle reaches the
    # actual child joint. The imported deformation bone's edit tail can point
    # somewhere else entirely and is therefore unsuitable as an IK endpoint.
    offsets=[]
    for side,end,upper,lower in LIMBS:
        n=identifiers(side,end)
        c=arm.pose.bones[n['lower']].constraints.new('IK')
        c.name='Atelier • two-bone IK'
        c.target=arm
        c.subtarget=n['target']
        c.pole_target=arm
        c.pole_subtarget=n['pole']
        c.chain_count=2
        c.use_stretch=False
        c.iterations=96
        calibrate_pole(arm,n,initial[side+lower].translation)
        for source,label in ((upper,'upper'),(lower,'lower')):
            mech=arm.pose.bones[n[label]]
            matrix=mech.bone.matrix_local @ mech.matrix.inverted() @ initial[side+source]
            offsets.append((n[label+'_out'],matrix,mech.length*.32,MECHANISM,n[label]))

    bpy.ops.object.mode_set(mode='EDIT')
    for args in offsets:
        oriented_bone(arm,*args)
    bpy.ops.object.mode_set(mode='OBJECT')
    target_shape,pole_shape=widgets()
    for side,end,upper,lower in LIMBS:
        n=identifiers(side,end)
        scale=(initial[side+upper].translation-initial[side+lower].translation).length
        for k,shape,factor in [('target',target_shape,.14),('pole',pole_shape,.08)]:
            p=arm.pose.bones[n[k]]
            p.custom_shape=shape
            p.use_custom_shape_bone_size=False
            p.custom_shape_scale_xyz=(scale*factor,)*3
            p.color.palette='THEME04' if side=='left' else 'THEME03'
            p.custom_shape_wire_width=2.0
        for source,label in ((upper,'upper_out'),(lower,'lower_out'),(end,'target')):
            driven_rotation(arm,bones[side+source],n[label],n['switch'])
    arm.data[VERSION]=1
    arm.data.display_type='STICK'
    arm.show_in_front=True
    bpy.context.view_layer.update()
