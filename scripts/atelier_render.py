"""Render a still or the continuous performance from the built scene."""
import argparse
from pathlib import Path
import sys
import bpy

parser=argparse.ArgumentParser()
parser.add_argument('shot',choices=['portrait','full','performance','three_quarter','frames'])
parser.add_argument('output',type=Path)
parser.add_argument('--width',type=int,default=1200)
parser.add_argument('--height',type=int,default=1500)
parser.add_argument('--frame',type=int,default=80)
parser.add_argument('--samples',type=int,default=64)
parser.add_argument('--engine',choices=['CYCLES','CYCLES_METAL','CYCLES_METAL_ONLY','CYCLES_CPU','BLENDER_EEVEE_NEXT'],default='CYCLES')
parser.add_argument('--range',type=int,nargs=2,default=(1,120))
a=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
s=bpy.context.scene
s.camera=next(c for c in s.objects if c.type=='CAMERA' and c.name.endswith({
    'portrait':'portrait','full':'silhouette','performance':'brush performance','frames':'brush performance','three_quarter':'sculpt study'}[a.shot]))
s.render.engine='CYCLES' if a.engine.startswith('CYCLES') else a.engine
if a.engine.startswith('CYCLES_METAL'):
    prefs=bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type='METAL';prefs.refresh_devices()
    for dev in prefs.devices:dev.use=(dev.type=='METAL')
    s.cycles.device='GPU' if any(d.use for d in prefs.devices) else 'CPU'
    if a.engine.endswith('ONLY') and s.cycles.device!='GPU': raise RuntimeError('Metal unavailable')
s.render.resolution_x=a.width;s.render.resolution_y=a.height
s.render.resolution_percentage=100
s.cycles.samples=a.samples
s.eevee.taa_render_samples=a.samples
a.output.parent.mkdir(exist_ok=True,parents=True)
if a.shot=='frames':
    a.output.mkdir(exist_ok=True,parents=True)
    s.render.use_persistent_data=True
    s.render.use_motion_blur=True
    s.render.motion_blur_shutter=.32
    s.cycles.adaptive_threshold=.055
    s.render.filepath=str(a.output.resolve()/'frame_')
    s.frame_start,s.frame_end=a.range
    bpy.ops.render.render(animation=True)
else:
    s.frame_set(a.frame)
    s.render.filepath=str(a.output.resolve())
    bpy.ops.render.render(write_still=True)
