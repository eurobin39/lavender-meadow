"""A native FK greeting for the supplied Character.blend's original Mixamo skeleton.

The arm and leg solve is expressed in armature space so the imported joint rolls
and bone-end markers do not change the path of a planted foot or an open palm.
"""
import math
import heapq
import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 24
LAST = 121
CLIP = "Brush greeting"
PREFIX = "mixamorig:"
IDENTITY = Quaternion()
OUT = Vector((0, -1, 0))


def angles(x=0, y=0, z=0):
    return Euler(tuple(map(math.radians, (x, y, z))), 'XYZ').to_quaternion()


def smooth(t):
    t = min(1., max(0., t))
    return t * t * t * (10. + t * (-15. + 6. * t))


def envelope(t, rise, fall):
    return smooth((t-rise[0])/(rise[1]-rise[0])) * (1.-smooth((t-fall[0])/(fall[1]-fall[0])))


def basis(forward, outward):
    f = Vector(forward).normalized()
    p = (Vector(outward) - f * f.dot(outward)).normalized()
    return Matrix((f, p, f.cross(p))).transposed().to_quaternion()


class Rig:
    def __init__(self, arm):
        self.arm = arm
        self.pose = {b.name.removeprefix(PREFIX): b for b in arm.pose.bones}
        self.rest = {key: p.bone.matrix_local.copy() for key, p in self.pose.items()}
        self.previous = {}

    def begin(self, frame):
        self.frame = frame
        self.deltas = {}
        self.heads = {}

    def start(self, name):
        return self.rest[name].translation

    def parent(self, name):
        p = self.pose[name].parent
        return p.name.removeprefix(PREFIX) if p else None

    def current(self, name):
        """Armature-space position computed from this frame's absolute deltas."""
        if name not in self.heads:
            parent = self.parent(name)
            self.heads[name] = self.current(parent) + self.deltas[parent] @ (self.start(name)-self.start(parent))
        return self.heads[name]

    def orient(self, name, rotation, absolute=False):
        parent = self.parent(name)
        parent_q = self.deltas[parent] if parent else IDENTITY
        delta = rotation if absolute else parent_q @ rotation
        rest = self.rest[name].to_quaternion()
        local = rest.inverted() @ parent_q.inverted() @ delta @ rest
        local.normalize()
        if name in self.previous:
            local.make_compatible(self.previous[name])
        self.previous[name] = local.copy()
        p = self.pose[name]
        p.rotation_mode = 'QUATERNION'
        p.rotation_quaternion = local
        p.keyframe_insert('rotation_quaternion', frame=self.frame, group=name)
        self.deltas[name] = delta

    def aim(self, name, child, direction):
        parent = self.parent(name)
        inherited = self.deltas[parent] if parent else IDENTITY
        original = self.start(child) - self.start(name)
        align = (inherited @ original.normalized()).rotation_difference(Vector(direction).normalized())
        self.orient(name, align @ inherited, absolute=True)

    def pelvis(self, offset, rotation):
        p = self.pose['Hips']
        p.location = self.rest['Hips'].to_3x3().inverted() @ Vector(offset)
        p.keyframe_insert('location', frame=self.frame, group='Hips')
        self.heads['Hips'] = self.start('Hips') + Vector(offset)
        self.orient('Hips', rotation)


def legs(rig, side, sign):
    thigh, shin, foot = [side+s for s in ('UpLeg', 'Leg', 'Foot')]
    a = rig.current(thigh)
    ankle = rig.start(foot) + Vector((sign*(.014 if sign>0 else .024), -.035 if sign>0 else .018, 0))
    line = ankle-a
    l1 = (rig.start(shin)-rig.start(thigh)).length
    l2 = (rig.start(foot)-rig.start(shin)).length
    distance = min(line.length, l1+l2-.000001)
    axis = line.normalized()
    pole = Vector((.09*sign, -1., 0.))
    pole = (pole-axis*axis.dot(pole)).normalized()
    along = (l1*l1-l2*l2+distance*distance)/(2*distance)
    knee = a+axis*along+pole*math.sqrt(max(0., l1*l1-along*along))
    rig.aim(thigh, shin, knee-a)
    rig.aim(shin, foot, ankle-knee)
    rig.orient(foot, angles(z=sign*(6 if sign>0 else 4)), absolute=True)


