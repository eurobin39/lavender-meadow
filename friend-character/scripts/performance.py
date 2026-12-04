"""Armature-space pose solving and garment weights for the supplied character."""
import heapq
import math

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

PREFIX = "mixamorig:"
IDENTITY = Quaternion()


def angles(x=0, y=0, z=0):
    return Euler(tuple(map(math.radians, (x, y, z))), 'XYZ').to_quaternion()


def smooth(t):
    t = min(1., max(0., t))
    return t * t * t * (10. + t * (-15. + 6. * t))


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
