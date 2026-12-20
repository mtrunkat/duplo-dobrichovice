"""Catalogue of part types: how many bricks and other parts of each kind, with a picture.

Bricks are grouped by their stud layout (read from stl/; rotation does not matter, a mirror
shape is a different type). Other parts (windows, doors, roofs…) by kind and size.

    python3 kit/catalog.py variants/original         # 1) groups -> variants/original/catalog/types.json
    docker run --rm -v "$PWD":/w -w /w blender-local \\
        blender -b -P kit/catalog.py -- variants/original    # 2) type pictures (Blender)
    python3 kit/catalog.py variants/original         # 3) again: composes catalog.png and catalog.md

Steps 1 and 3 need numpy and Pillow (pip install numpy pillow).
"""
import csv
import json
import math
import os
import sys

try:
    import bpy  # noqa: F401
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False

# ---------------------------------------------------------------- shapes
def stud_cells(path, read_stl):
    import numpy as np
    t = read_stl(path).reshape(-1, 3)
    top = t[t[:, 2] > t[:, 2].max() - 0.05][:, :2]
    cl = []
    for p in top:
        for c in cl:
            if math.hypot(*(c[0] / c[1] - p)) < 8:
                c[0] += p
                c[1] += 1
                break
        else:
            cl.append([p.copy(), 1])
    cs = np.array([c[0] / c[1] for c in cl])
    g = np.round((cs - cs.min(0)) / 16).astype(int)
    return [(int(x), int(y)) for x, y in g]


def canon(cells):
    """Normalised shape: the smallest of the 4 rotations (no mirroring), portrait."""
    best = None
    c = list(cells)
    for _ in range(4):
        c = [(y, -x) for x, y in c]
        mx = min(x for x, _ in c)
        my = min(y for _, y in c)
        n = sorted((x - mx, y - my) for x, y in c)
        w = max(x for x, _ in n) + 1
        h = max(y for _, y in n) + 1
        key = (w > h, w, tuple(n))   # prefer portrait, narrow
        if best is None or key < best[0]:
            best = (key, n)
    return best[1]


def ascii_shape(cells):
    w = max(x for x, _ in cells) + 1
    h = max(y for _, y in cells) + 1
    s = set(map(tuple, cells))
    return "|".join("".join("o" if (x, y) in s else "." for x in range(w)) for y in range(h))


def mirror(cells):
    return canon([(-x, y) for x, y in cells])


def shape_info(cells, n_by_shape):
    """Shape class of a brick: (shape, length, variant). shape is one of straight, L, U,
    thick_middle, cranked; variant is "A"/"B" for a pair of mirror shapes, else None."""
    a = ascii_shape(cells)
    rows = a.split("|")
    w = len(rows[0])
    h = len(rows)
    if all(r == "o" for r in rows):
        return "straight", len(cells), None
    # L: one arm along the full length, the other at the end
    full_col = all(r[0] == "o" for r in rows)
    if w == 2 and full_col and sum(r.count("o") for r in rows) == h + 1 and (rows[0] == "oo" or rows[-1] == "oo"):
        shape = "L"
    elif w == 2 and rows[0] == "oo" and rows[-1] == "oo" and full_col:
        shape = "U"
    elif full_col and any(r == "oo" for r in rows[1:-1]) and rows[0] != "oo" and rows[-1] != "oo":
        shape = "thick_middle"
    else:
        shape = "cranked"
    variant = None
    m = mirror(cells)
    if tuple(map(tuple, m)) != tuple(map(tuple, cells)) and tuple(map(tuple, m)) in n_by_shape:
        # pair of mirror shapes: A = the one with more pieces
        mine, other = n_by_shape[tuple(map(tuple, cells))], n_by_shape[tuple(map(tuple, m))]
        variant = "A" if (mine, ascii_shape(cells)) >= (other, ascii_shape(m)) else "B"
    return shape, h, variant


def shape_name(shape, length, variant):
    name = {
        "straight": f"Straight brick 1×{length}",
        "L": f"L-brick ({length} + 1)",
        "U": f"U-brick ({length} studs long)",
        "thick_middle": "Brick with a thickened middle",
        "cranked": "Cranked brick (offset corner)",
    }[shape]
    if variant == "A":
        name += ", variant A"
    elif variant == "B":
        name += ", variant B (mirror of A)"
    return name


