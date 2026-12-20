"""Villa Blaženka as a LEGO Duplo compatible building kit.

Run (from the repository root):
    docker run --rm -v "$PWD":/w -w /w blender-local \
        blender -b -P kit/build_kit.py -- variants/original          # the full kit
    docker run --rm -v "$PWD":/w -w /w blender-local \
        blender -b -P kit/build_kit.py -- variants/light light       # the same kit, hollow parts
    docker run --rm -v "$PWD":/w -w /w blender-local \
        blender -b -P kit/build_kit.py -- variants/light_detail light_detail   # hollow, richer facade

The approach is described in docs/DESIGN.md. The model is rebuilt by house/build_house.py
with dimensions aligned to the Duplo grid, scaled to millimetres (1 m = 19.2 mm)
and split into bricks (1 layer high, 3–8 studs), window panels printed flat,
canopies and roofs. At the end an automatic printability and assembly check runs.
"""
import csv
import itertools
import math
import os
import sys
import time
from copy import copy

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "house"))
import build_house as bh  # noqa: E402

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(ARGS[0] if ARGS else os.path.join("variants", "original"))
VARIANT = ARGS[1] if len(ARGS) > 1 else "full"

# ---------------------------------------------------------------- Duplo specification (mm)
PITCH = 16.0          # stud pitch
BRICK = 19.2          # brick height
GAP = 0.1             # clearance on each side of a part
STUD_D = 9.4          # stud outer diameter
STUD_H = 4.5          # stud height
STUD_HOLE = 6.5       # hole inside the stud
SOCKET_W = 9.5        # width of the socket underneath (the stud is held between socket walls)
SOCKET_H = 5.0        # socket depth
PIN_D = 6.0           # pin between two studs inside the socket
ROUND_SOCKET_D = 9.6  # round holes (roofs, canopies, window panels)
MAX_LEN = 8           # longest brick (studs)
LABEL_SIZE = 6.5
LABEL_DEPTH = 0.5
EPS = 0.01            # offset of cuts from layer boundaries (model faces lie exactly on them)
BED = 250.0           # print bed (mm)
BRIDGE_MAX = 20.0     # longest bridge accepted in hollow parts (mm)

MM = BRICK            # mm per 1 m of reality (scale 1 : 52.08)
P = PITCH / MM        # 1 stud in model metres (0.833 m)

# ---------------------------------------------------------------- house on the grid
# grid cells (i = east, j = north), 1 cell = 1 stud
MASSES = {
    "tower": {(i, j) for i in range(7, 13) for j in range(0, 12)},
    "wing": {(i, j) for i in range(0, 7) for j in range(1, 12)} - {(0, j) for j in range(1, 5)},
    "porch": {(i, j) for i in (5, 6) for j in (-2, -1, 0)},
    "bay": {(13, j) for j in (2, 3, 4, 5)},
}
TOP = {"tower": 7, "wing": 5, "porch": 4, "bay": 4}   # top edge of the mass in layers
COURSES = 7
CAP_T = 0.4           # thickness of the porch and bay canopies (m) -> 7.7 mm

D = copy(bh.REAL)
D.TW_X = (7 * P, 13 * P)
D.TW_Y = (0.0, 12 * P + 0.05)        # the tower sticks out towards the street by only 1 mm
D.LW_X = (0.0, 7 * P)
D.LW_Y = (1 * P, 12 * P)
D.NOTCH = (1 * P, 5 * P)
D.PORCH_X = (5 * P, 7 * P)
D.PORCH_Y = (-2 * P, 1 * P)
D.BAY_Y = (2 * P, 6 * P)
D.BAY_D = 1 * P
D.BAY_DIAG = 0.5
D.LW_KNEE = 7.0
D.TW_EAVE = 7.0
D.GF = (2.15, 3.65)                  # ground floor windows entirely within layers 2–3, sill included
D.FF = (5.15, 6.6)                   # first floor windows entirely within layers 5–6
D.STAIRS_Y = (-1 * P, 0.0)
D.STAIR_STEP = 2 * P / 5
D.FRAME_BAR = 0.08                   # ≥ 1.5 mm
D.STONE = (0.5, 0.06, 0.06)          # stone joint and relief ~1.2 mm
D.TEXT_SIZE = 0.55
D.TEXT_DEPTH = 0.04
D.FINIAL_R = (0.12, 0.22)
D.LW_ROOF_N = 12 * P + 0.3           # full overhang so the stud holes do not break through the eave
D.SURROUND = 0.10
D.SILL_EXT = 0.08
D.HEAD_EXT = 0.08
D.THROUGH_DEPTH = 0.84               # just a bit more than the wall thickness (0.833 m)
D.CAP_T = CAP_T
D.CAP_Z0 = 0.0                       # the canopy is a separate part and sits directly on the wall
D.DORMER_OVH = (0.06, 0.06)          # dormer canopy overhang ~1.2 mm (prints without supports)
D.TW_DORMER_LIP = 0.06               # lip of the tower dormer canopies ~1.2 mm

G = lambda i: i * P                  # grid line coordinate in metres
# window and door panels: id, cells, layers [c0, c1), face (ctx key), windows (u, height, width, options)
PANELS = [
    ("O-01", [(9, 11), (10, 11)], 2, 4, "N_tw", [(G(10), "GF", 1.1, dict(head=True))]),
    ("O-02", [(9, 11), (10, 11)], 5, 7, "N_tw", [(G(10), "FF", 1.05, {})]),
    ("O-03", [(2, 11), (3, 11), (4, 11)], 2, 4, "N_lw",
     [(G(3.5) - 0.78, "GF", 0.72, dict(head=True)), (G(3.5) + 0.78, "GF", 0.72, dict(head=True)),
      ("niche", G(3.5), 0.42)]),
    ("O-04", [(0, 9)], 2, 4, "W_lw", [(G(9.5), "GF", 0.6, dict(transom=False))]),
    ("O-05", [(2, 1), (3, 1), (4, 1)], 2, 4, "S_lw",
     [(G(2.5), "GF", 0.6, dict(transom=False)), (G(4.5), "GF", 0.6, dict(transom=False))]),
    ("O-06", [(9, 0), (10, 0)], 2, 4, "S_tw", [(G(10), "GF", 1.1, dict(head=True))]),
    ("O-07", [(9, 0), (10, 0)], 5, 7, "S_tw", [(G(10), "FF", 1.05, {})]),
    ("O-08", [(12, 8), (12, 9)], 2, 4, "E_tw", [(G(9), "GF", 1.1, dict(head=True))]),
    ("O-09", [(12, 8), (12, 9)], 5, 7, "E_tw", [(G(9), "FF", 1.05, {})]),
    ("O-10", [(12, 3), (12, 4)], 5, 7, "E_tw", [(G(4), "FF", 1.05, {})]),
    ("O-11", [(5, -2), (6, -2)], 2, 4, "S_po", [(G(6), "PORCH", 1.1, {})]),
    # porch door from the ground: the threshold (1 m) is thus high enough above the stud sockets
    ("D-01", [(5, -1)], 0, 4, "W_po", [(G(-0.5), "DOOR", 0.62, dict(door=True, transom=False))]),
]
NORMALS = {"N_tw": (0, 1), "N_lw": (0, 1), "S_tw": (0, -1), "S_lw": (0, -1), "S_po": (0, -1),
           "E_tw": (1, 0), "W_lw": (-1, 0), "W_po": (-1, 0)}
BAY_UNIT = ("A-01", [(13, 2), (13, 3), (13, 4), (13, 5)], 2, 4)   # bay windows, printed upright
# the corner cells of the bay cross its diagonal walls – a stud would stick out of the facade
# and a socket would cut through it, so there are no studs or sockets there
NO_STUD = {(13, 2), (13, 5),
           (3, -1)}           # low end of the stairs (a 3.8 mm step is shallower than the 5 mm socket)


STAIRS_CELLS = [(3, -1), (4, -1)]
CELLAR = (G(6), 0.08)        # cellar door in the porch: position along the facade, recess depth
DOOR_TOP = 3.2
HOLLOW = False               # bricks, panels and roofs hollow (open underneath, like real Duplo)
T_WALL = 1.2                 # wall thickness of hollow parts (3 perimeters with a 0.4 mm nozzle)
T_TOP = 1.2                  # top of hollow parts
ROOF_TOP = 0.65              # vertical thickness of hollow roofs (2 perimeters on the 36° wing slope)
PLAN_XS, PLAN_YS = range(-1, 16), range(-3, 14)
GUIDE_STEPS = [("step01_layer0", 0.6), ("step02_layer1", 1.5), ("step03_layer2_windows", 2.5),
               ("step04_layer3", 3.5), ("step05_canopies", 3.9), ("step06_layer4", 4.5),
               ("step07_wing_roof", 4.9), ("step08_layer5_windows", 5.5),
               ("step09_layer6", 6.5), ("step10_tower_roof", 9)]

HOLLOW_KINDS = ()
if VARIANT in ("light", "light_detail"):
    # the full kit, unchanged outside: only the inside of the parts is hollow
    HOLLOW = True
    T_WALL = T_TOP = 0.9     # 2 perimeters of 0.45 mm (PrusaSlicer default with a 0.4 mm nozzle)
    # (window panels are nearly all window: a cavity in them would save nothing)
    HOLLOW_KINDS = ("brick", "bay")
if VARIANT in ("light_detail", "detail"):
    # the same kit (same parts, same split) with a richer facade: profiled cornices and window
    # trims, glazing bars, grilles, door panels, brick quoins, rounder stones, roof tiles with
    # ridge and hip caps, gutters, downpipes, a corbelled chimney (house/build_house.py, DETAIL);
    # "detail" (solid) only serves to check the hollowing with compare_variants.py
    D.DETAIL = True
elif VARIANT not in ("full", "light"):
    sys.exit(f"unknown variant {VARIANT!r} (use full, light or light_detail)")

TW_I0 = min(i for i, _ in MASSES["tower"])      # first and last column of the tower
TW_I1 = max(i for i, _ in MASSES["tower"])
WING_TOP, TOWER_TOP, CANOPY_C = TOP["wing"], TOP["tower"], TOP["porch"]
SOCKET_ZONE = (SOCKET_H + 1.5) / MM      # above the part bottom it must be solid (sockets + 1.5 mm)


def rail_for(z0_window, part_bottom):
    """Height of the solid bottom rail so that the opening does not reach into the stud sockets."""
    return max(0.0, part_bottom + SOCKET_ZONE - z0_window)


