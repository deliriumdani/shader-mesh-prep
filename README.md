# Shader Mesh Prep

![Glowing blocks breaking into lines and shards in Assassin's Creed Valhalla](docs/cover.jpg)

*My work on Assassin's Creed Valhalla, the game I programmed the original tool for. This image
wasn't made with the add-on.*

A Blender add-on that prepares game meshes for layered shader effects.

Effects like glowing triangles, broken glass or a line around every edge need information that a
normal mesh doesn't have. Shader Mesh Prep adds it: it turns each mesh into three layers with
their own materials, and paints vertex colours that a shader can read.

## Where it comes from

I programmed the original tool in MAXScript, for 3ds Max. It prepared the pieces of the Animus
Anomalies in Assassin's Creed Valhalla, so that the shader effects would work on them. **This is
the Blender version, in Python.**

![A character hanging from a floating block in an Animus Anomaly](docs/animus-anomalies.jpg)

*An Animus Anomaly in the game. Also my work on Valhalla, not output of the add-on.*

- [Animus Anomalies on ArtStation](https://www.artstation.com/artwork/18BZbo)
- [Spiral Kit](https://github.com/deliriumdani/spiral-kit), the Blender version of another
  MAXScript tool I programmed for the same work. It generates pieces, and this one prepares them.

The Blender version is new code, rewritten from scratch with AI help. The add-on contains no
Ubisoft code or assets, and it isn't affiliated with Ubisoft.

## What you get

The three layers are the same surface, divided into pieces in three ways:

| Layer | One piece is | Example material |
| --- | --- | --- |
| Base | a triangle | Lines that pulse, each triangle in its own time |
| Shards | a Voronoi cell | Broken glass, just above the base |
| Shell | a side of the mesh | A bright line around each side, on the outside |

The vertex colours mean the same thing on every layer:

| Channel | Value | Use it to |
| --- | --- | --- |
| Red | Random, the same all over a piece | Give each piece its own timing or tint |
| Green | 0 on the piece's outline, 1 at its middle | Draw lines, or shrink pieces |
| Blue | 0 at the mesh's corners, 1 away from them | Fade the effect near corners |

The example materials read only these three channels. To see the raw colours, set the viewport to
Solid and choose Attribute as the colour.

## Install

Needs Blender 5.1 or newer.

1. Zip the contents of the `shader_mesh_prep` folder, with `blender_manifest.toml` at the top level.
2. In Blender, open Edit > Preferences > Get Extensions, and choose Install from Disk in the
   menu at the top right.
3. Select one or more meshes, press `N` in the 3D view, open the Shader Mesh Prep tab and press
   Prepare Selected.

The original mesh isn't changed, only hidden, also in renders. To try other values, change them
and press the button again. Export Selected writes FBX or glTF, one file per mesh.

## How the code is organised

| File | Job |
| --- | --- |
| `core/settings.py` | The settings and the rules that make them valid |
| `core/surface.py` | Reads the mesh, finds its sides and corners |
| `core/layers.py` | Divides the surface into triangles, sides or shards |
| `core/channels.py` | Works out the vertex colours |
| `core/build.py` | Joins the layers into one mesh |
| `scene.py` | Reads and writes Blender objects |
| `materials.py` | The example materials |
| `export.py`, `ui.py` | Files, panel and buttons |

`core` doesn't import Blender, so it can be tested on its own.

Four decisions worth knowing:

- **One rule paints every layer.** A layer is a list of pieces, and green depends only on the
  outline of each piece. Adding a layer means writing one function that groups faces.
- **Corners carry their data with them.** Position, normal, UV and push direction are one row of
  numbers, so cutting an edge is one interpolation and nothing gets lost.
- **Shards start from points on the surface**, not inside the volume. No cell is wasted, and it
  also works on open meshes.
- **Extra vertices go only where they're needed.** Vertex colours are blended between vertices,
  so a face with its whole outline at 0 needs one in the middle. Other faces stay as they were.

## Tests

```
pip install bpy==5.1.2 numpy pytest
pytest
```

They check that every layer is closed and faces outwards, that cutting never loses surface, that
each shard is closest to its own seed, and that the colours survive an export to FBX and glTF.

## Limits

- Not tried inside a game engine yet. Vertex colours are masks, so import them without any colour
  conversion.
- The result is much heavier than the original: a 2 m cube becomes about 2,000 triangles with the
  default sizes. Bigger triangles and shards bring that down.
- Green goes from 0 to 1 on every piece, so lines are thicker on bigger pieces. For an even width,
  a shader can divide it by its screen-space derivative.
- Blue is stored on vertices, so on the shell, which has few of them, it is only approximate.
- Only the active UV map is kept, and the original materials are replaced.
- There are at most 300 shards per mesh.

## License

The code is GPL-3.0-or-later, see [LICENSE](LICENSE). That doesn't include the images, which are
© Ubisoft Entertainment.
