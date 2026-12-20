"""Dense nesting of the parts onto as few print plates as possible (alternative to plates/).

Reads the finished parts from stl/ (already in print orientation). Parts are only rotated
about the vertical axis in 90° steps and translated, so print orientation and overhangs stay
the same. Parts are nested by their real footprint (0.5 mm raster), not by bounding boxes, so
L-shaped bricks interlock. Many orderings are tried and the layout with the fewest plates wins.

    pip install numpy
    python3 kit/nest_plates.py variants/original     # output to variants/original/plates_dense/

Options: --plate 240 (plate side, mm), --gap 4 (min. gap between parts, mm),
--tries 400 (number of attempts), --seed 1.

    python3 kit/nest_plates.py variants/light --like variants/original

--like ROOT takes the layout of ROOT/plates_dense/ over (the same parts on the same plates, in the same
place) instead of searching for one: the light kit then prints from the same plates as the full one.
"""
import argparse
import math
import os
import random
import struct
import sys
from collections import deque

import numpy as np

RES = 0.5  # mm per raster cell


# ---------------------------------------------------------------- STL
def read_stl(path):
    with open(path, "rb") as f:
        data = f.read()
    n = struct.unpack_from("<I", data, 80)[0]
    if 84 + n * 50 != len(data):
        raise ValueError(f"{path}: not a binary STL")
    rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                        count=n, offset=84)
    return rec["v"].astype(np.float64)


