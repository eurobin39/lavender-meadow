"""Build a new editable Artist-inspired bust; run with Blender 4.5 LTS."""
import bpy
import math
import sys
import json
from pathlib import Path
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def material(name, color, rough=.48, metal=0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    bs = m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = (*color, 1)
    bs.inputs['Roughness'].default_value = rough
    bs.inputs['Metallic'].default_value = metal
    return m


def smooth(obj):
    if obj.type == 'MESH':
        for face in obj.data.polygons:
            face.use_smooth = True
    return obj


def surface(name, verts, faces, mat, sub=0):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    smooth(obj)
    if sub:
        mod = obj.modifiers.new('Smooth cloth surface', 'SUBSURF')
        mod.levels = sub
        mod.render_levels = sub
    return obj


def sphere(name, pos, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, location=pos)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    return smooth(obj)


def path(name, points, radius, mat):
    data = bpy.data.curves.new(name, 'CURVE')
    data.dimensions = '3D'
    data.resolution_u = 16
    data.bevel_depth = radius
    data.bevel_resolution = 3
    s = data.splines.new('BEZIER')
    s.bezier_points.add(len(points)-1)
    for p, co in zip(s.bezier_points, points):
        p.co = co
        p.handle_left_type = p.handle_right_type = 'AUTO'
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def loft(name, sections, mat, folds=0, sub=2):
    verts, faces = [], []
    count = 64
    for k, (z, rx, ry, cy) in enumerate(sections):
        for j in range(count):
            t = math.tau*j/count
            variation = 1 + folds*math.cos(12*t + k*.15)
            verts.append((rx*math.cos(t)*variation, cy+ry*math.sin(t)*variation, z))
    for k in range(len(sections)-1):
        for j in range(count):
            a=k*count+j; b=k*count+(j+1)%count
            faces.append((a,b,b+count,a+count))
    faces.append(tuple(reversed(range(count))))
    faces.append(tuple((len(sections)-1)*count+j for j in range(count)))
    return surface(name, verts, faces, mat, sub)


def sleeve(side, mat):
    count=48
    sections=[(1.72,.60,.015,.15,.18), (1.66,.72,.01,.23,.23),
              (1.45,.80,.02,.245,.25), (1.13,.83,.03,.24,.25),
              (.81,.81,.015,.23,.24), (.58,.76,-.015,.19,.205),
              (.54,.76,-.015,.185,.20)]
    verts=[]; faces=[]
    for k,(z,x,y,rx,ry) in enumerate(sections):
        for i in range(count):
            t=math.tau*i/count
            f=1+.025*math.cos(9*t+k*.5)
            verts.append((side*(x+rx*math.cos(t)*f),y+ry*math.sin(t)*f,z))
    for k in range(len(sections)-1):
        for i in range(count):
            a=k*count+i;b=k*count+(i+1)%count
            faces.append((a,b,b+count,a+count))
    faces.append(tuple((len(sections)-1)*count+i for i in range(count)))
    return surface(('Left' if side<0 else 'Right')+' soft sleeve', verts,faces,mat,2)


def ribbon_loop(name, side, center, mat):
    cx,cy,cz=center
    verts=[];faces=[];n=40;w=8
    for i in range(n+1):
        t=i/n
        x=side*(.035+.36*math.sin(math.pi*t))
        z=.17*math.sin(math.tau*t)+.035*math.sin(math.pi*t)
        width=.085*(math.sin(math.pi*t)**.35)+.018
        for j in range(w+1):
            a=2*j/w-1
            y=cy+.026*math.cos(math.tau*t)-.035*(1-a*a)*math.sin(math.pi*t)
            verts.append((cx+x,y,cz+z+a*width))
    for i in range(n):
        for j in range(w):
            a=i*(w+1)+j
            faces.append((a,a+1,a+w+2,a+w+1))
    obj=surface(name,verts,faces,mat,1)
    solid=obj.modifiers.new('Ribbon thickness','SOLIDIFY');solid.thickness=.008
    return obj


def ribbon_tail(name, side, mat):
    verts=[];faces=[];n=24
    for i in range(n+1):
        t=i/n
        x=side*(.045+.08*t+.07*math.sin(math.pi*t))
        z=1.65-.51*t
        y=-.54-.055*math.sin(math.pi*t)
        width=.065+.025*math.sin(math.pi*t)
        verts.extend([(x-width,y+.008,z),(x,y-.012,z-.012*t),(x+width,y+.008,z)])
    for i in range(n):
        for j in range(2):
            a=i*3+j;faces.append((a,a+1,a+4,a+3))
    obj=surface(name,verts,faces,mat,1)
    solid=obj.modifiers.new('Tail thickness','SOLIDIFY');solid.thickness=.009
    return obj


def collect_new(name, before):
    col=bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    for obj in list(bpy.data.objects):
        if obj.name not in before:
            for old in list(obj.users_collection): old.objects.unlink(obj)
            col.objects.link(obj)
    return col


def costume():
    ivory=material('Garment | pearl ivory',(0.79,.77,.71),.58)
    fur=material('Collar | soft white',(0.90,.87,.80),.85)
    navy=material('Ribbons | midnight indigo',(.021,.017,.066),.28)
    gold=material('Trim | brushed pale gold',(.58,.37,.11),.28,.72)
    skin=material('Neck | warm porcelain',(.73,.49,.39),.52)
    gem=material('Brooch | violet amethyst',(.19,.035,.43),.12,.25)
    bs=gem.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Coat Weight'].default_value=.5
    sphere('Neck',(0,.015,2.035),(.175,.17,.28),skin)
    loft('Ivory fitted upper garment',[(.35,.35,.245,.015),(.39,.355,.25,.015),
        (.85,.405,.28,.015),(1.24,.51,.29,.02),(1.54,.60,.255,.035),
        (1.68,.64,.235,.05),(1.77,.49,.21,.03),(1.87,.245,.18,.015)],ivory,.012,2)
    for side in (-1,1):
        sleeve(side,ivory)
        path(('Left' if side<0 else 'Right')+' shoulder seam',
             [(side*.25,-.145,1.84),(side*.46,-.135,1.78),
              (side*.62,-.13,1.70),(side*.72,-.12,1.63)],.009,gold)
        path(('Left' if side<0 else 'Right')+' front panel piping',
             [(side*.22,-.235,1.66),(side*.27,-.28,1.4),
              (side*.23,-.27,.95),(side*.18,-.245,.43)],.006,gold)
        loft(('Left' if side<0 else 'Right')+' cuff',
             [(.53,.19,.20,-.015),(.55,.193,.203,-.015),(.60,.198,.208,-.015),(.62,.195,.205,-.015)],navy,0,1).location.x=side*.76
    loft('Raised soft collar',[(1.83,.24,.195,.012),(1.87,.265,.205,.012),
         (1.98,.253,.20,.012),(2.07,.23,.188,.012),(2.10,.215,.178,.012)],fur,.025,2)
    # Quiet scalloped edges suggest the reference collar without particle hair.
    for j in range(30):
        t=math.tau*j/30
        o=sphere('Collar scallop %02d'%j,(.244*math.cos(t),.012+.196*math.sin(t),2.055),(.036,.030,.045),fur)
        o.rotation_euler.z=t
    ribbon_tail('Left chest ribbon tail',-1,navy)
    ribbon_tail('Right chest ribbon tail',1,navy)
    for side in (-1,1):ribbon_loop(('Left' if side<0 else 'Right')+' chest bow',side,(0,-.52,1.70),navy)
    sphere('Brooch pale gold setting',(0,-.595,1.72),(.09,.036,.115),gold)
    sphere('Amethyst brooch',(0,-.625,1.725),(.067,.029,.09),gem)
    path('Brooch hanging gold loop',[(0,-.63,1.615),(.018,-.63,1.59),(0,-.63,1.57),(-.018,-.63,1.59),(0,-.63,1.615)],.006,gold)


def track(obj, target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()


def camera(name, loc, target, scale):
    data=bpy.data.cameras.new(name);data.type='ORTHO';data.ortho_scale=scale;data.lens=60
    obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj)
    obj.location=loc;track(obj,target)
    return obj


def studio():
    base=material('Plinth | dark satin indigo',(.035,.035,.065),.35,.25)
    backdrop=material('Backdrop | muted lilac',(.105,.09,.13),.8)
    bpy.ops.mesh.primitive_cylinder_add(vertices=96,radius=.64,depth=.17,location=(0,0,.24))
    obj=bpy.context.object;obj.name='Review plinth';obj.data.materials.append(base)
    b=obj.modifiers.new('Soft plinth edge','BEVEL');b.width=.045;b.segments=4;smooth(obj)
    bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,.145))
    obj=bpy.context.object;obj.name='Studio floor';obj.data.materials.append(backdrop)
    for name,loc,power,size,color in [
        ('Key softbox',(-3.8,-4.5,6.7),580,4.0,(1.0,.90,.82)),
        ('Fill softbox',(3.7,-3.0,4.0),430,3.8,(.82,.88,1.0)),
        ('Hair rim',(2.4,3.0,5.8),850,3.0,(1.0,.86,.72))]:
        data=bpy.data.lights.new(name,'AREA');data.energy=power;data.shape='DISK';data.size=size;data.color=color
        obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj);obj.location=loc;track(obj,(0,0,2.45))
    world=bpy.data.worlds.new('Studio world');world.use_nodes=True
    world.node_tree.nodes.get('Background').inputs[0].default_value=(.23,.20,.28,1)
    world.node_tree.nodes.get('Background').inputs[1].default_value=.45
    bpy.context.scene.world=world


