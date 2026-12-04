"""Full-figure tracking cameras, soft studio lights and stationary floor markings."""
import math

import bpy
from mathutils import Vector
from atelier_stage import light, material
from shot_path import tracking_shot


def floor():
    # A continuous circular sweep covers each camera bearing and curves the
    # floor into the wall well beyond the walking path.
    segments = 96
    rings = [(8., -.0008)]
    for i in range(1, 15):
        a = .5 * math.pi * i/14
        rings.append((8. + 2.4*math.sin(a), -.0008+2.4*(1.-math.cos(a))))
    rings.append((10.4, 12.))
    verts = [(r*math.cos(2*math.pi*j/segments), -3.+r*math.sin(2*math.pi*j/segments), z)
             for r,z in rings for j in range(segments)]
    faces = [tuple(range(segments))]
    for i in range(len(rings)-1):
        for j in range(segments):
            n = (j+1) % segments
            faces.append((i*segments+n, i*segments+j, (i+1)*segments+j, (i+1)*segments+n))
    data = bpy.data.meshes.new('Studio cyclorama')
    data.from_pydata(verts, [], faces)
    data.update()
    plane = bpy.data.objects.new('Studio floor · 0.5 m markings',data)
    plane.visible_shadow = False  # The cyclorama receives the character's shadow.
    bpy.context.scene.collection.objects.link(plane)
    for poly in data.polygons: poly.use_smooth = (poly.index != 0)
    mat = material('Slate · studio floor', (.080, .072, .092), .86)
    plane.data.materials.append(mat)
    # Real studio markings also remain visible during regular solid-viewport
    # playback. Keep their edges wide enough to sample cleanly in motion.
    verts, faces = [], []
    for i in range(-24, 6):
        y = i*.5
        a = len(verts)
        verts.extend([(-1.6,y-.004,-.00035),(1.6,y-.004,-.00035),
                      (1.6,y+.004,-.00035),(-1.6,y+.004,-.00035)])
        faces.append((a,a+1,a+2,a+3))
    guides = bpy.data.meshes.new('Half-metre floor graduations')
    guides.from_pydata(verts, [], faces)
    guides.update()
    lines = bpy.data.objects.new('Stationary floor marks · 0.5 m', guides)
    bpy.context.scene.collection.objects.link(lines)
    guides.materials.append(material('Studio marks', (.125,.115,.140), .93))
    lines.visible_shadow = False
    return plane


def studio_setup(scene, travel):
    floor()
    world = bpy.data.worlds.new('Studio ambient')
    world.use_nodes = True
    bg = world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (.31, .29, .38, 1)
    bg.inputs['Strength'].default_value = .55
    # Match the distant matte floor for the low-angle side camera.
    path = world.node_tree.nodes.new('ShaderNodeLightPath')
    visible = world.node_tree.nodes.new('ShaderNodeBackground')
    visible.inputs['Color'].default_value = (.023, .019, .032, 1)
    mix = world.node_tree.nodes.new('ShaderNodeMixShader')
    world.node_tree.links.new(path.outputs['Is Camera Ray'], mix.inputs[0])
    world.node_tree.links.new(bg.outputs[0], mix.inputs[1])
    world.node_tree.links.new(visible.outputs[0], mix.inputs[2])
    world.node_tree.links.new(mix.outputs[0], world.node_tree.nodes['World Output'].inputs['Surface'])
    scene.world = world
    scene.frame_set(scene.frame_end)
    far_y = travel.matrix_world.translation.y
    mid_y = far_y*.5
    scene.frame_set(scene.frame_start)
    focus = (0, mid_y, .55)
    size = abs(far_y) + 2.4
    # Long, stationary softboxes illuminate the whole path consistently.
    light('Softbox · key', (-2.0, mid_y, 2.55), 315, (1.,.91,.86), size,
          focus=focus, shape='RECTANGLE', height=1.6)
    light('Softbox · rim', (1.7, mid_y, 2.0), 205, (.86,.91,1.), size,
          focus=focus, shape='RECTANGLE', height=1.15)
    daylight = bpy.data.lights.new('Window · directional shadow', 'SUN')
    daylight.energy = 3.2
    daylight.angle = math.radians(7.)
    daylight.color = (1., .89, .80)
    sunlight = bpy.data.objects.new(daylight.name, daylight)
    scene.collection.objects.link(sunlight)
    sunlight.rotation_euler = Vector((-1.15, -1.35, -1.75)).to_track_quat('-Z','Y').to_euler()
    return tracking_shot(scene, travel)
