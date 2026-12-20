"""Simplified model of the villa "Blaženka" (Dobřichovice), later converted into a Duplo kit.

Usage:  blender -b -P house/build_house.py -- house

Coordinates in metres: X = east, Y = north (street), Z = up, 0 = ground level.
Sources: the original building plan (ground floor plan, section A-B, street elevation),
a site plan from the architects' SketchUp study, and photographs.

All dimensions live in REAL; other dimension sets (e.g. snapped to the Duplo grid
in kit/build_kit.py) are passed to build().
"""
import math
import os
import random
import sys
from types import SimpleNamespace

import bmesh
import bpy
from mathutils import Vector

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# ---------------------------------------------------------------- dimensions
REAL = SimpleNamespace(
    PLINTH=1.0,            # stone plinth (ground floor ~1.1 m above ground)
    BAND1=(4.00, 4.12),    # cornice band above the ground-floor windows
    BAND2=(4.85, 4.97),    # string course below the first-floor windows (lettering band in between)
    LW_EAVE=5.0,           # eave of the lower wing (tall attic knee wall)
    LW_RIDGE=8.6,
    LW_KNEE=7.2,           # height of the west gable wall, half-hip above it
    TW_EAVE=7.2,           # tower eave (2 storeys)
    TW_PITCH=math.radians(44),
    HALF_HIP_PITCH=math.radians(45),
    OVERHANG=0.3,
    TW_X=(5.66, 10.86),    # tower 5.20 m
    TW_Y=(0.0, 10.30),
    LW_X=(0.0, 5.66),      # wing 5.66 m
    LW_Y=(0.70, 10.00),    # set back 0.70 m from the garden side, 0.30 m from the street side
    NOTCH=(1.10, 3.80),    # notch in the SW corner (x, y)
    PORCH_X=(3.76, 5.66),  # later porch built in place of the outdoor staircase
    PORCH_Y=(-1.90, 0.70),
    PORCH_H=4.0,
    BAY_Y=(1.25, 4.25),    # bay window on the east wall of the tower
    BAY_D=0.80,
    BAY_DIAG=0.60,
    BAY_H=4.0,
    GF=(2.0, 3.7),         # ground-floor windows (sill, head)
    FF=(5.05, 6.65),       # first-floor windows
    RECESS=0.15,
    FRAME_BAR=0.06,
    STAIRS_Y=(-1.30, -0.10),
    STAIR_STEP=0.30,
    STONE=(0.42, 0.035, 0.035),   # stone size, joint, projection
    TEXT_SIZE=0.52,
    TEXT_DEPTH=0.02,
    FINIAL_R=(0.05, 0.12),
    TW_DORMER_LIP=0.03,    # how far the tower dormer roof overhangs its front
    LW_ROOF_N=None,        # north edge of the wing roof (None = tower face, so it does not overhang)
    SURROUND=0.12,         # window surround width
    SILL_EXT=0.18,         # sill overhang beyond the window
    HEAD_EXT=0.20,         # window head cornice overhang
    THROUGH_DEPTH=0.9,     # depth of through windows (more than the part's wall thickness)
    CAP_T=0.2,             # thickness of the porch and bay caps
    CAP_Z0=-0.03,          # bottom of the caps relative to the wall top (negative = sunk in)
    DORMER_OVH=(0.15, 0.12),  # dormer roof overhang at the front and sides
    WINDOW_LAYOUT=None,    # function ctx -> list of windows; None = real-life layout
)

# rectangles of windows and lettering on the facades (used later when splitting into parts,
# so that seams do not cut through windows)
FEATURES = []


