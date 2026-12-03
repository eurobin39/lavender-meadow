"""Five-second full-body performance for the Atelier painter. Blender 4.5.

The animator works from joint centres and the palm/finger plane, independent of
the bone-roll convention chosen by the glTF importer. The model's front is -Y.
"""
from math import cos, exp, pi, radians, sin, sqrt
from functools import cached_property

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

FPS = 24
FIRST = 1
LAST = 121
CLIP = "Atelier | a stroke of ink"
IDENTITY = Quaternion()
OUT = Vector((0, -1, 0))
UP = Vector((0, 0, 1))


def basis(primary, secondary):
    first = Vector(primary).normalized()
    second = (Vector(secondary) - first * first.dot(secondary)).normalized()
    return Matrix((first, second, first.cross(second))).transposed().to_quaternion()


def angles(x=0.0, y=0.0, z=0.0):
    return Euler(tuple(map(radians, (x, y, z))), 'XYZ').to_quaternion()


def beat(t, knots):
    """Periodic cubic Hermite interpolation with a single tangent at the seam."""
    t %= 1.0
    points = [(knots[-2][0]-1, knots[-2][1]), *knots, (knots[1][0]+1, knots[1][1])]
    for i in range(1, len(points)-2):
        a,b,c,d = points[i-1:i+3]
        if b[0] <= t <= c[0]:
            h = c[0]-b[0]
            s = (t-b[0])/h
            m = (c[1]-a[1])/(c[0]-a[0])*h
            n = (d[1]-b[1])/(d[0]-b[0])*h
            return (2*s**3-3*s*s+1)*b[1] + (s**3-2*s*s+s)*m + (-2*s**3+3*s*s)*c[1] + (s**3-s*s)*n
    return knots[0][1]


STROKE = [(0,.14),(.12,.06),(.23,-.05),(.39,.66),(.49,.95),(.59,.87),(.69,1.0),(.82,.36),(.94,.16),(1,.14)]
LOOK = [(0,.16),(.11,.12),(.23,.42),(.35,.91),(.52,.96),(.66,.32),(.78,-.18),(.89,.02),(1,.16)]
FLICK = [(0,0),(.18,-.07),(.33,.10),(.45,.32),(.52,-.55),(.61,.55),(.69,-.20),(.82,.08),(1,0)]


class PerformanceRig:
    def __init__(self, armature, bones):
        self.arm = armature
        self.names = dict(bones)
        self.pose = armature.pose.bones
        self.rest = {b.name: armature.matrix_world @ b.matrix_local for b in armature.data.bones}
        self.orientation = {n:m.to_quaternion() for n,m in self.rest.items()}
        self.previous = {}

    def begin(self, frame):
        self.frame = frame
        self.deltas = {}
        self.offset = Vector()

    def name(self, key):
        return self.names.get(key,key)

    def origin(self, key):
        return self.rest[self.name(key)].translation

    def parent_delta(self, name):
        parent = self.pose[name].parent
        while parent:
            if parent.name in self.deltas:
                return self.deltas[parent.name]
            parent = parent.parent
        return IDENTITY

    def position(self, name):
        """Forward kinematics, using the same basis as the baked quaternions."""
        name = self.name(name)
        parent = self.pose[name].parent
        if not parent:
            return self.origin(name)
        p = parent.name
        delta = self.deltas.get(p)
        if delta is None:
            delta = self.parent_delta(p)
        own = self.offset if name == self.name('hips') else Vector()
        return self.position(p) + delta @ (self.origin(name)-self.origin(p)) + own

    def delta(self, key, rotation, absolute=False):
        name = self.name(key)
        if name not in self.pose:
            return
        bone_q = self.orientation[name]
        parent = self.parent_delta(name)
        local = bone_q.inverted() @ (parent.inverted() @ rotation if absolute else rotation) @ bone_q
        local.normalize()
        if name in self.previous:
            local.make_compatible(self.previous[name])
        self.previous[name] = local.copy()
        p = self.pose[name]
        p.rotation_mode = 'QUATERNION'
        p.rotation_quaternion = local
        p.keyframe_insert('rotation_quaternion', frame=self.frame, group=name)
        self.deltas[name] = rotation if absolute else parent @ rotation

    def point(self, key, child, direction):
        name = self.name(key)
        parent = self.parent_delta(name)
        current = parent @ (self.origin(child)-self.origin(key)).normalized()
        desired = Vector(direction).normalized()
        self.delta(key,current.rotation_difference(desired) @ parent,True)

    def hip_shift(self, displacement):
        self.offset = Vector(displacement)
        name = self.name('hips')
        p = self.pose[name]
        p.location = self.rest[name].to_3x3().inverted() @ self.offset
        p.keyframe_insert('location',frame=self.frame,group=name)

    @cached_property
    def scale(self):
        return (self.origin('head')-self.origin('hips')).length


