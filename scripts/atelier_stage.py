"""Small photographic set for the Plum Atelier character."""
from math import cos, sin, pi
import random
import bpy
from mathutils import Vector


def material(name,color,roughness=.5,metallic=0):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*color,1)
    m.use_nodes=True
    p=m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metallic
    p.inputs['Roughness'].default_value=roughness
    return m


def curve(name,points,radius,mat,radii=None,cyclic=False):
    data=bpy.data.curves.new(name,'CURVE')
    data.dimensions='3D'
    data.resolution_u=10
    data.bevel_depth=radius
    data.bevel_resolution=3
    sp=data.splines.new('BEZIER')
    sp.bezier_points.add(len(points)-1)
    for i,(p,co) in enumerate(zip(sp.bezier_points,points)):
        p.co=co
        p.handle_left_type=p.handle_right_type='AUTO'
        if radii: p.radius=radii[i]
    sp.use_cyclic_u=cyclic
    o=bpy.data.objects.new(name,data)
    bpy.context.collection.objects.link(o)
    data.materials.append(mat)
    return o


def cyclorama():
    mat=material('Set • mulberry air',(.085,.06,.113),.85)
    # Large rounded sweep eliminates the line between wall and floor.
    sections=[(-20,-.0009),(1.6,-.0009)]
    for i in range(1,22):
        a=pi*.5*i/21
        sections.append((1.6+1.3*sin(a),-.0009+1.3*(1-cos(a))))
    sections.append((2.9,12))
    verts=[(x,y,z) for y,z in sections for x in (-12,12)]
    faces=[(2*i,2*i+1,2*i+3,2*i+2) for i in range(len(sections)-1)]
    me=bpy.data.meshes.new('Studio sweep');me.from_pydata(verts,[],faces);me.materials.append(mat)
    o=bpy.data.objects.new('Mulberry silk • studio cyclorama',me);bpy.context.collection.objects.link(o)
    for p in me.polygons:p.use_smooth=True
    nt=mat.node_tree
    geo=nt.nodes.new('ShaderNodeNewGeometry'); sep=nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Position'],sep.inputs[0])
    remap=nt.nodes.new('ShaderNodeMapRange');remap.inputs['From Max'].default_value=3.0
    nt.links.new(sep.outputs['Z'],remap.inputs['Value'])
    cr=nt.nodes.new('ShaderNodeValToRGB')
    ramp=cr.color_ramp;ramp.elements[0].color=(.13,.067,.117,1);ramp.elements[1].color=(.056,.067,.13,1)
    ramp.elements.new(.37).color=(.12,.071,.153,1)
    nt.links.new(remap.outputs[0],cr.inputs[0])
    nt.links.new(cr.outputs[0],nt.nodes['Principled BSDF'].inputs['Base Color'])


def botanicals():
    # A quiet, defocused branch frames the sitter. All blossoms are physical, five-petal meshes.
    twig=material('Set • lacquered plum branch',(.073,.037,.057),.65)
    blossom=[material('Set • blossom '+str(i),c,.56) for i,c in enumerate(
        [(.59,.245,.31),(.78,.37,.45),(.61,.39,.55),(.78,.52,.57)])]
    core=material('Set • blossom stamens',(.56,.31,.09),.48,.24)
    rng=random.Random(310)
    paths=[
      [(-1.85,1.22,.55),(-1.14,1.29,.94),(-.91,1.26,1.23),(-.61,1.3,1.53),(-.38,1.35,1.7)],
      [(-.98,1.28,1.12),(-1.05,1.27,1.42),(-1.02,1.25,1.65),(-.95,1.25,1.83)],
      [(-.83,1.27,1.31),(-.64,1.25,1.32),(-.43,1.27,1.39)],
      [(-.67,1.3,1.48),(-.70,1.29,1.66),(-.63,1.29,1.86)],
      [(.58,1.62,2.38),(.74,1.66,2.18),(.94,1.63,2.07),(1.15,1.61,2.00),(1.52,1.64,1.90)],
      [(.79,1.63,2.15),(.78,1.67,1.96),(.87,1.65,1.85)]]
    allv=[];allf=[];ids=[]
    def petal(center,angle,size,mat):
        base=len(allv)
        ax=Vector((cos(angle),0,sin(angle))); side=Vector((-sin(angle),0,cos(angle)))
        # elliptical spoon with a gentle notch on its outer lip and saddle-shaped cross section
        allv.append(center)
        for i in range(1,6):
            t=i/5
            for j in range(7):
                w=(j-3)/3
                p=center + size*((t-.10*t**5*(1-abs(w)))*ax + .48*w*sin(pi*t*.91)**.65*side)
                p.y+=size*(-.2*t+.25*t*w*w)
                allv.append(tuple(p))
        for j in range(6):allf.append((base,base+1+j,base+2+j));ids.append(mat)
        for i in range(4):
            for j in range(6):
                a=base+1+i*7+j;allf.append((a,a+7,a+8,a+1));ids.append(mat)
    for pi_,path in enumerate(paths):
        curve('Plum wood %02d'%pi_,path,.009 if pi_ in (0,4) else .0045,twig,[1-.88*i/(len(path)-1) for i in range(len(path))])
        for a,b in zip(path[:-1],path[1:]):
            for k in range(4):
                t=rng.uniform(.09,.96)
                c=Vector(a).lerp(Vector(b),t)
                q=c+Vector((rng.uniform(-.05,.05),rng.uniform(-.028,.028),rng.uniform(-.034,.047)))
                curve('Flower spur',[c,q],.0013,twig,[.9,.45])
                sz=rng.uniform(.018,.035);off=rng.random()*pi
                if rng.random()<.17:sz*=.55
                pick=rng.randrange(4)
                for j in range(5):petal(q,off+2*pi*j/5,sz*rng.uniform(.85,1.09),pick)
                for j in range(3):petal(q+Vector((0,-.0012,0)),off+j*2*pi/3,sz*.24,4)
    me=bpy.data.meshes.new('Sculpted plum petals');me.from_pydata(allv,[],allf)
    for m in blossom+[core]:me.materials.append(m)
    for f,idx in zip(me.polygons,ids): f.material_index=idx;f.use_smooth=True
    ob=bpy.data.objects.new('Flowering plum • background',me);bpy.context.collection.objects.link(ob)


