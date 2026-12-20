"""Renders for the assembly manual (Blender, Cycles). Run from the repository root:

    docker run --rm -v "$PWD":/w -w /w blender-local \\
        blender -b variants/original/kit.blend -P manual/render_manual.py -- [group ...] [quick] [s=N]

The variant is the folder of the opened kit.blend (variants/original, light or light_detail).

Groups: hero views exploded open steps types parts plates calib (all of them when none is given),
for the hollow variants also hollow (undersides of hollow parts next to the original ones,
the test bricks), and for light_detail also detail (close-ups of the facade; render them for
variants/original as well, the manual sets them side by side). `parts` renders every part
on its own with its facade turned to the camera.
`quick` renders with few samples, `s=N` limits the steps group to step N.
Output: manual/img/<variant>/*.png (transparent background with a shadow). A full run takes ~35 min on CPU.
"""
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import manual_data as MD  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(bpy.data.filepath))      # variants/<variant>
IMG = os.path.join(HERE, "img", os.path.basename(ROOT))
os.makedirs(IMG, exist_ok=True)
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
VAR = os.path.basename(ROOT)
WANT = set(ARGS) or {"hero", "views", "exploded", "open", "steps", "types", "parts", "plates", "calib"} | (
    {"hollow"} if VAR in ("light", "light_detail") else set()) | (
    {"detail"} if VAR == "light_detail" else set())
QUICK = "quick" in WANT

sc = bpy.context.scene
PARTS = {o.name: o for o in bpy.data.objects if o.type == "MESH"}
ALL = sorted(PARTS)
BASE_LOC = {n: o.location.copy() for n, o in PARTS.items()}


