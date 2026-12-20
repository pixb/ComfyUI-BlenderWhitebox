# ComfyUI-BlenderWhitebox

A tiny ComfyUI custom node that renders **parametric primitive whitebox scenes** with **headless Blender** (no GUI, no browser) and returns a clay or depth image ready for Qwen-Image / ControlNet workflows.

- No Python dependencies beyond ComfyUI's own PyTorch / Pillow / NumPy.
- Scenes are plain JSON: boxes, cylinders, cones, spheres + area lights + world settings.
- Blender runs as a subprocess: `blender -b -noaudio --factory-startup --python scripts/render_scene.py`.
- Works over the normal ComfyUI API (`POST /prompt`); only ComfyUI needs to be exposed on LAN — workstations do not need Blender.

## Requirements

- ComfyUI
- Blender installed on the ComfyUI host (tested with Blender 5.3.1; Python `bpy` API compatible with 4.4+)
- Set `BLENDER_BIN` if `blender` is not on `PATH`:
  ```bash
  export BLENDER_BIN=/usr/bin/blender
  ```

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/pixb/ComfyUI-BlenderWhitebox.git ComfyUI-BlenderWhitebox
# or symlink a local checkout:
# ln -s /path/to/ComfyUI-BlenderWhitebox ComfyUI-BlenderWhitebox
```

Restart ComfyUI. The node appears as **Blender Whitebox Render** under category `3D/Blender`.

## Node: `BlenderWhiteboxRender`

Inputs:

| Input | Default | Description |
| --- | --- | --- |
| `scene` | `corridor` | Scene name from `scenes/*.json` (`corridor`, `single_monk`) |
| `cam_x`, `cam_y`, `cam_z` | `-0.28`, `-1.55`, `0.10` | Camera position (Blender world, Z-up) |
| `target_x`, `target_y`, `target_z` | `0.35`, `5.0`, `2.55` | Look-at target |
| `lens` | `20` | Camera focal length in mm |
| `roll` | `0` | Camera roll around view axis in degrees |
| `mode` | `clay` | `clay` (gray shaded render) or `depth` (View-Z depth, near=white/far=black) |
| `width`, `height` | `768`, `432` | Output resolution (multiples of 8; max 2048) |
| `samples` | `8` | Cycles CPU samples (`depth` uses max 4) |
| `depth_near`, `depth_far` | `1.6`, `13.0` | Depth normalization range for `depth` mode |

Outputs:
- `image` (`IMAGE`): `[1, H, W, 3]` float tensor in 0–1, ready for `QwenImageDiffsynthControlnet.image`, `PreviewImage`, `SaveImage`, etc.
- `preview_path` (`STRING`): cached PNG path on the ComfyUI host (for debugging / reuse).

Rendering uses Cycles CPU, ~3–4 s for the example corridor at 768×432, and caches results by scene + camera + mode + resolution + mtime hash under ComfyUI's temp directory (`blender_whitebox/`).

### Example camera presets (corridor)

Defaults are the low-angle corridor (`cam=(-0.28,-1.55,0.10)`, `target=(0.35,5.0,2.55)`, `lens=20`, `roll=0`).

Other tested presets:
- High-side 45°: `cam=(1.35,-1.3,3.1)`, `target=(-0.45,2.8,0.75)`, `lens=24`, `roll=0`
- Dutch 20°: `cam=(-0.35,-2.1,0.28)`, `target=(0.55,5.8,2.0)`, `lens=22`, `roll=-20`

For `single_monk`: `cam=(0,-1.45,0.05)`, `target=(0,0,0.95)`, `lens=26`.

## Example API usage

```python
import json, time, uuid, urllib.request, urllib.parse

server = "http://127.0.0.1:8188"
prompt = {
    "1": {"class_type": "BlenderWhiteboxRender", "inputs": {
        "scene": "corridor",
        "cam_x": -0.28, "cam_y": -1.55, "cam_z": 0.10,
        "target_x": 0.35, "target_y": 5.0, "target_z": 2.55,
        "lens": 20.0, "roll": 0.0,
        "mode": "clay", "width": 768, "height": 432, "samples": 8,
        "depth_near": 1.6, "depth_far": 13.0,
    }},
    "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": "whitebox"}},
}
req = urllib.request.Request(server + "/prompt",
    data=json.dumps({"prompt": prompt, "client_id": uuid.uuid4().hex}).encode(),
    headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req).read().decode())
```

A dependency-free smoke test is included: `python3 tests/api_smoke.py --server http://127.0.0.1:8188 --scene corridor --mode clay --out smoke.png`.

## Using with ControlNet (example)

Connect `BlenderWhiteboxRender.image` directly into `QwenImageDiffsynthControlnet.image` (Qwen-Image-2.1 base / turbo + Fun ControlNet Union). Keep the original image as a reference input to `TextEncodeQwenImage21.images.image_1` (and optionally a character reference as `images.image_2`). When switching camera, change only the node's camera inputs — the whitebox/camera geometry is deterministic and cached.

An example UI workflow is included at `examples/BlenderWhitebox-ControlNet.json` (uses Qwen-Image-2.1 base/turbo + `qwen_image_2.1_fun_controlnet_union_int8_convrot.safetensors`; models are not included).

## Scene JSON format

```json
{
  "name": "my_scene",
  "world": {"strength": 0.0},
  "objects": [
    {"type": "box", "name": "floor", "location": [0, 9, -0.1], "scale": [4.8, 24, 0.2], "gray": 0.55},
    {"type": "cylinder", "name": "column", "location": [-2.05, 0, 2.75], "radius": 0.23, "depth": 3.8, "gray": 0.78, "vertices": 32},
    {"type": "cone", "name": "robe", "location": [0, 0, 0.7], "radius1": 0.30, "radius2": 0.25, "depth": 1.34, "gray": 0.68},
    {"type": "sphere", "name": "head", "location": [0, 0, 1.72], "radius": 0.135, "scale": [0.95, 1.0, 1.12], "gray": 0.75}
  ],
  "lights": [
    {"type": "AREA", "name": "key", "location": [1.5, 0.5, 4.2], "rotation_deg": [35, 0, 140], "energy": 55, "size": 4}
  ]
}
```

Supported object types: `box` (`scale`), `cylinder` (`radius`, `depth`, `vertices`), `cone` (`radius1`, `radius2`, `depth`), `sphere` (`radius`, `scale`, `segments`, `ring_count`). Optional `rotation_deg: [x, y, z]`. `gray` is 0–1.

Add a new scene by dropping `my_scene.json` into `scenes/` and restarting ComfyUI (or reloading custom nodes). The node only reads whitelisted JSON scene files from `scenes/`; it does not accept arbitrary Python paths or shell commands from API callers.

## Performance / notes

- Blender runs per request (cached afterwards); CPU Cycles avoids GPU VRAM usage and works headless.
- 768×432 / 8 samples corridor ≈ 3–4 s; depth ≈ 2–3 s.
- `BLENDER_BIN` may point to a portable Blender build; no system package required.
- Keep ComfyUI on a trusted LAN or behind authentication if exposing `/prompt`.
- Tested: Blender 5.3.1, ComfyUI 0.49.x; Python 3.10+.

## License

MIT — see `LICENSE`.