# ---------------------------------------------------------------- helper classes
class Face:
    """Local frame of a vertical wall: u = along the wall, z = height, d = outward from the wall."""

    def __init__(self, p0, t, n):
        self.p0, self.t, self.n = p0, t, n

    @staticmethod
    def y(c, s):
        return Face((0.0, c), (1.0, 0.0), (0.0, s))

    @staticmethod
    def x(c, s):
        return Face((c, 0.0), (0.0, 1.0), (s, 0.0))

    @staticmethod
    def seg(a, b):
        """Edge a->b of a CCW polygon, normal pointing out; u is measured from a."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        return Face(a, (dx / ln, dy / ln), (dy / ln, -dx / ln)), ln

    def pt(self, u, z, d):
        return (self.p0[0] + u * self.t[0] + d * self.n[0],
                self.p0[1] + u * self.t[1] + d * self.n[1], z)


class MB:
    """Geometry collector that becomes a single object with multiple materials."""

    def __init__(self):
        self.verts, self.faces, self.fmat = [], [], []

    def prism(self, bottom, top, mat=0):
        n = len(bottom)
        o = len(self.verts)
        self.verts += list(bottom) + list(top)
        self.faces.append([o + i for i in range(n)][::-1])
        self.faces.append([o + n + i for i in range(n)])
        for i in range(n):
            j = (i + 1) % n
            self.faces.append([o + i, o + j, o + n + j, o + n + i])
        self.fmat += [mat] * (n + 2)

    def loft(self, rings, mat=0):
        """Solid lofted through horizontal rings [(polygon, z), ...] with equal vertex counts."""
        n = len(rings[0][0])
        o = len(self.verts)
        for poly, z in rings:
            self.verts += [(x, y, z) for x, y in poly]
        self.faces.append([o + i for i in range(n)][::-1])
        self.faces.append([o + (len(rings) - 1) * n + i for i in range(n)])
        for r in range(len(rings) - 1):
            a, b = o + r * n, o + (r + 1) * n
            for i in range(n):
                j = (i + 1) % n
                self.faces.append([a + i, a + j, b + j, b + i])
        self.fmat += [mat] * (2 + n * (len(rings) - 1))

    def vprism(self, poly, z0, z1, mat=0):
        self.prism([(x, y, z0) for x, y in poly], [(x, y, z1) for x, y in poly], mat)

    def box(self, x, y, z, mat=0):
        self.vprism([(x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1])], z[0], z[1], mat)

    def cylinder(self, cx, cy, r, z0, z1, seg=32, mat=0):
        self.vprism([(cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg))
                     for i in range(seg)], z0, z1, mat)

    def tube(self, cx, cy, r_out, r_in, z0, z1, seg=32, mat=0):
        """Hollow cylinder (annulus extruded upwards)."""
        o = len(self.verts)
        ring = lambda r, z: [(cx + r * math.cos(2 * math.pi * i / seg),
                              cy + r * math.sin(2 * math.pi * i / seg), z) for i in range(seg)]
        self.verts += ring(r_out, z0) + ring(r_out, z1) + ring(r_in, z0) + ring(r_in, z1)
        ob, ot, ib, it = o, o + seg, o + 2 * seg, o + 3 * seg
        for i in range(seg):
            j = (i + 1) % seg
            self.faces += [[ob + i, ob + j, ot + j, ot + i], [ib + j, ib + i, it + i, it + j],
                           [ot + i, ot + j, it + j, it + i], [ob + j, ob + i, ib + i, ib + j]]
            self.fmat += [mat] * 4

    def lprism(self, face, poly_uz, d0, d1, mat=0):
        """Prism from a polygon in the wall plane (u, z), extruded from d0 to d1."""
        self.prism([face.pt(u, z, d0) for u, z in poly_uz],
                   [face.pt(u, z, d1) for u, z in poly_uz], mat)

    def lbox(self, face, u, z, d, mat=0):
        self.lprism(face, [(u[0], z[0]), (u[1], z[0]), (u[1], z[1]), (u[0], z[1])], d[0], d[1], mat)

    def build(self, name, mats, coll):
        me = bpy.data.meshes.new(name)
        me.from_pydata([Vector(v) for v in self.verts], [], self.faces)
        for f, m in zip(me.polygons, self.fmat):
            f.material_index = m
        me.validate()
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        return ob


def obj(name, mats, coll, fill):
    mb = MB()
    fill(mb)
    return mb.build(name, mats if isinstance(mats, list) else [mats], coll)


def _normal(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy)
    return (dy / ln, -dx / ln)


def offset_poly(poly, d):
    """Offset a CCW polygon outwards by d (sharp corners)."""
    out = []
    n = len(poly)
    for i in range(n):
        p, a, b = poly[i], poly[i - 1], poly[(i + 1) % n]
        n1, n2 = _normal(a, p), _normal(p, b)
        k = 1 + n1[0] * n2[0] + n1[1] * n2[1]
        out.append((p[0] + d * (n1[0] + n2[0]) / k, p[1] + d * (n1[1] + n2[1]) / k))
    return out


def material(name, rgb, rough=0.8):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1.0)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    return m


def make_manifold(me, dist=1e-5):
    """Merge duplicate vertices (text-to-mesh conversion leaves seams unwelded)."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=dist)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()