def duplo_layout(c):
    """Windows for the Duplo version: exactly centred on the panels, see-through, narrower surrounds."""
    zs = {"GF": D.GF, "FF": D.FF, "PORCH": (D.GF[0], D.GF[1] - 0.2), "DOOR": (D.PLINTH, DOOR_TOP)}
    W = []
    det = getattr(D, "DETAIL", False)
    for pid, cells, c0, c1, face, wins in PANELS:
        # the through opening must pass the inner face of the panel, but not into the neighbouring cell
        nx, ny = NORMALS[face]
        i, j = cells[0]
        inner = (j if ny > 0 else j + 1) * P if ny else (i if nx > 0 else i + 1) * P
        fc = c[face].p0[1] if ny else c[face].p0[0]
        through_depth = abs(fc - inner) - 0.002
        for w in wins:
            if w[0] == "niche":
                W.append(("niche", c[face], w[1], (c0 + SOCKET_ZONE, D.GF[1]), w[2]))
                continue
            u, zk, width, kw = w
            kw = dict(kw)
            if det:
                if pid == "O-03":       # the group gets one sill, frieze and cornice (below)
                    kw.update(head=False, sill=False)
                elif pid == "O-05":     # barred windows on the garden side (photographs)
                    kw["grille"] = 3
                elif pid == "D-01":
                    kw["panels"] = True
            kw.setdefault("through", not kw.get("door"))
            if kw["through"]:
                kw["depth"] = through_depth
            # a solid bottom rail only under through openings (a recessed door keeps the wall behind it)
            kw["rail"] = rail_for(zs[zk][0], c0) if kw["through"] else 0.0
            W.append(("window", c[face], u, zs[zk], width, kw))
    if det:
        # O-03, the coupled windows on the street (as photographed): a continuous sill under both
        # windows and the blind panel, and a frieze with a head cornice over the whole group
        f, uc, z1 = c["N_lw"], G(3.5), D.GF[1] + D.SURROUND
        half = 0.78 + 0.36 + D.SURROUND
        W += [("sill", f, uc - half - 0.05, uc + half + 0.05, D.GF[0]),
              ("frieze", f, uc - half, uc + half, z1, z1 + 0.08),
              ("cornice", f, uc - half - 0.07, uc + half + 0.07, z1 + 0.08)]
    # cellar door in the porch (recessed, in the plinth brick)
    # shallow (1.5 mm) so that a wall remains between the recess and the socket underneath
    W.append(("window", c["S_po"], CELLAR[0], (0.06, 0.85), 0.7,
              dict(surround=False, transom=False, door=True, recess=CELLAR[1],
                   **(dict(planks=5, jambs=True) if det else {}))))
    for spec in bh.bay_windows(c, through=True):
        spec[5]["rail"] = rail_for(D.GF[0], BAY_UNIT[2])
        W.append(spec)
    W.extend(bh.roof_windows(c))
    return W


D.WINDOW_LAYOUT = duplo_layout

WALL_SET = ["Wing_west", "Tower_east", "Porch", "Bay", "Cornices", "Plinth_stones",
            "Window_frames", "Window_trims", "Lettering_BLAZENKA", "Downpipes"]
ROOF_SET = ["Roof_wing", "Roof_tower", "Gable_west", "Dormer_north", "Dormer_north_roof",
            "Dormer_south", "Dormer_south_roof", "Tower_dormer_south", "Tower_dormer_south_roof",
            "Tower_dormer_north", "Tower_dormer_north_roof", "Chimney", "Finials",
            "Window_frames", "Window_trims", "Roof_caps", "Gutters"]


# ---------------------------------------------------------------- Blender helpers
def tmp_coll():
    c = bpy.data.collections.get("tmp")
    if not c:
        c = bpy.data.collections.new("tmp")
        bpy.context.scene.collection.children.link(c)
    return c


def duplicate(ob, name, coll):
    new = ob.copy()
    new.data = ob.data.copy()
    new.name = name
    coll.objects.link(new)
    return new


def join(obs, name, coll):
    copies = [duplicate(o, f"{name}_{i}", coll) for i, o in enumerate(obs)]
    bpy.ops.object.select_all(action="DESELECT")
    for c in copies:
        c.select_set(True)
    bpy.context.view_layer.objects.active = copies[0]
    bpy.ops.object.join()
    copies[0].name = name
    return copies[0]


def boolean(target, op, operand, use_self=False):
    mod = target.modifiers.new("b", "BOOLEAN")
    mod.operation = op
    mod.solver = "EXACT"
    mod.material_mode = "TRANSFER"
    mod.use_self = use_self
    mod.use_hole_tolerant = True
    mod.object = operand
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)


def remove(ob):
    me = ob.data
    bpy.data.objects.remove(ob)
    if me and me.users == 0:
        bpy.data.meshes.remove(me)


def mesh_from(mb, name, coll):
    return mb.build(name, [], coll)


def box_obj(name, x, y, z, coll):
    mb = bh.MB()
    mb.box(x, y, z)
    return mesh_from(mb, name, coll)


def mesh_stats(me):
    bm = bmesh.new()
    bm.from_mesh(me)
    bad = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    vol = bm.calc_volume(signed=True)
    seen, shells = set(), 0
    for f in bm.faces:
        if f.index in seen:
            continue
        shells += 1
        stack = [f]
        seen.add(f.index)
        while stack:
            g = stack.pop()
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
    bm.free()
    return bad, vol, shells


# ---------------------------------------------------------------- grid
NB4 = [(1, 0), (-1, 0), (0, 1), (0, -1)]
NB8 = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1) if (di, dj) != (0, 0)]


def add(c, d):
    return (c[0] + d[0], c[1] + d[1])


def present(course):
    return [m for m in MASSES if course < TOP[m]]


def union_at(course):
    return set().union(*(MASSES[m] for m in present(course)))


def boundary(m):
    """Wall cells of a mass (its rim; the wing/tower junction belongs to the tower only)."""
    cells = MASSES[m]
    out = set()
    for c in cells:
        for d in NB8:
            n = add(c, d)
            if n in cells or (m == "wing" and n in MASSES["tower"]):
                continue
            out.add(c)
            break
    return out


def panel_cells_at(course):
    out = set()
    for pid, cells, c0, c1, *_ in PANELS:
        if c0 <= course < c1:
            out |= set(cells)
    if BAY_UNIT[2] <= course < BAY_UNIT[3]:
        out |= set(BAY_UNIT[1])
    return out


def features_crossing(a, b, course):
    """Does the joint between neighbouring cells a, b lie inside a window or lettering on the facade?"""
    z0, z1 = course, course + 1
    if a[1] == b[1]:            # vertical joint in row j, at position x
        x, lo_line, hi_line, along = max(a[0], b[0]), a[1], a[1] + 1, 0
    else:
        x, lo_line, hi_line, along = max(a[1], b[1]), a[0], a[0] + 1, 1
    for face, u0, u1, fz0, fz1 in bh.FEATURES:
        if fz1 <= z0 or fz0 >= z1:
            continue
        t = face.t
        if along == 0 and abs(t[1]) < 1e-6:
            line = face.p0[1] / P
            lo, hi = sorted(((face.p0[0] + u0 * t[0]) / P, (face.p0[0] + u1 * t[0]) / P))
        elif along == 1 and abs(t[0]) < 1e-6:
            line = face.p0[0] / P
            lo, hi = sorted(((face.p0[1] + u0 * t[1]) / P, (face.p0[1] + u1 * t[1]) / P))
        else:
            continue
        if lo_line - 0.01 <= line <= hi_line + 0.01 and lo < x < hi:
            return True
    return False


# ---------------------------------------------------------------- splitting walls into bricks
LEN_COST = {1: 60, 2: 25, 3: 1.5, 4: 0, 5: 0, 6: 0.3, 7: 1.0, 8: 2.0}


def turns(seq):
    dirs = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(seq, seq[1:])]
    return sum(1 for d1, d2 in zip(dirs, dirs[1:]) if d1 != d2)


def piece_cost(seq, course, studs_below):
    cost = LEN_COST.get(len(seq), 99)
    t = turns(seq)
    cost += 0 if t <= 1 else (1.5 if t == 2 else 6)
    if course > 0 and not any(c in studs_below for c in seq):
        cost += 500                                # nothing would hold it
    return cost


CONCAVE_EDGES = set()          # joints in concave corners (the relief belongs to both walls)


def concave_edges(cells, union):
    out = set()
    for k in cells:
        for d1, d2 in (((1, 0), (0, 1)), ((1, 0), (0, -1)), ((-1, 0), (0, 1)), ((-1, 0), (0, -1))):
            n1, n2 = add(k, d1), add(k, d2)
            if n1 in cells and n2 in cells and add(n1, d2) not in union:
                out.add(frozenset((k, n1)))
                out.add(frozenset((k, n2)))
    return out


def joint_cost(a, b, course, prev_joints):
    cost = 0.0
    if frozenset((a, b)) in CONCAVE_EDGES:
        cost += 200
    if frozenset((a, b)) in prev_joints:
        cost += 6                                  # joint exactly above a joint
    if features_crossing(a, b, course):
        cost += 300                                # joint through lettering
    return cost


def partition_path(seq, course, studs_below, prev_joints):
    n = len(seq)
    best = [math.inf] * (n + 1)
    arg = [0] * (n + 1)
    best[0] = 0
    for b in range(1, n + 1):
        for a in range(max(0, b - MAX_LEN), b):
            if best[a] == math.inf:
                continue
            c = best[a] + piece_cost(seq[a:b], course, studs_below)
            if a > 0:
                c += joint_cost(seq[a - 1], seq[a], course, prev_joints)
            if c < best[b]:
                best[b], arg[b] = c, a
    parts, b = [], n
    while b > 0:
        parts.append(seq[arg[b]:b])
        b = arg[b]
    return best[n], parts[::-1]


def partition_cycle(seq, course, studs_below, prev_joints):
    best = None
    for s in range(len(seq)):
        rot = seq[s:] + seq[:s]
        c, parts = partition_path(rot, course, studs_below, prev_joints)
        c += joint_cost(rot[-1], rot[0], course, prev_joints)
        if best is None or c < best[0]:
            best = (c, parts)
    return best


