"""Small hand-combed additions fitted to Victoria's two face-framing hair chains."""
from math import cos, pi, sin

import bpy
from mathutils import Vector


def _spline(guide, t):
    """Catmull-Rom interpolation through the combed guide points."""
    segment = min(int(t * (len(guide)-1)), len(guide)-2)
    s = t*(len(guide)-1)-segment
    a = guide[max(0,segment-1)]
    b,c = guide[segment:segment+2]
    d = guide[min(len(guide)-1,segment+2)]
    return .5 * (2*b + (-a+c)*s + (2*a-5*b+4*c-d)*s*s + (-a+3*b-3*c+d)*s*s*s)


def _lock(name, guide, half_width, root, material, arm, head, anchor_fn, steps=29, sides=8):
    guide = [Vector(p) for p in guide]
    centers = [_spline(guide,i/steps) for i in range(steps+1)]
    vertices, uv, faces = [], [], []
    for i,c in enumerate(centers):
        t=i/steps
        tangent=(centers[min(steps,i+1)]-centers[max(0,i-1)]).normalized()
        across=Vector((0,-1,0)).cross(tangent).normalized()
        deep=tangent.cross(across)
        twist=.21*cos(pi*t)+.18*sin(2*pi*t)
        width = half_width*(.50+.70*sin(.84*pi*t)**.65)*(1-t)**.60
        for j in range(1 if i==steps else sides):
            a = 2*pi*j/sides
            radius=width*(across*(cos(a)*cos(twist)-.29*sin(a)*sin(twist))+
                          deep*(cos(a)*sin(twist)+.29*sin(a)*cos(twist)))
            vertices.append(c+radius)
            uv.append((.19+.13*cos(a),.92-.81*t))
    faces.extend((0,i+1,i) for i in range(1,sides-1))
    for i in range(steps):
        for j in range(sides):
            k=(j+1)%sides
            a=i*sides+j
            b=i*sides+k
            faces.append((a,b,(i+1)*sides) if i==steps-1 else (a,b,b+sides,a+sides))
    data=bpy.data.meshes.new(name)
    data.from_pydata(vertices,[],faces)
    data.materials.append(material)
    tex=data.uv_layers.new(name="Strand flow")
    for p in data.polygons:
        p.use_smooth=True
        for j in p.loop_indices:
            tex.data[j].uv=uv[data.loops[j].vertex_index]
    data.update()
    obj=bpy.data.objects.new(name,data)
    bpy.context.collection.objects.link(obj)
    anchor_fn(obj,"head")

    # The spring chains in the source grow downward. Reuse the corresponding
    # chain and spread each transition over a few centimetres so the tips follow
    # the original hair when the head turns.
    joints = [root]
    while joints[-1].children:
        joints.append(joints[-1].children[0])
    head_group = obj.vertex_groups.get(head.name)
    if head_group is None:
        head_group=obj.vertex_groups.new(name=head.name)
    groups=[head_group]+[obj.vertex_groups.new(name=b.name) for b in joints]
    heights=[(arm.matrix_world@b.head_local).z for b in joints]
    for i,c in enumerate(centers):
        ids=list(range(i*sides,i*sides+(1 if i==steps else sides)))
        head_group.remove(ids)
        active=0
        for n,height in enumerate(heights):
            # One ring blends two bones at most.
            transition=.018
            if c.z>height+transition:
                break
            active=n+1
            if c.z>height-transition:
                weight=(height+transition-c.z)/(2*transition)
                weight=weight*weight*(3-2*weight)
                groups[n].add(ids,1-weight,"REPLACE")
                groups[n+1].add(ids,weight,"REPLACE")
                active=None
                break
        if active is not None:
            groups[active].add(ids,1,"REPLACE")
    return obj


def add_groom(arm,bones,anchor_fn):
    """Call on the prepared character at its rest pose before keyframing."""
    head=arm.data.bones[bones["head"]]
    hair=bpy.data.objects["Hair001"]
    material=next(slot.material for slot in hair.material_slots if slot.name.endswith("HAIR_01"))
    roots=[b for b in head.children if b.name.startswith("HairJoint")]
    def root_near(point):
        return min(roots,key=lambda b: ((arm.matrix_world@b.head_local)-Vector(point)).length)

    cheeks_r=root_near((-.094,-.055,1.568))
    cheeks_l=root_near((.091,-.059,1.564))
    pony=root_near((.115,-.008,1.725))
    strands=[
        ("Atelier · cheek curl.R",[
            (-.079,-.055,1.648),(-.082,-.070,1.611),(-.085,-.073,1.573),
            (-.083,-.071,1.537),(-.077,-.076,1.503),(-.073,-.077,1.479),
            (-.080,-.080,1.453),(-.094,-.078,1.435),(-.102,-.072,1.420),
            (-.097,-.069,1.411)],.0050,cheeks_r,32,8),
        ("Atelier · cheek curl.L",[
            (.086,-.043,1.650),(.088,-.061,1.614),(.087,-.071,1.576),
            (.084,-.070,1.542),(.082,-.068,1.509),(.076,-.073,1.484),
            (.074,-.075,1.469),(.081,-.078,1.453),(.093,-.072,1.444),
            (.100,-.067,1.445)],.0046,cheeks_l,30,8),
        ("Atelier · cheek wisp.R",[
            (-.083,-.064,1.603),(-.088,-.070,1.558),(-.085,-.073,1.521),
            (-.077,-.076,1.496),(-.070,-.077,1.478),(-.075,-.080,1.459),
            (-.091,-.078,1.438)],.0014,cheeks_r,20,6),
        ("Atelier · cheek wisp.L",[
            (.087,-.064,1.59),(.091,-.070,1.554),(.088,-.068,1.521),
            (.080,-.071,1.496),(.072,-.075,1.475),(.076,-.079,1.456),
            (.090,-.076,1.443)],.0013,cheeks_l,20,6),
        ("Atelier · loose ponytail wisp",[
            (.140,-.007,1.710),(.169,-.030,1.686),(.192,-.020,1.649),
            (.202,-.011,1.610),(.197,-.012,1.571),(.183,-.016,1.540),
            (.164,-.020,1.519),(.150,-.017,1.498),(.151,-.011,1.478)],
         .00145,pony,24,6)]
    return [_lock(label,guide,w,root,material,arm,head,anchor_fn,n,k)
            for label,guide,w,root,n,k in strands]
