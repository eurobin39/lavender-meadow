# Lavender Meadow

**CSU4405 Computer Graphics • Tracing the Unbounded World**

Euro Bae · 20336861 · Trinity College Dublin

**Source code** [github.com/eurobin39/lavender-meadow](https://github.com/eurobin39/lavender-meadow) · [Commit history](https://github.com/eurobin39/lavender-meadow/commits/main/)

Walk from a dirt track into a rolling lavender field. Hills, paths, trees, stones, grass and flowering plants are generated around the moving character. A double-precision world position and a local rendering origin keep nearby details stable during long journeys. The C++17 application requests an OpenGL 3.3 core context and uses GLSL 330 shaders.

## Build and run

Start in the extracted folder containing this README. The course libraries, scene data, textures, GLSL programs and animation clips are included. Building requires a C++17 toolchain, CMake 3.16 or later and the operating system’s OpenGL development libraries. Use a graphical session with an OpenGL 3.3-capable driver.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --parallel 4
./build/character_player
```

On macOS, use Xcode Command Line Tools and CMake. The Finder launcher at `friend-character/player/실행.command` builds and runs the same source. On Debian/Ubuntu, the system build prerequisites can be installed with `apt install build-essential cmake pkg-config xorg-dev libgl1-mesa-dev`. CMake unpacks the Lab 4 libraries into the build directory. After the system prerequisites are installed, the build runs offline. Keep the executable with the source/assets used for its build, or build again after moving the source tree. With a multi-configuration generator, the executable is in the build configuration subfolder.

## Controls and feature checks

| Action | Input |
| --- | --- |
| Move forward, backward or sideways relative to the camera | W, S, A, D |
| Run / return to walking | Hold / release Shift while moving |
| Orbit and elevate the view | Left mouse drag or arrow keys |
| Change camera distance | Mouse wheel |
| Compare bloom and screen-space ambient occlusion | B and O independently |
| Visit the ray-tracing showcase | F |
| Compare traced mirror reflection and soft shadows | M and H independently |
| Return to the trailhead / exit | R / Escape |

In the meadow, the window title displays FPS. At the showcase, orbit and toggle one effect at a time to compare the reflected scene and area-light penumbrae. The following commands run from the same directory as the build commands.

```sh
./build/character_player --demo
./build/character_player --showcase
./build/character_player --replay friend-character/player/verification/controls.txt
./build/character_player --meadow --spawn 100000 -100000 --width 960 --height 540 --screenshot distant.png
./build/character_player --studio --check --time 0.18 --screenshot skinning.png
```

Use `--no-bloom`, `--no-ao`, `--no-reflections` or `--no-soft-shadows` for repeatable effect comparisons. `--demo` plays a guided walk and run. The replay file feeds forward, reverse, lateral, turn and sprint inputs through the same controller used for the keyboard and mouse. `--studio --check` samples both skeletal clips and compares the first and last deformed vertex positions of each loop.

## Source and data

| Location | Contents |
| --- | --- |
| `friend-character/player/character.cpp` | glTF accessor/sampler handling, skin palettes and morph targets, window/input, frame timing and capture |
| `friend-character/player/meadow_controller.hpp`, `meadow_footing.hpp` | Fixed-step locomotion, camera collision and independent planted-foot adjustment |
| `friend-character/player/meadow_scene.cpp`, `meadow_terrain.cpp`, `meadow_vegetation.cpp` | Scene passes, rolling terrain, obstacle placement and streamed/instanced plants |
| `friend-character/player/meadow_sculpture.cpp`, `meadow_avatar_ray.hpp` | Mirror geometry, scene probes and acceleration data for traced rays |
| `friend-character/player/meadow_bloom.hpp` | HDR bright-pass and separable blur |
| `friend-character/player/shaders/` | Vertex and fragment shaders for the terrain, plants, character and post-processing |
| `friend-character/player/assets/` | Scene meshes, botanical atlases, maps, mountain sky and asset source notices |
| `friend-character/Character.glb` | Runtime skinned character, embedded painted texture, Walk and Run clips |
| `friend-character/source/`, `friend-character/scripts/` | Base mesh and texture, BVH motion data and Blender scripts |
| `friend-character/Character - Performance.blend` | Editable rig and Blender performance preview |
| `friend-character/player/vendor/lab4-source.tar.gz` | Bundled course libraries, corresponding headers and shader compilation code |

### Lab ancestry and credits

The executable extends the course Lab 4 C++ character renderer (`lab4_character.cpp`), its GLFW loop and GLSL shader compiler. The original course pattern for reading glTF channels, composing local/global transforms and blending joint matrices was adapted for this character. Additions include sparse morph data, a texture-buffer palette, distance-driven gait blending, terrain contact, streamed foreground objects and effect-comparison views. The course’s GLAD and GLFW provide OpenGL entry points and window/input support. GLM supplies vector/matrix types; TinyGLTF and stb load the glTF data and images. The scene-rendering algorithms and shaders are part of the submitted source.

I used the mesh, UVs and colour texture in [Character.blend](friend-character/source/Character.blend) as the starting point for the character. The mesh and material names reference Tripo. The file does not specify a model version.

I adapted the walk and jog from Carnegie Mellon University Graphics Lab recordings 35_04 and 35_18, converted to BVH by Bruce Hahne (NSF EIA-0196217). I used Blender's BVH reader and referred to three.js r180 SkeletonUtils for the joint transforms. I used the opening of the Lost Ark Artist trailer as a reference for the shoulder swing and wrist timing. [CMU subject 35](https://mocap.cs.cmu.edu/search.php?subjectnumber=35) · [BVH source and credits](https://github.com/una-dinosauria/cmu-mocap/tree/09a07f54f3bbb58797325f009282d0b2048a2871) · [Blender reader](https://github.com/blender/blender/blob/v4.5.0/scripts/addons_core/io_anim_bvh/import_bvh.py) · [SkeletonUtils](https://github.com/mrdoob/three.js/blob/r180/examples/jsm/utils/SkeletonUtils.js) · [Motion reference](https://www.youtube.com/watch?v=wl0q0xi10Ng)

Poly Haven scans and sky photographs, the Mediterranean Conifer Kit and adapted lavender photographs by Wilson, Poulson, Packer, Carlson and Buch contribute to the landscape. The botanical geometry was simplified offline with meshoptimizer. The asset manifests identify individual creators, licenses, modifications and sources. [Terrain and sky credits](friend-character/player/assets/terrain/SOURCES.md) · [Botanical credits](friend-character/player/assets/vegetation/SOURCES.md)

## Development history

The submitted ZIP includes a local Git repository on the `submission` branch. Its commits are also available on GitHub under `main`. The ZIP includes all files needed to build and run the project. To restore the earlier preview stills and movies from the local history, run the last command below with Git 2.25 or newer.

```sh
git log --oneline --reverse
git fsck --full
git sparse-checkout disable
```

The `artist_bust_v1.blend`, `atelier/`, `notes/` and `scripts/` directories preserve earlier modeling work. The separate Plum Atelier exploration credits its VRoid base model in [its asset notice](atelier/CREDITS.txt). A Korean guide covers the Blender editing workflow. [Character authoring guide](friend-character/사용%20안내.md)
