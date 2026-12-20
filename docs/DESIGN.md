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

The fit can be tuned with the test bricks in `variants/<variant>/calibration/` (parameters `SOCKET_W` and `STUD_D` in `kit/build_kit.py`).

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

## 6. Light variant (`variants/light`)

`build_kit.py -- variants/light light` sets `VARIANT = "light"`: `HOLLOW = True`,
`T_WALL = T_TOP = 0.9` (2 perimeters of 0.45 mm, the PrusaSlicer default for a 0.4 mm nozzle) and
`HOLLOW_KINDS = ("brick", "bay")`. Nothing else changes: the same house, the same split into
parts, the same plates. The outside of every part stays as it is; only material inside is taken
away. `kit/compare_variants.py` checks that part by part.

* **Hollow bricks and the bay** (`hollow_walls`, `erode`). The cavity starts as the part's
  footprint grown by −(0.1 + `T_WALL`), from below the part up to `T_TOP` under the top. It is
  then intersected with copies of the part (closed by `cleanup` and extended by a slab below, so
  the cavity stays open underneath) shifted by `T_WALL` in ±X and ±Y and by `T_TOP` in ±Z. Parts
  with angled walls also get the edge and corner diagonals (the bay itself only the horizontal
  ones: the 3D ones make the exact boolean fail on it). So the cavity keeps the wall thickness
  from the real surface: stone grooves, recesses, cornices and angled walls included. The shifts
  are 0.02 mm short of the thickness, with small jitters, so no face of a copy is coplanar with the
  cavity. Boxes around each window, door and niche (opening + `T_WALL`) and behind the engraved part
  number stay solid; pockets that would then be sealed are removed. The studs below are held by
  `socket_ribs` (4 mm wide, from the wall to the socket line) and by tubes OD 6 / ID 4 between the
  studs, which reach up to the top plate.
* **Hollow roofs** (`hollow_roof`). The cavity is the roof (plus a slab under the footprint),
  limited to the main roof surfaces, eroded by `T_WALL` horizontally and by `ROOF_TOP` = 0.65 mm
  vertically. On the wing roof's slope (about 36°) that is 2 perimeters in every layer, and the
  inside ceiling is parallel to the slope (a 54° overhang, which prints). Dormers and the chimney
  stay solid, and nothing above ridge − 1.3 mm is hollow. Where the wing roof meets the tower, the
  flat strip gets a 45° chamfer underneath. Each stud socket gets a tube that goes up into the shell
  and is clipped 0.4 mm below the outer surface.
* **Window and door panels**, canopies and stairs stay solid. A sealed cavity with a 45° saw-tooth
  ceiling was tried in the panels: the panels are mostly openings, so it saved nothing.
* **Checks.** In hollow mode, a face pointing down passes if it is at most 55° from vertical, if
  material lies on both sides (in X or in Y) within 20 mm (a bridge), or if a wall is closer than
  0.8 mm. Hollow parts are welded at 5 µm and triangulated in `cleanup`; zero-thickness fins are
  removed and holes of a few µm are filled.
* **Comparison** (`compare_variants.py`). Both surfaces are sampled at about 4 points per mm².
  "Lost" is original surface above the socket zone with no light surface through it (a ray along
  the normal). "Wall" is, for every inside face of the light part, the distance into the material up
  to the original surface. Result: nothing is lost except the 0.2 mm tip of a sill edge on the wing
  roof's gable windows. Walls are ≥ 0.9 mm, except a few mm² in the bricks next to the bay
  (≥ 0.75 mm).
* **Test bricks** (`test_bricks`). Plain 2×2, 2×3 and 2×4 bricks, built like the kit's hollow
  bricks, with 0.9 and 1.3 mm walls, to try the fit and the strength before printing the kit.
* **Plates.** `nest_plates.py --like variants/original` puts every part on the same plate, in the
  same place and rotation, as in the full kit, so the manual's plate pages are valid for both.

## 7. Light variant with a richer facade (`variants/light_detail`)

`build_kit.py -- variants/light_detail light_detail` is the light variant (hollow bricks, bay and
roofs, the same walls) with `D.DETAIL = True`: `house/build_house.py` then adds what the
photographs show and the plain model left out. The parts, their split, the studs and the build
order do not change; only the surface does. Every new underside is 45° or steeper (or lies on the
build plate), so bricks and roofs still print upright without supports, and window panels face up.

* **Plinth.** Smaller stones (0.36 m, three rows instead of two), each with a 45° bevel and a
  flatter, slightly domed front; brick quoins on the outer corners (long and short blocks
  alternating, opposite on the two faces); on top a course of bricks on edge with its joints
  (slots 0.035 m with a 45° ceiling).
* **Cornices.** Profiled string courses, a deeper wing eave and, on the tower, a frieze band under
  a three-step eave cornice; the porch and bay canopies have a stepped edge; the bay has a sill
  band and a band over its windows.
* **Windows.** Surrounds in two steps (a flat band and a bead round the opening), sills with a
  45° underside, and over the main ground-floor windows a frieze with a head cornice. The coupled
  street windows of the wing share one sill, one frieze and one cornice, and the blind panel
  between them has a frame. Transoms of the wide windows are split into two panes per sash; the
  wing's garden windows have bars, the porch door raised panels, the cellar door planks and brick
  jambs with a brick lintel.
* **Roofs.** Tile courses 0.42 m along the slope: each drops 0.045 m towards its upper end, where
  the next one rises again with a vertical riser (no overhang). The tiles of a course are separated
  by joints 0.04 wide and 0.03 deep, staggered by half a tile; a joint is open at the lower end of
  its tile (through the riser) and stops 0.015 short of the next riser. Ridges and hips carry caps
  (0.2 wide, 0.06 above the edge); the cuts stop 0.012–0.015 short of the ridges and hips, under
  the caps. (All sizes here in metres of the real house; × 19.2 gives printed millimetres.)
  The courses are cut in two booleans (even and odd, so no two cutters share a face); each wedge
  reaches 0.004 back over the previous course, so no strip of the smooth roof is left between
  courses (such strips joined up with the ones along the hips into faces with holes, which the
  exact solver got wrong), and odd courses stop 0.003 further from the hips than even ones so their
  side walls do not lie in one plane. Joints are cut one slope at a time; the script checks that
  every roof stays a closed mesh. The dormer roofs are tiled too. Box gutters run along the eaves
  (on the build plate, outer face bevelled); the tower has them on three sides only, since its west
  eave hangs over the wing roof and is cut off half a stud from the tower wall.
* **Walls.** Downpipes (Ø 0.13) at the east ends of the tower's street and garden fronts and next
  to the tower on the wing's street front, sunk 0.02 into the wall (so no stretch of pipe hangs
  free between two brackets), with brackets (45° undersides) and a shoe at the bottom; the chimney
  has bed joints (V grooves, flanks 34° from vertical) and two corbelled courses.
* **Kit.** Bricks above the wing roof keep their 0.3 mm clearance from the smooth roof
  (`Roof_wing_base`), which lies above every tile: lifting the tiled roof would leave no clearance
  at the vertical risers.
* **Hollow roofs.** The cavity is limited to the smooth roofs (`Roof_*_base`, with the window
  openings cut like the real roofs) lowered by the course step plus the joint depth, so the shell
  is `ROOF_TOP` thick under the deepest joint. The cavity also keeps `T_WALL` above downward faces,
  and the stud tubes are clipped by the part as it was before hollowing, so they never fill the
  head of a gable window.
* **Check.** `build_kit.py -- <dir> detail` builds the same facade solid; `compare_variants.py`
  between that and `light_detail` checks that hollowing kept every detail.
