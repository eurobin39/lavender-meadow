"""Convert Victoria Rubin's VRM 0 material/rig conventions into a portable glTF 2.0 base.

Run in ordinary Python with Pillow and NumPy, followed by atelier_scene.py in Blender.
The source is pixiv's CC0 beta AvatarSample_4, available in the credits file.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import struct
import numpy as np
from PIL import Image


def iris_texture(src):
    """Paint a paired amber/plum iris, retaining the original UV silhouettes."""
    tex = np.asarray(src)
    height, width = tex.shape[:2]
    yy, xx = np.indices((height, width))
    out = tex.copy()
    for lo, hi in [(0, width // 2), (width // 2, width)]:
        alpha = tex[:, lo:hi, 3]
        py, px = np.where(alpha > 128)
        cx = lo + (px.min() + px.max()) / 2
        cy = (py.min() + py.max()) / 2
        x = (xx[:, lo:hi] - cx) / ((px.max()-px.min()) * .5)
        y = (yy[:, lo:hi] - cy) / ((py.max()-py.min()) * .5)
        angle = np.arctan2(y, x)
        r = np.hypot(x, y)
        fib = (.5*np.sin(angle*83 + np.sin(angle*11)*4 + r*6)
               + .35*np.sin(angle*137 + r*14) + .15*np.sin(angle*213-r*9))
        grad = np.clip((y + .8)/1.65, 0, 1)
        mix = np.sqrt(np.clip(1 - (r-.7)**2 * 4,0,1))
        low, high = np.array([56,33,58]), np.array([208,142,87])
        col = low + (high-low) * grad[...,None]
        col += (fib*16 * mix + 14*np.exp(-((r-.55)/.11)**2))[...,None] * np.array([1,.74,.48])
        rim = np.clip((r-.85)/.15,0,1)[...,None]
        col = col*(1-rim*.75) + np.array([47,31,53])*rim*.75
        pupil = np.clip((.46-np.hypot(x*.99,(y+.08)*.96))/.1,0,1)[...,None]
        col = col*(1-pupil) + np.array([36,24,44])*pupil
        out[:,lo:hi,:3] = np.clip(col,0,255).astype('uint8')
    return Image.fromarray(out)


def prepare(src, dest, dress=True):
    blob = Path(src).read_bytes()
    size = struct.unpack_from('<I', blob,12)[0]
    g = json.loads(blob[20:20+size])
    data = bytearray(blob[28+size:])
    vrm = g['extensions']['VRM']
    bones = {h['bone']:g['nodes'][h['node']]['name'] for h in vrm['humanoid']['humanBones']}
    dest = Path(dest)
    dest.parent.mkdir(parents=True,exist_ok=True)
    (dest.parent / 'bones.json').write_text(json.dumps(bones,indent=2))
    irises = next(i for i,v in enumerate(g['images']) if 'EyeIris' in v['name'])
    im = {}
    for i,img in enumerate(g['images']):
        bv = g['bufferViews'][img['bufferView']]
        off = bv.get('byteOffset', 0)
        im[i] = Image.open(BytesIO(data[off:off+bv['byteLength']])).convert('RGBA')
    if dress:
        from atelier_textiles import paint_textures
        im = {**im, **paint_textures(g, im)}
    im[irises] = iris_texture(im[irises])
    if dress:
        from atelier_complexion import paint_complexion
        im = paint_complexion(g, im)
    for i, img in enumerate(g['images']):
        if i != irises and not dress:
            continue
        encoded = BytesIO()
        im[i].save(encoded,format='PNG')
        raw = encoded.getvalue()
        data.extend(b'\x00'*(-len(data)%4))
        img['bufferView'] = len(g['bufferViews'])
        img['mimeType'] = 'image/png'
        g['bufferViews'].append({'buffer':0,'byteOffset':len(data),'byteLength':len(raw)})
        data.extend(raw)
    for m in g['materials']:
        name = m['name']
        m.pop('extensions',None)
        m.pop('emissiveTexture',None)
        m.pop('emissiveFactor',None)
        p = m['pbrMetallicRoughness']
        rough = .53 if 'HAIR' in name else .62
        p['roughnessFactor'] = rough
        if 'normalTexture' in m:
            m['normalTexture']['scale'] = .32 if 'SKIN' in name else .20
        if not dress and 'HAIR' in name and not name.endswith('_03'):
            p['baseColorFactor'] = [.98,.90,.82,1]
        if not dress and 'HAIR' in name and name.endswith('_03'):
            p['baseColorFactor'] = [.063,.055,.17,1]
        if 'FaceBrow' in name:
            p['baseColorFactor'] = [.48,.36,.33,1]
        if 'FaceEyeline' in name:
            p['baseColorFactor'] = [.105,.055,.077,1]
        # Decals have significant transparent margins. Alpha testing keeps them clean in the runtime as well.
        if m.get('alphaMode') == 'BLEND' and 'HairBack' not in name:
            m['alphaMode'] = 'MASK'
            m['alphaCutoff'] = .27
        if m.get('alphaMode') == 'MASK':
            m.setdefault('alphaCutoff',.35)
    for me in g['meshes']:
        names = me['primitives'][0].get('extras',{}).get('targetNames')
        if names:
            me['extras'] = {'targetNames':[n.split('_Fcl_')[-1] for n in names]}
        if me['name'].startswith('Hair001'):
            # The original long flat ponytail ribbon is replaced by the sculpted circlet and bows.
            me['primitives']=[p for p in me['primitives'] if not g['materials'][p['material']]['name'].endswith('HAIR_03')]
    # VRM 0 avatars face -Z in glTF, with their anatomical left on -X.
    # Rotate mesh and skin together for the standard Blender camera looking along +Y.
    sc = g['scenes'][0]
    new_root = {'name':'Atelier origin','children':sc['nodes'], 'rotation':[0,1,0,0]}
    sc['nodes'] = [len(g['nodes'])]
    g['nodes'].append(new_root)
    for key in ('extensions','extensionsUsed','extensionsRequired'):
        g.pop(key,None)
    g['buffers'][0]['byteLength'] = len(data)
    js = json.dumps(g,separators=(',',':'),ensure_ascii=False).encode()
    js += b' '*(-len(js)%4)
    data.extend(b'\x00'*(-len(data)%4))
    dest.write_bytes(struct.pack('<III',0x46546c67,2,28+len(js)+len(data))
                     + struct.pack('<I4s',len(js),b'JSON')+js
                     + struct.pack('<I4s',len(data),b'BIN\0')+data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('output')
    parser.add_argument('--draft',action='store_true')
    a=parser.parse_args()
    prepare(a.source,a.output,not a.draft)
