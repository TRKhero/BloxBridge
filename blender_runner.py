"""Runs inside Blender: build the model from the AI's script, export FBX, render a preview."""
import json, sys
import bpy
from mathutils import Vector

script, fbx, png = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
exec(compile(open(script, encoding="utf-8").read(), "model_script", "exec"), {"__name__": "__model__"})

if bpy.context.object and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
scene = bpy.context.scene
meshes = [o for o in scene.objects if o.type == "MESH" and o.data.polygons]
if not meshes:
    raise SystemExit("BLOXERROR the script made no mesh")
depsgraph = bpy.context.evaluated_depsgraph_get()
total = 0
for obj in meshes:
    mesh = obj.evaluated_get(depsgraph).to_mesh()
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    total += count
    if count > 20000:
        raise SystemExit(f"BLOXERROR {obj.name} has {count} triangles. Roblox allows 20,000 per mesh")

bpy.ops.object.select_all(action="DESELECT")
for obj in meshes:
    obj.hide_set(False)
    obj.select_set(True)
# the settings Roblox recommends for Blender
bpy.ops.export_scene.fbx(filepath=fbx, use_selection=True, object_types={"MESH"}, apply_scale_options="FBX_SCALE_UNITS",
                         path_mode="COPY", embed_textures=True, add_leaf_bones=False, bake_anim=False)


def srgb(value):
    return round(255 * (value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055))


def colour(material):
    if not material:
        return (200, 200, 200)
    node = material.node_tree.nodes.get("Principled BSDF") if material.node_tree else None
    base = node.inputs["Base Color"].default_value if node else material.diffuse_color
    return tuple(min(255, max(0, srgb(base[i]))) for i in range(3))


# the same model as plain points and triangles, for building inside the game (1 unit = 1 stud)
palette, parts = [], []
for obj in meshes:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    mesh.calc_loop_triangles()
    world = obj.matrix_world
    flipped = world.determinant() < 0
    points = [world @ v.co for v in mesh.vertices]
    points = [(-p.x, p.z, p.y) for p in points]  # Blender is Z up and faces -Y; Roblox is Y up and faces -Z
    centre = [(min(p[i] for p in points) + max(p[i] for p in points)) / 2 for i in range(3)]
    triangles = []
    for tri in mesh.loop_triangles:
        slot = tri.material_index
        shade = colour(obj.material_slots[slot].material if slot < len(obj.material_slots) else None)
        if shade not in palette:
            palette.append(shade)
        a, b, c = (i + 1 for i in tri.vertices)
        triangles.append([a, c, b, palette.index(shade) + 1] if flipped else [a, b, c, palette.index(shade) + 1])
    parts.append({"name": "".join(ch for ch in obj.name if ch.isalnum() or ch in " _-") or "Part",
                  "centre": [round(x, 3) for x in centre],
                  "verts": [[round(p[i] - centre[i], 3) for i in range(3)] for p in points], "tris": triangles})
with open(fbx[:-4] + ".json", "w", encoding="utf-8") as out:
    json.dump({"colours": palette, "parts": parts}, out)

try:  # the preview is a bonus: the model is already saved
    bpy.context.view_layer.update()
    corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    centre = sum(corners, Vector()) / len(corners)
    radius = max((c - centre).length for c in corners) or 1
    camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    away = Vector((1, -1.3, 0.8)).normalized()
    camera.location = centre + away * radius * 3.4
    camera.rotation_euler = (-away).to_track_quat("-Z", "Y").to_euler()
    camera.data.clip_end = radius * 20
    scene.collection.objects.link(camera)
    scene.camera = camera
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3
    sun.rotation_euler = (0.7, 0.3, 0.5)
    scene.collection.objects.link(sun)
    scene.world = bpy.data.worlds.new("w")
    scene.world.use_nodes = True
    back = scene.world.node_tree.nodes["Background"]
    back.inputs[0].default_value = (0.22, 0.2, 0.3, 1)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.render.resolution_x, scene.render.resolution_y = 480, 360
    scene.render.filepath = png
    bpy.ops.render.render(write_still=True)
except Exception as error:
    print("preview failed:", error)
print("BLOXRESULT " + json.dumps({"parts": len(meshes), "triangles": total}))
