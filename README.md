# Vila Blaženka: a 3D-printable house kit compatible with LEGO® Duplo®

A model of a family villa in Dobřichovice (Czech Republic) split into **92 parts** that print in a
single filament without supports. The parts snap together like Duplo and also fit genuine Duplo
bricks and baseplates.

![Vila Blaženka, the assembled kit](docs/images/hero.jpg)

* **Assembly manual (Czech):** [`manual/Vila_Blazenka_navod.pdf`](manual/Vila_Blazenka_navod.pdf), 20 pages A4 landscape. It covers printing, all 24 part types and 12 build steps with layer plans.
* **Ready to print:** single parts in [`kit/stl/`](kit/stl), or the whole kit on **4 plates** of 240 × 240 mm in [`kit/plates_dense/`](kit/plates_dense).
* **Finished size:** about 23 × 23 × 22 cm, with a footprint of 15 × 14 studs. It fits a 24 × 24 Duplo baseplate.
* **Material:** about 1.5 kg of PLA.

| | | |
|---|---|---|
| ![](docs/images/hero_filament.jpg) | ![](docs/images/open_roofs.jpg) | ![](docs/images/exploded.jpg) |
| printed in one colour | both roofs come off, so you can play inside | the 12 build steps |

## Repository layout

| path | contents |
|---|---|
| `kit/stl/` | the 92 parts, one file each, already **in print orientation** and on the bed |
| `kit/plates_dense/` | **the whole kit on 4 plates** of 240 × 240 mm. Includes the contents list, an overview (`overview.png`), screenshots with part numbers, top and 3D previews, and SVG plans |
| `kit/plates/` | the original simpler layout on 5 plates of 240 × 240 mm |
| `kit/calibration/` | 4 test bricks for tuning the fit (print these first) |
| `kit/catalog/` | catalogue of the **24 part types**. `catalog.png` shows each type with a picture, stud diagram, count and part numbers. The same is in `catalog.md` |
| `kit/guide/` | quick build-step renders and the layer plans with part numbers (`layer_plan_N.svg`) |
| `kit/parts.csv` | part list: kind, layer, studs, print size and check results |
| `kit/kit.blend` | the assembled kit in Blender |
| `manual/` | the PDF manual and its sources: renders (`render_manual.py`), typesetting (`build_pdf.py`), build steps (`manual_data.py`) and fonts |
| `house/` | the parametric house model (`build_house.py`) the kit is derived from, with preview renders |
| `docs/` | design notes ([`DESIGN.md`](docs/DESIGN.md)), photos of the real house and README images |

### Scripts

| script | runs in | what it does |
|---|---|---|
| `house/build_house.py` | Blender | builds the house model from real dimensions and renders previews |
| `kit/build_kit.py` | Blender | rebuilds the house on the Duplo grid, cuts it into parts, runs all checks and exports STLs, plates, calibration bricks, `parts.csv`, guide renders and layer plans |
| `kit/check_stl.py` | Python | independent check of the exported STLs: closed mesh, bed placement, size and a filament estimate |
| `kit/nest_plates.py` | Python + numpy | dense nesting onto as few plates as possible (`kit/plates_dense/`) |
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

* **Calibrate first.** Print the 4 bricks from `kit/calibration/`. You can tell them apart by the number of vertical notches.
  * Try to snap each one onto a genuine Duplo brick, and to put a genuine Duplo brick on top of it.
  * Variant 3 is the default: a 9.5 mm socket and a Ø 9.4 mm stud.
  * If another variant fits better, change `SOCKET_W` and `STUD_D` at the top of `kit/build_kit.py` and regenerate (see below).
* **Recommended settings:** PLA, 0.4 mm nozzle, 0.2 mm layers, 3 perimeters, 4–5 top and bottom layers, 15 % infill, **no supports**, elephant-foot compensation on.
* **Every part prints without supports:**
  * the undersides of cornices are chamfered at 45°;
  * the plinth stones have slanted sides;
  * windows print lying flat, so all their details grow upwards;
  * the teardrop stud holes in windows have a 45° ceiling.
* **The only horizontal overhangs are:**
  * bridges: socket ceilings (9.5 mm) and the tops of the bay windows and the door (≤ 18 mm);
  * small overhangs up to 2 mm: dormer canopy rims, the chimney cap, gable window sills, the finials and the undersides of the letters.
* **Filament:** about 1.5 kg of PLA. The parts total 2.9 l, and the roofs are about 40 % of that.

Every part fits a 250 × 250 mm bed.

**Fewest prints: `kit/plates_dense/`.** The whole kit fits on **4 plates** of 240 × 240 mm.
* Parts are only rotated about the vertical axis, so their print orientation is the same as in `kit/stl/`.
* They are nested by their real footprint, so the L-bricks interlock. Parts are at least 4 mm apart.
* 4 plates is the minimum. Even with no gaps, the footprints cover 2.67 plates, and with a 3–4 mm gap they need more than 3.
* Plate 1 holds both roofs. It is 93 mm tall and takes longest to print.
* On a full plate, one part that comes loose can knock over its neighbours, so watch the first layer.

For smaller printers, print the parts one by one from `kit/stl/`. The largest part is the tower roof at 110 × 205 mm.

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

# the kit: parts, checks, STLs, 5 plates, calibration, guide -> kit/
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/build_kit.py -- kit
python3 kit/check_stl.py kit

# dense plates -> kit/plates_dense/   (pip install numpy)
python3 kit/nest_plates.py kit

# part-type catalogue -> kit/catalog/   (pip install numpy pillow)
python3 kit/catalog.py kit
docker run --rm -v "$PWD":/w -w /w blender-local blender -b -P kit/catalog.py -- kit
python3 kit/catalog.py kit

# PDF manual -> manual/   (pip install reportlab pillow)
docker run --rm -v "$PWD":/w -w /w blender-local blender -b kit/kit.blend -P manual/render_manual.py
python3 manual/build_pdf.py
```

The manual renders (`manual/img/`) and the PDF image cache (`manual/img_pdf/`) are not in the
repository. Rendering them takes about 35 minutes on a CPU.

The preview images of the dense plates (`plate_NN_top.png`, `_3d.png`, `_labels.png` and `overview.png`) were
rendered once and are not regenerated by `nest_plates.py`. Re-running it clears the folder, so they are removed.

## Simplifications compared with the real house

* Dimensions are rounded to the 0.83 m grid:
  * the tower is 6 × 12 studs (5.0 × 10.0 m; really 5.2 × 10.3 m);
  * the wing is 7 × 11 studs (really 5.66 × 9.3 m).
* The tower sticks out towards the street by only 1 mm instead of 30 cm. Otherwise the bottom layer would hit the baseplate studs.
* The windows have a thicker bottom rail, because the panel has to stay solid above the stud holes.
* The bay corners have no studs, because the slanted walls cross the grid there.
* The window in the west wall of the wing is moved 0.4 m south, so that the corner brick has 3 studs.

## License

* **Code** (all `.py` files): [MIT](LICENSE).
* **Models, STL files, renders, photos and the PDF manual:** [CC BY 4.0](LICENSE-CC-BY-4.0.txt).
* **Bundled fonts:**
  * Fraunces and Inter in `manual/fonts/` are under the SIL Open Font License 1.1 (license files are next to them).
  * DejaVu Sans in `kit/catalog/font/` is under the Bitstream Vera license.

LEGO® and DUPLO® are trademarks of the LEGO Group. This project is not affiliated with,
sponsored or endorsed by the LEGO Group.