def sequences_from_edges(cells, edges):
    """Assemble paths and cycles from cells and edges (each cell has at most 2 edges)."""
    adj = {c: [] for c in cells}
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
    seen, out = set(), []
    for start in sorted(cells, key=lambda c: (len(adj[c]) != 1, c)):
        if start in seen:
            continue
        seq, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [n for n in adj[cur] if n != prev and n not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            seq.append(cur)
            seen.add(cur)
        cyc = len(seq) > 2 and seq[0] in adj[seq[-1]]
        out.append((seq, cyc))
    return out


def split_walls(cells, course, studs_below, prev_joints):
    """Split wall cells into bricks. Nodes with 3 neighbours (wall junctions) are resolved
    by trying every option (attach to one branch / thread two branches / standalone)."""
    adj = {c: [add(c, d) for d in NB4 if add(c, d) in cells] for c in cells}
    junctions = sorted(c for c in cells if len(adj[c]) >= 3)
    base_edges = {frozenset((a, b)) for a in cells for b in adj[a]
                  if a not in junctions and b not in junctions}
    options = []
    for j in junctions:
        nb = [n for n in adj[j] if n not in junctions]
        opts = [()]
        opts += [((j, n),) for n in nb]
        opts += [((j, a), (j, b)) for a, b in itertools.combinations(nb, 2)]
        options.append(opts)
    best = None
    for combo in itertools.product(*options) if options else [()]:
        edges = set(base_edges)
        for o in combo:
            for a, b in o:
                edges.add(frozenset((a, b)))
        deg = {}
        for e in edges:
            for c in e:
                deg[c] = deg.get(c, 0) + 1
        if any(v > 2 for v in deg.values()):
            continue
        total, parts_all = 0.0, []
        for seq, cyc in sequences_from_edges(cells, [tuple(e) for e in edges]):
            if cyc:
                c, parts = partition_cycle(seq, course, studs_below, prev_joints)
            else:
                c, parts = partition_path(seq, course, studs_below, prev_joints)
            total += c
            parts_all.append((parts, cyc))
        if best is None or total < best[0]:
            best = (total, parts_all)
    pieces, joints = [], set()
    for parts, cyc in best[1]:
        pieces += parts
        for p, q in zip(parts, parts[1:]):
            joints.add(frozenset((p[-1], q[0])))
        if cyc and len(parts) > 1:
            joints.add(frozenset((parts[-1][-1], parts[0][0])))
    return pieces, joints


# ---------------------------------------------------------------- part regions
def piece_halfcells(cells, union, claimed):
    """Half-cells (8 mm) of a part: its cells + an outward rim for the facade relief."""
    H = set()
    for i, j in cells:
        H |= {(2 * i + a, 2 * j + b) for a in (0, 1) for b in (0, 1)}
    for i, j in cells:
        for di, dj in NB8:
            if (i + di, j + dj) in union:
                continue
            # diagonal corner only where both adjacent sides are outside too (outer corner);
            # otherwise that piece of facade belongs to the neighbouring part
            if di and dj and ((i + di, j) in union or (i, j + dj) in union):
                continue
            xs = (2 * i, 2 * i + 1) if di == 0 else ((2 * i + 2,) if di == 1 else (2 * i - 1,))
            ys = (2 * j, 2 * j + 1) if dj == 0 else ((2 * j + 2,) if dj == 1 else (2 * j - 1,))
            for hx in xs:
                for hy in ys:
                    if claimed is None or (hx, hy) not in claimed:
                        if claimed is not None:
                            claimed.add((hx, hy))
                        H.add((hx, hy))
    return H


def grid_loops(filled):
    """Outlines of the union of index-grid squares (CCW); squares touching at a corner are separated."""
    edges = set()
    for x, y in filled:
        for a, b in (((x, y), (x + 1, y)), ((x + 1, y), (x + 1, y + 1)),
                     ((x + 1, y + 1), (x, y + 1)), ((x, y + 1), (x, y))):
            if (b, a) in edges:
                edges.discard((b, a))
            else:
                edges.add((a, b))
    out = {}
    for a, b in edges:
        out.setdefault(a, []).append(b)
    loops = []
    while edges:
        a, b = min(edges)
        edges.discard((a, b))
        loop, prev, cur = [a], a, b
        while cur != loop[0]:
            loop.append(cur)
            din = (cur[0] - prev[0], cur[1] - prev[1])
            cands = [n for n in out[cur] if (cur, n) in edges]
            cands.sort(key=lambda n: -(din[0] * (n[1] - cur[1]) - din[1] * (n[0] - cur[0])))
            nxt = cands[0]
            edges.discard((cur, nxt))
            prev, cur = cur, nxt
        simp = []
        n = len(loop)
        for i in range(n):
            p, q, r = loop[i - 1], loop[i], loop[(i + 1) % n]
            if (q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0]) != 0:
                simp.append(q)
        loops.append(simp)
    return loops


def rect_union_loops(rects):
    """Outline of the union of axis-aligned rectangles (x0, x1, y0, y1) in mm."""
    xs = sorted({r[0] for r in rects} | {r[1] for r in rects})
    ys = sorted({r[2] for r in rects} | {r[3] for r in rects})
    filled = set()
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2
        for j in range(len(ys) - 1):
            cy = (ys[j] + ys[j + 1]) / 2
            if any(r[0] < cx < r[1] and r[2] < cy < r[3] for r in rects):
                filled.add((i, j))
    return [[(xs[i], ys[j]) for i, j in loop] for loop in grid_loops(filled)]


def region_object(name, H, z0, z1, coll, grow=-GAP):
    mb = bh.MB()
    for loop in grid_loops(H):
        pts = [(x * PITCH / 2, y * PITCH / 2) for x, y in loop]
        mb.vprism(bh.offset_poly(pts, grow), z0, z1)
    return mesh_from(mb, name, coll)


def ring_region(name, H, z0, z1, coll):
    """Like region_object, but the set of half-cells may enclose holes (a ring of walls)."""
    outer, holes = bh.MB(), bh.MB()
    for loop in grid_loops(H):
        pts = [(x * PITCH / 2, y * PITCH / 2) for x, y in loop]
        (outer if bh.polygon_area(pts) > 0 else holes).vprism(pts, z0, z1)
    ob = mesh_from(outer, name, coll)
    if holes.verts:
        o = mesh_from(holes, name + "_holes", coll)
        boolean(ob, "DIFFERENCE", o)
        remove(o)
    return ob


# ---------------------------------------------------------------- connectors
def center(c):
    return ((c[0] + 0.5) * PITCH, (c[1] + 0.5) * PITCH)


def adjacent_pairs(cells):
    s = set(cells)
    return [(a, add(a, d)) for a in cells for d in ((1, 0), (0, 1)) if add(a, d) in s]


def conn(cells):
    """Cells that have a stud / socket."""
    return [c for c in cells if c not in NO_STUD]


def studs_mb(cells, z1):
    mb = bh.MB()
    for c in conn(cells):
        cx, cy = center(c)
        mb.tube(cx, cy, STUD_D / 2, STUD_HOLE / 2, z1 - 0.5, z1 + STUD_H)
    return mb


def slot_cavity(cells, z0):
    """Socket underneath for any shape made of cells: studs are held between its walls, pins between them."""
    h = SOCKET_W / 2
    rects = []
    cells = conn(cells)
    for c in cells:
        cx, cy = center(c)
        rects.append((cx - h, cx + h, cy - h, cy + h))
    for a, b in adjacent_pairs(cells):
        (ax, ay), (bx, by) = center(a), center(b)
        rects.append((min(ax, bx) - h, max(ax, bx) + h, min(ay, by) - h, max(ay, by) + h))
    sub = bh.MB()
    for loop in rect_union_loops(rects):
        if HOLLOW and bh.polygon_area(loop) < 0:
            continue        # the hole in the middle of a 2×2 block (a hollow part is open there anyway)
        sub.vprism(loop, z0 - 1, z0 + SOCKET_H)
    pins = bh.MB()
    for a, b in adjacent_pairs(cells):
        (ax, ay), (bx, by) = center(a), center(b)
        pins.cylinder((ax + bx) / 2, (ay + by) / 2, PIN_D / 2, z0 + EPS, z0 + SOCKET_H + 0.5)
    return sub, pins


def round_sockets(cells, z0, teardrop=None):
    """Round holes for studs; teardrop = horizontal direction the tip points to (printed lying down)."""
    mb = bh.MB()
    r = ROUND_SOCKET_D / 2
    for c in conn(cells):
        cx, cy = center(c)
        if teardrop is None:
            mb.cylinder(cx, cy, r, z0 - 1, z0 + SOCKET_H)
            continue
        ax = math.atan2(teardrop[1], teardrop[0])
        pts = [(cx + r * math.sqrt(2) * math.cos(ax), cy + r * math.sqrt(2) * math.sin(ax))]
        for k in range(25):                      # arc from ax+45° to ax+315°
            a = ax + math.pi / 4 + k * (3 * math.pi / 2) / 24
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        mb.vprism(pts, z0 - 1, z0 + SOCKET_H)
    return mb


# ---------------------------------------------------------------- hollow parts (variant "light")
def cell_halfcells(cells):
    return {(2 * i + a, 2 * j + b) for i, j in cells for a in (0, 1) for b in (0, 1)}


def opening_boxes(margin, z0, z1):
    """Openings of the facade (windows, doors, niches) as boxes through the wall, in mm:
    list of (face in mm, u0, u1, z0, z1, d0, d1). For a part spanning z0..z1: a box ending
    less than 3 mm from the socket zone or from the top plate is extended through it
    (no thin slices of the cavity are left)."""
    out = []
    for face, u0, u1, oz0, oz1 in bh.OPENINGS:
        f = bh.Face((face.p0[0] * MM, face.p0[1] * MM), face.t, face.n)
        a, b = (oz0 - margin) * MM, (oz1 + margin) * MM
        if a < z0 + SOCKET_H + 3:
            a = min(a, z0 - 1)
        if b > z1 - T_TOP - 3:
            b = max(b, z1 + 1)
        out.append((f, (u0 - margin) * MM, (u1 + margin) * MM, a, b, -(P + 0.2) * MM, 0.5 * MM))
    return out


