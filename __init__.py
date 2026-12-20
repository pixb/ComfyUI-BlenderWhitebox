from .nodes import BlenderWhiteboxRender

NODE_CLASS_MAPPINGS = {
    'BlenderWhiteboxRender': BlenderWhiteboxRender,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    'BlenderWhiteboxRender': 'Blender Whitebox Render',
}
__all__ = ['NODE_CLASS_MAPPINGS', 'NODE_DISPLAY_NAME_MAPPINGS']
