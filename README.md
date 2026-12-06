# Lavender Meadow

The brushless character from the supplied Blender project can be played in a streaming lavender landscape. Open `runtime/Lavender Meadow.app` on Apple silicon, or build the player from source using `friend-character/player/실행.command`. Walk with WASD, hold Shift to run and drag to turn the camera. [Player and controls](friend-character/player/README.md) · [Gameplay video](friend-character/player/Meadow.mp4)

## Artist character — first shape study

An editable Blender bust made from a new scene, using the supplied Lost Ark Artist image as a visual reference. The first review focuses on the face, ivory hair, rabbit-ear silhouette, navy ribbons and white upper garment.

The reference only shows the front upper body. Rear hair and the lower extent of the bust are provisional design choices. This stage is a shape and material study; production topology, UV textures, an armature and animation are later stages.

The GLB contains the static meshes and basic material colors. Blender's procedural fine hair bump is not baked into that export yet. The Blender scene is the source of truth for this first visual review.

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

## Next modelling stages

1. Review face proportions, eye shape, hair volume and the ear/ribbon silhouette.
2. Extend the approved bust into a full-body character; design the unseen clothing and footwear.
3. Prepare deformation-friendly topology and UV textures; bake procedural materials for export.
4. Add an armature and weights, then make idle and walking animations.
5. Test the exported glTF asset in the lab-based OpenGL loader and skinning code.

`notes/first-review/` preserves the first shape pass. The final images in `renders/` are different views of the refined shape study, rather than five separate development milestones.
