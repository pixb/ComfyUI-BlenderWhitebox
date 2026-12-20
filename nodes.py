"""ComfyUI custom node: render parametric whitebox scenes with headless Blender."""
import hashlib
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import numpy as np
import torch
from PIL import Image

try:
    import folder_paths
except Exception:  # allow importing outside ComfyUI for tests
    folder_paths = None

NODE_DIR = Path(__file__).resolve().parent
RENDER_SCRIPT = NODE_DIR / 'scripts' / 'render_scene.py'
SCENES_DIR = NODE_DIR / 'scenes'


def _scene_list():
    if not SCENES_DIR.is_dir():
        return ['corridor']
    names = sorted(p.stem for p in SCENES_DIR.glob('*.json'))
    return names or ['corridor']


def _find_blender():
    env = os.environ.get('BLENDER_BIN', '').strip()
    if env:
        return env
    for cand in ('blender', '/usr/bin/blender', '/usr/local/bin/blender'):
        p = shutil.which(cand) if os.sep not in cand else cand
        if p and Path(p).exists():
            return p
    return 'blender'


class BlenderWhiteboxRender:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            'required': {
                'scene': (_scene_list(), {'default': 'corridor'}),
                'cam_x': ('FLOAT', {'default': -0.28, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'cam_y': ('FLOAT', {'default': -1.55, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'cam_z': ('FLOAT', {'default': 0.10, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'target_x': ('FLOAT', {'default': 0.35, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'target_y': ('FLOAT', {'default': 5.0, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'target_z': ('FLOAT', {'default': 2.55, 'min': -1000.0, 'max': 1000.0, 'step': 0.01}),
                'lens': ('FLOAT', {'default': 20.0, 'min': 1.0, 'max': 400.0, 'step': 0.5}),
                'roll': ('FLOAT', {'default': 0.0, 'min': -180.0, 'max': 180.0, 'step': 0.5}),
                'mode': (['clay', 'depth'], {'default': 'clay'}),
                'width': ('INT', {'default': 768, 'min': 64, 'max': 2048, 'step': 8}),
                'height': ('INT', {'default': 432, 'min': 64, 'max': 2048, 'step': 8}),
                'samples': ('INT', {'default': 8, 'min': 1, 'max': 64, 'step': 1}),
                'depth_near': ('FLOAT', {'default': 1.6, 'min': 0.001, 'max': 1000.0, 'step': 0.01}),
                'depth_far': ('FLOAT', {'default': 13.0, 'min': 0.001, 'max': 1000.0, 'step': 0.01}),
            }
        }

    RETURN_TYPES = ('IMAGE', 'STRING')
    RETURN_NAMES = ('image', 'preview_path')
    FUNCTION = 'render'
    CATEGORY = '3D/Blender'
    DESCRIPTION = 'Render a parametric whitebox scene (clay or depth) with headless Blender; Blender path via BLENDER_BIN env or PATH.'

    @classmethod
    def VALIDATE_INPUTS(cls, scene, width, height, samples, depth_near, depth_far, **kwargs):
        if scene not in _scene_list():
            return f'Unknown scene: {scene}'
        if depth_far <= depth_near:
            return 'depth_far must be greater than depth_near'
        if width % 8 or height % 8:
            return 'width and height must be multiples of 8'
        return True

    def render(self, scene, cam_x, cam_y, cam_z, target_x, target_y, target_z, lens, roll,
               mode, width, height, samples, depth_near, depth_far):
        scene_path = SCENES_DIR / f'{scene}.json'
        if not scene_path.is_file():
            raise ValueError(f'Scene not found: {scene}')
        blender = _find_blender()
        cache_root = None
        if folder_paths is not None:
            cache_root = Path(folder_paths.get_temp_directory()) / 'blender_whitebox'
        else:
            cache_root = Path(os.environ.get('TMPDIR', '/tmp')) / 'blender_whitebox'
        cache_root.mkdir(parents=True, exist_ok=True)
        key_data = {
            'scene': scene,
            'cam': [round(v, 6) for v in (cam_x, cam_y, cam_z, target_x, target_y, target_z, lens, roll)],
            'mode': mode, 'width': width, 'height': height, 'samples': samples,
            'depth': [round(depth_near, 6), round(depth_far, 6)],
            'scene_mtime': scene_path.stat().st_mtime,
            'script_mtime': RENDER_SCRIPT.stat().st_mtime,
        }
        digest = hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()[:16]
        out_path = cache_root / f'{scene}_{digest}.png'
        if not out_path.is_file():
            tmp_out = cache_root / f'tmp_{uuid.uuid4().hex}.png'
            cmd = [
                blender, '-b', '-noaudio', '--factory-startup', '--python', str(RENDER_SCRIPT), '--',
                '--scene', str(scene_path), '--out', str(tmp_out), '--mode', mode,
                '--width', str(int(width)), '--height', str(int(height)), '--samples', str(int(samples)),
                '--cam', f'{cam_x},{cam_y},{cam_z}', '--target', f'{target_x},{target_y},{target_z}',
                '--lens', str(lens), '--roll', str(roll),
                '--depth-near', str(depth_near), '--depth-far', str(depth_far),
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except FileNotFoundError as e:
                raise RuntimeError(f'Blender executable not found: {blender}. Set BLENDER_BIN.') from e
            except subprocess.TimeoutExpired as e:
                raise RuntimeError('Blender render timed out (120s)') from e
            if proc.returncode != 0 or not tmp_out.is_file():
                tail = (proc.stderr or proc.stdout or '')[-1500:]
                tmp_out.unlink(missing_ok=True)
                raise RuntimeError(f'Blender render failed (rc={proc.returncode}): {tail}')
            tmp_out.replace(out_path)
        with Image.open(out_path) as im:
            rgb = im.convert('RGB')
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
        image = torch.from_numpy(arr.copy())[None, ...]
        return (image, str(out_path))