def write_stl(path, tris, name="plate"):
    tris = np.asarray(tris, dtype=np.float64)
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    nrm = np.cross(b - a, c - a)
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, ln, out=np.zeros_like(nrm), where=ln > 0)
    rec = np.zeros(len(tris), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"] = nrm
    rec["v"] = tris
    with open(path, "wb") as f:
        f.write(name.encode()[:80].ljust(80, b"\0"))
        f.write(struct.pack("<I", len(tris)))
        f.write(rec.tobytes())


def rot_z(tris, k):
    """Rotate a part by k·90° about Z and shift it so that min x = min y = 0 (z unchanged)."""
    t = tris.copy()
    for _ in range(k % 4):
        x, y = t[..., 0].copy(), t[..., 1].copy()
        t[..., 0], t[..., 1] = -y, x
    t[..., 0] -= t[..., 0].min()
    t[..., 1] -= t[..., 1].min()
    return t


# ---------------------------------------------------------------- footprint raster
def fill_holes(m):
    """Fill enclosed holes in a mask (flood fill from outside)."""
    h, w = m.shape
    pad = np.zeros((h + 2, w + 2), bool)
    pad[1:-1, 1:-1] = m
    out = np.zeros_like(pad)
    q = deque([(0, 0)])
    out[0, 0] = True
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h + 2 and 0 <= nx < w + 2 and not out[ny, nx] and not pad[ny, nx]:
                out[ny, nx] = True
                q.append((ny, nx))
    return ~out[1:-1, 1:-1]


def dilate(m, r):
    """Binary dilation by a disc of radius r cells (shifts, no scipy). The mask grows by r."""
    if r <= 0:
        return m.copy()
    h, w = m.shape
    out = np.zeros((h + 2 * r, w + 2 * r), bool)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dy * dy + dx * dx <= r * r + r:
                out[r + dy:r + dy + h, r + dx:r + dx + w] |= m
    return out


def footprint(t, res=RES):
    """Footprint (XY projection) of a part as a mask; conservatively one cell larger."""
    xy = t[..., :2] / res
    w = int(math.ceil(xy[..., 0].max())) + 1
    h = int(math.ceil(xy[..., 1].max())) + 1
    m = np.zeros((h, w), bool)
    lo = np.floor(xy.min(axis=1)).astype(int)
    hi = np.floor(xy.max(axis=1)).astype(int)
    small = ((hi - lo) <= 1).all(axis=1)
    # small triangles: vertex cells are enough (the 1-cell dilation covers them)
    v = np.floor(xy[small].reshape(-1, 2)).astype(int)
    m[np.clip(v[:, 1], 0, h - 1), np.clip(v[:, 0], 0, w - 1)] = True
    # large triangles: fill the cell centres inside
    for tri in xy[~small]:
        x0, y0 = np.floor(tri.min(axis=0)).astype(int)
        x1, y1 = np.floor(tri.max(axis=0)).astype(int)
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
        (ax, ay), (bx, by), (cx, cy) = tri
        d = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(d) < 1e-12:
            continue
        l1 = ((bx - gx) * (cy - gy) - (cx - gx) * (by - gy)) / d
        l2 = ((cx - gx) * (ay - gy) - (ax - gx) * (cy - gy)) / d
        l3 = 1 - l1 - l2
        inside = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        sub = m[y0:y1 + 1, x0:x1 + 1]
        sub |= inside[:sub.shape[0], :sub.shape[1]]
        for (px, py) in tri:              # thin triangles: at least their vertices
            m[min(int(py), h - 1), min(int(px), w - 1)] = True
    m = dilate(fill_holes(m), 1)[1:, 1:]   # +1 cell safety margin (right/up), origin at 0
    return m


# ---------------------------------------------------------------- packing
class Plate:
    def __init__(self, n, gap):
        self.n = n
        self.gap = gap
        self.occ = np.zeros((n, n), bool)       # occupied including the gap
        self.real = np.zeros((n, n), bool)      # occupied by parts
        self.items = []
        self._focc = None

    def fft_occ(self):
        if self._focc is None:
            self._focc = np.fft.rfft2(self.occ.astype(np.float64))
        return self._focc

    def candidates(self, mask):
        """All lower-left positions (y, x) where the mask does not collide."""
        h, w = mask.shape
        n = self.n
        if h > n or w > n:
            return None
        if not self.occ.any():
            ok = np.zeros((n - h + 1, n - w + 1), bool)
            ok[:] = True
            return ok
        k = np.zeros((n, n))
        k[:h, :w] = mask[::-1, ::-1]
        conv = np.fft.irfft2(self.fft_occ() * np.fft.rfft2(k), s=(n, n))
        # conv[y+h-1, x+w-1] = overlap of the mask placed at (y, x)
        ov = conv[h - 1:, w - 1:]
        return ov < 0.5

    def place(self, uid, k, mask, y, x):
        h, w = mask.shape
        self.real[y:y + h, x:x + w] |= mask
        g = self.gap
        dm = dilate(mask, g)
        y0, x0 = y - g, x - g
        sy0, sx0 = max(0, -y0), max(0, -x0)
        sy1 = min(dm.shape[0], self.n - y0)
        sx1 = min(dm.shape[1], self.n - x0)
        self.occ[y0 + sy0:y0 + sy1, x0 + sx0:x0 + sx1] |= dm[sy0:sy1, sx0:sx1]
        self._focc = None
        self.items.append((uid, k, y, x))


def best_spot(plate, masks, wy, rng):
    """Best position over the 4 rotations: lowest, then leftmost (bottom-left)."""
    best = None
    n = plate.n
    for k, mask in enumerate(masks):
        ok = plate.candidates(mask)
        if ok is None or not ok.any():
            continue
        ys, xs = np.nonzero(ok)
        h, w = mask.shape
        # score: top edge of the part (keeps the fill height low), then x
        top = ys + h
        right = xs + w
        score = top * wy + right
        i = int(np.argmin(score))
        cand = (score[i], k, int(ys[i]), int(xs[i]))
        if best is None or cand[0] < best[0]:
            best = cand
    return best


def pack(parts, order, n, gap, wy):
    plates = []
    for idx in order:
        uid, masks = parts[idx]
        placed = False
        for p in plates:
            s = best_spot(p, masks, wy, None)
            if s:
                p.place(uid, s[1], masks[s[1]], s[2], s[3])
                placed = True
                break
        if not placed:
            p = Plate(n, gap)
            s = best_spot(p, masks, wy, None)
            if not s:
                raise SystemExit(f"part {uid} does not fit on a plate")
            p.place(uid, s[1], masks[s[1]], s[2], s[3])
            plates.append(p)
    return plates


def quality(plates):
    """Fewer plates is better; on a tie, the emptiest last plate (more room for spares)."""
    last = plates[-1].real.sum()
    return (len(plates), last)


# ---------------------------------------------------------------- previews
def svg_plate(path, plate, res, mm, title):
    s = 2.4  # px/mm
    size = mm * s
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size + 20:.0f}" height="{size + 44:.0f}" '
           f'font-family="sans-serif">',
           f'<text x="10" y="18" font-size="14">{title}</text>',
           f'<rect x="10" y="30" width="{size:.1f}" height="{size:.1f}" fill="#f4f4f4" stroke="#888"/>']
    for uid, k, y, x, mask in plate.drawn:
        h, w = mask.shape
        cells = []
        for r in range(h):
            row = mask[r]
            c = 0
            while c < w:
                if row[c]:
                    c0 = c
                    while c < w and row[c]:
                        c += 1
                    cells.append((r, c0, c))
                else:
                    c += 1
        d = []
        for r, c0, c1 in cells:
            px = 10 + (x + c0) * res * s
            py = 30 + size - (y + r + 1) * res * s   # y up
            d.append(f"M{px:.1f} {py:.1f}h{(c1 - c0) * res * s:.1f}v{res * s:.2f}h{-(c1 - c0) * res * s:.1f}z")
        out.append(f'<path d="{"".join(d)}" fill="#7aa7d6" stroke="none"/>')
        cx = 10 + (x + w / 2) * res * s
        cy = 30 + size - (y + h / 2) * res * s
        out.append(f'<text x="{cx:.1f}" y="{cy + 4:.1f}" font-size="11" text-anchor="middle">{uid}</text>')
    out.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def shells(tris):
    """Split a plate into its parts: connected groups of triangles (shared vertices), in the order
    in which they first appear in the file."""
    key = np.round(tris.reshape(-1, 3), 4)
    _, vid = np.unique(key, axis=0, return_inverse=True)
    vid = vid.reshape(-1, 3)
    parent = np.arange(vid.max() + 1)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b, c in vid:
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    root = np.array([find(v) for v in vid[:, 0]])
    order = list(dict.fromkeys(root.tolist()))
    return [tris[root == r] for r in order]


