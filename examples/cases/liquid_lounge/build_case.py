import os, sys
CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *

sc = reset_scene()
g = geo()

# ---------------- materials (blender-modeling material presets)
build_material("M_Liquid_Floor", "metal_paint", base_color=[0.012, 0.016, 0.026, 1.0], metallic=0.9, roughness=0.13, bump=0.01)
build_material("M_Liquid_Body", "metal_paint", base_color=[0.022, 0.034, 0.058, 1.0], metallic=0.95, roughness=0.16, bump=0.02)
build_material("M_Liquid_CoreCyan", "emission", color=[0.10, 0.68, 1.0, 1.0], strength=9.0, mix=1.0)
build_material("M_Liquid_CoreWarm", "emission", color=[1.0, 0.52, 0.20, 1.0], strength=9.0, mix=1.0)

# ---------------- floor (open stage plane: excluded from the closed-mesh audit)
floor = add_plane("GEO_Liquid_Floor", (-16, 16), (-16, 16), 0.0, "M_Liquid_Floor")

# ---------------- dark monoliths with emissive light slots
specs = [
    ("GEO_Liquid_Mono_L1", -3.5, 1.0, 0.64, 0.64, 2.6, "M_Liquid_CoreCyan"),
    ("GEO_Liquid_Mono_L2", -4.2, -0.9, 0.52, 0.52, 1.8, "M_Liquid_CoreWarm"),
    ("GEO_Liquid_Mono_R1", 3.3, 0.9, 0.62, 0.62, 3.0, "M_Liquid_CoreCyan"),
    ("GEO_Liquid_Mono_R2", 4.1, -0.7, 0.54, 0.54, 2.0, "M_Liquid_CoreWarm"),
    ("GEO_Liquid_Mono_B1", 0.5, 3.8, 0.74, 0.74, 3.5, "M_Liquid_CoreCyan"),
]
modeled = []
for name, x, y, w, d, h, core_mat in specs:
    g("box", {"name": name, "xr": (x - w / 2, x + w / 2), "yr": (y - d / 2, y + d / 2), "zr": (0.0, h),
              "coll": "COL_Liquid", "bevel_mm": 35.0, "seg": 3, "smooth_angle": 40.0})
    apply_material("M_Liquid_Body", [name])
    modeled.append(name)
    # vertical light slot on the front face (slightly proud so it reads as an inlay)
    strip = name + "_Slot"
    g("box", {"name": strip, "xr": (x - 0.032, x + 0.032), "yr": (y - d / 2 - 0.014, y - d / 2 + 0.008),
              "zr": (0.22, h - 0.30), "coll": "COL_Liquid", "bevel_mm": 6.0, "seg": 2, "smooth_angle": 40.0})
    apply_material(core_mat, [strip])
    modeled.append(strip)

# ---------------- lights
add_world((0.004, 0.006, 0.013), 0.30)
add_area("L_Liquid_Key", (5.2, -6.5, 6.2), (0.0, 0.0, 1.8), power=1500, size=5.0, color=(0.82, 0.90, 1.0))
add_area("L_Liquid_Rim", (-5.8, 4.8, 5.4), (0.0, 0.0, 2.0), power=1800, size=4.0, color=(0.55, 0.38, 1.0))
add_area("L_Liquid_Fill", (-4.0, -5.5, 2.6), (0.0, 0.0, 1.2), power=450, size=5.0, color=(0.40, 0.72, 1.0))

# ---------------- mgkit treatment
ops = run_mgkit([
    {"op": "liquid_flow", "params": {"count": 5, "length": 7.4, "thickness": 0.066, "color": "#0d74c8", "speed": 0.7,
                                      "turbulence": 0.45, "material": "emissive", "spread": 2.9, "seed": 3}},
    {"op": "particle_field", "params": {"count": 460, "emitter": "sphere", "spread": 4.8, "size": 0.018,
                                         "colors": ["#38e0ff", "#b58cff", "#ffffff"], "emission": 2.0, "turbulence": 0.55,
                                         "gravity": 0.2, "swirl": 0.8, "seed": 4}},
    {"op": "camera_move", "params": {"move": "orbit_left", "origin": "default", "target": [0.0, 0.0, 1.7],
                                      "distance": 10.4, "height": 1.9, "azimuth": 22.0, "angle": 24.0,
                                      "duration": 3.2, "ease": "in_out", "lens": 50.0}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.035, "rotation": 0.25, "seed": 2}},
    {"op": "dof", "params": {"focus_distance": 10.4, "fstop": 2.8, "blades": 7}},
], {"seed": 11, "fps": 30, "frames": [1, 150], "resolution": [1280, 720]})

audit_receipt = audit_objects(modeled)
print("AUDIT", audit_receipt.get("verdict"), audit_receipt.get("state"))
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), [16, 55, 96])
finish(CASE_DIR, "liquid_lounge", ops, modeled, audit_receipt, renders,
       notes="Dark monoliths with emissive light slots + reflective floor modeled via blender-modeling geo/material presets (open stage plane excluded from closed-mesh audit); mgkit liquid_flow ribbons, particle dust, orbit camera, handheld shake and DOF.",
       extra={"title": "液态光廊 / Liquid Lounge"})
print("ALL_OK")
