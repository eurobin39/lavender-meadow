"""A restrained plum-toned photo studio sized for the one-metre source character."""
import bpy
from mathutils import Vector
from atelier_stage import cyclorama, botanicals, camera, light


def studio_setup(scene):
    initial=set(scene.objects)
    cyclorama()
    backdrop=bpy.data.materials['Set • mulberry air']
    ramp=next(n.color_ramp for n in backdrop.node_tree.nodes if n.type=='VALTORGB')
    for el,col in zip(ramp.elements,[(.085,.058,.094,1),(.101,.078,.145,1),(.042,.063,.12,1)]):
        el.color=col
    botanicals()
    for ob in set(scene.objects)-initial:
        ob.scale=(.57,.57,.57)
        if ob.type!='MESH' or 'cyclorama' not in ob.name:
            ob.location.x-=.035
    light('01 • front silk',(-.72,-1.04,1.52),60,(1,.87,.82),1.0,focus=(0,-.045,.76))
    light('02 • eye fill',(.57,-1.01,.92),32,(.88,.92,1),.85,focus=(0,-.06,.81))
    light('03 • champagne rim',(.56,.36,1.45),45,(1,.83,.72),.62,focus=(0,0,.79))
    light('04 • plum rim',(-.68,.37,1.14),23,(.83,.78,1),.59,focus=(0,0,.63))
    light('05 • background wash',(-.73,.65,1.30),14,(.87,.66,.80),.75,focus=(-.2,1.6,.65))
    world=bpy.data.worlds.new('Plum studio • ambient')
    world.use_nodes=True
    bg=world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value=(.24,.21,.25,1)
    bg.inputs['Strength'].default_value=.40
    scene.world=world
    cams={
        'portrait':camera('Portrait',(-.185,-1.49,.873),(-.063,-.034,.787),87,7.1),
        'full':camera('Full figure',(-.19,-2.54,.67),(-.046,-.016,.516),76,8.0),
    }
    for c in cams.values():
        c.data.clip_start=.018
    # Keep the portrait focus on the artist's actual eyes just in front of the fringe.
    cams['portrait'].data.dof.focus_distance=(cams['portrait'].location-Vector((-.006,-.086,.824))).length
    cams['full'].data.dof.focus_distance=(cams['full'].location-Vector((0,-.06,.75))).length
    return cams