def layout_like(root, parts, n, g):
    """The plates of root/plates_dense/ rebuilt with these parts: the plate STLs hold the parts
    of contents.txt in that order, each rotated by k·90° and shifted. k is found by the
    footprint, so a part whose triangulation changed since is still recognised."""
    masks = dict(parts)
    plates = []
    pdir = os.path.join(root, "plates_dense")
    for line in open(os.path.join(pdir, "contents.txt"), encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        name, ids = line.split(" (")[0], line.split(": ", 1)[1].strip().split(", ")
        blocks = shells(read_stl(os.path.join(pdir, name)))
        if len(blocks) != len(ids):
            sys.exit(f"{name}: {len(blocks)} shells for {len(ids)} parts")
        p = Plate(n, g)
        def verts(t):
            return set(map(tuple, np.round(t.reshape(-1, 3) / 0.05).astype(int).tolist()))
        for uid, blk in zip(ids, blocks):
            off = blk[..., :2].min(axis=(0, 1))
            src = read_stl(os.path.join(root, "stl", uid + ".stl"))
            vb = verts(blk - [*off, 0])
            best = None
            for k in range(4):
                # share of the vertices in the same place (a part re-triangulated since the
                # plates were made keeps most of its vertices)
                va = verts(rot_z(src, k))
                score = len(va & vb) / max(len(va), len(vb))
                if best is None or score > best[0]:
                    best = score, k
            if best[0] < 0.8:
                sys.exit(f"{name}: {uid} not found in the layout of {root}")
            x, y = (int(round(v / RES)) for v in off)
            if abs(x * RES - off[0]) > 0.01 or abs(y * RES - off[1]) > 0.01:
                sys.exit(f"{name}: {uid} is not on the {RES} mm raster")
            p.place(uid, best[1], masks[uid][best[1]], y, x)
        plates.append(p)
    return plates


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", default=os.path.join("variants", "original"))
    ap.add_argument("--plate", type=float, default=240.0)
    ap.add_argument("--gap", type=float, default=4.0)
    ap.add_argument("--tries", type=int, default=400)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="plates_dense")
    ap.add_argument("--like", help="take the plate layout of this variant over")
    a = ap.parse_args()

    n = int(round(a.plate / RES))
    g = int(math.ceil(a.gap / RES))
    sdir = os.path.join(a.root, "stl")
    names = sorted(f[:-4] for f in os.listdir(sdir) if f.endswith(".stl"))
    geo, parts = {}, []
    for uid in names:
        t = read_stl(os.path.join(sdir, uid + ".stl"))
        geo[uid] = t
        masks = []
        for k in range(4):
            masks.append(footprint(rot_z(t, k)))
        parts.append((uid, masks))
    area = sum(p[1][0].sum() for p in parts) * RES * RES
    print(f"parts: {len(parts)}, footprint area {area / 1e3:.1f} cm² = {area / a.plate ** 2:.2f} plates "
          f"{a.plate:.0f}×{a.plate:.0f} mm (without gaps)")

    rng = random.Random(a.seed)
    base = sorted(range(len(parts)), key=lambda i: -parts[i][1][0].sum())
    best, best_q = None, None
    if a.like:
        best = layout_like(a.like, parts, n, g)
    for t in range(0 if a.like else a.tries):
        if t == 0:
            order, wy = base, 1000
        else:
            order = base[:]
            # shuffle: a few swaps of neighbours in the area-sorted order
            for _ in range(rng.randint(1, 25)):
                i = rng.randrange(len(order) - 1)
                j = min(len(order) - 1, i + rng.randint(1, 6))
                order[i], order[j] = order[j], order[i]
            wy = rng.choice([1000, 4, 2, 1])
        plates = pack(parts, order, n, g, wy)
        q = quality(plates)
        if best_q is None or q < best_q:
            best, best_q = plates, q
            print(f"  try {t}: {q[0]} plates, last one filled to "
                  f"{q[1] * RES * RES / a.plate ** 2 * 100:.0f} %")

    odir = os.path.join(a.root, a.out)
    os.makedirs(odir, exist_ok=True)
    for f in os.listdir(odir):
        os.remove(os.path.join(odir, f))
    masks_by = {uid: m for uid, m in parts}
    lines = []
    for pi, p in enumerate(best, 1):
        tris, p.drawn = [], []
        for uid, k, y, x in p.items:
            t = rot_z(geo[uid], k)
            t[..., 0] += x * RES
            t[..., 1] += y * RES
            tris.append(t)
            p.drawn.append((uid, k, y, x, masks_by[uid][k]))
        name = f"plate_{pi:02d}"
        write_stl(os.path.join(odir, name + ".stl"), np.concatenate(tris), name)
        fill = p.real.sum() / p.real.size * 100
        lines.append(f"{name}.stl ({len(p.items)} parts, {fill:.0f} % filled): "
                     + ", ".join(f"{uid}" for uid, *_ in p.items))
        svg_plate(os.path.join(odir, name + ".svg"), p, RES, a.plate,
                  f"{name}: {len(p.items)} parts, {a.plate:.0f}×{a.plate:.0f} mm, gap ≥ {a.gap:g} mm")
    with open(os.path.join(odir, "contents.txt"), "w", encoding="utf-8") as f:
        f.write(f"# Dense layout on {a.plate:.0f}×{a.plate:.0f} mm plates, gap between parts ≥ {a.gap:g} mm.\n"
                f"# Parts are only rotated about the vertical axis; print orientation is the same as in stl/.\n")
        f.write("\n".join(lines) + "\n")
    print(f"print plates: {len(best)}")
    for l in lines:
        print(" ", l)


if __name__ == "__main__":
    main()
