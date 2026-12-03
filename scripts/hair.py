"""Editable ivory hair, rabbit-ear headpiece and satin bows for the first bust.

Coordinate convention: +Z up, front towards -Y.  All visible forms are meshes;
no particle hair or external assets are used.  Call build_hair() after the face.
"""

import math
import bpy
from mathutils import Vector


def _material(name, color, roughness=.42, metallic=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['Metallic'].default_value = metallic
    if 'Sheen Weight' in bsdf.inputs:
        bsdf.inputs['Sheen Weight'].default_value = .18
    return mat


def _collection(name):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def _mesh(name, vertices, faces, mat, col):
    mesh = bpy.data.meshes.new(name + '_Mesh')
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    col.objects.link(ob)
    ob.data.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True
    return ob


def _catmull(points, t):
    """Interpolating, clamped Catmull-Rom curve and its numerical tangent."""
    pts = [Vector(p) for p in points]
    value = max(0., min(.999999, t)) * (len(pts) - 1)
    i = int(value)
    u = value - i
    p0, p1 = pts[max(0, i - 1)], pts[i]
    p2, p3 = pts[min(i + 1, len(pts) - 1)], pts[min(i + 2, len(pts) - 1)]
    return .5 * ((2 * p1) + (-p0 + p2) * u +
                 (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u +
                 (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u)


def _strand(name, points, width, mat, col, depth=.22, twist=0., grooves=0):
    """A tapered, flattened lens, rather than a round spaghetti tube."""
    verts, faces = [], []
    length_steps, around = 32, 12
    for i in range(length_steps + 1):
        t = i / length_steps
        center = _catmull(points, t)
        tangent = (_catmull(points, min(1., t + .002)) -
                   _catmull(points, max(0., t - .002))).normalized()
        normal = Vector((0, -1, 0))
        side = tangent.cross(normal).normalized()
        if side.length < .1:
            side = Vector((1, 0, 0))
        normal = side.cross(tangent).normalized()
        turn = twist * t
        sx = side * math.cos(turn) + normal * math.sin(turn)
        nz = normal * math.cos(turn) - side * math.sin(turn)
        # A broad shoulder and a fine, curved tip.  Roots sit inside the scalp.
        taper = (.30 + .70 * math.sin(math.pi * (.14 + .79*t)) ** .65)
        taper *= max(.015, (1 - t) ** .42)
        w = width * taper
        for j in range(around):
            a = 2 * math.pi * j / around
            rib = 1 + .035 * math.cos(5 * a + .2 * t)
            v = center + sx * (w * math.cos(a)) + nz * (w * depth * math.sin(a) * rib)
            verts.append(tuple(v))
    for i in range(length_steps):
        for j in range(around):
            a = i * around + j
            b = i * around + (j + 1) % around
            faces.append((a, b, b + around, a + around))
    faces.append(tuple(reversed(range(around))))
    faces.append(tuple(length_steps * around + j for j in range(around)))
    return _mesh(name, verts, faces, mat, col)


def _scalp(mat, col):
    verts, faces = [], []
    radial, rings = 96, 22
    for i in range(rings + 1):
        for j in range(radial):
            a = j / radial * 2 * math.pi
            # The front stops above the eyebrows, sides/back wrap the skull.
            phi_max = 1.24 + .42 * (1 - math.cos(a)) * .5
            phi = .002 + i / rings * phi_max
            x = .555 * math.sin(phi) * math.sin(a)
            y = -.485 * math.sin(phi) * math.cos(a)
            z = 2.73 + .735 * math.cos(phi)
            verts.append((x, y, z))
    for i in range(rings):
        for j in range(radial):
            a = i * radial + j
            b = i * radial + (j + 1) % radial
            faces.append((a, a + radial, b + radial, b))
    return _mesh('Hair_Crown', verts, faces, mat, col)


def _ear(side, mat, pink, col):
    points = [(side*.375, .02, 3.27), (side*.465, .025, 3.66),
              (side*.625, .07, 4.12), (side*.57, .13, 4.40)]
    verts, faces = [], []
    along, ring = 40, 20
    for i in range(along + 1):
        t = i / along
        center = _catmull(points, t)
        tangent = (_catmull(points, min(1, t + .002)) -
                   _catmull(points, max(0, t - .002))).normalized()
        side_vec = Vector((tangent.z, 0, -tangent.x)).normalized()
        width = .155 * math.sin(math.pi * (.06 + .94*t)) ** .68 + .002
        for j in range(ring):
            a = j / ring * 2*math.pi
            v = center + side_vec * (width*math.cos(a)) + Vector((0, .057*math.sin(a)*math.sin(math.pi*(.05+.95*t))**.45, 0))
            verts.append(tuple(v))
    for i in range(along):
        for j in range(ring):
            a = i*ring+j
            b = i*ring+(j+1)%ring
            faces.append((a,b,b+ring,a+ring))
    faces.extend([tuple(reversed(range(ring))), tuple(along*ring+j for j in range(ring))])
    outer = _mesh('Rabbit_Ear_' + ('L' if side < 0 else 'R'), verts, faces, mat, col)
    # Softly inset rosy inner panel, fully supported by the outer ear geometry.
    verts, faces = [], []
    steps, across = 32, 10
    for i in range(steps + 1):
        u = i/steps
        t = .16 + .76*u
        center = _catmull(points,t)
        tangent = (_catmull(points, min(1,t+.002))-_catmull(points,max(0,t-.002))).normalized()
        side_vec = Vector((tangent.z,0,-tangent.x)).normalized()
        width = .101*math.sin(math.pi*u)**.65 + .001
        for j in range(across + 1):
            v = j/across*2-1
            point = center + side_vec*(width*v)
            # The outer front is -Y.  Follow its convexity at the edge.
            point.y -= .057*math.sin(math.pi*(.05+.95*t))**.45 * math.sqrt(max(.01, 1-(.64*v)**2)) + .003
            verts.append(tuple(point))
    for i in range(steps):
        for j in range(across):
            a=i*(across+1)+j
            faces.append((a,a+1,a+across+2,a+across+1))
    inner = _mesh('Rabbit_Inner_' + ('L' if side < 0 else 'R'),verts,faces,pink,col)
    return [outer,inner]


def _bow_loop(name, center, side, navy, col, tilt=0):
    verts, faces = [], []
    rows, cols = 18, 12
    for i in range(rows + 1):
        u = i/rows
        half_height = .018 + .095*math.sin(math.pi*u*.78)**.6
        for j in range(cols + 1):
            v = 2*j/cols - 1
            x = side*.205*u
            z = .042*math.sin(math.pi*u) + half_height*v + tilt*x
            y = -.055*math.sin(math.pi*u) + .046*v*v*math.sin(math.pi*u) + .009*math.cos(3*math.pi*u)*v
            verts.append(tuple(Vector(center)+Vector((x,y,z))))
    for i in range(rows):
        for j in range(cols):
            a=i*(cols+1)+j
            faces.append((a,a+1,a+cols+2,a+cols+1))
    ob=_mesh(name,verts,faces,navy,col)
    mod=ob.modifiers.new('Satin edge thickness','SOLIDIFY')
    mod.thickness=.012
    mod.offset=0
    bevel=ob.modifiers.new('Soft fabric hem','BEVEL')
    bevel.width=.004
    bevel.segments=2
    return ob


def _tail(name, center, side, mat, col, length=.29):
    verts,faces=[],[]
    rows,cols=20,6
    for i in range(rows+1):
        u=i/rows
        for j in range(cols+1):
            v=j/cols*2-1
            # A forked hem and a broad, hanging satin ribbon with a gentle curl.
            z=-length*u
            if i==rows:
                z += .034*(1-abs(v))
            x=side*(.015+.072*u+.012*math.sin(math.pi*u)) + .04*v
            y=-.018-.016*math.sin(1.7*math.pi*u)+.007*v*v
            verts.append(tuple(Vector(center)+Vector((x,y,z))))
    for i in range(rows):
        for j in range(cols):
            a=i*(cols+1)+j
            faces.append((a,a+1,a+cols+2,a+cols+1))
    ob=_mesh(name,verts,faces,mat,col)
    mod=ob.modifiers.new('Ribbon thickness','SOLIDIFY');mod.thickness=.008
    return ob


def _ellipsoid(name, center, scale, mat, col):
    verts,faces=[],[]
    n,m=24,16
    for i in range(m+1):
        p=math.pi*i/m
        for j in range(n):
            a=2*math.pi*j/n
            verts.append((center[0]+scale[0]*math.sin(p)*math.cos(a),
                          center[1]+scale[1]*math.sin(p)*math.sin(a),
                          center[2]+scale[2]*math.cos(p)))
    for i in range(m):
        for j in range(n):
            a=i*n+j;b=i*n+(j+1)%n
            faces.append((a,b,b+n,a+n))
    return _mesh(name,verts,faces,mat,col)


def build_hair():
    before=set(bpy.data.objects)
    hair_col=_collection('CHAR_Hair')
    ears_col=_collection('CHAR_Ear_Headpiece')
    bow_col=_collection('CHAR_Hair_Ribbons')
    ivory=_material('Hair_Ivory',(.81,.735,.605),.39)
    cream=_material('Hair_Cream_Highlight',(.93,.86,.72),.38)
    shade=_material('Hair_Warm_Shadow',(.64,.555,.43),.44)
    pale=_material('Headpiece_Soft_Ivory',(.94,.88,.77),.52)
    pink=_material('Headpiece_Inner_Rose',(.73,.42,.40),.61)
    navy=_material('Ribbon_Deep_Indigo',(.033,.023,.095),.29,.08)
    gold=_material('Ribbon_Antique_Gold',(.57,.34,.11),.26,.68)
    pearl=_material('Ribbon_Pearl',(.93,.87,.72),.24,.08)
    _scalp(ivory,hair_col)

    # Asymmetric swept fringe: overlap the scalp, stop before the upper eyelids.
    bangs=[
        ('Fringe_01',[(-.30,-.20,3.36),(-.39,-.39,3.22),(-.43,-.46,3.01),(-.40,-.48,2.91)],.098,ivory),
        ('Fringe_02',[(-.22,-.23,3.39),(-.26,-.43,3.22),(-.28,-.50,3.03),(-.20,-.52,2.92)],.111,cream),
        ('Fringe_03',[(-.10,-.27,3.41),(-.13,-.45,3.22),(-.09,-.52,3.03),(.015,-.52,2.91)],.121,ivory),
        ('Fringe_04',[(.025,-.25,3.41),(.065,-.45,3.25),(.13,-.52,3.07),(.22,-.50,2.96)],.105,cream),
        ('Fringe_05',[(.15,-.23,3.39),(.25,-.41,3.25),(.32,-.49,3.07),(.35,-.47,2.94)],.104,ivory),
        ('Fringe_06',[(.28,-.18,3.37),(.39,-.34,3.2),(.46,-.40,2.99),(.47,-.40,2.84)],.085,cream)
    ]
    for name,points,width,mat in bangs:
        _strand(name,points,width,mat,hair_col,.22)
    # Crown ribbons reveal the direction of the combed hair without particles.
    for side in (-1,1):
        for j in range(5):
            x=.10+.085*j
            _strand('Crown_Combed_%s_%02d'%(side,j),
                    [(side*x*.35,.055,3.455), (side*x*.9,.27,3.38),
                     (side*(x+.10),.41,3.12),(side*.46,.40,2.91)],
                    .055,cream if j%3==0 else ivory,hair_col,.17)
        # Temple locks leave the cheeks and eye contour visible.
        for j in range(3):
            offset=j*.032
            _strand('Temple_Lock_%s_%02d'%(side,j),
                    [(side*(.43+offset),-.12,3.25),
                     (side*(.50+offset),-.24,2.95),
                     (side*(.50+offset),-.34,2.58),
                     (side*(.43+offset),-.35,2.24),
                     (side*(.49+offset),-.28,2.09)],
                    .045 if j<2 else .033, cream if j==0 else ivory,hair_col,.25,twist=side*.14)
        # Broad, loose ponytails fall behind the shoulders.  Unequal clumps
        # make the silhouette organic while retaining a readable face.
        for j in range(6):
            phase=j*.065
            lower=1.70+.055*(j%3)
            _strand('Wavy_Ponytail_%s_%02d'%(side,j),
                    [(side*.43,.24+phase*.4,3.10),
                     (side*(.59+.025*j),.40+phase,2.82),
                     (side*(.59+.045*j),.44+phase,2.51),
                     (side*(.77+.037*j),.31+phase,2.18),
                     (side*(.65+.045*j),.18+phase,lower)],
                    .13-.009*j, cream if j%3==0 else (shade if j==5 else ivory),
                    hair_col,.45,twist=side*(.45+.07*j))
        _ear(side,pale,pink,ears_col)
        center=(side*.43,-.33,3.40)
        _bow_loop('Ear_Bow_%s_Left'%side,center,-1,navy,bow_col,tilt=side*.08)
        _bow_loop('Ear_Bow_%s_Right'%side,center,1,navy,bow_col,tilt=side*.08)
        _tail('Ear_Bow_%s_TailA'%side,center,-1,navy,bow_col,.26)
        _tail('Ear_Bow_%s_TailB'%side,center,1,navy,bow_col,.31)
        _ellipsoid('Ear_Bow_%s_Knot'%side,(center[0],center[1]-.02,center[2]),(.047,.036,.061),navy,bow_col)
        _ellipsoid('Ear_Bow_%s_Gold'%side,(center[0],center[1]-.055,center[2]+.005),(.025,.01,.029),gold,bow_col)
        _ellipsoid('Ear_Bow_%s_Pearl'%side,(center[0],center[1]-.065,center[2]+.006),(.017,.009,.021),pearl,bow_col)
    return [ob for ob in bpy.data.objects if ob not in before]
