"""Compare a hollow variant with the original part by part (run in Blender):

    blender -b -P kit/compare_variants.py -- variants/original variants/light

For every part it samples both surfaces (about 4 points per mm²) and reports:
* lost: area of the original surface above the socket zone (z > 6 mm) that is not on the light
  part any more. The outside must be unchanged, so this should be 0 (the open underside and the
  socket zone are left out: there the sockets differ on purpose);
* wall: for the inside faces of the light part (those not on the original surface), the
  thickness of the wall behind them (a ray into the material up to the original surface): its
  minimum and the area thinner than the limit.
"""
import csv
import os
import struct
import sys

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ARGS = sys.argv[sys.argv.index("--") + 1:]
ORIG, LIGHT = ARGS[0], ARGS[1]
DENSITY = 4.0          # samples per mm²
ON = 0.01              # a point closer than this to the other surface lies on it (mm)


def read_stl(path):
    d = open(path, "rb").read()
    n = struct.unpack("<I", d[80:84])[0]
    a = np.frombuffer(d[84:84 + n * 50], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return a["v"].reshape(-1, 3, 3).astype(float)


def tree(t):
    verts, idx = {}, []
    for tri in t:
        f = []
        for p in tri:
            k = tuple(np.round(p, 5))
            if k not in verts:
                verts[k] = len(verts)
            f.append(verts[k])
        idx.append(f)
    return BVHTree.FromPolygons([Vector(k) for k in verts], idx, all_triangles=True)


def sample(t, rng):
    e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    cr = np.cross(e1, e2)
    area = np.linalg.norm(cr, axis=1) / 2
    nrm = cr / np.maximum(2 * area, 1e-12)[:, None]
    k = rng.poisson(area * DENSITY)
    k[area > 0] = np.maximum(k[area > 0], 1)
    ti = np.repeat(np.arange(len(t)), k)
    r1, r2 = rng.random(len(ti)), rng.random(len(ti))
    s = np.sqrt(r1)
    p = t[ti, 0] * (1 - s)[:, None] + t[ti, 1] * (s * (1 - r2))[:, None] + t[ti, 2] * (s * r2)[:, None]
    w = (area / np.maximum(k, 1))[ti]          # area each sample stands for
    return p, nrm[ti], w


def on_surface(bvh, pts, nrm, eps=0.05):
    """True where the other surface passes through the point (with the same orientation): a ray
    from just outside the point, against the normal, hits it at eps ± ON."""
    out = np.zeros(len(pts), bool)
    for i, (p, n) in enumerate(zip(pts, nrm)):
        o = Vector(p + n * eps)
        loc, hn, idx, d = bvh.ray_cast(o, Vector(-n), eps + 0.2)
        out[i] = loc is not None and abs(d - eps) < ON and Vector(n).dot(hn) > 0.5
    return out


def depth(bvh, pts, nrm, far=5.0):
    """Wall thickness behind an inside face: distance from the point, against its normal (into
    the material), to the original surface."""
    out = np.full(len(pts), far)
    for i, (p, n) in enumerate(zip(pts, nrm)):
        loc, hn, idx, d = bvh.ray_cast(Vector(p - n * 1e-4), Vector(-n), far)
        if loc is not None:
            out[i] = d
    return out


def main():
    rows = {r["part"]: r for r in csv.DictReader(open(os.path.join(LIGHT, "parts.csv"), encoding="utf-8"))}
    rng = np.random.default_rng(1)
    out = []
    for uid in sorted(rows):
        a = read_stl(os.path.join(ORIG, "stl", uid + ".stl"))
        b = read_stl(os.path.join(LIGHT, "stl", uid + ".stl"))
        ta, tb = tree(a), tree(b)
        pa, na, wa = sample(a, rng)
        up = pa[:, 2] > 6.0
        kept = on_surface(tb, pa[up], na[up])
        lost = wa[up][~kept].sum()
        pb, nb, wb = sample(b, rng)
        inner = ~on_surface(ta, pb, nb) & (pb[:, 2] > 6.5)
        db = np.full(len(pb), 99.0)
        db[inner] = depth(ta, pb[inner], nb[inner])
        limit = 0.5 if rows[uid]["kind"] == "roof" else 0.85
        thin = wb[inner][db[inner] < limit].sum()
        wmin = db[inner].min() if inner.any() else float("nan")
        # where the thinnest spot is (in the part's own coordinates)
        at = pb[inner][db[inner].argmin()] if inner.any() else None
        out.append((uid, rows[uid]["kind"], lost, wmin, limit, thin, at))
        print(f"{uid:5s} {rows[uid]['kind']:18s} lost {lost:7.2f} mm²   wall min {wmin:5.2f} mm   "
              f"< {limit} mm: {thin:6.2f} mm²   at {np.round(at, 1) if at is not None else '-'}",
              flush=True)
    bad = [o for o in out if o[2] > 1.0 or o[5] > 1.0]
    print(f"parts with lost surface > 1 mm² or thin walls > 1 mm²: {[o[0] for o in bad]}")


main()
