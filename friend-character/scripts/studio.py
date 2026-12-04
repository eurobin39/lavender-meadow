"""Full-figure tracking cameras, soft studio lights and stationary floor markings."""
import math

import bpy
from mathutils import Vector
from atelier_stage import light, material
from shot_path import stage_course, stage_shots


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
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    geometry = nodes.new('ShaderNodeNewGeometry')
    xyz = nodes.new('ShaderNodeSeparateXYZ')
    link(geometry.outputs['Position'], xyz.inputs[0])
    periodic = nodes.new('ShaderNodeMath')
    periodic.operation = 'PINGPONG'
    periodic.inputs[1].default_value = .25
    link(xyz.outputs['Y'], periodic.inputs[0])
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (.137, .124, .148, 1)
    ramp.color_ramp.elements[1].position = .0045
    ramp.color_ramp.elements[1].color = (.080, .072, .092, 1)
    link(periodic.outputs[0], ramp.inputs[0])
    camera_data = nodes.new('ShaderNodeCameraData')
    distance = nodes.new('ShaderNodeMapRange')
    distance.interpolation_type = 'SMOOTHERSTEP'
    distance.inputs['From Min'].default_value = 3.4
    distance.inputs['From Max'].default_value = 8.5
    link(camera_data.outputs['View Distance'], distance.inputs['Value'])
    fade = nodes.new('ShaderNodeMixRGB')
    link(distance.outputs[0], fade.inputs[0])
    link(ramp.outputs[0], fade.inputs[1])
    fade.inputs[2].default_value = (.080, .072, .092, 1)
    link(fade.outputs[0], nodes['Principled BSDF'].inputs['Base Color'])
    return plane


def studio_setup(scene, travel):
    frames, positions, run = stage_course(scene, travel)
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
    focus = (0, -.015, .52)
    lighting = (
        ('Softbox · key', (-1.1, -1.35, 1.77), 49, (1, .89, .84), 1.20),
        ('Softbox · fill', (.85, -.95, 1.10), 24, (.80, .89, 1), 1.05),
        ('Softbox · rim', (.60, .63, 1.63), 22, (1, .82, .72), .78),
        ('Softbox · edge', (-.83, .56, 1.33), 18, (.78, .81, 1), .75),
    )
    for name, position, power, color, size in lighting:
        light(name, position, power, color, size, focus=focus).parent = travel

    daylight = bpy.data.lights.new('Window · directional shadow', 'SUN')
    daylight.energy = 4.8
    daylight.angle = math.radians(4.)
    daylight.color = (1., .89, .80)
    sunlight = bpy.data.objects.new(daylight.name, daylight)
    scene.collection.objects.link(sunlight)
    sunlight.rotation_euler = Vector((-1.15, -1.35, -1.75)).to_track_quat('-Z','Y').to_euler()
    return stage_shots(scene, frames, positions, run)