OTHER = [
    # (key, name, parts, description)
    ("window_1", "Window, 1 stud", ["O-04"], "Narrow window, 2 layers tall. Printed flat, face up."),
    ("window_2", "Window, 2 studs", ["O-01", "O-06", "O-08", "O-11", "O-02", "O-07", "O-09", "O-10"],
     "Window spanning 2 layers, sits on 2 studs. Ground floor: O-01, O-06, O-08, O-11; "
     "upper floor: O-02, O-07, O-09, O-10 (frame details differ). Printed flat, face up."),
    ("window_3", "Window, 3 studs", ["O-03", "O-05"], "Wide ground-floor window spanning 2 layers. Printed flat, face up."),
    ("porch_door", "Porch door", ["D-01"], "4 layers tall, stands on the ground (layer 0). Printed flat, face up."),
    ("bay_windows", "Bay windows", ["A-01"], "1×4 part with slanted sides, 2 layers tall, layer 2. Printed as it stands."),
    ("stairs", "Stairs", ["SCH"], "Steps in front of the porch, layer 0. Printed as they stand."),
    ("porch_canopy", "Porch canopy", ["T-01"], "Above the porch, goes on after layer 3. Printed as it lies."),
    ("bay_canopy", "Bay canopy", ["T-02"], "Above the bay, goes on after layer 3. Printed as it lies."),
    ("wing_roof", "Wing roof", ["S-01"], "Goes on after layer 4, before the tower's upper floor. Removable. Printed as it lies."),
    ("tower_roof", "Tower roof", ["S-02"], "Goes on last. Removable. Printed as it lies."),
]
PREFER_LAYER = ["1", "3", "2", "5", "6", "4", "0"]


def groups(root):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from nest_plates import read_stl
    rows = {r["part"]: r for r in csv.DictReader(open(os.path.join(root, "parts.csv"), encoding="utf-8"))}
    by_shape = {}
    for uid, r in rows.items():
        if r["kind"] != "brick":
            continue
        cells = stud_cells(os.path.join(root, r["file"]), read_stl)
        assert len(cells) == int(r["studs_top"]), uid
        by_shape.setdefault(tuple(map(tuple, canon(cells))), []).append(uid)
    n_by = {k: len(v) for k, v in by_shape.items()}
    out = []
    for cells, ids in sorted(by_shape.items(), key=lambda kv: (len(kv[0]), -len(kv[1]), ascii_shape(kv[0]))):
        ids.sort()
        rep = sorted(ids, key=lambda u: (PREFER_LAYER.index(rows[u]["layer"]), u))[0]
        rc = stud_cells(os.path.join(root, rows[rep]["file"]), read_stl)   # x right, y back
        rot = max(y for _, y in rc) > max(x for x, _ in rc)       # long side horizontal
        if rot:                                                    # rotate +90° about Z
            rc = [(-y, x) for x, y in rc]
            mx = min(x for x, _ in rc)
            rc = [(x - mx, y) for x, y in rc]
        w = max(x for x, _ in cells) + 1
        h = max(y for _, y in cells) + 1
        layers = {}
        for u in ids:
            layers.setdefault(rows[u]["layer"], []).append(u)
        shape, length, variant = shape_info(list(cells), n_by)
        out.append(dict(kind="brick", name=shape_name(shape, length, variant),
                        shape=shape, length=length, variant=variant, ids=ids, rep=rep,
                        cells=[list(c) for c in rc], rot90=rot, studs=len(cells), grid=[min(w, h), max(w, h)],
                        layers={k: layers[k] for k in sorted(layers)},
                        size=f"{min(w, h) * 16 - 0.2:.1f} × {max(w, h) * 16 - 0.2:.1f} × 19.2 mm (+ 4.5 mm studs)"))
    for key, name, ids, desc in OTHER:
        r = rows[ids[0]]
        out.append(dict(kind="other", key=key, name=name, ids=ids, rep=ids[0], desc=desc,
                        size=r["print_size_mm"].replace(" x ", " × ") + " mm (in print orientation)",
                        holes=int(r["sockets_bottom"])))
    for i in range(len(out) - 1):          # mirror pair: variant A before B
        if out[i].get("variant") == "B" and out[i + 1].get("variant") == "A":
            out[i], out[i + 1] = out[i + 1], out[i]
    for k, g in enumerate(out, 1):
        g["type"] = f"{k:02d}"
    return out