def legs(rig, side, lateral):
    thigh,shin,foot = [side+x for x in ('UpperLeg','LowerLeg','Foot')]
    a = rig.position(thigh)
    rest_ankle = rig.origin(foot)
    across = .15 if side=='left' else .070
    stagger = -.19 if side=='left' else .055
    target = rest_ankle + rig.scale*Vector((lateral*across,stagger,0))
    line = target-a
    l1 = (rig.origin(shin)-rig.origin(thigh)).length
    l2 = (rig.origin(foot)-rig.origin(shin)).length
    d = min(line.length,l1+l2-.000001)
    axis = line.normalized()
    pole = Vector((lateral*.10,-1,0))
    pole = (pole-axis*axis.dot(pole)).normalized()
    u = (l1*l1-l2*l2+d*d)/(2*d)
    knee = a+axis*u+pole*sqrt(max(0,l1*l1-u*u))
    rig.point(thigh,shin,knee-a)
    rig.point(shin,foot,target-knee)
    rig.delta(foot,angles(z=lateral*(7 if side=='left' else 4)),True)


def hand_axes(rig, side):
    hand = side+'Hand'
    middle = side+'MiddleProximal'
    index = side+'IndexProximal'
    little = side+'LittleProximal'
    forward = (rig.origin(middle)-rig.origin(hand)).normalized()
    across = (rig.origin(index)-rig.origin(little)).normalized()
    normal = forward.cross(across).normalized()
    palm = normal if normal.z < 0 else -normal
    return forward,across,palm


def fingers(rig, side, grip, flick):
    forward,thumb_side,palm = hand_axes(rig,side)
    flexions = ((55,76,45),(62,87,53),(64,87,55),(65,86,54)) if grip else ((10,11,8),(13,17,11),(18,20,14),(22,26,17))
    for j,digit in enumerate(('Index','Middle','Ring','Little')):
        first = side+digit+'Proximal'
        second = side+digit+'Intermediate'
        axis = (rig.origin(second)-rig.origin(first)).cross(palm).normalized()
        for i,joint in enumerate(('Proximal','Intermediate','Distal')):
            value = flexions[j][i] + (flick*2.7*(1-i*.25) if grip and j==0 else 0)
            rig.delta(side+digit+joint, Quaternion(axis,radians(value)))
    thumb = [side+'Thumb'+k for k in ('Metacarpal','Proximal','Intermediate','Distal') if side+'Thumb'+k in rig.names]
    if len(thumb) < 2:
        return
    if grip:
        # Oppose the thumb across the shaft. Its pad meets the middle finger
        # while the thumb's carpometacarpal joint stays embedded in the palm.
        hand_delta = rig.deltas[rig.name(side+'Hand')]
        targets = ((.90,.28,.34),(.80,.32,-.48),(-.32,-.04,-.94))
        for i,k in enumerate(thumb):
            p = rig.pose[rig.name(k)]
            if not p.children:
                continue
            child = thumb[i+1] if i+1<len(thumb) else p.children[0].name
            f,normal,thumbward = targets[min(i,2)]
            direction = hand_delta @ (f*forward + normal*palm + thumbward*thumb_side)
            rig.point(k,child,direction)
    else:
        aim = (rig.origin(thumb[1])-rig.origin(thumb[0])).normalized()
        axis = aim.cross((palm*.66 - thumb_side*.88).normalized()).normalized()
        for k,ang in zip(thumb,(7,11,7)):
            rig.delta(k, Quaternion(axis,radians(ang)))