def erode(cav, piece, z0, cells, coll, diagonal=False):
    """Cut the cavity back so it keeps T_WALL from every side face of the part and T_TOP from its
    top and bottom faces (grooves between stones, recesses, engraved labels, angled walls):
    the cavity is intersected with copies of the part shifted by those amounts. The part is
    extended downwards first, so the cavity stays open at the bottom."""
    if os.environ.get("KIT_TRACE") == piece.name:
        dbg("piece", piece)
        dbg("cavity", cav)
    ext = duplicate(piece, "erode_ext", coll)
    cleanup(ext)            # the shifted copies must be closed, or the exact booleans fail
    if os.environ.get("KIT_TRACE") == piece.name:
        dbg("ext", ext)
    slab = region_object("erode_slab", cell_halfcells(cells), z0 - 3, z0 + 1, coll)
    boolean(ext, "UNION", slab)
    remove(slab)
    # 0.02 mm short of T_WALL / T_TOP: where the cavity is already that far from a flat face,
    # the shifted face stays just outside it (coplanar faces would break the exact boolean)
    w, h = T_WALL - 0.02, T_TOP - 0.02
    shifts = [(w, 0.011, 0.007), (-w, -0.007, 0.013), (0.013, w, -0.009),
              (-0.009, -w, 0.011), (0.007, 0.009, h), (-0.011, 0.013, -h)]
    if diagonal:
        # angled walls and sloped caps (the bay): also the 12 edge diagonals of a cube
        d = w / math.sqrt(2)
        jit = iter([0.003, -0.004, 0.005, -0.002, 0.006, -0.003, 0.002, -0.005, 0.004, -0.006,
                    0.001, -0.001])
        for a_, b_ in ((0, 1), (0, 2), (1, 2)) if diagonal == "3d" else ((0, 1),):
            for sa in (1, -1):
                for sb in (1, -1):
                    v = [0.0, 0.0, 0.0]
                    v[a_], v[b_] = sa * d, sb * d
                    v[3 - a_ - b_] = next(jit)
                    shifts.append(tuple(v))
        if diagonal == "3d":
            # and the 8 corner diagonals
            c = w / math.sqrt(3)
            shifts += [(sx * c + 0.001 * i, sy * c, sz * c) for i, (sx, sy, sz) in enumerate(
                (sx, sy, sz) for sx in (1, -1) for sy in (1, -1) for sz in (1, -1))]
    for t in shifts:
        sh = duplicate(ext, "erode_shift", coll)
        sh.data.transform(Matrix.Translation(Vector(t)))
        boolean(cav, "INTERSECT", sh, use_self=True)
        remove(sh)
        tidy(cav)
        if os.environ.get("KIT_TRACE") == piece.name:
            dbg(f"erode {t}", cav)
    remove(ext)


def hollow_walls(piece, u, z0, z1, coll, keep_boxes=()):
    """Hollow out a brick or the bay: walls T_WALL thick, top T_TOP, open underneath. Around
    windows, doors and niches the wall stays solid (opening + T_WALL); keep_boxes (behind the
    engraved part number) stay solid too. The cavity keeps T_WALL from the real surface of the
    part, grooves and angled walls included."""
    cells = list(u["cells"])
    cav = region_object("cavity", cell_halfcells(cells), z0 - 1, z1 - T_TOP, coll,
                        grow=-(GAP + T_WALL))
    # the bay itself (full of window openings) with the horizontal diagonals only: the 3D ones make
    # the exact boolean fail on it
    diag = any(c in NO_STUD for c in cells) and ("xy" if u["kind"] == "bay" else "3d")
    erode(cav, piece, z0, cells, coll, diagonal=diag)
    if not cav.data.vertices:
        remove(cav)
        return
    vs = [v.co for v in cav.data.vertices]
    lo = [min(v[k] for v in vs) for k in range(3)]
    hi = [max(v[k] for v in vs) for k in range(3)]
    keep = bh.MB()
    for f, u0, u1, oz0, oz1, d0, d1 in opening_boxes(T_WALL / MM, z0, z1):
        pts = [f.pt(uu, zz, dd) for uu in (u0, u1) for zz in (oz0, oz1) for dd in (d0, d1)]
        if all(max(p[k] for p in pts) > lo[k] and min(p[k] for p in pts) < hi[k] for k in range(3)):
            keep.lprism(f, [(u0, oz0), (u1, oz0), (u1, oz1), (u0, oz1)], d0, d1)
    for blo, bhi in keep_boxes:
        keep.box((blo[0], bhi[0]), (blo[1], bhi[1]), (blo[2], bhi[2]))
    if keep.verts:
        o = mesh_from(keep, "keep_solid", coll)
        boolean(cav, "DIFFERENCE", o, use_self=True)
        remove(o)
        # pockets of the cavity that do not reach down to the opening underneath would be sealed
        # voids: they stay solid
        bm = bmesh.new()
        bm.from_mesh(cav.data)
        bm.faces.ensure_lookup_table()
        seen = set()
        for f in bm.faces:
            if f.index in seen:
                continue
            comp, stack = [], [f]
            seen.add(f.index)
            while stack:
                g = stack.pop()
                comp.append(g)
                for e in g.edges:
                    for h2 in e.link_faces:
                        if h2.index not in seen:
                            seen.add(h2.index)
                            stack.append(h2)
            if min(v.co.z for g in comp for v in g.verts) > z0 + SOCKET_H - 0.1:
                bmesh.ops.delete(bm, geom=comp, context="FACES")
        bm.to_mesh(cav.data)
        bm.free()
    boolean(piece, "DIFFERENCE", cav)
    remove(cav)


RIB_W = 4.0                  # width of the ribs that grip a stud in a hollow part (mm)
LIFT = EPS + 0.02            # bottom of parts added onto a wall: not coplanar with the part's bottom


def socket_ribs(cells, z0):
    """Ribs on the inside of the walls of a hollow part, one on each side of every stud socket that
    faces a wall (towards a neighbouring cell of the same part the studs are held by the pins).
    Each rib reaches from the wall to the socket line (SOCKET_W)."""
    mb = bh.MB()
    s = set(cells)
    reach = PITCH / 2 - GAP - T_WALL + 0.3              # from the socket centre into the wall
    for c in conn(cells):
        cx, cy = center(c)
        for dx, dy in NB4:
            if add(c, (dx, dy)) in s:
                continue
            a, b = SOCKET_W / 2 + 0.02, reach     # not coplanar with the socket cut
            if dx:
                xs = sorted((cx + dx * a, cx + dx * b))
                mb.box(xs, (cy - RIB_W / 2, cy + RIB_W / 2), (z0 + LIFT, z0 + SOCKET_H + 0.3))
            else:
                ys = sorted((cy + dy * a, cy + dy * b))
                mb.box((cx - RIB_W / 2, cx + RIB_W / 2), ys, (z0 + LIFT, z0 + SOCKET_H + 0.3))
    return mb


def hollow_pins(cells, z0, z1):
    """Pins between the studs of a hollow part: tubes from the bottom up to the top plate, or up to
    the solid wall under a window (a pin must never stand in an opening)."""
    mb = bh.MB()
    boxes = opening_boxes(T_WALL / MM, z0, z1)
    for a, b in adjacent_pairs(conn(cells)):
        (ax, ay), (bx, by) = center(a), center(b)
        x, y = (ax + bx) / 2, (ay + by) / 2
        top = z1 - T_TOP + 0.5
        for f, u0, u1, oz0, oz1, d0, d1 in boxes:
            uu = (x - f.p0[0]) * f.t[0] + (y - f.p0[1]) * f.t[1]
            dd = (x - f.p0[0]) * f.n[0] + (y - f.p0[1]) * f.n[1]
            if u0 <= uu <= u1 and d0 <= dd <= d1 and oz1 > z0 and oz0 < top:
                top = min(top, oz0 + 0.5)
        if top > z0 + SOCKET_H:
            mb.tube(x, y, PIN_D / 2, 2.0, z0 + EPS, top)
        else:
            mb.cylinder(x, y, PIN_D / 2, z0 + EPS, z0 + SOCKET_H + 0.5)
    return mb


def dbg(tag, ob):
    if os.environ.get("KIT_DEBUG"):
        print(f"    [{tag}] non-manifold / volume / shells:", mesh_stats(ob.data))