def relaxed_hand(rig, side):
    wrist = side+'Hand'
    forward = (rig.start(wrist+'Middle1')-rig.start(wrist)).normalized()
    thumbward = (rig.start(wrist+'Index1')-rig.start(wrist+'Pinky1')).normalized()
    palm = forward.cross(thumbward).normalized()
    if palm.z > 0:
        palm.negate()
    rig.orient(wrist,angles(y=2.))
    for d, digit in enumerate(('Index','Middle','Ring','Pinky')):
        base=wrist+digit
        finger=(rig.start(base+'2')-rig.start(base+'1')).normalized()
        axis=finger.cross(palm).normalized()
        for j,factor in enumerate((1.,.80,.65),1):
            rig.orient(base+str(j),Quaternion(axis,math.radians((11.+3.8*d)*factor)))
    base=wrist+'Thumb'
    finger=(rig.start(base+'2')-rig.start(base+'1')).normalized()
    curl_axis=finger.cross((palm*.68-thumbward*.76).normalized()).normalized()
    for j,factor in enumerate((1.,.65,.45),1):
        rig.orient(base+str(j),Quaternion(curl_axis,math.radians(9.*factor)))


def arms(rig, side, sign, t, lift, sway):
    right = side=='Right'
    elbow_lift = envelope(t,(.105,.365),(.692,.92)) if right else 0.
    wrist_lift = envelope(t,(.156,.425),(.73,.965)) if right else 0.
    gesture = envelope(t,(.31,.405),(.655,.77)) * math.sin(2*math.pi*(t-.355)/.19) if right else 0.
    shoulder, upper, elbow, wrist = [side+s for s in ('Shoulder','Arm','ForeArm','Hand')]
    rig.orient(shoulder, angles(-.4-1.6*elbow_lift,sign*(-1.6-3.1*elbow_lift),sign*(.9+2.4*elbow_lift)))
    rest_upper = Vector((sign*.48, .016+(.02*sway), -.88))
    rest_lower = Vector((sign*.32, -.19-.035*sway, -.92))
    if right:
        raised_upper = Vector((-.76,-.28,-.50))
        raised_lower = Vector((-.19+.22*gesture,-.56-.03*gesture,.88))
        rest_lower = Vector((-.21,-.78,.53))
        upper_dir = rest_upper.lerp(raised_upper,elbow_lift)
        lower_dir = rest_lower.normalized().slerp(raised_lower.normalized(),wrist_lift)
    else:
        upper_dir = rest_upper+Vector((.008*lift,-.245-.05*lift,0))
        lower_dir = rest_lower+Vector((-.006*lift,-.088*lift,.014*lift))
    rig.aim(upper,elbow,upper_dir)
    rig.aim(elbow,wrist,lower_dir)
    if right:
        grasp(rig,wrist_lift,gesture)
    else:
        relaxed_hand(rig,side)


def connected_sets(adjacency, vertices):
    pending=set(vertices)
    result=[]
    while pending:
        seed=pending.pop()
        stack=[seed]
        component=[seed]
        while stack:
            neighbors=adjacency[stack.pop()] & pending
            pending.difference_update(neighbors)
            component.extend(neighbors)
            stack.extend(neighbors)
        result.append(component)
    return result


