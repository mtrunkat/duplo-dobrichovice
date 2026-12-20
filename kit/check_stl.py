"""Independent check of the exported STL files (no Blender needed): closed mesh, volume,
placement on the bed, size and a filament estimate.

    python3 kit/check_stl.py variants/original
"""
import os
import struct
import sys
from collections import Counter

BED = 250.0
PLA_DENSITY = 1.24          # g/cm³


def read_stl(path):
    with open(path, "rb") as f:
        data = f.read()
    n = struct.unpack_from("<I", data, 80)[0]
    if 84 + n * 50 != len(data):
        raise ValueError("not a binary STL")
    tris = []
    for k in range(n):
        vals = struct.unpack_from("<12f", data, 84 + k * 50)
        tris.append((vals[3:6], vals[6:9], vals[9:12]))
    return tris


def check(path):
    tris = read_stl(path)
    key = lambda v: (round(v[0], 3), round(v[1], 3), round(v[2], 3))
    edges = Counter()
    vol = 0.0
    lo = [1e9] * 3
    hi = [-1e9] * 3
    bed_area = 0.0
    area = 0.0
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        area += ((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2) ** .5 / 2
        ka, kb, kc = key(a), key(b), key(c)
        for e in ((ka, kb), (kb, kc), (kc, ka)):
            edges[tuple(sorted(e))] += 1
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for v in (a, b, c):
            for i in range(3):
                lo[i] = min(lo[i], v[i])
                hi[i] = max(hi[i], v[i])
        if max(a[2], b[2], c[2]) < 0.01:
            ux, uy = b[0] - a[0], b[1] - a[1]
            vx, vy = c[0] - a[0], c[1] - a[1]
            bed_area += abs(ux * vy - uy * vx) / 2
    open_edges = sum(1 for v in edges.values() if v != 2)
    size = [hi[i] - lo[i] for i in range(3)]
    # weight estimate: ~1.2 mm shell (3 perimeters / 5 layers) solid, 15 % infill inside
    shell = min(vol, area * 1.2)
    grams = (shell + 0.15 * max(0.0, vol - shell)) / 1000 * PLA_DENSITY
    return dict(triangles=len(tris), open_edges=open_edges, volume=vol, size=size,
                min_z=lo[2], bed_area=bed_area, grams=grams)


def main(root):
    problems, total, grams = [], 0.0, 0.0
    for sub in ("stl", "calibration"):
        d = os.path.join(root, sub)
        for name in sorted(os.listdir(d)):
            if not name.endswith(".stl"):
                continue
            r = check(os.path.join(d, name))
            total += r["volume"] if sub == "stl" else 0
            grams += r["grams"] if sub == "stl" else 0
            bad = []
            if r["open_edges"]:
                bad.append(f"open edges {r['open_edges']}")
            if r["volume"] <= 0:
                bad.append("negative volume (flipped normals)")
            if abs(r["min_z"]) > 0.01:
                bad.append(f"not on the bed (min z {r['min_z']:.2f})")
            if max(r["size"]) > BED:
                bad.append("larger than the bed")
            if r["bed_area"] < 30:
                bad.append(f"small bed contact {r['bed_area']:.0f} mm²")
            status = "OK   " if not bad else "ERROR"
            print(f"{status} {sub}/{name:42s} {r['size'][0]:6.1f} x {r['size'][1]:6.1f} x "
                  f"{r['size'][2]:6.1f} mm  {r['volume'] / 1000:6.1f} cm³  "
                  f"bed contact {r['bed_area']:6.0f} mm²  {'; '.join(bad)}")
            if bad:
                problems.append(name)
    print(f"\nTotal part volume: {total / 1000:.0f} cm³; PLA estimate at 15 % infill and 3 perimeters "
          f"≈ {grams:.0f} g (± 15 %)")
    print("Problems:", problems or "none")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join("variants", "original")))