def light(name,position,power,color,size,focus=(0,0,1.13),shape='DISK',height=None):
    data=bpy.data.lights.new(name,'AREA');data.energy=power;data.color=color;data.shape=shape;data.size=size
    if height and shape=='RECTANGLE':data.size_y=height
    ob=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(ob);ob.location=position
    ob.rotation_euler=(Vector(focus)-ob.location).to_track_quat('-Z','Y').to_euler()
    return ob


def camera(name,pos,focus,lens,fstop):
    data=bpy.data.cameras.new(name);data.lens=lens;data.sensor_width=36;data.clip_start=.025
    ob=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(ob);ob.location=pos
    target=Vector(focus)
    ob.rotation_euler=(target-ob.location).to_track_quat('-Z','Y').to_euler()
    data.dof.use_dof=True;data.dof.focus_distance=(target-ob.location).length;data.dof.aperture_fstop=fstop;data.dof.aperture_blades=8
    return ob


def set_stage(scene):
    cyclorama()
    botanicals()
    light('01 • warm silk key',(-1.4,-1.85,2.50),126,(1,.82,.71),1.4,focus=(0,-.02,1.25))
    light('02 • cool window',(1.7,-1.7,2.0),53,(.75,.84,1),2.2)
    light('03 • hair rim',(1,.8,2.6),102,(1,.77,.71),1.25,focus=(0,0,1.5))
    light('04 • mauve edge',(-1.05,.65,1.8),40,(.81,.68,1),.85)
    light('05 • eyes',(-.12,-2.4,1.9),13,(1,.91,.85),1.35,focus=(0,0,1.55))
    light('06 • set wash',(-1.3,1.3,2.3),30,(.73,.46,.58),1.5,focus=(-.4,2.85,1.32))
    world=bpy.data.worlds.new('Studio ambient');world.use_nodes=True
    world.node_tree.nodes['Background'].inputs['Color'].default_value=(.19,.175,.24,1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value=.30
    scene.world=world
    cameras = {
        'portrait':camera('Camera • portrait',(-.38,-1.92,1.65),(-.082,-.025,1.52),82,7.1),
        'full':camera('Camera • silhouette',(-.35,-4.45,1.19),(-.025,0,.94),72,7.1),
        'performance':camera('Camera • brush performance',(-.48,-2.65,1.56),(-.078,-.025,1.31),76,7.1),
        'three_quarter':camera('Camera • sculpt study',(.95,-1.47,1.66),(-.035,-.025,1.51),78,7.1),
    }
    # A gentle lateral move gives the foreground, face and branches separate parallax.
    lens = cameras['performance']
    rest = lens.location.copy()
    target = Vector((-.078,-.025,1.31))
    for i in range(-1,10):
        phase = i*2*pi/8
        lens.location = rest + Vector((.078*sin(phase),.027*(1-cos(phase)),.007*sin(phase)))
        lens.rotation_euler = (target-lens.location).to_track_quat('-Z','Y').to_euler()
        for channel in ('location','rotation_euler'):
            lens.keyframe_insert(channel,frame=1+i*15,group='Camera arc')
    return cameras
