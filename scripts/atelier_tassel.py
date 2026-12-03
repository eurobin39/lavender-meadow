"""Secondary motion for the painter's real knotted silk brush tassel."""
from math import sqrt

import bpy
from mathutils import Quaternion, Vector

UPPER="Silk • brush cord"
LOWER="Silk • tassel fringe"
DOWN=Vector((0.,0.,-1.))


def smooth(lo,hi,x):
    t=max(0.,min(1.,(x-lo)/(hi-lo)))
    return t*t*(3.-2.*t)


def pendulum(anchors,length,fps,damping):
    """Small-angle damped pendulum forced by the moving suspension point.

    Several warm-up cycles converge to the periodic response. Short inner
    steps resolve the fast response of this miniature length of silk.
    """
    count=len(anchors)
    width=min(count//2,2)
    def acceleration(i):
        # Symmetric filtering suppresses key interpolation noise in acceleration.
        return sum(((anchors[(j+1)%count]-2*anchors[j%count]+anchors[(j-1)%count])*(fps*fps)
                    for j in range(i-width,i+width+1)),Vector())/(2*width+1)
    forces=[acceleration(i) for i in range(count)]
    damping_frequency=sqrt(9.81/length)
    state=Vector()
    velocity=Vector()
    dt=1./(fps*8)
    result=[]
    for cycle in range(4):
        for i in range(count):
            if cycle==3:
                result.append(state.copy())
            for sub in range(8):
                acc=forces[i].lerp(forces[(i+1)%count],sub/8.)
                drive=Vector((-acc.x,-acc.y,0))/length
                velocity+=(drive-state*(damping_frequency**2)-velocity*(2*damping*damping_frequency))*dt
                state+=velocity*dt
    return result


def bind_tassel(arm,bones,obj,start,end):
    """Call at frame 1 after add_brush. Accept either its result or the tassel."""
    scene=bpy.context.scene
    if "knotted brush tassel" not in obj.name:
        obj=next(o for o in scene.objects if "knotted brush tassel" in o.name and o.parent==arm)
    if UPPER in arm.data.bones:
        return
    first=scene.frame_start
    last=first+120
    scene.frame_set(first)
    hand=bones['rightHand']
    w=arm.matrix_world.copy()
    wrist=arm.pose.bones[hand]
    hand_rest=w @ wrist.bone.matrix_local
    first_hand=w @ wrist.matrix
    # Analytic attachment and knot centres used by atelier_accessories.add_brush.
    start,end=Vector(start),Vector(end)
    length=(end-start).length
    axis=(end-start).normalized()
    ref=Vector((0,1,0)) if abs(axis.y)<.9 else Vector((1,0,0))
    right=ref.cross(axis).normalized()
    out=right if abs(right.z)<.7 else axis.cross(right).normalized()
    root=start+length*(right*.011+axis*.011)
    pearl=root+length*(out*.022+DOWN*.108)
    tips=pearl+length*DOWN*.047
    to_hand_rest=hand_rest @ first_hand.inverted()
    rest_p=[to_hand_rest@p for p in (root,pearl,tips)]
    local=[w.inverted()@p for p in rest_p]
    # The source mesh was already rebound to hand rest space. Recover its
    # assembly pose for normalized depth weights, independently of object origin.
    to_first=first_hand @ hand_rest.inverted() @ obj.matrix_world
    groups=obj.vertex_groups
    rigid=groups[hand]
    cord=groups.new(name=UPPER)
    fringe=groups.new(name=LOWER)
    for v in obj.data.vertices:
        p=to_first@v.co
        depth=(root.z-p.z)/length
        follow=smooth(.008,.047,depth)
        bend=smooth(.007,.030,(pearl.z-p.z)/length)
        rigid.add([v.index],1.-follow,'REPLACE')
        if follow*(1.-bend)>0.:
            cord.add([v.index],follow*(1.-bend),'REPLACE')
        if follow*bend>0.:
            fringe.add([v.index],follow*bend,'REPLACE')

    if bpy.context.object and bpy.context.object.mode!='OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    arm.select_set(True)
    bpy.context.view_layer.objects.active=arm
    bpy.ops.object.mode_set(mode='EDIT')
    for i,(name,parent) in enumerate(((UPPER,hand),(LOWER,UPPER))):
        b=arm.data.edit_bones.new(name)
        b.head,b.tail=local[i:i+2]
        b.parent=arm.data.edit_bones[parent]
        b.use_connect=i==1
        b.use_deform=True
    bpy.ops.object.mode_set(mode='OBJECT')
    matrices=[]
    anchors=[]
    for frame in range(first,last):
        scene.frame_set(frame)
        m=w @ arm.pose.bones[hand].matrix @ hand_rest.inverted()
        matrices.append(m)
        anchors.append(m@rest_p[0])
    rig=arm.data.bones
    rest_q=[(w@rig[name].matrix_local).to_quaternion() for name in (UPPER,LOWER)]
    cord_len=(pearl-root).length
    fringe_len=(tips-pearl).length
    fps=scene.render.fps/scene.render.fps_base
    sway=pendulum(anchors,cord_len,fps,.42)
    upper_dirs=[]
    # Preserve the hand-threaded bow of the cord while gravity keeps it down.
    old=(pearl-root).normalized()
    neutral=Vector((old.x/-old.z,old.y/-old.z,0.))
    initial_rotation=matrices[0].to_quaternion()
    for m,tilt in zip(matrices,sway):
        yaw=(m.to_quaternion()@initial_rotation.inverted()).to_swing_twist('Z')[1]
        lean=Quaternion((0,0,1),yaw)@neutral
        upper_dirs.append((DOWN+lean+tilt).normalized())
    bead=[p+d*cord_len for p,d in zip(anchors,upper_dirs)]
    lower_dirs=[(DOWN+t).normalized() for t in pendulum(bead,fringe_len,fps,.57)]
    prev={}
    for i in range(last-first+1):
        j=i%len(matrices)
        inherited=matrices[j].to_quaternion()
        for k,(name,direction) in enumerate(((UPPER,upper_dirs[j]),(LOWER,lower_dirs[j]))):
            original=(rest_p[k+1]-rest_p[k]).normalized()
            adjust=(inherited@original).rotation_difference(direction)
            basis=inherited@rest_q[k]
            q=basis.inverted()@adjust@basis
            q.normalize()
            if name in prev:q.make_compatible(prev[name])
            prev[name]=q.copy()
            p=arm.pose.bones[name]
            p.rotation_mode='QUATERNION'
            p.rotation_quaternion=q
            p.keyframe_insert('rotation_quaternion',frame=first+i,group=name)
            inherited=adjust@inherited
    scene.frame_set(first)
    return (UPPER,LOWER)