def refine_garment_skin(arm, mesh):
    """Separate the hanging cape/ponytails from the upper-arm weights in the source."""
    positions=[v.co.copy() for v in mesh.data.vertices]
    adjacency=[set() for _ in positions]
    for e in mesh.data.edges:
        a,b=e.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    islands=connected_sets(adjacency,range(len(positions)))
    garment=max(islands,key=len)
    # Below the shoulder seam, the cape and dress are distinct mesh islands.
    # This keeps sleeve cuffs, skirt and bodice on their authored weights.
    below=connected_sets(adjacency,[i for i in garment if positions[i].z<.747])
    cape=next(part for part in below if max(positions[i].y for i in part)>.125)
    pendants=[]
    locks=[]
    for part in islands:
        v=[positions[i] for i in part]
        lo=Vector(tuple(min(p[k] for p in v) for k in range(3)))
        hi=Vector(tuple(max(p[k] for p in v) for k in range(3)))
        cx=(lo.x+hi.x)*.5
        if hi.z<.52 and ((abs(cx)>.18 and lo.z>.36) or lo.y>.095):
            pendants.extend(part)
        tail=hi.z>.785 and hi.z<.85 and lo.z>.625 and lo.z<.78 and lo.y>-.005 and abs(cx)>.025
        cheek=.875<hi.z<.9 and .685<lo.z<.740 and hi.y<0 and abs(cx)>.025
        if cheek or tail:
            locks.append((part,1 if cx>0 else -1,cheek))
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active=arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    points={
        'Cape.L':((.046,.028,.76),(.203,.015,.477),'Spine2'),
        'Cape.R':((-.046,.028,.76),(-.203,.015,.477),'Spine2'),
        'Cape.Back':((0,.042,.75),(0,.115,.374),'Spine2'),
        'Hair.L':((.057,.040,.829),(.103,.061,.651),'Head'),
        'Hair.R':((-.057,.040,.829),(-.103,.061,.651),'Head'),
    }
    for key,(a,b,parent) in points.items():
        bone=arm.data.edit_bones.new(key)
        bone.head=a;bone.tail=b
        bone.parent=arm.data.edit_bones[PREFIX+parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    for name in points:
        mesh.vertex_groups.new(name=name)
    def replace(i,weights):
        v=mesh.data.vertices[i]
        for index in [g.group for g in v.groups]:
            mesh.vertex_groups[index].remove([i])
        for group,value in weights.items():
            if value>.000001:mesh.vertex_groups[group].add([i],value,'REPLACE')
    # Carry the correction over the top of the cape along mesh edges.
    # Spatial distance alone would also catch the overlapping sleeve patches.
    distance={i:0. for i in cape}
    queue=[(0.,i) for i in cape]
    heapq.heapify(queue)
    while queue:
        value,i=heapq.heappop(queue)
        if value!=distance[i]:continue
        for other in adjacency[i]:
            p=positions[other]
            if p.z<.747 or abs(p.x)>.145:continue
            travel=value+(positions[i]-p).length
            if travel<.066 and travel<distance.get(other,1.):
                distance[other]=travel
                heapq.heappush(queue,(travel,other))
    for i in pendants:distance[i]=0.
    for i,dist in distance.items():
        p=positions[i]
        strength=1.-smooth(dist/.066)
        collar=smooth((p.z-.686)/.078)
        lateral=smooth((abs(p.x)-.025)/.126)
        weights={mesh.vertex_groups[g.group].name:g.weight*(1.-strength) for g in mesh.data.vertices[i].groups}
        chest=PREFIX+'Spine2'
        weights[chest]=weights.get(chest,0.)+strength*collar
        weights['Cape.Back']=strength*(1.-collar)*(1.-lateral)
        weights['Cape.L' if p.x>0 else 'Cape.R']=strength*(1.-collar)*lateral
        # Max four weights per vertex for the supplied realtime character shader.
        keep=sorted(weights.items(),key=lambda entry:entry[1],reverse=True)[:4]
        total=sum(v for _,v in keep)
        replace(i,{k:v/total for k,v in keep})
    for part,side,cheek in locks:
        key='Hair.L' if side>0 else 'Hair.R'
        for i in part:
            z=positions[i].z
            amount=smooth((.834-z)/(.129 if cheek else .155))
            replace(i,{PREFIX+'Head':1.-amount,key:amount})
    # Full garment weights are validated before use by both Blender and GLB.
    for i in set(distance).union(i for part,_,_ in locks for i in part):
        if abs(sum(g.weight for g in mesh.data.vertices[i].groups)-1.)>.0001:
            raise ValueError(f"Invalid secondary skin weights at vertex {i}")


def cloth_motion(rig,t,lift,sway):
    # The hem remains under gravity as the shoulders turn. The two sides
    # respond at different phases as the raised arm passes the cape.
    phase=2.*math.pi*t
    for side,s in [('L',1),('R',-1)]:
        follow=envelope(t-.028,(.12,.40),(.70,.925))
        amount=follow*(.35 if s>0 else 1.)
        rig.orient('Cape.'+side,angles(.9*sway+2.1*amount,-s*(2.5+.7*math.sin(phase+.4*s)+2.4*amount),s*(.6*sway+1.6*amount)))
        delayed=envelope(t-.035,(.025,.22),(.75,.95))
        lead=envelope(t,(.025,.22),(.75,.95))
        rig.orient('Hair.'+side,angles(.8*sway+2.8*(delayed-lead),s*.9*math.sin(phase+.4*s),2.6*(delayed-lead)+.34*sway))
    rig.orient('Cape.Back',angles(1.7+.55*math.sin(phase-.3)+1.4*lift,1.1*sway,-.45*sway))


def shaft_in_rest(rig):
    start=rig.start
    wrist='RightHand'
    forward=(start(wrist+'Middle1')-start(wrist)).normalized()
    thumb=(start(wrist+'Index1')-start(wrist+'Pinky1')).normalized()
    axis=(thumb-forward*forward.dot(thumb)).normalized()
    palm=-forward.cross(axis).normalized()
    mean=sum((start(wrist+n+'1') for n in ('Index','Middle','Ring','Pinky')),Vector())*.25
    center=mean-forward*.0045+palm*.0189
    return center,axis,forward,palm


def grasp(rig,lift,gesture):
    center,across,forward,palm=shaft_in_rest(rig)
    hand='RightHand'
    direction=Vector((-.38-.09*lift,-.9,.04+.20*lift))
    tip=Vector((-.19+.25*gesture,.14*lift,.99))
    rotation=basis(direction,tip) @ basis(forward,across).inverted()
    rig.orient(hand,rotation,absolute=True)
    for d,digit in enumerate(('Index','Middle','Ring','Pinky')):
        base=hand+digit
        axis=(rig.start(base+'2')-rig.start(base+'1')).cross(palm).normalized()
        for j,curl in enumerate(((59,80,54),(62,84,56),(64,87,56),(66,88,57))[d],1):
            rig.orient(base+str(j),Quaternion(axis,math.radians(curl)))
    # Aim the opposed thumb across the barrel while preserving all phalange lengths.
    thumb=hand+'Thumb'
    a,b,c,d=[rig.start(thumb+str(j)) for j in (1,2,3,4)]
    end=center-forward*.003+across*.004-palm*.002
    last=(-.86*across+.51*palm+.08*forward).normalized()
    knuckle=end-(d-c).length*last
    line=knuckle-a
    l1,l2=(b-a).length,(c-b).length
    dist=min(line.length,l1+l2-.000001)
    normal=line.normalized()
    pole=(across+.1*forward)
    pole=(pole-normal*pole.dot(normal)).normalized()
    along=(l1*l1-l2*l2+dist*dist)/(2*dist)
    intermediate=a+normal*along+pole*math.sqrt(max(0.,l1*l1-along*along))
    for j,direc in enumerate((intermediate-a,knuckle-intermediate,last),1):
        rig.aim(thumb+str(j),thumb+str(j+1),rotation @ direc)


def brush_grip(arm):
    """Return world-space butt and tip, centred inside the closed right hand."""
    p=arm.pose.bones[PREFIX+'RightHand']
    transform=arm.matrix_world @ p.matrix @ p.bone.matrix_local.inverted()
    center,axis,_,_=shaft_in_rest(Rig(arm))
    return transform @ (center-.090*axis),transform @ (center+.246*axis)


def prepare_performance(scene):
    arm=next(o for o in scene.objects if o.type=='ARMATURE' and o.data.bones.get(PREFIX+'Hips'))
    # A view-layer hidden armature cannot be selected by the glTF exporter.
    arm.hide_set(False)
    meshes=[o for o in scene.objects if o.type=='MESH' and any(m.type=='ARMATURE' and m.object==arm for m in o.modifiers)]
    if not meshes:
        raise ValueError('The supplied armature has no weighted character mesh')
    scene.render.fps=FPS
    scene.render.fps_base=1.
    scene.frame_start,scene.frame_end=1,120
    arm.animation_data_create()
    action=bpy.data.actions.new(CLIP)
    arm.animation_data.action=action
    refine_garment_skin(arm,meshes[0])
    rig=Rig(arm)
    for frame in range(1,LAST+1,2):
        t=(frame-1)/120.
        phase=2*math.pi*t
        breath=math.cos(phase-.58)
        sway=math.sin(phase)
        lift=envelope(t,(.10,.38),(.71,.945))
        notice=envelope(t,(.025,.22),(.76,.98))
        nod=envelope(t,(.33,.46),(.48,.62))
        rig.begin(frame)
        rig.pelvis((-.0088+.0043*sway+.0021*lift,.0008*sway,-.012+.0014*breath), angles(1.0+.45*breath,-2.0+.7*sway,-2.9+1.6*lift))
        rig.orient('Spine',angles(-1.3-.60*breath,1.8-.6*sway,.7+1.1*lift))
        rig.orient('Spine1',angles(-.4-.44*breath,.6-.5*lift,.3-.9*lift))
        rig.orient('Spine2',angles(-.2-.35*breath,.4-1.2*lift,1.5-2.0*lift))
        rig.orient('Neck',angles(1.0+1.8*nod,-.9-1.7*notice,-2.0+2.5*notice))
        rig.orient('Head',angles(1.3+4.0*nod,1.9-5.8*notice,-4.2+5.9*notice))
        for side,sign in [('Left',1),('Right',-1)]:
            legs(rig,side,sign)
            arms(rig,side,sign,t,lift,sway)
        cloth_motion(rig,t,lift,sway)
    action.use_fake_user=True
    arm['Performance']='A brush greeting on the original Mixamo deform rig'
    scene.frame_set(1)
    return arm,meshes