def tidy(ob, dist=1e-3):
    """Weld near-coincident vertices left by stacked booleans and drop degenerate faces."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=dist)
    bm.to_mesh(ob.data)
    bm.free()


def hollow_roof(piece, u, z0, coll, solid_objs, clip_objs):
    """Hollow roof, open underneath. The cavity is the roof eroded by T_WALL sideways (in X and Y)
    and by ROOF_TOP downwards, so each printed layer of a slope is exactly 2 perimeters wide and
    the slicer adds no solid infill; the underside of a slope is parallel to it (the wing roof:
    about 54° from vertical, a shift of 0.27 mm per 0.2 mm layer, which prints without supports)."""
    v = ROOF_TOP
    if u["id"] == "S-01":
        foot = [c for c in MASSES["wing"] if c[0] < TW_I0]
    else:
        foot = sorted(MASSES["tower"])
    # eroded is the part itself, limited to its main roof surfaces: the dormers and the chimney
    # stay solid above the slope (inside a dormer roof of 22° the ceiling would overhang 68°)
    slab = region_object("roof_slab", cell_halfcells(foot), z0 - 3, z0 + 1, coll)
    dbg("roof", piece)
    ext = duplicate(piece, "roof_ext", coll)
    boolean(ext, "UNION", slab)
    main = join(clip_objs, "roof_main", coll)
    boolean(main, "UNION", slab, use_self=True)
    boolean(ext, "INTERSECT", main, use_self=True)
    remove(main)
    remove(slab)
    tidy(ext)
    dbg("ext", ext)
    cav = duplicate(ext, "roof_cavity", coll)
    # tiny extra offsets keep the shifted copies from having faces exactly coplanar with the original
    shifts = [(0.011, 0.007, v), (T_WALL, 0.013, 0.009), (-T_WALL, -0.009, 0.013),
              (0.007, T_WALL, 0.011), (-0.017, -T_WALL - 0.003, 0.019)]
    if getattr(D, "DETAIL", False):
        # also T_WALL above every downward face (the heads of the gable windows, under deeper
        # window trims); the underside of the roof is the slab, so the cavity stays open below
        shifts.append((0.005, -0.006, -T_WALL))
    for t in shifts:
        sh = duplicate(ext, "roof_shift", coll)
        sh.data.transform(Matrix.Translation(-Vector(t)))
        boolean(cav, "INTERSECT", sh, use_self=True)
        remove(sh)
        tidy(cav)
        dbg("cav", cav)
    remove(ext)
    # with details: the part as it was before hollowing, so the stud tubes stay inside it (the
    # clip below is lowered 0.4 mm and would let a tube into the head of a gable window)
    whole = duplicate(piece, "roof_whole", coll) if getattr(D, "DETAIL", False) else None
    if u["id"] == "S-01":
        # next to the tower the wing roof is cut flat at the tower floor: under that 8 mm strip
        # the cavity ends in a 45° chamfer (a flat ceiling there would hang free over the cavity)
        x1, x2 = TW_I0 * PITCH - PITCH / 2 - GAP, TW_I0 * PITCH
        zt = TOWER_TOP * BRICK - ROOF_TOP
        mb = bh.MB()
        prof = [(x1 - 0.01, zt + 1), (x2 + 1, zt + 1), (x2 + 1, zt - (x2 + 1 - x1))]
        mb.prism([(x, -60, z) for x, z in prof], [(x, 300, z) for x, z in prof])
        o = mesh_from(mb, "roof_chamfer", coll)
        boolean(cav, "DIFFERENCE", o)
        remove(o)
    # dormers and the chimney stay solid (small, and full of windows and edges)
    for ob in solid_objs:
        d = duplicate(ob, "roof_keep", coll)
        boolean(cav, "DIFFERENCE", d, use_self=True)
        remove(d)
    # nothing hollow above the ridge (finials, the chimney top)
    if u["id"] == "S-01":
        ridge = D.LW_RIDGE * MM
    else:
        ridge = (D.TW_EAVE + (D.TW_X[1] - D.TW_X[0] + 2 * D.OVERHANG) / 2 * math.tan(D.TW_PITCH)) * MM
    top = box_obj("roof_top", (-100, 400), (-100, 400), (ridge - 1.3, ridge + 100), coll)
    boolean(cav, "DIFFERENCE", top)
    remove(top)
    tidy(cav)
    dbg("cav final", cav)
    boolean(piece, "DIFFERENCE", cav)
    remove(cav)
    dbg("hollow", piece)
    # a tube round every stud socket, from the bottom up into the shell (the holes are cut later)
    tubes = bh.MB()
    for c in conn(u["cells"]):
        cx, cy = center(c)
        tubes.tube(cx, cy, ROUND_SOCKET_D / 2 + T_WALL, ROUND_SOCKET_D / 2 - 0.5, z0 + LIFT, z0 + 60)
    o = mesh_from(tubes, "roof_tubes", coll)
    # clipped by the main roof surfaces (without dormers) lowered 0.4 mm: the tubes end inside the
    # shell, not on its outer surface
    solid = join(clip_objs, "roof_solid", coll)
    solid.data.transform(Matrix.Translation((0, 0, -0.4)))
    boolean(o, "INTERSECT", solid, use_self=True)
    if whole is not None:
        boolean(o, "INTERSECT", whole)
        remove(whole)
    dbg("tubes", o)
    boolean(piece, "UNION", o)
    dbg("with tubes", piece)
    remove(o)
    remove(solid)


def label_top(text, cells, z, coll):
    """Engraved label on the top face of a part (on window panels it is covered by the lintel)."""
    cu = bpy.data.curves.new("label", "FONT")
    cu.body = text
    cu.size = 4.5
    cu.font = label_font()
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = LABEL_DEPTH
    t = bpy.data.objects.new("label", cu)
    coll.objects.link(t)
    xs = [center(c)[0] for c in cells]
    ys = [center(c)[1] for c in cells]
    t.location = (sum(xs) / len(xs), sum(ys) / len(ys), z)
    along_y = max(ys) - min(ys) > max(xs) - min(xs)
    t.rotation_euler = (0, 0, math.pi / 2 if along_y else 0)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = t
    t.select_set(True)
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bh.make_manifold(t.data)
    return t


def label_obj(text, cells, inner, z, coll, size=LABEL_SIZE):
    """Engraved label on the inner side (inner = direction into the house)."""
    cu = bpy.data.curves.new("label", "FONT")
    cu.body = text
    cu.size = size
    cu.font = label_font()
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = LABEL_DEPTH
    t = bpy.data.objects.new("label", cu)
    coll.objects.link(t)
    xs = [center(c)[0] for c in cells]
    ys = [center(c)[1] for c in cells]
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    half = PITCH / 2 - GAP
    dx, dy = inner
    t.location = (cx + dx * half, cy + dy * half, z)
    # text readable when viewed from inside the house
    rz = {(0, 1): math.pi, (0, -1): 0.0, (1, 0): math.pi / 2, (-1, 0): -math.pi / 2}[(dx, dy)]
    t.rotation_euler = (math.radians(90), 0, rz)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = t
    t.select_set(True)
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bh.make_manifold(t.data)
    return t


def label_font():
    f = bpy.data.fonts.get("DejaVuSans-Bold")
    return f or bpy.data.fonts.load(bh.FONT)


def shell_volume(faces):
    vol = 0.0
    for f in faces:
        v = [x.co for x in f.verts]
        for k in range(1, len(v) - 1):
            vol += v[0].dot(v[k].cross(v[k + 1])) / 6
    return vol


def cleanup(ob):
    """Merge duplicate vertices, remove degenerate faces and floating fragments.
    Returns the volumes of the removed fragments (mm³)."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    # merge vertices closer than 2 µm (otherwise degenerate triangles end up in the STL)
    # (hollow parts go through more booleans: 5 µm)
    weld = 5e-3 if HOLLOW else 2e-3
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=weld)
    if HOLLOW:
        # triangulate as the STL will be, then drop pairs of coincident triangles (zero-thickness
        # fins that a self-touching n-gon leaves after triangulation)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        by_verts = {}
        for f in bm.faces:
            by_verts.setdefault(frozenset(v.index for v in f.verts), []).append(f)
        fins = [f for fs in by_verts.values() if len(fs) == 2 for f in fs]
        if fins:
            bmesh.ops.delete(bm, geom=fins, context="FACES_ONLY")
        # tiny holes (a few µm) that stacked booleans leave behind are closed again
        open_edges = [e for e in bm.edges if len(e.link_faces) == 1]
        if open_edges:
            bmesh.ops.holes_fill(bm, edges=open_edges, sides=6)
    loose = [e for e in bm.edges if not e.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
    bm.faces.ensure_lookup_table()
    seen, shells = set(), []
    for f in bm.faces:
        if f.index in seen:
            continue
        comp, stack = [], [f]
        seen.add(f.index)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
        shells.append((abs(shell_volume(comp)), comp))
    shells.sort(key=lambda t: -t[0])
    removed = []
    for vol, comp in shells[1:]:
        if vol < 0.05 * shells[0][0]:
            removed.append(round(vol, 2))
            if os.environ.get("KIT_DEBUG"):
                cs = [v.co for f in comp for v in f.verts]
                print(f"    {ob.name}: removed {vol:.1f} mm³, box",
                      [round(min(c[k] for c in cs), 1) for k in range(3)],
                      [round(max(c[k] for c in cs), 1) for k in range(3)])
            bmesh.ops.delete(bm, geom=comp, context="FACES")
    bm.to_mesh(ob.data)
    bm.free()
    return removed


def inner_side(cells, wall_cells, union):
    """Longest straight run of a part whose inner side faces the inside of the house."""
    best = None
    for d in NB4:
        sub = [c for c in cells if add(c, d) in union and add(c, d) not in wall_cells]
        if not sub:
            continue
        # only a contiguous straight run (same row / column)
        key = (lambda c: c[1]) if d[1] else (lambda c: c[0])
        groups = {}
        for c in sub:
            groups.setdefault(key(c), []).append(c)
        g = max(groups.values(), key=len)
        if best is None or len(g) > len(best[1]):
            best = (d, g)
    return best


# ---------------------------------------------------------------- main procedure
def main():
    t0 = time.time()
    bh.build(D)
    scene = bpy.context.scene
    house = bpy.data.collections["House"]
    for ob in house.objects:
        ob.data.transform(Matrix.Scale(MM, 4))
    src = {ob.name: ob for ob in house.objects}
    coll_t = tmp_coll()
    pcoll = bpy.data.collections.new("Parts")
    scene.collection.children.link(pcoll)

    wall_src = join([src[n] for n in WALL_SET if n in src], "wall_source", coll_t)
    # wing roof only within the extent of its part (x < tower face) -> subtracted from the tower's upper floor
    # with tiles: the smooth roof, which lies above every tile (shifting the tiled roof up would
    # leave no clearance at the vertical risers of the courses)
    wing_roof = duplicate(src["Roof_wing_base" if getattr(D, "DETAIL", False) else "Roof_wing"],
                          "wing_roof_clip", coll_t)
    cb = box_obj("clip", (-60, TW_I0 * PITCH), (-80, 300), (0, 400), coll_t)
    boolean(wing_roof, "INTERSECT", cb)
    remove(cb)
    # 0.3 mm clearance above the roof: a copy shifted upwards is subtracted as well
    wing_roof_up = duplicate(wing_roof, "wing_roof_clearance", coll_t)
    wing_roof_up.data.transform(Matrix.Translation((0, 0, 0.3)))

    units = []
    claims = {c: set() for c in range(COURSES)}
    wall_cells_c = {}
    for c in range(COURSES):
        wc = set()
        for m in present(c):
            wc |= boundary(m)
        wall_cells_c[c] = wc

    def make_unit(uid, kind, cells, c0, c1, **kw):
        u = dict(id=uid, kind=kind, cells=list(cells), c0=c0, c1=c1, studs=False,
                 socket="slot", normal=None, top=None, label=True, order=c0)
        u.update(kw)
        units.append(u)
        return u

    # --- special parts first (they claim the facade rims)
    for pid, cells, c0, c1, face, _ in PANELS:
        make_unit(pid, "panel", cells, c0, c1, socket="teardrop", normal=NORMALS[face])
    make_unit(BAY_UNIT[0], "bay", BAY_UNIT[1], BAY_UNIT[2], BAY_UNIT[3], studs=True,
              label=False)
    for u in units:
        # a panel takes the facade rim only where no panel placed before it has taken it,
        # in every one of its layers (a rim piece it cannot have in all of them is given back)
        per = {c: piece_halfcells(u["cells"], union_at(c), claims[c]) for c in range(u["c0"], u["c1"])}
        u["H"] = set.intersection(*per.values())
        for c, Hc in per.items():
            claims[c] -= Hc - u["H"]

    # --- bricks layer by layer
    studs_top = {}                   # cells with a stud on the top edge of layer c-1
    prev_joints = set()
    for c in range(COURSES):
        occupied = panel_cells_at(c)
        studs_below = union_at(0) if c == 0 else studs_top[c]
        pieces = []
        # porch: one brick per layer (2×3 without windows and doors)
        porch_rest = set()
        if c < TOP["porch"]:
            cells = sorted(MASSES["porch"] - occupied)
            if len(cells) >= 3:
                pieces.append(cells)
            else:                    # too few for a brick of its own: joined to the house walls
                porch_rest = set(cells)
        tower_wing = set(porch_rest)
        for m in ("tower", "wing"):
            if c < TOP[m]:
                tower_wing |= boundary(m)
        tower_wing -= occupied
        # bay: in layers 0 and 1 together with the tower's east wall as a 2×4 block
        # (the bay corners have no studs, so the block sits on 6 studs)
        if c < TOP["bay"] and not (MASSES["bay"] & occupied):
            bay2 = sorted(MASSES["bay"] | {(TW_I1, j) for _, j in MASSES["bay"]})
            pieces.append(bay2)
            tower_wing -= set(bay2)
        CONCAVE_EDGES.clear()
        CONCAVE_EDGES.update(concave_edges(tower_wing, union_at(c)))
        walls, prev_joints = split_walls(tower_wing, c, studs_below, prev_joints)
        pieces += walls
        # the house walls claim the facade rims first (longer ones first), porch and bay last –
        # the tower/wing wall relief lies in the corners next to them
        extra = set(MASSES["porch"]) | set(MASSES["bay"])
        pieces.sort(key=lambda p: (bool(set(p) & extra), -len(p), p))
        for k, cells in enumerate(pieces, 1):
            make_unit(f"{c}-{k:02d}", "brick", cells, c, c + 1, studs=True, order=c + 0.5)
        studs_top[c + 1] = {cell for u in units if u["studs"] and u["c1"] == c + 1
                            for cell in conn(u["cells"])}

    # --- canopies, roofs, stairs
    cap_z = CANOPY_C * BRICK
    cap_top = cap_z + CAP_T * MM
    make_unit("T-01", "canopy", sorted(MASSES["porch"]), CANOPY_C, CANOPY_C, socket="round",
              order=CANOPY_C - 0.15, label=False, top=cap_top)
    make_unit("T-02", "canopy", sorted(MASSES["bay"]), CANOPY_C, CANOPY_C, socket="round",
              order=CANOPY_C - 0.15, label=False, top=cap_top)
    make_unit("S-01", "roof", sorted(c for c in wall_cells_c[WING_TOP - 1]
                                     if c[0] < TW_I0 and c in MASSES["wing"]),
              WING_TOP, WING_TOP, socket="round", order=WING_TOP - 0.1, label=False)
    make_unit("S-02", "roof", sorted(c for c in wall_cells_c[TOWER_TOP - 1] if c in MASSES["tower"]),
              TOWER_TOP, TOWER_TOP, socket="round", order=TOWER_TOP + 0.9, label=False)
    make_unit("SCH", "stairs", STAIRS_CELLS, 0, 1, order=0.6, label=False)

    # --- geometry
    forbid = []                       # space of the canopies (layer 4 bricks must not enter it)
    for uid in ("T-01", "T-02"):
        u = next(x for x in units if x["id"] == uid)
        H = piece_halfcells(u["cells"], union_at(CANOPY_C - 1), None)
        forbid.append(region_object("forbidden", H, cap_z - 1, u["top"] + GAP, coll_t, grow=GAP))

    slabs = {}

    def slab(z0, z1, key):
        if key not in slabs:
            s = duplicate(wall_src, f"layer_{key}", coll_t)
            b = box_obj("sb", (-60, 300), (-80, 300), (z0 - 1, z1 + 1), coll_t)
            boolean(s, "INTERSECT", b, use_self=True)
            remove(b)
            slabs[key] = s
        return slabs[key]

    roof_src = join([src[n] for n in ROOF_SET if n in src], "roof_source", coll_t)

    def roof_main(name):
        """The main roof surfaces the cavity of a hollow roof is limited to. With tiles: the smooth
        roof lowered by the depth of the tiles (course step + joint), so the shell is ROOF_TOP thick
        under the deepest joint."""
        if not getattr(D, "DETAIL", False):
            return src[name]
        ob = duplicate(src[name + "_base"], name + "_low", coll_t)
        ob.data.transform(Matrix.Translation((0, 0, -(D.TILE[1] + D.TILE[4]) * MM)))
        return ob

    for u in sorted(units, key=lambda x: x["order"]):
        kind = u["kind"]
        z0, z1 = u["c0"] * BRICK, u["c1"] * BRICK
        if kind in ("brick", "panel", "bay"):
            if kind == "brick":
                H = piece_halfcells(u["cells"], union_at(u["c0"]), claims[u["c0"]])
            else:
                H = u["H"]
            region = region_object("region", H, z0 + EPS, z1 - EPS, coll_t)
            piece = duplicate(slab(z0, z1, (u["c0"], u["c1"])), u["id"], pcoll)
            boolean(piece, "INTERSECT", region)
            remove(region)
            if u["c1"] > WING_TOP:
                boolean(piece, "DIFFERENCE", wing_roof)
                boolean(piece, "DIFFERENCE", wing_roof_up)
            if u["c0"] <= CANOPY_C < u["c1"]:
                for f in forbid:
                    boolean(piece, "DIFFERENCE", f)
            if HOLLOW and kind in HOLLOW_KINDS:
                keep = []
                if u["label"] and not u["normal"]:
                    # the part number is engraved later: solid wall behind it
                    side = inner_side(u["cells"], wall_cells_c[u["c0"]], union_at(u["c0"]))
                    if side:
                        t = label_obj(u["id"], side[1], side[0], z0 + SOCKET_H + 6.5, coll_t)
                        lv = [v.co for v in t.data.vertices]
                        m = Vector((T_WALL, T_WALL, T_WALL))
                        keep.append((Vector([min(v[k] for v in lv) for k in range(3)]) - m,
                                     Vector([max(v[k] for v in lv) for k in range(3)]) + m))
                        remove(t)
                hollow_walls(piece, u, z0, z1, coll_t, keep)
        elif kind == "canopy":
            H = piece_halfcells(u["cells"], union_at(CANOPY_C - 1), None)
            region = region_object("region", H, cap_z + EPS, u["top"], coll_t)
            piece = duplicate(slab(cap_z, u["top"], "canopy"), u["id"], pcoll)
            boolean(piece, "INTERSECT", region)
            remove(region)
            z0 = cap_z
        elif kind == "roof":
            x_tw = TW_I0 * PITCH
            zA, zB = WING_TOP * BRICK, TOWER_TOP * BRICK
            if u["id"] == "S-01":
                prof = [(-30, zA + EPS), (x_tw - GAP, zA + EPS), (x_tw - GAP, zB),
                        (x_tw - PITCH / 2 - GAP, zB), (x_tw - PITCH / 2 - GAP, 400), (-30, 400)]
                mb = bh.MB()
                mb.prism([(x, -40, z) for x, z in prof], [(x, 240, z) for x, z in prof])
                region = mesh_from(mb, "region", coll_t)
            else:
                region = box_obj("region", (x_tw - PITCH / 2, 260), (-40, 240), (zB + EPS, 400),
                                 coll_t)
            piece = duplicate(roof_src, u["id"], pcoll)
            boolean(piece, "INTERSECT", region, use_self=True)
            remove(region)
            if u["id"] == "S-01" and WING_TOP == CANOPY_C:
                for f in forbid:            # the wing eave would reach over the canopies
                    boolean(piece, "DIFFERENCE", f)
            if HOLLOW:
                keep = []
                clip = ([roof_main("Roof_wing"), src["Gable_west"]] if u["id"] == "S-01"
                        else [roof_main("Roof_tower")])
                hollow_roof(piece, u, z0, coll_t, keep, clip)
        else:   # stairs
            region = region_object("region", cell_halfcells(STAIRS_CELLS), EPS, BRICK - EPS, coll_t)
            piece = duplicate(src["Stairs"], u["id"], pcoll)
            boolean(piece, "INTERSECT", region, use_self=True)
            remove(region)

        # connectors
        if u["socket"] == "slot":
            sub, pins = slot_cavity(u["cells"], z0)
            o = mesh_from(sub, "socket", coll_t)
            boolean(piece, "DIFFERENCE", o)
            remove(o)
            if HOLLOW and u["kind"] in HOLLOW_KINDS:
                pins = hollow_pins(u["cells"], z0, z1)
                o = mesh_from(socket_ribs(u["cells"], z0), "ribs", coll_t)
                boolean(piece, "UNION", o, use_self=True)
                remove(o)
            if pins.verts:
                o = mesh_from(pins, "pins", coll_t)
                boolean(piece, "UNION", o)
                remove(o)
        else:
            mb = round_sockets(u["cells"], z0, u["normal"] if u["socket"] == "teardrop" else None)
            o = mesh_from(mb, "holes", coll_t)
            boolean(piece, "DIFFERENCE", o)
            remove(o)
        if u["studs"]:
            o = mesh_from(studs_mb(u["cells"], z1), "studs", coll_t)
            boolean(piece, "UNION", o)
            remove(o)
        # label with the part number on the inside
        if u["label"]:
            lsize = LABEL_SIZE
            if u["normal"]:
                side, zl = "top", z1 - EPS
            else:
                side = inner_side(u["cells"], wall_cells_c[u["c0"]], union_at(u["c0"]))
                zl = z0 + SOCKET_H + 6.5
            if side:
                if side == "top":
                    t = label_top(u["id"], u["cells"], zl, coll_t)
                else:
                    t = label_obj(u["id"], side[1], side[0], zl, coll_t, lsize)
                lv = [v.co for v in t.data.vertices]
                u["label_box"] = (Vector([min(v[k] for v in lv) for k in range(3)]) - Vector((.3, .3, .3)),
                                  Vector([max(v[k] for v in lv) for k in range(3)]) + Vector((.3, .3, .3)))
                backup = piece.data.copy()
                before = mesh_stats(piece.data)[0]
                boolean(piece, "DIFFERENCE", t)
                remove(t)
                if mesh_stats(piece.data)[0] > before:
                    old = piece.data
                    piece.data = backup
                    bpy.data.meshes.remove(old)
                    u["label"] = False
                else:
                    bpy.data.meshes.remove(backup)
            else:
                u["label"] = False
        if os.environ.get("KIT_DUMP") and u["id"] in os.environ["KIT_DUMP"].split(","):
            os.makedirs(os.path.join(OUT, "debug"), exist_ok=True)
            bpy.ops.object.select_all(action="DESELECT")
            piece.select_set(True)
            bpy.context.view_layer.objects.active = piece
            bpy.ops.wm.stl_export(filepath=os.path.join(OUT, "debug", f"{u['id']}.stl"),
                                  export_selected_objects=True, ascii_format=False)
        u["removed"] = cleanup(piece)
        u["obj"] = piece
        print(f"  {u['id']:5s} {kind:8s} {len(u['cells'])} studs  {time.time() - t0:5.0f} s",
              flush=True)

    for f in forbid:
        remove(f)
    for s in slabs.values():
        remove(s)
    for ob in list(coll_t.objects):
        remove(ob)
    for ob in list(house.objects):
        remove(ob)
    bpy.data.collections.remove(house)

    report = validate(units)
    export(units, report)
    calibration()
    if VARIANT == "light":
        test_bricks()
    single_color()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "kit.blend"))
    render_guide(units)
    plans(units)
    print(f"done in {time.time() - t0:.0f} s")


