# Vila Blaženka: a 3D-printable house kit compatible with LEGO® Duplo®

A model of a family villa in Dobřichovice (Czech Republic) split into **92 parts** that print in a
single filament without supports. The parts snap together like Duplo and also fit genuine Duplo
bricks and baseplates.

![Vila Blaženka, the assembled kit](docs/images/hero.jpg)

* **Three variants of the same kit**, side by side in [`variants/`](variants):
  * [`variants/original/`](variants/original): the full kit with solid parts.
  * [`variants/light/`](variants/light): **the same kit, outside identical, but with hollow parts**. It needs about
    **a third less filament**. See [Light variant](#light-variant).
  * [`variants/light_detail/`](variants/light_detail): **the light kit with a much richer facade**, modelled
    after the photographs: tiled roofs, profiled cornices, window surrounds, a finer stone plinth with brick
    quoins, gutters and downpipes. The same 92 parts. See [Light variant with details](#light-variant-with-details).
* **Assembly manual (Czech):** [`variants/original/Vila_Blazenka_navod.pdf`](variants/original/Vila_Blazenka_navod.pdf),
  23 pages A4 landscape. It covers printing, all 24 part types, every one of the 92 parts with its facade turned to the reader, and 12 build steps with layer plans. The light variant has its own
  edition, [`variants/light/Vila_Blazenka_navod_lehky.pdf`](variants/light/Vila_Blazenka_navod_lehky.pdf), with one extra page about the hollow parts,
  and so has the detailed one, [`variants/light_detail/Vila_Blazenka_navod_lehky_detail.pdf`](variants/light_detail/Vila_Blazenka_navod_lehky_detail.pdf),
  with two more pages about the details.
* **Ready to print:** single parts in `variants/<variant>/stl/`, or the whole kit on **4 plates** of 240 × 240 mm in `variants/<variant>/plates_dense/`.
* **Finished size:** about 23 × 23 × 22 cm, with a footprint of 15 × 14 studs. It fits a 24 × 24 Duplo baseplate.
* **Material:** about 1.3 kg of PLA for the full kit, about 0.8 kg for the light one and 0.9 kg for the detailed one (PrusaSlicer, default settings).

| | | |
|---|---|---|
| ![](docs/images/hero_filament.jpg) | ![](docs/images/open_roofs.jpg) | ![](docs/images/exploded.jpg) |
| printed in one colour | both roofs come off, so you can play inside | the 12 build steps |

## Repository layout

| path | contents |
|---|---|
Each variant folder (`variants/original/`, `variants/light/`, `variants/light_detail/`) holds the same set of outputs:

| path | contents |
|---|---|
| `stl/` | the 92 parts, one file each, already **in print orientation** and on the bed |
| `plates_dense/` | **the whole kit on 4 plates** of 240 × 240 mm, with the contents list. In `original/` also an overview (`overview.png`), screenshots with part numbers, top and 3D previews, and SVG plans |
| `plates/` | the original simpler layout on 5 plates of 240 × 240 mm |
| `calibration/` | 4 test bricks for tuning the fit (print these first) |
| `test_bricks/` | `light/` only: 6 hollow test bricks with 0.9 and 1.3 mm walls (see [Light variant](#light-variant)); they serve the detailed variant too |
| `catalog/` | catalogue of the **24 part types**. `catalog.png` shows each type with a picture, stud diagram, count and part numbers. The same is in `catalog.md` |
| `guide/` | quick build-step renders and the layer plans with part numbers (`layer_plan_N.svg`) |
| `parts.csv` | part list: kind, layer, studs, print size and check results |
| `kit.blend` | the assembled kit in Blender |
| `Vila_Blazenka_navod*.pdf` | the Czech assembly manual of the variant |

The rest of the repository:

| path | contents |
|---|---|
| `kit/` | the kit generators (see below) and the catalogue font |
| `manual/` | the sources of the PDF manual: renders (`render_manual.py`), typesetting (`build_pdf.py`), build steps (`manual_data.py`) and fonts |
| `house/` | the parametric house model (`build_house.py`) the kit is derived from, with preview renders |
| `docs/` | design notes ([`DESIGN.md`](docs/DESIGN.md)), photos of the real house and README images |

### Scripts

| script | runs in | what it does |
|---|---|---|
| `house/build_house.py` | Blender | builds the house model from real dimensions and renders previews |
| `kit/build_kit.py` | Blender | rebuilds the house on the Duplo grid, cuts it into parts (hollow ones for the light variant), runs all checks and exports STLs, plates, calibration bricks, `parts.csv`, guide renders and layer plans |
| `kit/check_stl.py` | Python | independent check of the exported STLs: closed mesh, bed placement, size and a filament estimate |
| `kit/compare_variants.py` | Blender + numpy | compares the light variant with the original part by part: lost outer surface and wall thickness |
| `kit/nest_plates.py` | Python + numpy | dense nesting onto as few plates as possible (`plates_dense/`) |
| `kit/catalog.py` | Python + Blender | groups the parts into types and draws the catalogue |
| `manual/render_manual.py` | Blender | renders all images for the PDF manual (about 35 min on CPU) |
| `manual/build_pdf.py` | Python + reportlab | typesets the PDF and checks that no text overflows |

## Parts

| kind | count | ids | printed |
|---|---|---|---|
| bricks, one layer tall (3–6 studs, straight or L-shaped) | 74 | `0-01` … `6-06` (layer-number) | as they stand |
| window and door panels | 12 | `O-01` … `O-11`, `D-01` | **flat, face up** |
| bay windows | 1 | `A-01` | as it stands |
| porch and bay canopies | 2 | `T-01`, `T-02` | as they lie |
| wing roof, tower roof | 2 | `S-01`, `S-02` | as they lie |
| stairs | 1 | `SCH` | as they stand |

![The 4 dense print plates](docs/images/plates_dense.jpg)

Each part number is engraved on the inside of the brick. On windows and doors it is on the top
edge, where the brick above hides it. A brick number starts with the layer it belongs to.

## Printing

* **Calibrate first.** Print the 4 bricks from `variants/<variant>/calibration/`. You can tell them apart by the number of vertical notches.
  * Try to snap each one onto a genuine Duplo brick, and to put a genuine Duplo brick on top of it.
  * Variant 3 is the default: a 9.5 mm socket and a Ø 9.4 mm stud.
  * If another variant fits better, change `SOCKET_W` and `STUD_D` at the top of `kit/build_kit.py` and regenerate (see below).
* **Recommended settings:** PLA, 0.4 mm nozzle, 0.2 mm layers, 3 perimeters, 4–5 top and bottom layers, 15 % infill, **no supports**, elephant-foot compensation on.
  For the light variant keep the slicer defaults (2 perimeters): its walls are exactly 2 perimeters thick.
* **Every part prints without supports:**
  * the undersides of cornices are chamfered at 45°;
  * the plinth stones have slanted sides;
  * windows print lying flat, so all their details grow upwards;
  * the teardrop stud holes in windows have a 45° ceiling.
* **The only horizontal overhangs are:**
  * bridges: socket ceilings (9.5 mm) and the tops of the bay windows and the door (≤ 18 mm);
  * small overhangs up to 2 mm: dormer canopy rims, the chimney cap, gable window sills, the finials and the undersides of the letters.
* **Filament (full kit):** about 1.5 kg of PLA with 3 perimeters, 1.27 kg with the PrusaSlicer defaults (2 perimeters). The parts total 2.9 l, and the roofs are about 40 % of that.

Every part fits a 250 × 250 mm bed.

**Fewest prints: `plates_dense/`.** The whole kit fits on **4 plates** of 240 × 240 mm.
* Parts are only rotated about the vertical axis, so their print orientation is the same as in `stl/`.
* They are nested by their real footprint, so the L-bricks interlock. Parts are at least 4 mm apart.
* 4 plates is the minimum. Even with no gaps, the footprints cover 2.67 plates, and with a 3–4 mm gap they need more than 3.
* Plate 1 holds both roofs. It is 93 mm tall and takes longest to print.
* On a full plate, one part that comes loose can knock over its neighbours, so watch the first layer.

For smaller printers, print the parts one by one from `stl/`. The largest part is the tower roof at 110 × 205 mm.

## Building

The PDF manual walks through it step by step. In short, build on a Duplo baseplate or a flat table. North (the street) is at the top of every layer plan.

1. **Layer 0, stone plinth:** bricks `0-…`, the stairs `SCH` and the porch door `D-01`, which stands on the ground.
2. **Layer 1:** bricks `1-…`.
3. **Ground-floor windows:** panels `O-01`, `O-03`, `O-04`, `O-05`, `O-06`, `O-08`, `O-11` and the bay windows `A-01`.
4. **Layer 2:** bricks `2-…` around the windows.
5. **Layer 3:** bricks `3-…`.
6. **Canopies:** `T-01` over the porch and `T-02` over the bay.
7. **Layer 4, the BLAŽENKA lettering band:** bricks `4-…` cover the ground-floor windows.
8. **Wing roof `S-01`:** it has to go on before the tower's upper floor, because the tower's eaves overhang it.
9. **Upper-floor windows:** panels `O-02`, `O-07`, `O-09`, `O-10`.
10. **Layer 5:** bricks `5-…`.
11. **Layer 6:** bricks `6-…`, with the eaves cornice.
12. **Tower roof `S-02`.**

| step 1 | step 4 | step 7 | step 12 |
|---|---|---|---|
| ![](docs/images/step_01.jpg) | ![](docs/images/step_04.jpg) | ![](docs/images/step_07.jpg) | ![](docs/images/step_12.jpg) |

## Duplo-compatible dimensions

| dimension | value |
|---|---|
| stud pitch | 16.0 mm |
| brick height | 19.2 mm |
| stud | Ø 9.4 mm, 4.5 mm tall, hollow (Ø 6.5 mm) |
| socket underneath | 9.5 mm wide, 5.0 mm deep, Ø 6 mm pins between the studs |
| holes in roofs, canopies and windows | Ø 9.6 mm |
| clearance between parts | 0.1 mm per side (a brick of N studs = N·16 − 0.2 mm) |
| scale | 1 : 52 (one brick of height = 1 m in reality) |

Where these values come from and how the house is split into parts is described in [`docs/DESIGN.md`](docs/DESIGN.md).

## Checks

`kit/build_kit.py` runs these checks after every build and prints the results. The current kit passes all of them:
* every part is a closed mesh in one piece, with no floating fragments, and fits the bed;
* overhangs in print orientation;
* thin walls (< 0.6 mm);
* no two parts overlap in the assembly (mesh collisions);
* every part can be put on from above in the given order, with nothing in the way;
* every stud is covered by the part above, and every part holds on at least one stud;
* no brick has fewer than 3 studs.

`kit/check_stl.py` then checks the exported STL files independently, without Blender.

Three remaining warnings are known and harmless:
* thin edges of the háček above the "Ž" in the lettering (~0.3 mm; it prints simplified);
* a sliver of a stone that is cut by the joint between two bricks;
* a corner of the bay's plinth cap that reaches 0.4 mm into the neighbouring brick.

## Regenerating

You need Blender 5 for the generators. The commands below use a Docker image named
`blender-local` with Blender 5.0 on the `PATH`; any Blender 5 install works the same way with
`blender -b …`. Run everything from the repository root.

```sh
# the house model and its preview renders -> house/
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P house/build_house.py -- house

# the full kit: parts, checks, STLs, 5 plates, calibration, guide -> variants/original/
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/build_kit.py -- variants/original
python3 kit/check_stl.py variants/original

# dense plates -> variants/original/plates_dense/   (pip install numpy)
python3 kit/nest_plates.py variants/original

# part-type catalogue -> variants/original/catalog/   (pip install numpy pillow)
python3 kit/catalog.py variants/original
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/catalog.py -- variants/original
python3 kit/catalog.py variants/original

# PDF manual -> variants/original/Vila_Blazenka_navod.pdf   (pip install reportlab pillow)
docker run --rm -v "$PWD":/w -w /w blender-local blender -b variants/original/kit.blend -P manual/render_manual.py
python3 manual/build_pdf.py
```

For the light variant, run the same commands with `variants/light` and add the argument `light`
to `build_kit.py` and `build_pdf.py`:

```sh
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/build_kit.py -- variants/light light
python3 kit/check_stl.py variants/light
python3 kit/nest_plates.py variants/light --like variants/original   # the same plates as the full kit
python3 kit/catalog.py variants/light          # and the other two catalogue steps
docker run --rm -v "$PWD":/w -w /w blender-local blender -b variants/light/kit.blend -P manual/render_manual.py
python3 manual/build_pdf.py light              # -> variants/light/Vila_Blazenka_navod_lehky.pdf

# compare with the full kit (Blender with numpy)
blender -b -P kit/compare_variants.py -- variants/original variants/light
```

The detailed variant is built the same way with `light_detail`; its close-up comparison pictures
need the `detail` render group of the original variant as well:

```sh
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/build_kit.py -- variants/light_detail light_detail
python3 kit/check_stl.py variants/light_detail
python3 kit/nest_plates.py variants/light_detail --like variants/light
python3 kit/catalog.py variants/light_detail   # and the other two catalogue steps
docker run --rm -v "$PWD":/w -w /w blender-local blender -b variants/light_detail/kit.blend -P manual/render_manual.py
docker run --rm -v "$PWD":/w -w /w blender-local blender -b variants/original/kit.blend -P manual/render_manual.py -- detail
python3 manual/build_pdf.py light_detail       # -> variants/light_detail/Vila_Blazenka_navod_lehky_detail.pdf

# check that hollowing kept every detail: the same facade built solid, then compared
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/build_kit.py -- /tmp/detail_solid detail
blender -b -P kit/compare_variants.py -- /tmp/detail_solid variants/light_detail
```

The manual renders (`manual/img/<variant>/`) and the PDF image cache (`manual/img_pdf/<variant>/`) are not in the
repository. Rendering them takes about 35 minutes on a CPU.

The preview images of the dense plates (`plate_NN_top.png`, `_3d.png`, `_labels.png` and `overview.png`) were
rendered once and are not regenerated by `nest_plates.py`. Re-running it clears the folder, so they are removed.

## Light variant

`variants/light/` is the same kit as `variants/original/`: the same 92 parts, the same plates, the
same manual. **The outside of every part is unchanged** (stones, cornices, windows, lettering,
studs, labels). Only the inside is hollow:

* **Bricks and the bay** have 0.9 mm walls and a 0.9 mm top, exactly 2 perimeters of a 0.4 mm
  nozzle. They are open underneath. The studs below are held by ribs on the walls and by Ø 6 mm
  tubes between the studs, as in genuine Duplo. The cavity keeps 0.9 mm from every outer face,
  grooves and angled walls included. It stays solid around windows, doors and niches, and behind
  the engraved part number.
* **Roofs** are shells, open underneath, 0.65 mm thick measured vertically (2 perimeters on the
  wing roof's slope). Each stud hole has a tube that reaches up into the shell. Dormers and the
  chimney stay solid.
* **Window and door panels**, the canopies and the stairs stay solid. The panels are mostly
  openings, so a cavity in them would save nothing.

Sliced in PrusaSlicer 2.9.4 for an Original Prusa MK4 (0.4 mm nozzle, profile 0.20mm QUALITY,
Generic PLA, default settings), every part on its own:

| | full (`variants/original/`) | light (`variants/light/`) | saving |
|---|---|---|---|
| bricks (74) | 770 g | 564 g | 27 % |
| roofs (2) | 357 g | 120 g | 66 % |
| windows and doors (12) | 110 g | 110 g | – |
| bay windows, canopies, stairs | 30 g | 30 g | – |
| **total** | **1 267 g** | **824 g** | **35 %** |
| print time | 86 h | 86 h | – |

The print time stays the same: the printer still traces the same outlines, and the cavities add
their own inner walls.

**Test bricks first.** `variants/light/test_bricks/` has six plain hollow bricks (2×2, 2×3 and
2×4), built the same way as the kit's bricks. Three have 0.9 mm walls, as in the light kit, and
three have 1.3 mm walls (3 perimeters). The wall thickness is engraved on the side.
`test_bricks_plate.stl` holds all six. Try how they hold on genuine Duplo and how strong they are.
To build the light kit with thicker walls, change `T_WALL = T_TOP = 0.9` in the `light` branch of
`kit/build_kit.py`.

`kit/compare_variants.py` checks each light part against the original part. No outer surface is
lost. The only exception is the 0.2 mm tip of a sill edge on the wing roof's gable windows, which
is thinner than the nozzle and does not print anyway. The walls are at least 0.9 mm, except a few
mm² inside the bricks next to the bay, where angled walls meet (at least 0.75 mm).

## Light variant with details

![The detailed variant: street front, roofs and plinth](docs/images/detail_street.jpg)

`variants/light_detail/` is the light kit (hollow parts, the same 92 parts, studs, plates and
build steps) with a facade modelled much closer to the photographs of the house. Everything new
is relief on the surface of the existing parts, and every new underside is at most 45° from
vertical, so the parts still print upright without supports:

* **roofs**: clay tiles in courses with stepped edges, staggered joints, ridge and hip caps, box
  gutters along the eaves; the dormer roofs are tiled too;
* **plinth**: smaller stones with bevelled edges, brick quoins on the corners, a brick course on
  edge with mortar joints on top;
* **cornices**: profiled string courses, a deeper wing eave, a frieze and a stepped eave cornice on
  the tower, stepped edges on the canopies, bands round the bay;
* **windows**: two-step surrounds, sills, a frieze and a head cornice over the ground-floor
  windows, glazing bars in the transoms, bars on the garden windows, a panelled porch door, a
  plank cellar door with brick jambs, a framed blind window between the street windows;
* **walls**: downpipes with brackets and shoes, a chimney with brick courses and a corbelled top.

| | full | light | light with details |
|---|---|---|---|
| bricks (74) | 770 g | 564 g | 562 g |
| roofs (2) | 357 g | 120 g | 177 g |
| windows and doors (12) | 110 g | 110 g | 114 g |
| bay windows, canopies, stairs | 30 g | 30 g | 31 g |
| **total** | **1 267 g** | **824 g** | **885 g** |
| print time | 86 h | 86 h | 94 h |

(The same slicer settings as above.) The details cost 61 g more than the light kit, mostly the
tiles, caps and gutters on the roofs, and about 8 hours more printing for all the extra outlines.
The plain test bricks of `variants/light/test_bricks/` apply here as well.

The details are switched on by `D.DETAIL` in `house/build_house.py` (the `light_detail` and
`detail` arguments of `build_kit.py`; `detail` gives the same facade with solid parts, for
comparison). The original and light variants build exactly as before. The way the details are
modelled is described in [docs/DESIGN.md](docs/DESIGN.md#7-light-variant-with-a-richer-facade-variantslight_detail).

Checks: no collisions, every part a closed mesh, the same overhangs as the light kit (plus 5 mm² on
the bay), and `compare_variants.py` against the solid build loses no visible surface (at most a
few mm² where the downpipes meet the wall and under the hip caps at the tower's eaves).

## Simplifications compared with the real house

* Dimensions are rounded to the 0.83 m grid:
  * the tower is 6 × 12 studs (5.0 × 10.0 m; really 5.2 × 10.3 m);
  * the wing is 7 × 11 studs (really 5.66 × 9.3 m).
* The tower sticks out towards the street by only 1 mm instead of 30 cm. Otherwise the bottom layer would hit the baseplate studs.
* The windows have a thicker bottom rail, because the panel has to stay solid above the stud holes.
* The bay corners have no studs, because the slanted walls cross the grid there.
* The window in the west wall of the wing is moved 0.4 m south, so that the corner brick has 3 studs.

## License

* **Everything except the bundled fonts** (code, models, STL files, renders, photos and the PDF manuals): [MIT](LICENSE).
* **Bundled fonts:**
  * Fraunces and Inter in `manual/fonts/` are under the SIL Open Font License 1.1 (license files are next to them).
  * DejaVu Sans in `kit/font/` is under the Bitstream Vera license.

LEGO® and DUPLO® are trademarks of the LEGO Group. This project is not affiliated with,
sponsored or endorsed by the LEGO Group.