# ---------------------------------------------------------------- materials
def mat(name, rgb, rough=0.55, spec=0.35, sss=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    if sss:
        b.inputs["Subsurface Weight"].default_value = sss
        b.inputs["Subsurface Radius"].default_value = (1.0, 0.8, 0.6)
        b.inputs["Subsurface Scale"].default_value = 0.6
    m.diffuse_color = (*rgb, 1)
    return m


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


M_FIL = mat("x_filament", srgb("#F2ECE0"), 0.5, 0.4, sss=0.08)
M_ACC = mat("x_accent", srgb("#D0603F"), 0.45, 0.45, sss=0.05)
M_SAGE = mat("x_sage", srgb("#8FAE95"), 0.5, 0.4)
COLOR = {   # coloured "architectural" variant, keyed by the kit's material names
    "Roof_tile": mat("c_roof_tile", srgb("#9A4632"), 0.65),
    "Glass": mat("c_glass", srgb("#3B4A52"), 0.15, 0.6),
    "Plaster": mat("c_plaster", srgb("#EFE4CC"), 0.75),
    "Chimney": mat("c_chimney", srgb("#B5654A"), 0.7),
    "Sheet_metal": mat("c_sheet_metal", srgb("#56636A"), 0.35, 0.6),
    "Frames": mat("c_frames", srgb("#FAF7F0"), 0.5),
    "Cornices": mat("c_cornices", srgb("#F7F2E8"), 0.6),
    "Plinth_mortar": mat("c_mortar", srgb("#9C9890"), 0.85),
    "Stone_1": mat("c_stone1", srgb("#B9B2A4"), 0.85),
    "Stone_2": mat("c_stone2", srgb("#A39C8E"), 0.85),
    "Stone_3": mat("c_stone3", srgb("#C9C2B3"), 0.85),
}
LAYER_TINT = [srgb(h) for h in ("#9C8F80", "#C2A98A", "#D9B98F", "#E3C9A1", "#D0603F", "#8FAE95", "#7E9BA6",
                                "#5E7380", "#4A5A63")]


def orig_name(slot):
    n = slot.material.name if slot.material else ""
    return n.split(".")[0]


ORIG = {n: [orig_name(s) for s in o.material_slots] for n, o in PARTS.items()}


def paint(fn):
    """fn(name, origmat) -> material"""
    for n, o in PARTS.items():
        for i, s in enumerate(o.material_slots):
            s.link = "OBJECT"
            s.material = fn(n, ORIG[n][i])


def show(ids):
    ids = set(ids)
    for n, o in PARTS.items():
        o.hide_render = n not in ids


def reset_loc():
    for n, o in PARTS.items():
        o.location = BASE_LOC[n]
    bpy.context.view_layer.update()


# ---------------------------------------------------------------- scene
def setup():
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24 if QUICK else 128
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    sc.cycles.max_bounces = 6
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = 0.25
    except Exception:
        pass
    # world: soft warm light
    w = bpy.data.worlds.new("w_manual")
    sc.world = w
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*srgb("#F3EEE6"), 1)
    bg.inputs[1].default_value = 0.5
    # shadow-catcher ground
    bpy.ops.mesh.primitive_plane_add(size=6000, location=(110, 80, 0))
    g = bpy.context.object
    g.name = "x_ground"
    g.is_shadow_catcher = True
    # lights
    def area(name, loc, energy, size, color):
        bpy.ops.object.light_add(type="AREA", location=loc)
        L = bpy.context.object
        L.name = name
        L.data.energy = energy
        L.data.size = size
        L.data.color = color
        d = Vector((110, 80, 60)) - L.location
        L.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        return L
    area("x_key", (-500, -420, 760), 4.2e6, 420, (1.0, 0.95, 0.88))
    area("x_fill", (700, 500, 300), 0.7e6, 600, (0.86, 0.92, 1.0))
    area("x_rim", (300, 900, 500), 0.6e6, 300, (1.0, 0.97, 0.92))
    # outlines (Freestyle)
    sc.render.use_freestyle = True
    sc.render.line_thickness_mode = "ABSOLUTE"
    sc.render.line_thickness = 1.0
    vl = sc.view_layers[0]
    vl.use_freestyle = True
    fs = vl.freestyle_settings
    fs.crease_angle = math.radians(140)
    ls = fs.linesets[0] if fs.linesets else fs.linesets.new("L")
    ls.select_by_visibility = True
    ls.select_silhouette = True
    ls.select_border = True
    ls.select_crease = True
    ls.select_contour = True
    ls.select_external_contour = True
    ls.select_by_collection = True          # parts only, not the ground (else a horizon line)
    ls.collection = bpy.data.collections["Parts"]
    if ls.linestyle is None:
        ls.linestyle = bpy.data.linestyles.new("x_ls")
    ls.linestyle.color = srgb("#2A2420")
    ls.linestyle.alpha = 0.55
    ls.linestyle.thickness = 1.1
    cd = bpy.data.cameras.new("x_cam")
    cam = bpy.data.objects.new("x_cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    cd.clip_start = 1
    cd.clip_end = 20000
    return cam


CAM = None


def fit(direction, ids, lens=70, margin=0.86, res=(2000, 1400), target=None, ortho=False, extra=None):
    """Camera in `direction` from the centre of the given parts, at a distance where they fit."""
    cam = CAM
    sc.render.resolution_x, sc.render.resolution_y = res
    pts = []
    for n in ids:
        o = PARTS[n]
        pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    if extra:
        pts += [Vector(p) for p in extra]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    c = target or (lo + hi) / 2
    d = Vector(direction).normalized()
    cam.data.type = "ORTHO" if ortho else "PERSP"
    cam.data.lens = lens
    cam.data.sensor_fit = "AUTO"
    cam.data.shift_x = cam.data.shift_y = 0
    asp = res[0] / res[1]

    def place(dist, scale=None):
        cam.location = c + d * dist
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        if ortho:
            cam.data.ortho_scale = scale
        bpy.context.view_layer.update()
        v = [world_to_camera_view(sc, cam, p) for p in pts]
        return (min(p.x for p in v), max(p.x for p in v), min(p.y for p in v), max(p.y for p in v))

    if ortho:
        dist = 3000
        s = 400.0
        for _ in range(30):
            x0, x1, y0, y1 = place(dist, s)
            ext = max(x1 - x0, (y1 - y0))
            s *= ext / margin
        x0, x1, y0, y1 = place(dist, s)
    else:
        lo_d, hi_d = 50.0, 20000.0
        for _ in range(50):
            mid = (lo_d + hi_d) / 2
            x0, x1, y0, y1 = place(mid)
            if max(x1 - x0, y1 - y0) > margin:
                lo_d = mid
            else:
                hi_d = mid
        x0, x1, y0, y1 = place(hi_d)
    # centre by lens shift
    cx, cy = (x0 + x1) / 2 - 0.5, (y0 + y1) / 2 - 0.5
    if asp >= 1:
        cam.data.shift_x, cam.data.shift_y = cx, cy / asp
    else:
        cam.data.shift_x, cam.data.shift_y = cx * asp, cy


def shoot(name, samples=None):
    if not QUICK:
        sc.cycles.samples = samples or 48
    sc.render.filepath = os.path.join(IMG, name + ".png")
    bpy.ops.render.render(write_still=True)
    print("RENDER", name)


def look(loc, target, lens=50, res=(1600, 1100)):
    cam = CAM
    sc.render.resolution_x, sc.render.resolution_y = res
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.shift_x = cam.data.shift_y = 0
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


# close-ups (mm): the street windows of the wing, the roofs, the plinth at the tower's SE corner
DETAIL_VIEWS = [("detail_street", (20, 420, 120), (90, 192, 70), 50),
                ("detail_roof", (330, 340, 330), (150, 110, 185), 50),
                ("detail_plinth", (370, -170, 95), (205, 15, 35), 45)]

SW = (-0.62, -1.0, 0.62)       # garden / south-west
NE = (0.75, 0.95, 0.62)        # street / north-east
NW = (-0.85, 0.9, 0.42)        # street / north-west
SE = (0.95, -0.8, 0.50)        # east / south-east

# ---------------------------------------------------------------- render
CAM = setup()
reset_loc()
HOUSE = [n for n in ALL]

if "hero" in WANT:
    show(ALL)
    paint(lambda n, m: COLOR.get(m, COLOR["Plaster"]))
    fit((-0.75, 1.0, 0.30), HOUSE, lens=55, margin=0.80, res=(2600, 1900))
    shoot("hero_color", 160)
    paint(lambda n, m: M_FIL)
    shoot("hero_filament", 160)

if "views" in WANT:
    show(ALL)
    paint(lambda n, m: COLOR.get(m, COLOR["Plaster"]))
    for nm, d in (("view_nw", NW), ("view_ne", NE), ("view_se", SE), ("view_sw", SW)):
        fit(d, HOUSE, lens=70, margin=0.84, res=(1600, 1300))
        shoot(nm)

if "detail" in WANT:
    # close-ups of the facade from fixed cameras (the same for every variant, so they compare)
    show(ALL)
    paint(lambda n, m: COLOR.get(m, COLOR["Plaster"]))
    for nm, loc, tgt, lens in DETAIL_VIEWS:
        look(loc, tgt, lens)
        shoot(nm, 96)

if "exploded" in WANT:
    show(ALL)
    steps = MD.steps(ALL)
    order = {}
    for k, s in enumerate(steps):
        for u in s["ids"]:
            order[u] = k
    tint = {}
    for k, s in enumerate(steps):
        for u in s["ids"]:
            tint[u] = mat(f"x_tint{k}", LAYER_TINT[min(k * len(LAYER_TINT) // len(steps), len(LAYER_TINT) - 1)], 0.5)
    for n, o in PARTS.items():
        o.location = BASE_LOC[n] + Vector((0, 0, order[n] * 34))
    bpy.context.view_layer.update()
    paint(lambda n, m: tint[n])
    fit((-0.8, -1.0, 0.55), HOUSE, lens=60, margin=0.92, res=(1700, 2300))
    shoot("exploded")
    reset_loc()

if "open" in WANT:
    show(ALL)
    PARTS["S-02"].location = BASE_LOC["S-02"] + Vector((70, 40, 150))
    PARTS["S-01"].location = BASE_LOC["S-01"] + Vector((-150, -40, 90))
    bpy.context.view_layer.update()
    paint(lambda n, m: M_ACC if n.startswith("S-") else M_FIL)
    fit((-0.55, -1.0, 0.75), HOUSE, lens=60, margin=0.9, res=(2200, 1600))
    shoot("open_roofs")
    reset_loc()

if "steps" in WANT:
    steps = MD.steps(ALL)
    done = []
    only = [a for a in ARGS if a.startswith("s=")]
    for k, s in enumerate(steps, 1):
        new = s["ids"]
        vis = done + new
        if not only or f"s={k}" in only:
            show(vis)
            nn = set(new)
            paint(lambda n, m: M_ACC if n in nn else M_FIL)
            foot = [(x, y, 0) for x in (-2, 226) for y in (-33, 199)]
            for vn, d in (("a", SW), ("b", NE)):
                fit(d, vis, lens=70, margin=0.86, res=(1800, 1350), extra=foot)
                shoot(f"step_{k:02d}_{vn}")
        done = vis

if "types" in WANT:
    import json
    data = json.load(open(os.path.join(ROOT, "catalog", "types.json"), encoding="utf-8"))
    paint(lambda n, m: M_FIL)
    for g in data:
        rep = g["rep"]
        show([rep])
        o = PARTS[rep]
        # part on the ground, oriented as in the assembly
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        zmin = min(p.z for p in bb)
        o.location = BASE_LOC[rep] - Vector((0, 0, zmin))
        bpy.context.view_layer.update()
        paint(lambda n, m: M_ACC if n == rep else M_FIL)
        big = rep.startswith("S-")
        # uniform scale: small parts share the same ortho frame
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        cen = sum(bb, Vector()) / 8
        if big:
            fit((-0.8, -1.0, 0.8), [rep], ortho=True, margin=0.9, res=(900, 700))
        else:
            r = 60
            fit((-0.8, -1.0, 0.8), [rep], ortho=True, margin=0.9, res=(900, 700),
                extra=[cen + Vector((sx * r, sy * r, sz * 25)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
        shoot(f"type_{g['type']}")
        o.location = BASE_LOC[rep]

def outside_sides(n):
    """Which of the part's sides (+x, -x, +y, -y) face out of the house.

    Footprint of every part at the height of this one (bounding boxes on a 2 mm grid), filled
    from the edge of the grid: a side faces out when most points just beyond it are outside."""
    G = 2.0

    def box(o):
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        return [min(p[i] for p in bb) for i in range(3)], [max(p[i] for p in bb) for i in range(3)]
    lo, hi = box(PARTS[n])
    zm = (lo[2] + hi[2]) / 2
    boxes = []
    for m, o in PARTS.items():
        if m.startswith(("S-", "T-")) or m == "SCH":
            continue
        a, b = box(o)
        if a[2] < zm < b[2]:
            boxes.append((a, b))
    X0 = min(a[0] for a, _ in boxes) - 10
    Y0 = min(a[1] for a, _ in boxes) - 10
    nx = int((max(b[0] for _, b in boxes) + 10 - X0) / G) + 1
    ny = int((max(b[1] for _, b in boxes) + 10 - Y0) / G) + 1
    occ = [[False] * ny for _ in range(nx)]
    for a, b in boxes:
        for i in range(max(int((a[0] - X0) / G), 0), min(int((b[0] - X0) / G) + 1, nx)):
            for j in range(max(int((a[1] - Y0) / G), 0), min(int((b[1] - Y0) / G) + 1, ny)):
                occ[i][j] = True
    out = [[False] * ny for _ in range(nx)]
    stack = [(i, j) for i in range(nx) for j in (0, ny - 1)] + [(i, j) for i in (0, nx - 1) for j in range(ny)]
    while stack:
        i, j = stack.pop()
        if 0 <= i < nx and 0 <= j < ny and not out[i][j] and not occ[i][j]:
            out[i][j] = True
            stack += [(i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)]

    def is_out(x, y):
        i, j = int((x - X0) / G), int((y - Y0) / G)
        return not (0 <= i < nx and 0 <= j < ny) or out[i][j]
    sides = []
    for d, (ax, s) in {(1, 0): (0, 1), (-1, 0): (0, -1), (0, 1): (1, 1), (0, -1): (1, -1)}.items():
        o = 1 - ax
        edge = (hi if s > 0 else lo)[ax] + s * 3 * G
        pts = []
        for t in (0.15, 0.3, 0.5, 0.7, 0.85):
            u = lo[o] + t * (hi[o] - lo[o])
            pts.append(is_out(edge, u) if ax == 0 else is_out(u, edge))
        if sum(pts) >= 3:
            sides.append(Vector((d[0], d[1], 0)))
    return sides


if "parts" in WANT:
    # every part on its own, turned (quarter turns about Z) so that its facade faces the camera
    PDIR = Vector((-0.8, -1.0, 0.8))
    paint(lambda n, m: M_ACC)
    reset_loc()
    flat = Vector((PDIR.x, PDIR.y, 0)).normalized()
    for n in ALL:
        o = PARTS[n]
        m0 = o.matrix_world.copy()
        q = 0
        if not n.startswith(("S-", "T-")) and n != "SCH":
            sides = outside_sides(n)
            if sides:
                score = lambda k: sum((Matrix.Rotation(k * math.pi / 2, 3, "Z") @ v).dot(flat) for v in sides)
                q = max(range(4), key=score)
        bb = [m0 @ Vector(c) for c in o.bound_box]
        cx = sum(p.x for p in bb) / 8
        cy = sum(p.y for p in bb) / 8
        zmin = min(p.z for p in bb)
        o.matrix_world = (Matrix.Translation((cx, cy, 0)) @ Matrix.Rotation(q * math.pi / 2, 4, "Z")
                          @ Matrix.Translation((-cx, -cy, -zmin)) @ m0)
        show([n])
        bpy.context.view_layer.update()
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        h = max(p.z for p in bb)
        if n.startswith("S-"):
            fit(PDIR, [n], ortho=True, margin=0.94, res=(640, 600))
        else:
            # each part fills its picture, but small parts get at least a 2 x 2 stud frame
            r = 24
            fit(PDIR, [n], ortho=True, margin=0.94, res=(640, 600),
                extra=[Vector((cx + sx * r, cy + sy * r, z)) for sx in (-1, 1) for sy in (-1, 1)
                       for z in (0, max(h, 26))])
        print("PARTDIR", n, q)
        shoot(f"part_{n}", samples=32)
        o.matrix_world = m0
    reset_loc()

if WANT & {"plates", "calib", "hollow"}:
    for o in PARTS.values():
        o.hide_render = True

    def stl_scene(paths, name, direction, res, offs=None, margin=0.88, flip=False, lens=60):
        """flip: upside down on the ground, to show the underside."""
        objs = []
        for i, p in enumerate(paths):
            bpy.ops.wm.stl_import(filepath=p)
            ob = bpy.context.selected_objects[0]
            for c in list(ob.users_collection):
                c.objects.unlink(ob)
            bpy.data.collections["Parts"].objects.link(ob)
            ob.data.materials.clear()
            ob.data.materials.append(M_FIL)
            if flip:
                ob.data.transform(Matrix.Rotation(math.pi, 4, "X"))
                ob.data.transform(Matrix.Translation((0, 0, -min(v.co.z for v in ob.data.vertices))))
            if offs:
                ob.location = offs[i]
            objs.append(ob)
        bpy.context.view_layer.update()
        PARTS.update({ob.name: ob for ob in objs})
        fit(direction, [ob.name for ob in objs], lens=lens, margin=margin, res=res)
        shoot(name)
        for ob in objs:
            PARTS.pop(ob.name)
            bpy.data.objects.remove(ob)

    if "plates" in WANT:
        pdir = os.path.join(ROOT, "plates_dense")
        # print bed
        bpy.ops.mesh.primitive_plane_add(size=1, location=(120, 120, -0.3))
        bed = bpy.context.object
        bed.scale = (246, 246, 1)
        bed.data.materials.append(mat("x_bed", srgb("#2E3438"), 0.35, 0.5))
        for k in range(1, 5):
            stl_scene([os.path.join(pdir, f"plate_{k:02d}.stl")], f"plate_{k}", (-0.55, -1.0, 1.25), (1400, 1100),
                      margin=0.95)
        bpy.data.objects.remove(bed)
    if "calib" in WANT:
        kdir = os.path.join(ROOT, "calibration")
        fs = sorted(f for f in os.listdir(kdir) if f.endswith(".stl"))
        stl_scene([os.path.join(kdir, f) for f in fs], "calib", (-0.5, -1.0, 0.8), (1400, 800),
                  offs=[(i * 62, 0, 0) for i in range(len(fs))])
    if "hollow" in WANT:
        # the same parts of the full and of the light kit, upside down: original left, light right
        orig = os.path.join(os.path.dirname(ROOT), "original", "stl")
        for part, name, dx in (("1-01", "hollow_brick", 90), ("S-02", "hollow_roof", 125)):
            stl_scene([os.path.join(orig, part + ".stl"), os.path.join(ROOT, "stl", part + ".stl")],
                      name, (-0.35, -1.0, 1.1), (1600, 900), offs=[(0, 0, 0), (dx, 0, 0)], flip=True,
                      margin=0.92)
        tdir = os.path.join(ROOT, "test_bricks")
        if not os.path.isdir(tdir):         # light_detail: the same test bricks as light
            tdir = os.path.join(os.path.dirname(ROOT), "light", "test_bricks")
        stl_scene([os.path.join(tdir, "test_bricks_plate.stl")], "test_bricks", (-0.5, -1.0, 0.9),
                  (1400, 900), margin=0.92)