# ---------------------------------------------------------------- Blender: pictures
def render(root):
    import bpy
    from mathutils import Vector
    kdir = os.path.join(root, "catalog")
    data = json.load(open(os.path.join(kdir, "types.json"), encoding="utf-8"))
    os.makedirs(os.path.join(kdir, "types"), exist_ok=True)
    for g in data:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        bpy.ops.wm.stl_import(filepath=os.path.join(root, "stl", g["rep"] + ".stl"))
        ob = bpy.context.selected_objects[0]
        mat = bpy.data.materials.new("m")
        mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.85, 0.55, 0.25, 1)
        ob.data.materials.append(mat)
        if g.get("rot90"):
            ob.rotation_euler = (0, 0, math.pi / 2)
            bpy.context.view_layer.update()
        vs = [ob.matrix_world @ v.co for v in ob.data.vertices]
        lo = Vector([min(v[i] for v in vs) for i in range(3)])
        hi = Vector([max(v[i] for v in vs) for i in range(3)])
        c = (lo + hi) / 2
        big = g["rep"].startswith("S-")
        # ground under the part (shadow)
        bpy.ops.mesh.primitive_plane_add(size=2000, location=(c.x, c.y, -0.01))
        sc.render.film_transparent = True
        bpy.context.object.is_shadow_catcher = True
        w = bpy.data.worlds.new("w")
        sc.world = w
        w.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
        w.node_tree.nodes["Background"].inputs[1].default_value = 0.7
        bpy.ops.object.light_add(type="SUN", location=(0, 0, 300))
        s = bpy.context.object
        s.data.energy = 3.0
        s.rotation_euler = (math.radians(40), math.radians(10), math.radians(-30))
        sc.render.engine = "CYCLES"
        sc.cycles.samples = 32
        sc.cycles.use_denoising = False
        sc.render.resolution_x, sc.render.resolution_y = 640, 480
        cd = bpy.data.cameras.new("c")
        cam = bpy.data.objects.new("c", cd)
        sc.collection.objects.link(cam)
        sc.camera = cam
        cd.type = "ORTHO"
        cd.ortho_scale = 290 if big else 118          # same scale for all small parts
        d = Vector((1.0, -1.25, 1.1)).normalized()
        cam.location = c + d * 500
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = os.path.join(kdir, "types", f"type_{g['type']}.png")
        bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------- composing the catalogue
