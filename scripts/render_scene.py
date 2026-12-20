"""Headless Blender whitebox renderer for ComfyUI-BlenderWhitebox.

Usage:
  blender -b -noaudio --factory-startup --python render_scene.py -- \
      --scene scene.json --out out.png --mode clay|depth \
      --width 768 --height 432 --samples 8 \
      --cam 0,0,1 --target 0,0,0 --lens 35 --roll 0 \
      --depth-near 1.0 --depth-far 15.0
"""
import argparse, json, math, sys
from pathlib import Path
import bpy
from mathutils import Vector, Quaternion


def parse_floats(text):
    parts = [p.strip() for p in text.split(',')]
    if len(parts) != 3:
        raise ValueError(f'expected x,y,z, got: {text}')
    return [float(p) for p in parts]


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument('--scene', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--mode', choices=['clay', 'depth'], default='clay')
    ap.add_argument('--width', type=int, default=768)
    ap.add_argument('--height', type=int, default=432)
    ap.add_argument('--samples', type=int, default=8)
    ap.add_argument('--cam', default='0,0,1')
    ap.add_argument('--target', default='0,0,0')
    ap.add_argument('--lens', type=float, default=35.0)
    ap.add_argument('--roll', type=float, default=0.0)
    ap.add_argument('--depth-near', type=float, default=1.0)
    ap.add_argument('--depth-far', type=float, default=15.0)
    args = ap.parse_args(argv)

    spec = json.loads(Path(args.scene).read_text(encoding='utf-8'))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    world_cfg = spec.get('world', {})
    world = bpy.data.worlds.new('World')
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes['Background']
    bg.inputs['Color'].default_value = (0, 0, 0, 1)
    bg.inputs['Strength'].default_value = float(world_cfg.get('strength', 0.0))

    gray_mats = {}

    def mat_for(gray):
        key = round(float(gray), 4)
        if key not in gray_mats:
            m = bpy.data.materials.new(f'gray_{key}')
            m.use_nodes = True
            b = m.node_tree.nodes.get('Principled BSDF')
            b.inputs['Base Color'].default_value = (key, key, key, 1)
            b.inputs['Roughness'].default_value = 0.85
            gray_mats[key] = m
        return gray_mats[key]

    def apply_transform(obj, item):
        rot = item.get('rotation_deg')
        if rot:
            obj.rotation_euler = [math.radians(v) for v in rot]

    for item in spec.get('objects', []):
        kind = item['type']
        loc = item.get('location', [0, 0, 0])
        gray = item.get('gray', 0.75)
        if kind == 'box':
            bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
            obj = bpy.context.object
            obj.scale = item.get('scale', [1, 1, 1])
        elif kind == 'cylinder':
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=int(item.get('vertices', 24)),
                radius=float(item.get('radius', 0.2)),
                depth=float(item.get('depth', 1.0)),
                location=loc,
            )
            obj = bpy.context.object
        elif kind == 'cone':
            bpy.ops.mesh.primitive_cone_add(
                vertices=int(item.get('vertices', 24)),
                radius1=float(item.get('radius1', 0.3)),
                radius2=float(item.get('radius2', 0.2)),
                depth=float(item.get('depth', 1.0)),
                location=loc,
            )
            obj = bpy.context.object
        elif kind == 'sphere':
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=int(item.get('segments', 20)),
                ring_count=int(item.get('ring_count', 12)),
                radius=float(item.get('radius', 0.2)),
                location=loc,
            )
            obj = bpy.context.object
            obj.scale = item.get('scale', [1, 1, 1])
        else:
            raise ValueError(f'Unsupported object type: {kind}')
        obj.name = item.get('name', kind)
        apply_transform(obj, item)
        obj.data.materials.append(mat_for(gray))

    for item in spec.get('lights', []):
        kind = item.get('type', 'AREA').upper()
        ld = bpy.data.lights.new(item.get('name', 'light'), kind)
        ld.energy = float(item.get('energy', 100.0))
        if kind == 'AREA':
            ld.size = float(item.get('size', 3.0))
        lo = bpy.data.objects.new(item.get('name', 'light'), ld)
        scene.collection.objects.link(lo)
        lo.location = item.get('location', [0, 0, 3])
        rot = item.get('rotation_deg', [0, 0, 0])
        lo.rotation_euler = [math.radians(v) for v in rot]

    # camera
    cam_data = bpy.data.cameras.new('Camera')
    cam = bpy.data.objects.new('Camera', cam_data)
    scene.collection.objects.link(cam)
    cam_loc = Vector(parse_floats(args.cam))
    target = Vector(parse_floats(args.target))
    cam.location = cam_loc
    base_q = (target - cam_loc).to_track_quat('-Z', 'Y')
    cam.rotation_mode = 'QUATERNION'
    cam.rotation_quaternion = base_q @ Quaternion((0, 0, 1), math.radians(args.roll))
    cam_data.lens = args.lens
    cam_data.sensor_fit = 'HORIZONTAL'
    scene.camera = cam

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = args.samples
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'Standard'
    scene.view_settings.look = 'None'
    scene.render.filepath = args.out

    if args.mode == 'depth':
        scene.render.image_settings.color_mode = 'BW'
        dm = bpy.data.materials.new('depth_override')
        dm.use_nodes = True
        nt = dm.node_tree
        nt.nodes.clear()
        outn = nt.nodes.new('ShaderNodeOutputMaterial')
        em = nt.nodes.new('ShaderNodeEmission')
        camdata = nt.nodes.new('ShaderNodeCameraData')
        mr = nt.nodes.new('ShaderNodeMapRange')
        mr.clamp = True
        mr.inputs['From Min'].default_value = args.depth_near
        mr.inputs['From Max'].default_value = args.depth_far
        mr.inputs['To Min'].default_value = 1.0
        mr.inputs['To Max'].default_value = 0.0
        nt.links.new(camdata.outputs['View Z Depth'], mr.inputs['Value'])
        nt.links.new(mr.outputs['Result'], em.inputs['Color'])
        nt.links.new(em.outputs['Emission'], outn.inputs['Surface'])
        bpy.context.view_layer.material_override = dm
        scene.cycles.samples = min(args.samples, 4)
    else:
        scene.render.image_settings.color_mode = 'RGB'

    bpy.ops.render.render(write_still=True)
    print('RENDER_DONE', args.out)


if __name__ == '__main__':
    main()
