"""Full-figure tracking cameras, soft studio lights and stationary floor markings."""
import bpy
from atelier_stage import camera, light, material


def floor():
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -.0008))
    plane = bpy.context.object
    plane.name = 'Studio floor · 0.5 m markings'
    mat = material('Slate · studio floor', (.18, .16, .21), .78)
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
    ramp.color_ramp.elements[0].color = (.235, .217, .263, 1)
    ramp.color_ramp.elements[1].position = .0032
    ramp.color_ramp.elements[1].color = (.163, .145, .193, 1)
    link(periodic.outputs[0], ramp.inputs[0])
    camera_data = nodes.new('ShaderNodeCameraData')
    distance = nodes.new('ShaderNodeMapRange')
    distance.interpolation_type = 'SMOOTHERSTEP'
    distance.inputs['From Min'].default_value = 2.65
    distance.inputs['From Max'].default_value = 4.65
    link(camera_data.outputs['View Distance'], distance.inputs['Value'])
    fade = nodes.new('ShaderNodeMixRGB')
    link(distance.outputs[0], fade.inputs[0])
    link(ramp.outputs[0], fade.inputs[1])
    fade.inputs[2].default_value = (.163, .145, .193, 1)
    link(fade.outputs[0], nodes['Principled BSDF'].inputs['Base Color'])
    return plane


def studio_setup(scene, travel):
    floor()
    world = bpy.data.worlds.new('Studio ambient')
    world.use_nodes = True
    bg = world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (.31, .29, .38, 1)
    bg.inputs['Strength'].default_value = .55
    scene.world = world
    focus = (0, -.015, .52)
    lighting = (
        ('Softbox · key', (-1.1, -1.35, 1.77), 99, (1, .89, .84), 1.20),
        ('Softbox · fill', (.85, -.95, 1.10), 48, (.80, .89, 1), 1.05),
        ('Softbox · rim', (.60, .63, 1.63), 76, (1, .82, .72), .78),
        ('Softbox · edge', (-.83, .56, 1.33), 37, (.78, .81, 1), .75),
    )
    for name, position, power, color, size in lighting:
        light(name, position, power, color, size, focus=focus).parent = travel

    def tracking_camera(name, position, target, span):
        cam = camera(name, position, target, 74, 8)
        cam.parent = travel
        cam.data.type = 'ORTHO'
        cam.data.ortho_scale = span
        cam.data.dof.use_dof = False
        return cam

    main = tracking_camera('Walk · tracking camera', (-1.58, -1.62, .83), (0, -.020, .485), 1.19)
    side = tracking_camera('Run · tracking camera', (-2.03, -1.10, .79), (0, -.038, .485), 1.22)
    scene.camera = main
    return main, side
