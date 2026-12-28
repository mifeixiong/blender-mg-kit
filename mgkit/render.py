"""mgkit.render — headless still rendering for previews and verification."""
from __future__ import annotations

import os

import bpy

ENGINE_MAP = {
    "eevee": "BLENDER_EEVEE",
    "cycles": "CYCLES",
    "workbench": "BLENDER_WORKBENCH",
}


def _setup_glare(scene, strength=0.55, threshold=1.0, size=0.55, quality="High"):
    """Blender 4.2+ removed EEVEE bloom; add a compositor Glare (Bloom) instead."""
    group = bpy.data.node_groups.get("MG_Compositor")
    if group is None:
        group = bpy.data.node_groups.new("MG_Compositor", "CompositorNodeTree")
        group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = group.nodes.new("CompositorNodeRLayers")
        glare = group.nodes.new("CompositorNodeGlare")
        out = group.nodes.new("NodeGroupOutput")
        rl.location = (-400, 0)
        glare.location = (-100, 0)
        out.location = (220, 0)
        group.links.new(rl.outputs["Image"], glare.inputs["Image"])
        group.links.new(glare.outputs["Image"], out.inputs[0])
    glare = next((n for n in group.nodes if n.bl_idname == "CompositorNodeGlare"), None)
    if glare is not None:
        for key, value in (("Type", "Bloom"), ("Quality", quality), ("Threshold", threshold),
                           ("Strength", strength), ("Size", size), ("Saturation", 1.0)):
            sock = glare.inputs.get(key)
            if sock is not None:
                try:
                    sock.default_value = value
                except Exception:
                    pass
    scene.compositing_node_group = group
    try:
        scene.render.use_compositing = True
    except Exception:
        pass


def configure(scene, engine="eevee", samples=32, resolution=(1280, 720), glare=True,
              view_transform="AgX", transparent=False):
    """Apply render settings to the scene."""
    scene.render.engine = ENGINE_MAP.get(engine, engine)
    scene.render.resolution_x = int(resolution[0])
    scene.render.resolution_y = int(resolution[1])
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.film_transparent = bool(transparent)
    if engine == "cycles":
        scene.cycles.samples = int(samples)
        scene.cycles.device = "CPU"
        try:
            scene.cycles.use_denoising = True
        except Exception:
            pass
    elif engine == "eevee":
        scene.eevee.taa_render_samples = int(samples)
    try:
        scene.view_settings.view_transform = view_transform
    except Exception:
        pass
    if glare:
        _setup_glare(scene)


def output_path(path, frame, multi):
    path = os.path.abspath(path)
    if "{frame}" in path:
        return path.replace("{frame}", f"{frame:04d}")
    if not multi:
        return path
    stem, ext = os.path.splitext(path)
    return f"{stem}_{frame:04d}{ext}"


def render_frames(scene, path, frames, engine="eevee", samples=32, resolution=(1280, 720),
                  glare=True, view_transform="AgX", transparent=False):
    """Render the given frame numbers to PNG; returns the list of written paths."""
    configure(scene, engine=engine, samples=samples, resolution=resolution, glare=glare,
              view_transform=view_transform, transparent=transparent)
    frames = [int(f) for f in frames]
    multi = len(frames) > 1
    written = []
    for frame in frames:
        scene.frame_set(frame)
        out = output_path(path, frame, multi)
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        written.append(out)
    return written