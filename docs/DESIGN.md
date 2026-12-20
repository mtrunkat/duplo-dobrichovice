# Kit design (how it is split up and why)

## 1. Duplo dimensions

LEGO does not publish drawings. The values come from community measurements and OpenSCAD generators:
* [LEGO.scad](https://github.com/cfinke/LEGO.scad): stud 9.40 × 4.5 mm, hollow Ø 6.5 mm, pitch 16, height 19.2, clearance 0.1;
* [brickify](https://github.com/richfelker/brickify): stud 9.35 × 4.4 mm, hole depth 4.8 mm, clearance 0.1;
* [caliper measurements](http://stealingcommas.blogspot.com/2018/07/need-help-accurate-and-reasonably.html): stud 9.4 × 4.55 mm, tube Ø 13.5 mm.

| dimension | chosen | note |
|---|---|---|
| pitch | 16.0 mm | all sources |
| brick height | 19.2 mm | all sources |
| clearance | 0.1 mm per side | a part of N studs = N·16 − 0.2 |
| stud | Ø 9.4 × 4.5 mm, hollow Ø 6.5 | middle of the source values |
| 1×N underside | 9.5 mm socket between ~3.15 mm walls, Ø 6 pins between studs | like the 1×N bricks in LEGO.scad |
| socket depth | 5.0 mm | stud 4.5 + clearance |
| round holes | Ø 9.6 mm | roofs, canopies; teardrop-shaped in windows (printed lying flat) |

The fit can be tuned with the test bricks in `kit/calibration/` (parameters `SOCKET_W` and `STUD_D` in `kit/build_kit.py`).

## 2. Scale and grid

One brick of height = 1 m, i.e. a scale of 1 : 52.08. The 16 mm pitch then corresponds to 0.833 m.
The house is **not distorted**: `house/build_house.py` is parametric, and for Duplo it is rebuilt
with dimensions rounded to whole studs. Windows, lettering, stones and cornices are placed relative to that.

| volume | real | Duplo |
|---|---|---|
| tower | 5.20 × 10.30 m | 6 × 12 studs |
| wing | 5.66 × 9.30 m, notch 1.1 × 3.1 | 7 × 11, notch 1 × 4 |
| porch | 1.9 × 2.6 m | 2 × 3 |
| bay | 0.8 × 3.0 m | 1 × 4 |
| heights | plinth 1 m, wing eaves 5 m, tower eaves 7.2 m | 1 / 5 / 7 bricks |

## 3. Kinds of parts

**Bricks** are one layer tall, 3–8 studs, hollow walls one stud thick.
* Each wall layer is decomposed into chains of cells; wall junctions (wing × tower) are solved
  by trying all variants.
* The chains are split by dynamic programming. Bricks of 4–5 studs are cheapest, 3 and 6–8 cost more,
  and 1–2 are practically forbidden. Penalised are:
  * a joint above a joint in the layer below (running bond, like brickwork);
  * a joint through the lettering;
  * a joint in a concave corner (the relief there belongs to both walls);
  * a brick that would not sit on any stud (a lintel above a window must reach the piers).
* Corners bend into L shapes and the layers alternate, so the walls interlock.
* The porch is one brick per layer (2×3 without windows and door). The bay is joined with the tower
  wall into a 2×4 block in layers 0–1.

**Window and door panels** fill a gap in the wall (1–3 studs × 2 layers, the porch door 4 layers).
* They sit on the studs below and are covered from above by a lintel brick.
* They are printed flat, face up: the trim, sill and frame grow upwards and the panes are through
  openings, so nothing overhangs.
* The stud holes are teardrop-shaped with the tip towards the face (ceiling under 45°).
* The window opening starts 6.5 mm above the bottom of the part (a thicker bottom rail) so it does not cut into the holes.

**Bay windows** (`A-01`) are a 1×4 × 2-layer part with slanted sides, printed upright
(through windows, bridges ≤ 18 mm).

**Canopies** over the porch and the bay are 7.7 mm plates with holes for the studs.

**Roofs** are two large parts with stud holes underneath. The tower roof's eaves overhang
the wing roof, so it goes on only after the tower's upper floor.

## 4. How a part is made

1. The facade source geometry (walls, cornices, stones, frames, trims, lettering) is joined and cut
   to the layer.
2. A part's region is its cells (16 mm) plus an 8 mm outward margin for the relief. The margin wraps
   a corner only on an outside corner. Each piece of margin belongs to exactly one part: panels first,
   then the house walls, then the porch and the bay.
3. Cuts are 0.01 mm inside the layer boundaries, because the model's faces lie exactly on them.
4. Sockets, pins, studs and the engraved part number are added.
5. The mesh is cleaned: vertices merged within 2 µm, degenerate faces and floating fragments removed.

## 5. Checks

See the [README](../README.md). The mesh, size, overhangs, thin walls, collisions in the assembly,
top-down insertion in the given order and stud engagement are all checked automatically.
`kit/check_stl.py` then independently verifies the exported files.
