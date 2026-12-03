# Artist character - first shape study

An editable Blender bust made from a new scene, using the supplied Lost Ark Artist image as a visual reference. The first review focuses on the face, ivory hair, rabbit-ear silhouette, navy ribbons and white upper garment.

The reference only shows the front upper body. Rear hair and the lower extent of the bust are provisional design choices. This stage is a shape and material study; production topology, UV textures, an armature and animation are later stages.

## Files

- `artist_bust_v1.blend`: editable Blender scene, with named collections and review cameras.
- `renders/`: front, three-quarter, profile and face review images.
- `exports/artist_bust_v1.glb`: static model for inspection and later pipeline work.
- `scripts/`: reproducible Blender Python sources.
- `references/artist_reference.png`: supplied visual reference.

## Rebuild

Use Blender 4.5 LTS or a compatible later version:

```sh
blender --background --factory-startup --python scripts/build_character.py
```

Blender authors the asset. The coursework application will render and animate the exported asset in the lab-based C++/OpenGL framework.
