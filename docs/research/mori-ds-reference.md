# Mori-TM DS project: reuse review

Reference repository: https://github.com/Mori-TM/The-Legend-of-Zelda-Ocarina-of-Time-Nintendo-DS
Reviewed revision: `0f4528d33479903f4616bf5d00e128145e5f9f88`

## Decision

Do not transplant the reference renderer, model loader, collision code, or texture allocator into this port. The current port already has a more directly compatible F3DEX2-to-DS backend and uses the original OoT room and collision formats. The reference is useful as a design comparison and as a source of future ideas, but copying its engine wholesale would replace working OoT-specific code with a simpler custom scene format.

## What the reference contains

- ARM9/libnds 3D rendering, using the DS geometry engine.
- A preconverted Kokiri Forest scene: separate binary meshes, PCX textures, and a custom collision mesh.
- Generated Link model data and a model-animation path.
- Camera/player movement, basic collision, and Maxmod audio.
- A PCX texture path and a custom texture/VRAM management implementation.

The project does not implement a general N64 display-list converter: `source/64ToDS.h` is empty, and the scene meshes are already converted into custom binary files. Its scene pipeline therefore does not replace this port's F3DEX2 decoder or room extraction tools.

## Cross-reference to this port

| Reference project | Current port | Decision |
|---|---|---|
| `Renderer.h`, `glTexImage.h` | `source/gfx/ge_draw.c`, `ge_draw.h` | Keep our renderer. It already translates F3DEX2 state, handles OoT RGBA16/CI4/CI8 texture data, bakes palette lookups to DS-compatible direct colour, and caches texture uploads. |
| Custom texture allocator | `GeTexSlot` cache in `ge_draw.h` and `ensureTex()` in `ge_draw.c` | Do not import. Our 64-slot LRU cache pins textures used by queued geometry, drains the geometry engine before safe reuse, and records cache/VRAM failures. |
| `Collision.h` | `source/oot/oot_col.c` plus vendored `z_bgcheck.c` / `sys_math3d.c` | Keep the OoT collision implementation. It reads the original scene collision header and calls the game's floor and line/polygon queries. |
| `Camera.h`, `Player.h` | `source/oot/oot_play.c`, `oot_col.c`, and `source/nds/input.c` | Keep the existing game-facing movement and collision path. The current port already maps DS controls to the OoT input structures. |
| `Md2Loader.h`, generated Link model headers | Future OoT object/skeleton work | Do not adopt MD2 as the game model format. OoT uses its own skeleton, limb, animation, and display-list data. Revisit only for general lessons about frame interpolation and updating dynamic vertices. |
| `PCXLoader.h` | F3DEX2 texture decode in `source/gfx/ge_draw.c` | Not needed for original OoT textures. The existing path handles the formats and palette state emitted by OoT display lists. |
| `Audio.h`, Maxmod setup | No equivalent gameplay audio subsystem yet | Potential future reference only. Add audio as a separate subsystem when the project is ready to load and stream the game's audio assets; do not add the reference project's WAV/PCX assets. |

## Concrete techniques worth retaining

1. **Treat texture VRAM as a bounded cache.** Never overwrite a texture while queued geometry may still sample it. The current `geGpuDrain()`, frame pinning, and LRU eviction implement this principle already.
2. **Separate asset conversion from runtime rendering.** The reference's preconverted meshes demonstrate why a predictable runtime format is useful. Our exporter can eventually emit a compact, validated representation, while retaining the original display-list path as the correctness reference.
3. **Validate all asset lengths and indices.** The reference loaders are useful examples, but their input validation is not strong enough to copy directly. New asset readers in this project should check headers, offsets, dimensions, palette lengths, and index ranges before accessing memory.
4. **Keep audio independent from rendering.** Maxmod is a possible DS audio backend, but it should not be coupled to the geometry engine.

## Licensing and assets

The reference repository declares Apache-2.0 for its project code. This review does not copy its implementation or assets. Its license does not grant rights to Nintendo game content. Continue to keep ROMs and extracted proprietary assets out of this repository, consistent with the project's existing README.

## Next useful comparison

When implementing OoT object/skeleton rendering, compare the reference's dynamic model update path with the original OoT limb and animation structures. Do not convert the game's assets to MD2 just to match the reference project.
