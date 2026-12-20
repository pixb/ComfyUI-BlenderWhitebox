#!/usr/bin/env python3
"""Minimal ComfyUI API smoke test for BlenderWhiteboxRender (stdlib only)."""
import argparse, json, os, time, urllib.request, urllib.parse, uuid
from pathlib import Path

def post_json(url, data):
    req = urllib.request.Request(url, data=json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default=os.environ.get('COMFYUI_URL', 'http://127.0.0.1:8188'))
    ap.add_argument('--scene', default='corridor')
    ap.add_argument('--mode', default='clay')
    ap.add_argument('--out', default='smoke.png')
    args = ap.parse_args()
    server = args.server.rstrip('/')
    prompt = {
        '1': {'class_type': 'BlenderWhiteboxRender', 'inputs': {
            'scene': args.scene, 'cam_x': -0.28, 'cam_y': -1.55, 'cam_z': 0.10,
            'target_x': 0.35, 'target_y': 5.0, 'target_z': 2.55, 'lens': 20.0, 'roll': 0.0,
            'mode': args.mode, 'width': 768, 'height': 432, 'samples': 8,
            'depth_near': 1.6, 'depth_far': 13.0}},
        '2': {'class_type': 'SaveImage', 'inputs': {'images': ['1', 0], 'filename_prefix': 'BlenderWhitebox'}},
    }
    t0 = time.time()
    res = post_json(f'{server}/prompt', {'prompt': prompt, 'client_id': uuid.uuid4().hex})
    if 'prompt_id' not in res:
        raise SystemExit(f'submit failed: {res}')
    pid = res['prompt_id']
    while True:
        with urllib.request.urlopen(f'{server}/history/{pid}', timeout=30) as r:
            hist = json.loads(r.read())
        item = hist.get(pid)
        if item:
            if item.get('status', {}).get('status_str') == 'error':
                raise SystemExit(f'execution failed: {item["status"]}')
            imgs = item.get('outputs', {}).get('2', {}).get('images', [])
            if not imgs:
                raise SystemExit(f'no output image: {item}')
            info = imgs[0]
            qs = urllib.parse.urlencode({'filename': info['filename'], 'subfolder': info.get('subfolder', ''), 'type': info.get('type', 'output')})
            with urllib.request.urlopen(f'{server}/view?{qs}', timeout=60) as r:
                Path(args.out).write_bytes(r.read())
            print(json.dumps({'wall_s': round(time.time() - t0, 2), 'output': args.out, 'filename': info['filename']}))
            return
        time.sleep(1)

if __name__ == '__main__':
    main()