# ---------------------------------------------------------------- print orientation
def print_matrix(u):
    """Matrix from the position in the house to the print position (no translation)."""
    if u["kind"] == "panel" and u["normal"]:
        n = Vector((u["normal"][0], u["normal"][1], 0))
        return n.rotation_difference(Vector((0, 0, 1))).to_matrix().to_4x4()
    return Matrix.Identity(4)


def printed_mesh(u):
    """Copy of the mesh in print position, moved onto the bed (min = 0)."""
    me = u["obj"].data.copy()
    me.transform(print_matrix(u))
    vs = [v.co for v in me.vertices]
    mn = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
    me.transform(Matrix.Translation(-mn))
    me.update()
    return me


# ---------------------------------------------------------------- validation
def validate(units):
    """Automatic check: mesh, size, overhangs, collisions, build order, stud grip."""
    rep = {}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    trees, boxes = {}, {}
    for u in units:
        ob = u["obj"]
        trees[u["id"]] = BVHTree.FromObject(ob, depsgraph)
        bad, vol, shells = mesh_stats(ob.data)
        me = printed_mesh(u)
        vs = [v.co for v in me.vertices]
        size = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
        # overhangs in print position: faces with a normal more than 45° downwards, off the bed.
        # The ceiling of the stud socket (a 9.5 mm bridge) is counted separately.
        over, bridge = 0.0, 0.0
        if HOLLOW:
            ptree = BVHTree.FromPolygons([v.co.copy() for v in me.vertices],
                                         [tuple(p.vertices) for p in me.polygons])
        for f in me.polygons:
            if f.normal.z < -0.74 and f.center.z > 0.3:
                if HOLLOW and f.normal.z >= -0.82:
                    # inside a hollow part an overhang up to 55° from vertical is fine (the layer
                    # moves by at most 0.29 mm, less than 2/3 of a 0.45 mm line)
                    bridge += f.area
                elif HOLLOW:
                    # a bridge has material on both sides (in X or in Y) at most BRIDGE_MAX away
                    q = Vector(f.center) - Vector((0, 0, 0.2))
                    dirs = ((1, 0, 0), (0, 1, 0))
                    sup = any(all(ptree.ray_cast(q, Vector(d) * sg, BRIDGE_MAX)[0] is not None
                                  for sg in (1, -1)) for d in dirs)
                    # a short overhang (relief, lettering) is fine too: wall less than 0.8 mm away
                    sup = sup or any(ptree.ray_cast(q, Vector(d) * sg, 0.8)[0] is not None
                                     for d in dirs for sg in (1, -1))
                    if sup:
                        bridge += f.area
                    else:
                        over += f.area
                elif u["socket"] in ("slot", "round") and abs(f.center.z - SOCKET_H) < 0.05:
                    bridge += f.area
                else:
                    over += f.area
        bpy.data.meshes.remove(me)
        rep[u["id"]] = dict(non_manifold=bad, volume=round(vol, 1), shells=shells,
                            size=f"{size.x:.1f} x {size.y:.1f} x {size.z:.1f}",
                            too_big=max(size) > BED, overhang_mm2=round(over, 1),
                            bridge_mm2=round(bridge, 1))
        vs = [ob.matrix_world @ Vector(b) for b in ob.bound_box]
        boxes[u["id"]] = (Vector([min(v[k] for v in vs) for k in range(3)]),
                          Vector([max(v[k] for v in vs) for k in range(3)]))
    # thin walls: from each face cast a ray into the part, distance to the opposite face
    thin = {}
    for u in units:
        ob = u["obj"]
        tree = trees[u["id"]]
        worst = []
        lb = u.get("label_box") if u["label"] else None
        for f in ob.data.polygons:
            if f.area < 0.3:
                continue
            if lb and all(lb[0][k] <= f.center[k] <= lb[1][k] for k in range(3)):
                continue                       # engraved part number (cosmetic)
            n = f.normal
            o = Vector(f.center) - n * 0.01
            loc, nrm, idx, dist = tree.ray_cast(o, -n)
            if loc is not None and dist < 0.6:
                worst.append((round(dist + 0.01, 2), tuple(round(c, 1) for c in f.center)))
        if worst:
            thin[u["id"]] = sorted(worst)[:3]
    rep["_thin"] = thin
    # collisions in the assembly (parts may only touch across clearances)
    ids = [u["id"] for u in units]
    collisions = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            (amn, amx), (bmn, bmx) = boxes[a], boxes[b]
            if any(amx[k] < bmn[k] or bmx[k] < amn[k] for k in range(3)):
                continue
            if trees[a].overlap(trees[b]):
                collisions.append((a, b))
    # build order: a part must go on from above; nothing placed earlier may be above it
    order = sorted(units, key=lambda x: (x["order"], x["id"]))
    blocked = []
    for k, u in enumerate(order):
        ob = u["obj"]
        mn, mx = boxes[u["id"]]
        verts = [ob.matrix_world @ v.co for v in ob.data.vertices]
        step = max(1, len(verts) // 800)
        for q in order[:k]:
            qmn, qmx = boxes[q["id"]]
            if qmx.z <= mn.z + 0.05 or any(qmx[i] < mn[i] or mx[i] < qmn[i] for i in range(2)):
                continue
            for v in verts[::step]:
                loc, nrm, idx, dist = trees[q["id"]].ray_cast(v + Vector((0, 0, 0.02)),
                                                              Vector((0, 0, 1)))
                if loc is not None:
                    blocked.append((u["id"], q["id"]))
                    break
    # grip: how many studs below the part fit into its sockets
    studs = {}
    for u in units:
        if u["studs"]:
            for c in conn(u["cells"]):
                studs[(c, u["c1"])] = u["id"]
    for u in units:
        if u["c0"] == 0 and u["kind"] in ("brick", "stairs", "panel"):
            n = len(conn(u["cells"]))         # on the base plate
        else:
            n = sum(1 for c in conn(u["cells"]) if (c, u["c0"]) in studs)
        rep[u["id"]]["held_by_studs"] = n
        rep[u["id"]]["removed"] = u.get("removed")
        rep[u["id"]]["studs"] = len(u["cells"])
    # studs not covered by anything (visible) – for information only
    sockets = {(c, u["c0"]) for u in units for c in conn(u["cells"])}
    free = sorted(k for k in studs if k not in sockets)
    rep["_collisions"] = collisions
    rep["_blocked"] = blocked
    rep["_free_studs"] = free
    print("VALIDATION:")
    print(f"  collisions: {collisions}")
    print(f"  blocked placement: {blocked}")
    print(f"  free (uncovered) studs: {free}")
    print(f"  thin walls < 0.6 mm: {thin}")
    small = [u["id"] for u in units if u["kind"] == "brick" and len(conn(u["cells"])) < 3]
    print(f"  bricks with fewer than 3 studs: {small}")
    for uid, r in rep.items():
        if uid.startswith("_"):
            continue
        flags = []
        if r["non_manifold"]:
            flags.append(f"non-manifold {r['non_manifold']}")
        if r["shells"] != 1:
            flags.append(f"shells {r['shells']}")
        if r["too_big"]:
            flags.append("larger than the print bed")
        if r["overhang_mm2"] > 1:
            flags.append(f"overhang {r['overhang_mm2']} mm²")
        if r["held_by_studs"] == 0:
            flags.append("NOT HELD BY ANY STUDS")
        if r.get("removed"):
            flags.append(f"removed fragments {r['removed']} mm³")
        if flags:
            print(f"  {uid}: " + ", ".join(flags))
    return rep


# ---------------------------------------------------------------- export
KIND_LABEL = {"brick": "brick", "panel": "window/door panel", "bay": "bay windows",
              "canopy": "canopy", "roof": "roof", "stairs": "stairs"}


def export(units, rep):
    stl_dir = os.path.join(OUT, "stl")
    os.makedirs(stl_dir, exist_ok=True)
    for f in os.listdir(stl_dir):
        os.remove(os.path.join(stl_dir, f))
    coll = tmp_coll()
    rows = []
    for u in sorted(units, key=lambda x: (x["order"], x["id"])):
        me = printed_mesh(u)
        tmp = bpy.data.objects.new("export", me)
        coll.objects.link(tmp)
        bpy.ops.object.select_all(action="DESELECT")
        tmp.select_set(True)
        bpy.context.view_layer.objects.active = tmp
        fname = f"{u['id']}.stl"
        bpy.ops.wm.stl_export(filepath=os.path.join(stl_dir, fname),
                              export_selected_objects=True, ascii_format=False)
        remove(tmp)
        r = rep[u["id"]]
        rows.append(dict(part=u["id"], kind=KIND_LABEL[u["kind"]], layer=u["c0"],
                         studs_top=len(conn(u["cells"])) if u["studs"] else 0,
                         sockets_bottom=len(conn(u["cells"])),
                         print_orientation="flat (face up)" if u["kind"] == "panel" and u["normal"]
                         else "as built",
                         print_size_mm=r["size"], file=f"stl/{fname}",
                         non_manifold_edges=r["non_manifold"], overhang_mm2=r["overhang_mm2"],
                         held_by_studs=r["held_by_studs"],
                         label="yes" if u["label"] else "no"))
    with open(os.path.join(OUT, "parts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    plates(units)


PLATE = 240.0         # usable area of the print bed (mm)
PLATE_GAP = 6.0


def plates(units):
    """Lay out the parts in print position on 240×240 mm beds (shelf packing) and save one file per plate."""
    pdir = os.path.join(OUT, "plates")
    os.makedirs(pdir, exist_ok=True)
    for f in os.listdir(pdir):
        os.remove(os.path.join(pdir, f))
    coll = tmp_coll()
    items = []
    for u in units:
        me = printed_mesh(u)
        vs = [v.co for v in me.vertices]
        w, d = max(v.x for v in vs), max(v.y for v in vs)
        if d > w:                                   # longer side along X
            me.transform(Matrix.Rotation(math.pi / 2, 4, "Z"))
            vs = [v.co for v in me.vertices]
            mn = Vector([min(v[k] for v in vs) for k in range(3)])
            me.transform(Matrix.Translation(-mn))
            w, d = d, w
        items.append((u["id"], me, w, d))
    items.sort(key=lambda t: (-t[3], -t[2]))
    boards, cur = [], None
    for uid, me, w, d in items:
        placed = False
        for b in boards:
            # try the current shelf, otherwise a new shelf on the same plate
            if b["x"] + w <= PLATE and b["shelf_y"] + d <= PLATE:
                pos = (b["x"], b["shelf_y"])
                b["x"] += w + PLATE_GAP
                b["shelf_h"] = max(b["shelf_h"], d)
                b["items"].append((uid, me, pos))
                placed = True
                break
            ny = b["shelf_y"] + b["shelf_h"] + PLATE_GAP
            if ny + d <= PLATE and w <= PLATE:
                b["shelf_y"], b["x"], b["shelf_h"] = ny, w + PLATE_GAP, d
                b["items"].append((uid, me, (0.0, ny)))
                placed = True
                break
        if not placed:
            boards.append(dict(x=w + PLATE_GAP, shelf_y=0.0, shelf_h=d, items=[(uid, me, (0.0, 0.0))]))
    lines = []
    for k, b in enumerate(boards, 1):
        objs = []
        for uid, me, (x, y) in b["items"]:
            ob = bpy.data.objects.new(f"plate_{uid}", me)
            coll.objects.link(ob)
            ob.location = (x, y, 0)
            objs.append(ob)
        bpy.ops.object.select_all(action="DESELECT")
        for ob in objs:
            ob.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.wm.stl_export(filepath=os.path.join(pdir, f"plate_{k:02d}.stl"),
                              export_selected_objects=True, ascii_format=False)
        lines.append(f"plate_{k:02d}.stl: " + ", ".join(uid for uid, _, _ in b["items"]))
        for ob in objs:
            remove(ob)
    with open(os.path.join(pdir, "contents.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"  print plates: {len(boards)}")


def calibration():
    """1×3 test bricks: varying socket width and stud diameter (number = count of notches)."""
    global SOCKET_W, STUD_D
    cal_dir = os.path.join(OUT, "calibration")
    os.makedirs(cal_dir, exist_ok=True)
    for f in os.listdir(cal_dir):
        os.remove(os.path.join(cal_dir, f))
    coll = tmp_coll()
    saved = SOCKET_W, STUD_D
    cells = [(0, 0), (1, 0), (2, 0)]
    for num, (sw, sd) in enumerate(((9.3, 9.3), (9.4, 9.35), (9.5, 9.4), (9.6, 9.5)), 1):
        SOCKET_W, STUD_D = sw, sd
        ob = box_obj(f"cal_{num}", (GAP, 3 * PITCH - GAP), (GAP, PITCH - GAP), (EPS, BRICK - EPS),
                     coll)
        sub, pins = slot_cavity(cells, 0)
        o = mesh_from(sub, "s", coll)
        boolean(ob, "DIFFERENCE", o)
        remove(o)
        o = mesh_from(pins, "p", coll)
        boolean(ob, "UNION", o)
        remove(o)
        o = mesh_from(studs_mb(cells, BRICK), "st", coll)
        boolean(ob, "UNION", o)
        remove(o)
        marks = bh.MB()
        for m in range(num):
            x = 1.5 * PITCH - (num - 1) * 2.5 + m * 5
            marks.box((x - 0.8, x + 0.8), (-1, GAP + 0.6), (8, 16))
        o = mesh_from(marks, "m", coll)
        boolean(ob, "DIFFERENCE", o)
        remove(o)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.wm.stl_export(
            filepath=os.path.join(cal_dir, f"calibration_{num}_socket{sw:.1f}_stud{sd:.2f}.stl"),
            export_selected_objects=True, ascii_format=False)
        bad, vol, shells = mesh_stats(ob.data)
        print(f"  calibration {num}: socket {sw} / stud {sd}: non-manifold {bad}, shells {shells}")
        remove(ob)
    SOCKET_W, STUD_D = saved


def test_bricks():
    """Plain hollow 2×2, 2×3 and 2×4 bricks with walls of 0.9 mm (2 perimeters, the light kit) and
    1.3 mm (3 perimeters), the thickness engraved on the side: print them to try the fit and the
    strength before printing the whole light kit. Each brick is built like a hollow brick of the
    kit (socket ribs, hollow pins, ring studs); test_bricks_plate.stl holds all six."""
    global T_WALL, T_TOP
    tdir = os.path.join(OUT, "test_bricks")
    os.makedirs(tdir, exist_ok=True)
    for f in os.listdir(tdir):
        os.remove(os.path.join(tdir, f))
    coll = tmp_coll()
    saved = T_WALL, T_TOP, bh.OPENINGS
    bh.OPENINGS = []                       # no facade here: nothing to keep solid
    plate = []
    for row, t in enumerate((0.9, 1.3)):
        T_WALL = T_TOP = t
        for col, n in enumerate((2, 3, 4)):
            cells = [(i, j) for i in range(n) for j in range(2)]
            name = f"test_{n}x2_wall{t:.1f}"
            ob = box_obj(name, (GAP, n * PITCH - GAP), (GAP, 2 * PITCH - GAP), (EPS, BRICK - EPS),
                         coll)
            # the thickness on the front (-y) side, solid wall behind it
            lab = label_obj(f"{t:.1f}", [(i, 0) for i in range(n)], (0, -1), SOCKET_H + 6.5, coll)
            lv = [v.co for v in lab.data.vertices]
            klo = [min(v[k] for v in lv) - t for k in range(3)]
            khi = [max(v[k] for v in lv) + t for k in range(3)]
            cav = box_obj("cavity", (GAP + t, n * PITCH - GAP - t), (GAP + t, 2 * PITCH - GAP - t),
                          (-1, BRICK - t), coll)
            keep = box_obj("keep", (klo[0], khi[0]), (-1, khi[1]), (klo[2], khi[2]), coll)
            boolean(cav, "DIFFERENCE", keep)
            remove(keep)
            boolean(ob, "DIFFERENCE", cav)
            remove(cav)
            sub, _ = slot_cavity(cells, 0)
            for mb, op in ((sub, "DIFFERENCE"), (socket_ribs(cells, 0), "UNION"),
                           (hollow_pins(cells, 0, BRICK), "UNION"), (studs_mb(cells, BRICK), "UNION")):
                o = mesh_from(mb, "part", coll)
                boolean(ob, op, o, use_self=op == "UNION")
                remove(o)
            boolean(ob, "DIFFERENCE", lab)
            remove(lab)
            cleanup(ob)
            bad, vol, shells = mesh_stats(ob.data)
            print(f"  {name}: non-manifold {bad}, shells {shells}, {vol / 1000 * 1.24:.1f} g solid")
            bpy.ops.object.select_all(action="DESELECT")
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob
            bpy.ops.wm.stl_export(filepath=os.path.join(tdir, name + ".stl"),
                                  export_selected_objects=True, ascii_format=False)
            cp = duplicate(ob, name + "_p", coll)
            cp.data.transform(Matrix.Translation(Vector((col * 75, row * 45, 0))))
            plate.append(cp)
            remove(ob)
    bpy.ops.object.select_all(action="DESELECT")
    for cp in plate:
        cp.select_set(True)
    bpy.context.view_layer.objects.active = plate[0]
    bpy.ops.wm.stl_export(filepath=os.path.join(tdir, "test_bricks_plate.stl"),
                          export_selected_objects=True, ascii_format=False)
    for cp in plate:
        remove(cp)
    T_WALL, T_TOP, bh.OPENINGS = saved


# ---------------------------------------------------------------- assembly guide
def single_color():
    """Single filament colour: the same colour for all materials."""
    for m in bpy.data.materials:
        rgb = (0.86, 0.84, 0.80)
        m.diffuse_color = (*rgb, 1)
        if m.use_nodes and m.node_tree.nodes.get("Principled BSDF"):
            m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*rgb, 1)
            m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6


def render_guide(units):
    guide_dir = os.path.join(OUT, "guide")
    os.makedirs(guide_dir, exist_ok=True)
    for f in os.listdir(guide_dir):
        os.remove(os.path.join(guide_dir, f))
    bh.setup_render(ground_size=900, ground_at=(110, 90, -0.2), sun_energy=3.0)
    bpy.data.objects["Ground"].data.materials[0] = bh.material("Ground_guide", (0.25, 0.42, 0.22))
    target = (110, 90, 85)
    garden = (-190, -300, 230)
    street = (-150, 470, 230)
    for name, limit in GUIDE_STEPS:
        for u in units:
            u["obj"].hide_render = u["order"] > limit
        bh.render_view(guide_dir, name, garden, target=target, clip_end=5000)
    for u in units:
        u["obj"].hide_render = False
    bh.render_view(guide_dir, "finished_street", street, target=target, clip_end=5000)
    bh.render_view(guide_dir, "finished_garden", (40, -330, 150), target=(110, 90, 80),
                   clip_end=5000)
    bh.render_view(guide_dir, "finished_east", (480, -120, 200), target=target, clip_end=5000)
    for u in units:
        u["obj"].location.z = u["order"] * 26
    bh.render_view(guide_dir, "exploded", (-480, -640, 640), target=(110, 90, 230),
                   clip_end=5000)
    for u in units:
        u["obj"].location.z = 0


def plans(units):
    """SVG layer plans with part numbers."""
    guide_dir = os.path.join(OUT, "guide")
    s = 26
    pal = ["#e8c07a", "#9fc5e8", "#b6d7a8", "#f4cccc", "#d9d2e9", "#ffe599", "#c9daf8", "#fce5cd"]
    xs, ys = list(PLAN_XS), list(PLAN_YS)
    W, H = len(xs) * s + 40, len(ys) * s + 70
    X = lambda i: 20 + (i - xs[0]) * s
    Y = lambda j: 50 + (ys[-1] - j) * s
    for c in range(COURSES):
        us = [u for u in units if u["kind"] in ("brick", "panel", "bay", "stairs")
              and u["c0"] <= c < max(u["c1"], u["c0"] + 1)]
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
               f'font-family="sans-serif">', f'<rect width="{W}" height="{H}" fill="#fff"/>',
               f'<text x="20" y="28" font-size="17" font-weight="bold">Layer {c} '
               f'(height {c * BRICK:.1f}–{(c + 1) * BRICK:.1f} mm) — north (street) at the top</text>']
        for i in xs:
            for j in ys:
                out.append(f'<circle cx="{X(i) + s / 2}" cy="{Y(j) + s / 2}" r="2" fill="#ccc"/>')
        for k, u in enumerate(us):
            dash = ' stroke-dasharray="3,2"' if u["c0"] < c else ""
            col = "#dddddd" if u["kind"] in ("panel", "bay") else pal[k % len(pal)]
            for i, j in u["cells"]:
                out.append(f'<rect x="{X(i) + 1}" y="{Y(j) + 1}" width="{s - 2}" height="{s - 2}" '
                           f'fill="{col}" stroke="#444"{dash}/>')
            ci = sum(cc[0] for cc in u["cells"]) / len(u["cells"])
            cj = sum(cc[1] for cc in u["cells"]) / len(u["cells"])
            out.append(f'<text x="{X(ci) + s / 2}" y="{Y(cj) + s / 2 + 4}" font-size="9" '
                       f'text-anchor="middle">{u["id"]}</text>')
        out.append("</svg>")
        with open(os.path.join(guide_dir, f"layer_plan_{c}.svg"), "w", encoding="utf-8") as f:
            f.write("\n".join(out))


if __name__ == "__main__":
    main()
