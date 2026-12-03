"""Small porcelain travel inkwell on a silk cord, worn at the painter's sash."""
from math import cos, sin, pi
from mathutils import Vector
import bpy
from atelier_stage import material, curve


def add_inkwell(bind):
    jade=material('Porcelain • celadon',(.265,.495,.438),.24,.14)
    dark=material('Celadon • deep glaze',(.053,.184,.174),.28,.19)
    gold=material('Ink bottle • vermeil',(.67,.38,.133),.25,.78)
    cord=material('Ink bottle • indigo cord',(.045,.033,.082),.52)
    glaze=jade.node_tree.nodes.get('Principled BSDF')
    glaze.inputs['Coat Weight'].default_value=.36
    glaze.inputs['Coat Roughness'].default_value=.16
    part=[]
    centre=Vector((.141,-.137,1.087))
    # Flatten the flask slightly for a comfortable fit against the skirt.
    ring=[(-.034,.009),(-.032,.019),(-.027,.023),(-.020,.028),(-.011,.030),(.001,.028),
          (.011,.021),(.016,.012),(.021,.009),(.029,.008),(.031,.011),(.034,.011),(.035,.007)]
    def co(ang,r,z):
        return centre+Vector((cos(ang)*r,sin(ang)*r*.66,z))
    vs=[];fs=[]
    for z,r in ring:
        for i in range(40):vs.append(co(i*2*pi/40,r,z))
    for j in range(len(ring)-1):
        for i in range(40):
            a=40*j;fs.append((a+i,a+(i+1)%40,a+40+(i+1)%40,a+40+i))
    fs.extend((0,i+1,i) for i in range(1,39))
    cap=len(vs)-40
    fs.extend((cap,cap+i,cap+i+1) for i in range(1,39))
    mesh=bpy.data.meshes.new('Porcelain travel inkwell');mesh.from_pydata(vs,[],fs)
    for m in (jade,dark,gold):mesh.materials.append(m)
    for f in mesh.polygons:
        f.use_smooth=True
        if f.index//40 in (0,1,7,8):f.material_index=1
        if f.index//40 in (9,10,11,12):f.material_index=2
    body=bpy.data.objects.new('Atelier · celadon travel inkwell',mesh);bpy.context.collection.objects.link(body);part.append(body)
    def line(name,path,r,m,closed=False,radii=None):
        part.append(curve(name,path,r,m,radii,closed))
    for z,r in [(-.028,.0225),(.019,.0108),(.028,.009)]:
        line('Gilt foot and collar',[co(i*pi/8,r+.0007,z) for i in range(16)],.00075,gold,True)
    # Twin cords. Their raised line follows the curvature of the waistband.
    line('Belt cord',[(.052,-.122,1.145),(.073,-.123,1.121),(.101,-.115,1.112),
                      (.121,-.100,1.123),(.131,-.109,1.135),(.141,-.132,1.120)],.0024,cord)
    line('Gilt couching',[(.052,-.124,1.145),(.075,-.125,1.118),(.100,-.118,1.107),
                      (.121,-.104,1.119),(.132,-.111,1.132)],.0008,gold)
    for i in range(5):
        a=2*pi*i/5
        pts=[]
        for j in range(10):
            t=2*pi*j/10
            px=.0046*cos(t)*cos(a)-.0025*sin(t)*sin(a)+.004*cos(a)
            pz=.0046*cos(t)*sin(a)+.0025*sin(t)*cos(a)+.004*sin(a)
            pts.append(centre+Vector((px,-.0205,pz-.008)))
        line('Five-petal maker mark',pts,.00054,gold,True)
    # Join the entire compatible rigid shell before binding; keep individual materials editable.
    bpy.ops.object.select_all(action='DESELECT')
    for o in part:o.select_set(True)
    bpy.context.view_layer.objects.active=body
    bpy.ops.object.convert(target='MESH')
    bpy.ops.object.join()
    for layer in list(body.data.uv_layers):body.data.uv_layers.remove(layer)
    bind(body,'spine')
    return body