def set_render(scene):
    scene.render.engine='CYCLES'
    scene.cycles.samples=40
    scene.cycles.use_denoising=True
    scene.render.image_settings.file_format='PNG'
    scene.render.resolution_x=900;scene.render.resolution_y=1100;scene.render.resolution_percentage=100
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.render.film_transparent=False


def export_static(collections):
    bpy.ops.object.select_all(action='DESELECT')
    for col in collections:
        for obj in list(col.objects):
            if obj.type=='CURVE':
                bpy.context.view_layer.objects.active=obj
                obj.select_set(True);bpy.ops.object.convert(target='MESH');obj.select_set(False)
    for col in collections:
        for obj in col.objects:
            if obj.type=='MESH':obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(ROOT/'exports/artist_bust_v1.glb'),
         export_format='GLB',use_selection=True,export_apply=True,export_animations=False)
    bpy.ops.object.select_all(action='DESELECT')


def main():
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    for col in list(bpy.data.collections):
        if not col.objects and col.name!='Collection':bpy.data.collections.remove(col)
    from face import build_face
    from hair import build_hair
    before=set(bpy.data.objects.keys());build_face();face=collect_new('01 Face',before)
    before=set(bpy.data.objects.keys());build_hair();hair=collect_new('02 Hair and accessories',before)
    before=set(bpy.data.objects.keys());costume();cloth=collect_new('03 Upper garment',before)
    export_static([face,hair,cloth])
    before=set(bpy.data.objects.keys());studio()
    cams={
       'front':camera('Review - front',(0,-10,2.70),(0,0,2.30),4.90),
       'three_quarter':camera('Review - three quarter',(4.0,-9,3.9),(0,0,2.30),4.90),
       'profile':camera('Review - profile',(9,-.08,2.8),(0,0,2.30),4.90),
       'face':camera('Review - face',(1.25,-8,3.25),(0,-.1,2.73),1.85)}
    collect_new('04 Review studio',before)
    scene=bpy.context.scene;set_render(scene);scene.camera=cams['three_quarter']
    # Pack the user's reference into an image datablock without placing a photo on the model.
    ref=bpy.data.images.load(str(ROOT/'references/artist_reference.png'),check_existing=True);ref.pack()
    scene['stage']='01 - face and upper-body shape review; unrigged'
    scene['reference']='Supplied Lost Ark Artist image; rear and lower-body details are provisional.'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_distance=6.5
                area.spaces.active.region_3d.view_location=(0,0,2.3)
                area.spaces.active.shading.type='MATERIAL'
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'artist_bust_v1.blend'),compress=True)
    meshes=[o for c in [face,hair,cloth] for o in c.objects if o.type=='MESH']
    report={'stage':'unrigged shape study','mesh_objects':len(meshes),
            'base_vertices':sum(len(o.data.vertices) for o in meshes),
            'base_polygons':sum(len(o.data.polygons) for o in meshes),
            'cameras':list(cams),'reference_image':str(ROOT/'references/artist_reference.png')}
    (ROOT/'notes/build_summary.json').write_text(json.dumps(report,indent=2))
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    views=args[0].split(',') if args else ['three_quarter']
    for name in views:
        scene.camera=cams[name]
        if name=='face':scene.render.resolution_x=1000;scene.render.resolution_y=1000
        else:scene.render.resolution_x=900;scene.render.resolution_y=1100
        scene.render.filepath=str(ROOT/'renders'/f'{name}.png')
        bpy.ops.render.render(write_still=True)
    print('BUILD_COMPLETE',json.dumps(report))


if __name__=='__main__':main()