def arms(rig, side, stroke, flick, breath):
    right = side=='right'
    s = -1 if right else 1
    shoulder, upper, elbow, hand = [side+k for k in ('Shoulder','UpperArm','LowerArm','Hand')]
    rig.delta(shoulder,angles(-.8 if right else .3,s*(-1.5-(2.1*stroke if right else 0)),s*(1.9+(2*stroke if right else 0))))
    if right:
        upper_dir = (-.46-.11*stroke, -.13-.20*stroke, -.88+.13*stroke)
        lower_dir = (-.22-.10*flick, -.78+.13*stroke, .54+.41*stroke)
    else:
        upper_dir = (.47+.015*breath,.015,-.89)
        lower_dir = (.33, -.29-.022*breath, -.90)
    rig.point(upper,elbow,upper_dir)
    rig.point(elbow,hand,lower_dir)
    if right:
        fwd = Vector((-.46+.10*stroke,-.88,.18+.22*stroke))
        across = Vector((-.30+.21*flick,.20,1.0))
        forward,thumb_side,_ = hand_axes(rig,side)
        rig.delta(hand,basis(fwd,across) @ basis(forward,thumb_side).inverted(),True)
    else:
        rig.delta(hand,angles(-3,4,-3))
    fingers(rig,side,right,flick)


def secondary_bones(rig, extra):
    """Select hair strands by real chain hierarchy; never rotate a leaf marker."""
    table = []
    for p in rig.pose:
        name = p.name
        if name in (extra or {}) or not p.children or name.lower().endswith('_end'):
            continue
        if name.startswith('HairJoint-') or name.startswith('J_Sec_Hair'):
            depth = sum(q.name.startswith(('HairJoint-','J_Sec_Hair')) for q in p.parent_recursive)
            if depth == 0:
                continue
            table.append((name,'hair',depth))
        elif 'Skirt' in name and name[-1:] in ('1','2'):
            table.append((name,'skirt',int(name[-1])))
        elif 'Sleeve' in name and 'J_Sec_' in name:
            table.append((name,'sleeve',1))
    return table


def swing(rig, table, t, extra):
    for name,kind,depth in table:
        phase = 2*pi*t
        delayed = beat(t-.015*depth,LOOK)-beat(t+.01,LOOK)
        wave = sin(phase+.17*depth)
        if kind=='hair':
            # Small incremental bends along the lock accumulate at its tip.
            rig.delta(name,angles(.38*wave+1.9*delayed,.42*wave+1.8*delayed,.28*wave))
        elif kind=='skirt':
            side = 1 if '_L_' in name else -1
            rig.delta(name,angles(.37*wave,side*(.42+.37*wave),.15*wave))
        else:
            right = '_R_' in name
            lag = beat(t-.025,STROKE)-beat(t,STROKE)
            rig.delta(name,angles(-5*lag if right else .45*wave,.5*wave))
    for name,values in (extra or {}).items():
        rig.delta(name,angles(*(x*sin(2*pi*t) for x in values)))


def find_expressions(meshes):
    if isinstance(meshes,dict):
        return meshes
    if meshes is None:
        meshes = [o for o in bpy.context.scene.objects if o.type=='MESH' and o.data.shape_keys]
    # The source primitives carry target names; legacy VRM imports may use indices.
    targets = {'blink':('eye_close',12), 'smile':('mth_up',21), 'joy':('mth_fun',25),'brow':('brw_fun',6)}
    result = {k:[] for k in targets}
    for obj in meshes:
        keys = obj.data.shape_keys
        if not keys:
            continue
        keylist = list(keys.key_blocks)[1:]
        for role,(tail,index) in targets.items():
            shape = next((k for k in keylist if k.name.lower().endswith(tail)),None)
            if shape is None and len(keylist)==41 and 'face' in obj.name.lower():
                shape = keylist[index]
            if shape:
                result[role].append((obj,shape.name,1.0))
    return result