def split_plinth(ob, z):
    """Bisect the mass at plinth height and assign the plinth material (index 1) to the faces below."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                           plane_co=(0, 0, z), plane_no=(0, 0, 1))
    for f in bm.faces:
        f.material_index = 1 if f.calc_center_median().z < z else 0
    bm.to_mesh(ob.data)
    bm.free()


def apply_boolean(target, operation, operand=None, collection=None, use_self=False):
    mod = target.modifiers.new("bool", "BOOLEAN")
    mod.operation = operation
    mod.solver = "EXACT"
    mod.material_mode = "TRANSFER"
    mod.use_self = use_self
    if collection is not None:
        mod.operand_type = "COLLECTION"
        mod.collection = collection
    else:
        mod.object = operand
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)


# ---------------------------------------------------------------- stone plinth
def clip(poly, a, b, c):
    """Clip a convex polygon by the half-plane a*u + b*z <= c."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        fp, fq = a * p[0] + b * p[1] - c, a * q[0] + b * q[1] - c
        if fp <= 0:
            out.append(p)
        if fp * fq < 0:
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def edge_distance(q, a, b):
    """Distance of a point from the line ab."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    return abs(dx * (q[1] - a[1]) - dz * (q[0] - a[0])) / math.hypot(dx, dz)


def clean_convex(poly, tol=0.01):
    """CCW convex polygon without duplicate or nearly collinear points (None if degenerate)."""
    if polygon_area(poly) < 0:
        poly = poly[::-1]
    changed = True
    while changed and len(poly) >= 3:
        changed = False
        for k in range(len(poly)):
            a, p, b = poly[k - 1], poly[k], poly[(k + 1) % len(poly)]
            if math.dist(a, p) < tol or abs((p[0] - a[0]) * (b[1] - a[1]) -
                                            (p[1] - a[1]) * (b[0] - a[0])) < tol * tol:
                poly = poly[:k] + poly[k + 1:]
                changed = True
                break
    return poly if len(poly) >= 3 and polygon_area(poly) > 1e-3 else None


def point_in_convex(q, poly):
    """Is the point inside the convex CCW polygon?"""
    return all((b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0]) > 0
               for a, b in zip(poly, poly[1:] + poly[:1]))


def polygon_area(poly):
    return 0.5 * sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))


def stones(mb, face, length, z0, z1, n_mats, size, gap, depth):
    """Irregular (Voronoi) stones on a wall segment."""
    cols = max(1, round(length / size))
    rows = max(1, round((z1 - z0) / (size * 0.8)))
    cw, rh = length / cols, (z1 - z0) / rows
    pts = [((i + 0.5 + random.uniform(-0.35, 0.35)) * cw,
            z0 + (j + 0.5 + random.uniform(-0.3, 0.3)) * rh)
           for i in range(cols) for j in range(rows)]
    rect = [(0, z0), (length, z0), (length, z1), (0, z1)]
    for p in pts:
        cell = rect
        for q in pts:
            if q is p or abs(q[0] - p[0]) > 3 * cw:
                continue
            a, b = q[0] - p[0], q[1] - p[1]
            ln = math.hypot(a, b)
            mx, mz = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            cell = clip(cell, a, b, a * mx + b * mz - gap / 2 * ln)
            if len(cell) < 3:
                break
        # keep clear of the segment ends so stones do not stick out past the corner
        for a, b, c in ((-1, 0, -gap / 2), (1, 0, length - gap / 2),
                        (0, -1, -(z0 + gap / 2)), (0, 1, z1 - gap / 2)):
            if len(cell) >= 3:
                cell = clip(cell, a, b, c)
        if len(cell) >= 3:
            # the stone starts 2 cm inside the wall so it merges with it (touching faces would leave
            # a separate shell); the front is smaller by the depth, so the sides are bevelled
            # at 45 degrees (prints without overhangs)
            dep = depth * random.uniform(0.7, 1.2)
            cell = clean_convex(cell)
            if cell is None:
                continue
            # front = copy scaled about the centroid; every edge is inset by at least the stone
            # depth, so the sides are steeper than 45 degrees
            cu = sum(p[0] for p in cell) / len(cell)
            cz = sum(p[1] for p in cell) / len(cell)
            r_min = min(edge_distance((cu, cz), a, b) for a, b in zip(cell, cell[1:] + cell[:1]))
            k = 1 - (dep + 0.02) / r_min        # include the embedded part so the side is >= 45 degrees
            if k < 0.35:
                continue
            front = [(cu + (u - cu) * k, cz + (z - cz) * k) for u, z in cell]
            mb.prism([face.pt(u, z, -0.02) for u, z in cell],
                     [face.pt(u, z, dep) for u, z in front], random.randrange(n_mats))


# ---------------------------------------------------------------- windows
class Windows:
    def __init__(self, D, cut_coll, m_glass, m_wall, only_colls=None):
        self.D = D
        self.cut_coll, self.m_glass, self.m_wall = cut_coll, m_glass, m_wall
        self.only_colls = only_colls or {}   # cutters that belong to a single mass only (bay)
        self.frames = MB()    # frames, mullions and transoms
        self.trims = MB()     # surrounds, sills, window head cornices
        self.n = 0

    def _cutter(self, face, poly_uz, depth, mat, only=None):
        mb = MB()
        mb.lprism(face, poly_uz, -depth, 0.4)
        self.n += 1
        mb.build(f"cut_{self.n}", [mat], self.only_colls[only] if only else self.cut_coll)

    def add(self, face, u, z, w, *, surround=True, head=False, transom=True, door=False,
            through=False, depth=None, only=None, rail=0.0, recess=None):
        """Window or door. through=True: opening through the whole wall and a full-depth frame
        (for parts printed flat or upright without floating transoms)."""
        z0, z1 = z
        h = w / 2
        D = self.D
        FEATURES.append((face, u - h - 0.2, u + h + 0.2, z0 - 0.15, z1 + 0.3))
        depth = depth or (D.THROUGH_DEPTH if through else (recess or D.RECESS))
        # rail = solid bottom frame rail: the opening starts higher (above the stud cavities)
        self._cutter(face, [(u - h, z0 + rail), (u + h, z0 + rail), (u + h, z1), (u - h, z1)],
                     depth, self.m_glass, only)
        f, b = self.frames, D.FRAME_BAR
        # the frame reaches the bottom of the opening, so nothing floats in the air;
        # horizontal bars are shifted slightly so faces do not overlap
        lip = min(0.05, depth / 3)          # in a shallow recess the frame must not be thin
        d = (-depth, -lip)
        dh = (-depth + 0.005, -lip + 0.005)
        # the frame is sunk 1 cm into the reveal instead of just touching it (clean mesh for printing)
        k = 0.01
        f.lbox(face, (u - h - k, u - h + b), (z0 - k, z1 + k), d)
        f.lbox(face, (u + h - b, u + h + k), (z0 - k, z1 + k), d)
        f.lbox(face, (u - h - k, u + h + k), (z1 - b, z1 + k), dh)
        f.lbox(face, (u - h - k, u + h + k), (z0 - k, z0 + b), dh)
        if w > 0.6 and not door:
            f.lbox(face, (u - b / 2, u + b / 2), z, d)
        if transom and z1 - z0 > 1.0:
            zt = z0 + 0.68 * (z1 - z0)
            f.lbox(face, (u - h - k, u + h + k), (zt - b / 2, zt + b / 2), dh)
        if surround:
            t, s = self.trims, D.SURROUND
            s_d = (-0.02, 0.045)      # sunk into the wall so they merge with it
            t.lbox(face, (u - h - s, u - h), (z0, z1), s_d)
            t.lbox(face, (u + h, u + h + s), (z0, z1), s_d)
            t.lbox(face, (u - h - s, u + h + s), (z1, z1 + s), (-0.02, 0.05))
            if not door:
                t.lbox(face, (u - h - D.SILL_EXT, u + h + D.SILL_EXT), (z0 - 0.1, z0),
                       (-0.02, 0.09))
            if head:
                t.lbox(face, (u - h - D.HEAD_EXT, u + h + D.HEAD_EXT), (z1 + s, z1 + s + 0.12),
                       (-0.02, 0.08))

    def niche(self, face, u, z, w, depth=0.08):
        """Blind niche (recessed plaster) in a coupled window."""
        h = w / 2
        FEATURES.append((face, u - h - 0.1, u + h + 0.1, z[0], z[1]))
        self._cutter(face, [(u - h, z[0]), (u + h, z[0]), (u + h, z[1]), (u - h, z[1])],
                     depth, self.m_wall)

    def lunette(self, face, u, zb, r):
        """Semicircular lunette window."""
        poly = [(u + r * math.cos(math.pi * i / 12), zb + r * math.sin(math.pi * i / 12))
                for i in range(13)]
        self._cutter(face, poly, self.D.RECESS, self.m_glass)
        b = self.D.FRAME_BAR
        self.frames.lbox(face, (u - b / 2, u + b / 2), (zb, zb + r), (-0.10, -0.05))


# ---------------------------------------------------------------- roofs
def lw_roof(mb, x0, x1, ys, yn, ze, zr, zk, hip_pitch):
    """Gable roof of the wing, ridge along X, half-hip at the west end (x0)."""
    ym = (ys + yn) / 2
    tan_side = (zr - ze) / (ym - ys)
    w = (zr - zk) / tan_side
    run = (zr - zk) / math.tan(hip_pitch)
    v = [(x0, ys, ze), (x1, ys, ze), (x1, yn, ze), (x0, yn, ze),
         (x0, ym - w, zk), (x0, ym + w, zk), (x0 + run, ym, zr), (x1, ym, zr)]
    o = len(mb.verts)
    mb.verts += v
    for f in ([0, 3, 2, 1], [0, 1, 7, 6, 4], [3, 5, 6, 7, 2], [0, 4, 5, 3], [4, 6, 5], [1, 2, 7]):
        mb.faces.append([o + i for i in f])
        mb.fmat.append(0)


def hip_roof_y(mb, x, y, ze, pitch):
    """Hip roof with the ridge along Y; returns the ridge height and its end points."""
    W, L = x[1] - x[0], y[1] - y[0]
    a = W / 2
    R = a * math.tan(pitch)
    v = [(0, 0, 0), (W, 0, 0), (W, L, 0), (0, L, 0), (a, a, R), (a, L - a, R)]
    o = len(mb.verts)
    mb.verts += [(x[0] + p[0], y[0] + p[1], ze + p[2]) for p in v]
    for f in ([0, 3, 2, 1], [0, 1, 4], [2, 3, 5], [1, 2, 5, 4], [3, 0, 4, 5]):
        mb.faces.append([o + i for i in f])
        mb.fmat.append(0)
    return ze + R, (y[0] + a, y[1] - a)


# ---------------------------------------------------------------- window layout
def default_layout(c):
    """Real-life window layout. Returns a list of ("window", face, u, (z0, z1), width, options),
    ("niche", face, u, (z0, z1), width) and ("lunette", face, u, z_bottom, radius)."""
    D, e = c["D"], c["e"]
    GF, FF = D.GF, D.FF
    W = []

    def win(face, u, z, w, **kw):
        W.append(("window", face, u, z, w, kw))
    lw_at = c["lw_at"]
    # north (street): tower, coupled kitchen window with a blind niche, pantry window
    win(c["N_tw"], c["xe"], GF, 1.1, head=True)
    win(c["N_tw"], c["xe"], FF, 1.05)
    win(c["N_lw"], lw_at(0.671), GF, 0.85, head=True)
    W.append(("niche", c["N_lw"], lw_at(0.505), (GF[0] + 0.05, GF[1]), 0.55))
    win(c["N_lw"], lw_at(0.339), GF, 0.85, head=True)
    # south (garden)
    win(c["S_tw"], c["xe"], GF, 1.1, head=True)
    win(c["S_tw"], c["xe"], FF, 1.05)
    for f in (0.376, 0.808):
        win(c["S_lw"], c["NOTCH_X"] + f * (c["PORCH_X"][0] - c["NOTCH_X"]), GF, 0.6, transom=False)
    pc = sum(c["PORCH_X"]) / 2
    win(c["S_po"], pc, (GF[0], GF[1] - 0.2), 1.1)
    win(c["S_po"], pc, (0.0, 0.85), 0.7, surround=False, transom=False, door=True)
    win(c["W_po"], c["PORCH_Y"][0] + 1.2, (D.PLINTH, 3.2), 0.9, transom=False, door=True)
    # east: one ground-floor window, two upstairs, bay with three windows
    TW_Y = c["TW_Y"]
    ye = TW_Y[0] + 0.748 * (TW_Y[1] - TW_Y[0])
    win(c["E_tw"], ye, GF, 1.1, head=True)
    win(c["E_tw"], ye, FF, 1.05)
    win(c["E_tw"], c["bay_c"], FF, 1.05)
    W.extend(bay_windows(c))
    # west: pantry window and two gable windows
    LW_Y = c["LW_Y"]
    win(c["W_lw"], LW_Y[0] + 0.817 * (LW_Y[1] - LW_Y[0]), GF, 0.6, transom=False)
    W.extend(roof_windows(c))
    return W


def bay_windows(c, through=False):
    """The three bay windows (two narrow ones on the angled walls, one at the front); they cut the bay only."""
    D, BAY = c["D"], c["BAY"]
    diag_w = min(0.45, math.hypot(D.BAY_D, D.BAY_DIAG) - 0.4)
    out = []
    for k, (a, b, w) in enumerate(((BAY[0], BAY[1], diag_w), (BAY[1], BAY[2], 0.95),
                                   (BAY[2], BAY[3], diag_w))):
        face, ln = Face.seg(a, b)
        kw = dict(surround=False, through=through, only="bay")
        if through and k != 1:
            kw["depth"] = 2 * D.BAY_D      # an angled window must pass through the full depth of the bay
        out.append(("window", face, ln / 2, D.GF, w, kw))
    return out


def roof_windows(c):
    """Gable windows, dormer windows and the lunettes in the small tower dormers."""
    e, ym = c["e"], c["ym"]
    no = dict(surround=False, transom=False)
    out = [("window", c["W_lw"], ym - 0.7, (e + 0.6, e + 1.6), 0.55, dict(transom=False)),
           ("window", c["W_lw"], ym + 0.7, (e + 0.6, e + 1.6), 0.55, dict(transom=False)),
           ("window", Face.y(c["dny"][0], 1), c["dnc"], (e + 0.85, e + 1.45), 0.8, no),
           ("window", Face.y(c["dsy"][0], -1), c["dsc"], (e + 0.95, e + 1.65), 0.85, no)]
    for yf, s in c["tw_dormer_y"]:
        out.append(("lunette", Face.y(yf, s), c["xe"], c["tw_dormer_z0"] + 0.08, 0.33))
    return out


# ---------------------------------------------------------------- build
def build(D=REAL):
    """Build the house into the "House" collection (the previous scene is discarded)."""
    random.seed(7)
    FEATURES.clear()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    house = bpy.data.collections.new("House")
    scene.collection.children.link(house)
    cut = bpy.data.collections.new("Window_cuts")
    scene.collection.children.link(cut)

    m_wall = material("Plaster", (0.80, 0.68, 0.48))
    m_trim = material("Cornices", (0.88, 0.80, 0.64))
    m_roof = material("Roof_tile", (0.55, 0.20, 0.13))
    m_mortar = material("Plinth_mortar", (0.52, 0.50, 0.46))
    m_stone = [material("Stone_1", (0.42, 0.38, 0.34)), material("Stone_2", (0.50, 0.44, 0.38)),
               material("Stone_3", (0.36, 0.34, 0.33))]
    m_glass = material("Glass", (0.10, 0.13, 0.16), 0.2)
    m_frame = material("Frames", (0.92, 0.90, 0.85))
    m_brick = material("Chimney", (0.62, 0.36, 0.24))
    m_metal = material("Sheet_metal", (0.25, 0.27, 0.28), 0.4)
    o = D.OVERHANG
    TW_X, TW_Y, LW_X, LW_Y = D.TW_X, D.TW_Y, D.LW_X, D.LW_Y
    PORCH_X, PORCH_Y = D.PORCH_X, D.PORCH_Y
    NOTCH_X, NOTCH_Y = D.NOTCH
    xe = (TW_X[0] + TW_X[1]) / 2
    lw_w = LW_X[1] - LW_X[0]
    BAY = [(TW_X[1], D.BAY_Y[0]), (TW_X[1] + D.BAY_D, D.BAY_Y[0] + D.BAY_DIAG),
           (TW_X[1] + D.BAY_D, D.BAY_Y[1] - D.BAY_DIAG), (TW_X[1], D.BAY_Y[1])]
    bay_c = sum(D.BAY_Y) / 2

    # --- wall masses (plaster; below PLINTH = plinth mortar)
    lw_poly = [(LW_X[0], NOTCH_Y), (NOTCH_X, NOTCH_Y), (NOTCH_X, LW_Y[0]),
               (LW_X[1], LW_Y[0]), (LW_X[1], LW_Y[1]), (LW_X[0], LW_Y[1])]
    tw_poly = [(TW_X[0], TW_Y[0]), (TW_X[1], TW_Y[0]), (TW_X[1], TW_Y[1]), (TW_X[0], TW_Y[1])]
    porch_poly = [(PORCH_X[0], PORCH_Y[0]), (PORCH_X[1], PORCH_Y[0]),
                  (PORCH_X[1], PORCH_Y[1]), (PORCH_X[0], PORCH_Y[1])]

    def walls_of(name, poly, h):
        ob = obj(name, [m_wall, m_mortar], house, lambda mb: mb.vprism(poly, 0, h))
        split_plinth(ob, D.PLINTH)
        return ob

    lw = walls_of("Wing_west", lw_poly, D.LW_EAVE)
    tw = walls_of("Tower_east", tw_poly, D.TW_EAVE)
    porch = walls_of("Porch", porch_poly, D.PORCH_H)
    bay = walls_of("Bay", BAY, D.BAY_H)

    # west gable wall (below the half-hip)
    ys_r = LW_Y[0] - o
    yn_r = D.LW_ROOF_N if D.LW_ROOF_N is not None else TW_Y[1] - 0.02
    ym = (ys_r + yn_r) / 2
    tan_side = (D.LW_RIDGE - D.LW_EAVE) / (ym - ys_r)
    wk = (D.LW_RIDGE - D.LW_KNEE) / tan_side
    gable_pts = lambda x: [(x, LW_Y[0], D.LW_EAVE - 0.01), (x, LW_Y[1], D.LW_EAVE - 0.01),
                           (x, ym + wk, D.LW_KNEE), (x, ym - wk, D.LW_KNEE)]
    gable = obj("Gable_west", m_wall, house, lambda mb: mb.prism(gable_pts(0), gable_pts(0.8)))
    walls = [lw, tw, porch, bay, gable]

    # --- cornices: plinth cap, string courses, eave cornices, porch and bay cap slabs
    def chamfered(mb, poly, d, z0, z1):
        """Cornice with its underside chamfered at 45 degrees (prints without supports)."""
        mb.loft([(offset_poly(poly, -0.02), z0), (offset_poly(poly, d), z0 + d + 0.02),
                 (offset_poly(poly, d), z1)])

    def cornices(mb):
        # plinth cap and lower string course start at the bottom of the layer (on the build plate)
        for poly in (lw_poly, tw_poly, BAY):
            mb.vprism(offset_poly(poly, 0.07), D.PLINTH, D.PLINTH + 0.12)
        for poly in (lw_poly, tw_poly):
            mb.vprism(offset_poly(poly, 0.06), *D.BAND1)
        chamfered(mb, tw_poly, 0.06, *D.BAND2)
        chamfered(mb, lw_poly, 0.08, D.LW_EAVE - 0.18, D.LW_EAVE)
        chamfered(mb, tw_poly, 0.10, D.TW_EAVE - 0.2, D.TW_EAVE)
        mb.vprism(offset_poly(porch_poly, 0.12), D.PORCH_H + D.CAP_Z0, D.PORCH_H + D.CAP_T)
        mb.vprism(offset_poly(BAY, 0.12), D.BAY_H + D.CAP_Z0, D.BAY_H + D.CAP_T)
    obj("Cornices", m_trim, house, cornices)

    # --- stone plinth (visible wall segments only)
    def plinth_stones(mb):
        segs = [
            ((TW_X[0], TW_Y[0]), (TW_X[1], TW_Y[0])), ((TW_X[1], TW_Y[1]), (TW_X[0], TW_Y[1])),
            ((TW_X[1], TW_Y[0]), BAY[0]), (BAY[3], (TW_X[1], TW_Y[1])),
            ((LW_X[1], LW_Y[1]), (LW_X[0], LW_Y[1])), ((LW_X[0], LW_Y[1]), (LW_X[0], NOTCH_Y)),
            ((LW_X[0], NOTCH_Y), (NOTCH_X, NOTCH_Y)), ((NOTCH_X, NOTCH_Y), (NOTCH_X, LW_Y[0])),
            ((NOTCH_X, LW_Y[0]), (PORCH_X[0], LW_Y[0])),
            (BAY[0], BAY[1]), (BAY[1], BAY[2]), (BAY[2], BAY[3]),
        ]
        for a, b in segs:
            face, ln = Face.seg(a, b)
            stones(mb, face, ln, 0.0, D.PLINTH - 0.03, len(m_stone), *D.STONE)
    obj("Plinth_stones", m_stone, house, plinth_stones)

    # --- roofs
    mb = MB()
    lw_roof(mb, LW_X[0] + 0.02, xe, ys_r, yn_r, D.LW_EAVE, D.LW_RIDGE, D.LW_KNEE, D.HALF_HIP_PITCH)
    roof_lw = mb.build("Roof_wing", [m_roof], house)
    mb = MB()
    tw_ridge_z, tw_ridge_y = hip_roof_y(mb, (TW_X[0] - o, TW_X[1] + o),
                                        (TW_Y[0] - o, TW_Y[1] + o), D.TW_EAVE, D.TW_PITCH)
    roof_tw = mb.build("Roof_tower", [m_roof], house)

    # small triangular dormers with a lunette on the tower hips
    tan_tw = math.tan(D.TW_PITCH)
    tdz0, tdz1, tdw = D.TW_EAVE + 0.8, D.TW_EAVE + 1.65, 0.9
    tw_dormers, tw_dormer_y = [], []
    for side, yfront, s in (("south", TW_Y[0] - o + 0.8 / tan_tw, -1),
                            ("north", TW_Y[1] + o - 0.8 / tan_tw, +1)):
        yback = yfront - s * 1.4

        def wall(mb, yf=yfront, yb=yback):
            # the base is sunk below the hip surface instead of just touching it
            tri = lambda yy: [(xe - tdw - 0.25, yy, tdz0 - 0.25), (xe + tdw + 0.25, yy, tdz0 - 0.25),
                              (xe, yy, tdz1)]
            mb.prism(tri(yf), tri(yb))

        def roof(mb, yf=yfront - s * D.TW_DORMER_LIP, yb=yback):
            tri = lambda yy: [(xe - tdw - 0.45, yy, tdz0 - 0.3), (xe + tdw + 0.45, yy, tdz0 - 0.3),
                              (xe, yy, tdz1 + 0.13)]
            mb.prism(tri(yf), tri(yb))
        tw_dormers.append(obj(f"Tower_dormer_{side}", m_wall, house, wall))
        tw_dormer_y.append((yfront, s))
        obj(f"Tower_dormer_{side}_roof", m_roof, house, roof)

    # wing dormers: shed dormer to the street, gabled dormer to the garden
    e = D.LW_EAVE
    dnc = LW_X[0] + 0.525 * lw_w
    dn_x = (dnc - 0.6, dnc + 0.6)
    dny = (LW_Y[1] - 1.0, LW_Y[1] - 3.4)          # front, back end

    def dormer_n(mb):
        side = lambda x: [(x, dny[0], e + 0.6), (x, dny[0], e + 1.6), (x, dny[1], e + 2.5),
                          (x, dny[1], e + 0.6)]
        mb.prism(side(dn_x[0]), side(dn_x[1]))

    ovf, ovs = D.DORMER_OVH

    def dormer_n_roof(mb):
        side = lambda x: [(x, dny[0] + ovf, e + 1.50), (x, dny[0] + ovf, e + 1.70),
                          (x, dny[1] - 0.1, e + 2.69), (x, dny[1] - 0.1, e + 2.49)]
        mb.prism(side(dn_x[0] - ovs), side(dn_x[1] + ovs))
    dsc = LW_X[0] + 0.636 * lw_w
    ds_x = (dsc - 0.65, dsc + 0.65)
    dsy = (LW_Y[0] + 0.9, LW_Y[0] + 3.7)

    def dormer_s_roof(mb):
        tri = lambda yy: [(ds_x[0] - ovs, yy, e + 1.85), (ds_x[1] + ovs, yy, e + 1.85),
                          (dsc, yy, e + 2.6)]
        mb.prism(tri(dsy[0] - ovf), tri(dsy[1] + 0.2))
    dn = obj("Dormer_north", m_wall, house, dormer_n)
    obj("Dormer_north_roof", m_roof, house, dormer_n_roof)
    ds = obj("Dormer_south", m_wall, house, lambda mb: mb.box(ds_x, dsy, (e + 0.5, e + 1.9)))
    obj("Dormer_south_roof", m_roof, house, dormer_s_roof)

    # chimney on the wing ridge next to the tower
    def chimney(mb):
        cx = (TW_X[0] - 1.3, TW_X[0] - 0.7)
        mb.box(cx, (ym - 0.3, ym + 0.3), (D.LW_RIDGE - 1.1, D.LW_RIDGE + 1.1))
        mb.box((cx[0] - 0.07, cx[1] + 0.07), (ym - 0.37, ym + 0.37),
               (D.LW_RIDGE + 1.1, D.LW_RIDGE + 1.25))
    obj("Chimney", m_brick, house, chimney)

    # finials at the ends of the tower ridge
    def finials(mb):
        r_rod, r_knob = D.FINIAL_R
        for yy in tw_ridge_y:
            mb.cylinder(xe, yy, r_rod, tw_ridge_z - 0.3, tw_ridge_z + 1.0, seg=12)
            mb.cylinder(xe, yy, r_knob, tw_ridge_z + 0.35, tw_ridge_z + 0.55, seg=12)
    obj("Finials", m_metal, house, finials)

    # stairs to the porch (rising eastwards along the south wall)
    def stairs(mb):
        steps = 5
        for i in range(steps):
            mb.box((PORCH_X[0] - D.STAIR_STEP * (steps - i), PORCH_X[0]), D.STAIRS_Y,
                   (0, (i + 1) * D.PLINTH / steps))
    obj("Stairs", m_mortar, house, stairs)

    # --- windows (layout from D.WINDOW_LAYOUT, otherwise the real-life one)
    ctx = dict(
        D=D, e=e, xe=xe, ym=ym, BAY=BAY, bay_c=bay_c, NOTCH_X=NOTCH_X,
        PORCH_X=PORCH_X, PORCH_Y=PORCH_Y, LW_X=LW_X, LW_Y=LW_Y, TW_X=TW_X, TW_Y=TW_Y,
        lw_at=lambda f: LW_X[0] + f * lw_w,
        N_lw=Face.y(LW_Y[1], 1), N_tw=Face.y(TW_Y[1], 1),
        S_lw=Face.y(LW_Y[0], -1), S_tw=Face.y(TW_Y[0], -1), S_po=Face.y(PORCH_Y[0], -1),
        E_tw=Face.x(TW_X[1], 1), W_lw=Face.x(LW_X[0], -1), W_po=Face.x(PORCH_X[0], -1),
        dny=dny, dnc=dnc, dsy=dsy, dsc=dsc, tw_dormer_y=tw_dormer_y, tw_dormer_z0=tdz0,
    )
    cut_bay = bpy.data.collections.new("Window_cuts_bay")
    scene.collection.children.link(cut_bay)
    win = Windows(D, cut, m_glass, m_wall, {"bay": cut_bay})
    for spec in (D.WINDOW_LAYOUT or default_layout)(ctx):
        kind, args = spec[0], spec[1:]
        if kind == "window":
            face, u, z, w, kw = args
            win.add(face, u, z, w, **kw)
        elif kind == "niche":
            win.niche(*args)
        else:
            win.lunette(*args)

    win.frames.build("Window_frames", [m_frame], house)
    win.trims.build("Window_trims", [m_trim], house)

    for ob in walls + [dn, ds, roof_tw, roof_lw] + tw_dormers:
        apply_boolean(ob, "DIFFERENCE", collection=cut)
    if cut_bay.objects:
        apply_boolean(bay, "DIFFERENCE", collection=cut_bay)
    for coll in (cut, cut_bay):
        for c in list(coll.objects):
            bpy.data.objects.remove(c)
        bpy.data.collections.remove(coll)

    # --- BLAŽENKA lettering on the band between the cornices, north wall of the tower
    cu = bpy.data.curves.new("Lettering", "FONT")
    cu.body = "BLAŽENKA"
    if os.path.exists(FONT):
        cu.font = bpy.data.fonts.load(FONT)
    cu.size = D.TEXT_SIZE
    cu.space_character = 1.1        # letters must not touch (otherwise the mesh is not clean)
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = D.TEXT_DEPTH
    cu.materials.append(m_trim)
    txt = bpy.data.objects.new("Lettering_BLAZENKA", cu)
    house.objects.link(txt)
    txt.rotation_euler = (math.radians(90), 0, math.radians(180))
    txt.location = (xe, TW_Y[1] + D.TEXT_DEPTH - 0.01, (D.BAND1[1] + D.BAND2[0]) / 2)
    bpy.context.view_layer.objects.active = txt
    txt.select_set(True)
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    make_manifold(txt.data)
    tx = [v.co.x for v in txt.data.vertices]
    FEATURES.append((ctx["N_tw"], min(tx) - 0.2, max(tx) + 0.2, D.BAND1[1], D.BAND2[0]))
    return house


# ---------------------------------------------------------------- previews
def setup_render(ground_size=60, ground_at=(5.5, 4.5, -0.001), sun_energy=3.5):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"          # no GPU in the container -> Cycles on CPU
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 900
    world = bpy.data.worlds.new("W")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.75, 0.82, 0.92, 1)
    bg.inputs["Strength"].default_value = 0.6
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = sun_energy
    sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
    scene.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=ground_size, location=ground_at)
    bpy.context.active_object.name = "Ground"
    bpy.context.active_object.data.materials.append(material("Ground", (0.35, 0.5, 0.25)))


def render_view(out_dir, name, loc, target=(5.6, 4.8, 4.5), lens=35, ortho=None, clip_end=1000):
    scene = bpy.context.scene
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.clip_end = clip_end
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho
    cam = bpy.data.objects.new(name, cam_data)
    scene.collection.objects.link(cam)
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.filepath = os.path.join(out_dir, f"{name}.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else os.getcwd()
    build()
    os.makedirs(OUT, exist_ok=True)
    renders = os.path.join(OUT, "renders")
    os.makedirs(renders, exist_ok=True)
    setup_render()
    views = {
        "street_NW": dict(loc=(-9, 26, 5)),
        "garden_S": dict(loc=(9, -20, 3.5)),
        "garden_SW": dict(loc=(-8, -18, 4)),
        "east_SE": dict(loc=(24, -8, 4)),
        "aerial": dict(loc=(22, 22, 20)),
        "street": dict(loc=(5.4, 40, 5.2), target=(5.4, 0, 5.2), ortho=14.5),
        "detail_lettering": dict(loc=(9.5, 17, 4.2), target=(8.26, 10.3, 3.6), lens=50),
        "detail_bay": dict(loc=(17, -3, 2.5), target=(11.2, 2.75, 2.2), lens=40),
    }
    for n, kw in views.items():
        render_view(renders, "preview_" + n, **kw)
    for n in ("Ground", "Sun"):
        bpy.data.objects.remove(bpy.data.objects[n])
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "house.blend"))
