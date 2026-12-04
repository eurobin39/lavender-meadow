"""Promote standalone skinned mesh nodes to scene roots, as recommended by glTF 2.0."""
from pathlib import Path
import json
import struct
import sys


def promote_skin_meshes(path, destination, *, animation_extras=None):
    blob=Path(path).read_bytes()
    size=struct.unpack_from('<I',blob,12)[0]
    doc=json.loads(blob[20:20+size])
    if animation_extras is not None:
        animations = {clip['name']: clip for clip in doc.get('animations', [])}
        if set(animations) != set(animation_extras):
            raise ValueError(f'Exported animation names differ: {list(animations)}')
        for name, metadata in animation_extras.items():
            animations[name].setdefault('extras', {}).update(metadata)
    nodes=doc['nodes']
    # Mesh transforms are ignored for glTF skin deformation. Only relocate leaf
    # meshes that are not a skeleton joint and have no transform of their own.
    joints={j for skin in doc.get('skins',[]) for j in skin['joints']}
    candidates={i for i,n in enumerate(nodes)
                if 'mesh' in n and 'skin' in n and not n.get('children')
                and not (set(n)&{'matrix','translation','rotation','scale'}) and i not in joints}
    for scene in doc['scenes']:
        to_visit=list(scene['nodes'])
        attached=[]
        while to_visit:
            parent=nodes[to_visit.pop()]
            children=parent.get('children',[])
            attached.extend(i for i in children if i in candidates)
            to_visit.extend(children)
        scene['nodes'].extend(i for i in attached if i not in scene['nodes'])
    for node in nodes:
        if 'children' in node:
            node['children']=[i for i in node['children'] if i not in candidates]
            if not node['children']:
                del node['children']
    json_bytes=json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    json_bytes+=b' '*(-len(json_bytes)%4)
    remaining=blob[20+size:]
    Path(destination).write_bytes(struct.pack('<4sII',b'glTF',2,20+len(json_bytes)+len(remaining))
                                  +struct.pack('<I4s',len(json_bytes),b'JSON')+json_bytes+remaining)


if __name__=='__main__':promote_skin_meshes(*sys.argv[1:])