def animate(armature,bones,face_meshes=None,secondary=None):
    """Return action/range metadata. 1–120 are played; 121 duplicates frame 1."""
    rig = PerformanceRig(armature,bones)
    springs = secondary_bones(rig,secondary)
    expressions = find_expressions(face_meshes)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.frame_start,scene.frame_end = FIRST,LAST-1
    armature.animation_data_create()
    armature.animation_data.action = bpy.data.actions.new(CLIP)
    for frame in range(FIRST,LAST+1,2):
        t = (frame-FIRST)/(LAST-FIRST)
        rig.begin(frame)
        wave = sin(2*pi*t)
        b = cos(2*pi*(t-.12))
        stroke = beat(t,STROKE)
        look = beat(t,LOOK)
        flick = beat(t,FLICK)
        rig.hip_shift(Vector((-.063+.012*wave,.0026*wave,-.045+.006*b))*rig.scale)
        rig.delta('hips',angles(1.0+.45*b,-3.3+.6*wave,-4.5+.7*wave))
        rig.delta('spine',angles(-1.3-.8*b,2.4-.7*wave,1.8-.9*stroke))
        rig.delta('chest',angles(-1.0-.6*b,.25+.6*stroke,-1.8-2.7*stroke))
        rig.delta('upperChest',angles(-.7-.35*b,-.5-.5*stroke, .8-1.6*stroke))
        rig.delta('neck',angles(.9+2.6*look,.3+1.2*look,1.5-3.1*look))
        rig.delta('head',angles(1.3+3.7*look,-2.8-2.4*look,3.8-10.2*look))
        for eye in ('rightEye','leftEye'):
            rig.delta(eye,angles(.6+1.7*look,0,1.2-4.1*beat(t+.028,LOOK)))
        legs(rig,'left',1)
        legs(rig,'right',-1)
        arms(rig,'left',stroke,flick,b)
        arms(rig,'right',stroke,flick,b)
        swing(rig,springs,t,secondary)
    for frame in range(FIRST,LAST+1):
        t = (frame-FIRST)/(LAST-FIRST)
        # Lower lids and reopen over several frames, with two offset saccades.
        blink = max(exp(-((t-.191)/(.014 if t<.191 else .023))**2),exp(-((t-.737)/(.014 if t<.737 else .021))**2))
        if blink<.002: blink=0
        greet=beat(t,STROKE)
        values={'blink':blink,'smile':.21+.15*greet,'joy':.065+.072*greet,'brow':.06+.075*greet}
        for role,binds in expressions.items():
            for obj,key,weight in binds:
                block=obj.data.shape_keys.key_blocks[key]
                block.value = max(0,min(1,values.get(role,0)*weight))
                block.keyframe_insert('value',frame=frame,group='Expression')
                obj.data.shape_keys.animation_data.action.name = CLIP+' | expression'
    scene.frame_set(FIRST)
    return {'clip':CLIP,'start':FIRST,'last_unique':LAST-1,'loop_key':LAST,'fps':FPS,'secondary_bones':len(springs)}


def brush_grip(armature,bones):
    """World-space shaft endpoints at the currently evaluated pose; butt to tip."""
    bpy.context.view_layer.update()
    def joint(k):
        return armature.matrix_world @ armature.pose.bones[bones[k]].head
    wrist = joint('rightHand')
    middle = joint('rightMiddleProximal')
    index = joint('rightIndexProximal')
    pinky = joint('rightLittleProximal')
    forward = (middle-wrist).normalized()
    axis = (index-pinky).normalized()
    axis = (axis-forward*axis.dot(forward)).normalized()
    palm = -forward.cross(axis).normalized()
    long = (middle-wrist).length
    hand_mid = sum((joint('right'+finger+'Proximal') for finger in ('Index','Middle','Ring','Little')), Vector())*.25
    center = hand_mid + forward*.01*long + palm*.36*long
    height = (joint('head')-joint('hips')).length
    return center-axis*height*.25, center+axis*height*.71