def compose(root, data):
    from PIL import Image, ImageDraw, ImageFont
    kdir = os.path.join(root, "catalog")
    fdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "font")
    F = lambda s, b=False: ImageFont.truetype(os.path.join(fdir, "DejaVuSans-Bold.ttf" if b else "DejaVuSans.ttf"), s)
    CW, CH = 1180, 430
    cols = 2
    ORANGE, INK, GREY = (214, 120, 40), (30, 30, 35), (110, 110, 118)

    def wrap(d, text, font, width):
        lines, cur = [], ""
        for word in text.split(" "):
            t = (cur + " " + word).strip()
            if d.textlength(t, font=font) <= width:
                cur = t
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
        return lines

    def card(g):
        im = Image.new("RGB", (CW, CH), "white")
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((2, 2, CW - 3, CH - 3), 18, outline=(205, 205, 210), width=3)
        pic = Image.open(os.path.join(kdir, "types", f"type_{g['type']}.png")).convert("RGBA")
        pic.thumbnail((440, 330))
        bg = Image.new("RGB", (450, CH - 30), (246, 244, 240))
        bg.paste(pic, ((450 - pic.width) // 2, (CH - 30 - pic.height) // 2), pic)
        im.paste(bg, (15, 15))
        x = 485
        d.text((x, 20), f"type {g['type']}", font=F(22), fill=GREY)
        cnt = f"× {len(g['ids'])}"
        d.text((CW - 25 - d.textlength(cnt, font=F(60, True)), 14), cnt, font=F(60, True), fill=ORANGE)
        y = 48
        for line in wrap(d, g["name"], F(32, True), CW - x - 170):
            d.text((x, y), line, font=F(32, True), fill=INK)
            y += 40
        y += 6
        if g["kind"] == "brick":
            # stud diagram: top view in the same orientation as the picture (y back = up)
            cells = g["cells"]
            wt = max(c[0] for c in cells) + 1
            ht = max(c[1] for c in cells) + 1
            s = 34
            ox, oy = x, y + 4
            for cx, cy in cells:
                bx, by = ox + cx * s, oy + (ht - 1 - cy) * s
                d.rectangle((bx, by, bx + s - 1, by + s - 1), fill=(240, 200, 160), outline=(170, 100, 40), width=2)
                r = s * 0.29
                d.ellipse((bx + s / 2 - r, by + s / 2 - r, bx + s / 2 + r, by + s / 2 + r),
                          outline=(170, 100, 40), width=2)
            tx = ox + wt * s + 22
            d.text((tx, oy), f"{g['studs']} studs",
                   font=F(24, True), fill=INK)
            d.text((tx, oy + 32), f"grid {g['grid'][0]} × {g['grid'][1]}", font=F(22), fill=GREY)
            y = max(oy + ht * s, oy + 64) + 18
            info = [f"Size: {g['size']}", "Print: as it stands, no supports."]
            info.append("Parts by layer: " + "  ·  ".join(f"{k}: {', '.join(v)}" for k, v in g["layers"].items()))
            if len(g["layers"]) > 1:
                info.append("Sides differ by layer (stones, cornices, lettering); pictured: " + g["rep"] + ".")
        else:
            info = [g["desc"], f"Size: {g['size']}", "Parts: " + ", ".join(g["ids"])]
        for para in info:
            for line in wrap(d, para, F(21), CW - x - 25):
                if y > CH - 30:
                    raise SystemExit(f"text does not fit the card of type {g['type']}")
                d.text((x, y), line, font=F(21), fill=INK)
                y += 27
            y += 5
        return im

    bricks = [g for g in data if g["kind"] == "brick"]
    others = [g for g in data if g["kind"] != "brick"]
    nb = sum(len(g["ids"]) for g in bricks)
    no = sum(len(g["ids"]) for g in others)
    W = cols * CW + (cols + 1) * 30
    sections = [(f"Bricks – {nb} pcs, {len(bricks)} shapes", bricks),
                (f"Windows, door, canopies, roofs and stairs – {no} pcs, {len(others)} types", others)]
    H = 250 + sum(90 + math.ceil(len(gs) / cols) * (CH + 30) for _, gs in sections)
    sheet = Image.new("RGB", (W, H), (252, 251, 249))
    d = ImageDraw.Draw(sheet)
    d.text((30, 30), "Vila Blaženka – kit part types", font=F(64, True), fill=INK)
    d.text((32, 120), f"{nb + no} parts in {len(data)} types: {nb} bricks in {len(bricks)} shapes "
                      f"and {no} other parts. The part number is engraved inside (on windows, on the top edge).",
           font=F(28), fill=GREY)
    d.text((32, 165), "Bricks with the same stud layout are one type; a mirror variant is a different part "
                      "(it cannot be replaced by rotating). Small parts are pictured at the same scale.",
           font=F(24), fill=GREY)
    y = 230
    for title, gs in sections:
        d.text((30, y), title, font=F(44, True), fill=ORANGE)
        y += 80
        for i, g in enumerate(gs):
            sheet.paste(card(g), (30 + (i % cols) * (CW + 30), y + (i // cols) * (CH + 30)))
        y += math.ceil(len(gs) / cols) * (CH + 30) + 10
    sheet.save(os.path.join(kdir, "catalog.png"), optimize=True)

    md = ["# Kit part types", "",
          f"**{nb + no} parts** in **{len(data)} types**: {nb} bricks in {len(bricks)} shapes "
          f"and {no} other parts. The whole overview as one image: `catalog.png`.", "",
          "| type | picture | name | count | parts |", "|---|---|---|---|---|"]
    for g in data:
        ids = ", ".join(g["ids"])
        md.append(f"| {g['type']} | ![](types/type_{g['type']}.png) | {g['name']} | {len(g['ids'])} | {ids} |")
    md.append("")
    md.append(f"| **total** | | | **{nb + no}** | |")
    with open(os.path.join(kdir, "catalog.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"catalogue: {len(data)} types, {nb + no} parts -> {kdir}/catalog.png")


def main():
    if IN_BLENDER:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        render(argv[0] if argv else os.path.join("variants", "original"))
        return
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join("variants", "original")
    kdir = os.path.join(root, "catalog")
    os.makedirs(kdir, exist_ok=True)
    data = groups(root)
    total = sum(len(g["ids"]) for g in data)
    n_files = len([f for f in os.listdir(os.path.join(root, "stl")) if f.endswith(".stl")])
    assert total == n_files, (total, n_files)
    with open(os.path.join(kdir, "types.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for g in data:
        print(f"  type {g['type']}: {len(g['ids']):2d}× {g['name']}")
    if all(os.path.exists(os.path.join(kdir, "types", f"type_{g['type']}.png")) for g in data):
        compose(root, data)
    else:
        print("type pictures missing: run step 2 (Blender), then this script again")


if __name__ == "__main__":
    main()
