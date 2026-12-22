# MagForge

The magnet tool for OrcaSlicer 2.5+. MagForge:

- finds the magnet holes already in a model,
- tells you which magnets fit with your printer's clearance,
- plans new or resized pockets,
- adds the pause at the right layer so magnets get sealed in.

**Version 1.2.0 (Portuguese (Brazil)).** 1.1.1 is on Orca Cloud.

![MagForge tab](docs/screenshot-tab.png) <!-- placeholder: add a screenshot -->
![Detect and match](docs/detect.gif) <!-- placeholder: add a GIF -->

## What it does

| Tab | What you do there |
|---|---|
| **Detect** | **Find magnet holes** scans every object for magnet-sized holes and sealed voids, and picks the best magnet for each. Click one to see every magnet that fits. **Use** plans a pocket for that magnet, for one hole or all matching holes. ([details](#hole-detection)) |
| **Add / Edit** | Pick a magnet and a fit, then click a face in MagForge's 3D view. ([fits](#fits), [pockets in Orca](#how-pockets-get-into-orca)) |
| **Library** | 833 standard magnets: discs, rods, blocks, cubes, rings, countersunk rings and blocks (M2–M6), spheres, pot magnets, arcs, ferrite and SmCo. Search (`6x3`, `ring`, `m3`…) and filter by shape, size, grade, material or tag. Popular sizes come first, and ★ pins favourites. |
| **My Magnets** | Add, edit, duplicate and delete your own magnets in any shape. Import and export JSON or CSV. Catalogue updates never touch them. |
| **Calibrate** | Shows the clearances in use for this printer + filament. Makes a test coupon, a numbered row of holes at stepped clearances for the magnet you pick. Print it, click the number that fit best, and that value is saved. |
| **BOM** | Every magnet you need, with size, grade, quantity, polarity and which pause each goes in. Lists the pauses with layer and Z, and what the last G-code export did. Export CSV or text. |
| **⚙ Settings** | Pauses (message, park, z-hop, purge, BOM as G-code comments), the printer's pause G-code (**Fix pause G-code** puts one into your printer preset), pocket defaults, the side panel. |

**Hole detection** finds round, hex and rectangular holes at any angle: blind, through or fully enclosed (a sealed void). It also finds spherical voids and countersinks. Each hole is listed as **fits snug**, **fits loose** or **too tight**, with the clearance in mm per side. Low-poly holes are measured across the flats, not the corners, so an 8-sided "6 mm" hole is treated as the 5.7 mm it really is.

<a id="fits"></a>**Fits:**

| Fit | What you get |
|---|---|
| Press-fit | Open recess. Options: chamfer, crush ribs. |
| Glue | Open recess. Option: glue channel. |
| Sealed | Pause added automatically. Works on top, bottom or upright side faces. |
| Side slot | The magnet slides in from the wall, so no pause is needed. |

**Other options:**
- pocket shape (round, hex or rectangle) and turn;
- cover thickness and depth offset;
- corner vents;
- polarity (which pole faces out);
- patterns: linear, grid, circular, mirror;
- mating pairs with opposite poles;
- a wall-thickness check that warns when a pocket is too close to the surface or breaks out.

A small **side panel** in Prepare and Preview lists the magnets to have ready and a tick-off list of the pauses.

## How pockets get into Orca (for now)

OrcaSlicer 2.5's plugin API can read the project but can't add parts to it. So MagForge never exports or replaces your project. Instead, each pocket gets a card:

```
#3 6×3 disc · sealed · Base
1. In Orca's Prepare tab, right-click Base → Add Negative Part → Cylinder: Diameter 6.35, Height 3.20.
2. With the new part selected, press M (Move), set the menu to Object and type Position:
  Position  -12.00 7.00   3.40
Optional: rename the part to MagForge #3 6x3 disc S-up                       ✓ in Orca
```

- **Simple pockets:** use Orca's own negative **Cylinder** or **Cube** and type in the numbers. **Copy values** puts them on the clipboard.
- **Shaped pockets** (chamfer, ribs, glue channel, hex, vents, side slot) and **patterns:** MagForge saves an STL in its `pockets` folder. Use **Add negative part → Load…** and set the position shown. **STL of selected** merges several pockets into one file, for one load.
- **Checking:** MagForge watches the project. When you add or change a part, its card shows **✓ in Orca**, **wrong size** or **off by x mm**.
- **Pauses:** only pockets that really exist in Orca get a pause.
- **Your own negative parts:** parts you add without MagForge show up under *Negative parts not from MagForge* and can be used as magnet pockets.
- **Shrinking a hole:** MagForge also gives the values for a **filler** part (Add part → Cylinder) that fills the old hole, then a smaller negative part.

When Orca adds a plugin API for adding parts, this becomes one click.

## Pauses

- **Automatic for sealed voids:** a hidden void in a model gets planned, with its pause, as soon as the model is on the plate. Delete it with ✕ if it isn't for a magnet; ⚙ Settings switches this to manual.
- **Where:** each sealed pocket pauses just before the first layer that covers it, using the layer heights in the sliced G-code. Variable layer height works too.
- **Grouping:** pockets that close on the same layer share one pause.
- **Message:** shown on the printer (`M117`, plus `RESPOND` on Klipper), for example `MagForge pause 1/2: insert 4 x 6x3 disc (2 N side UP, 2 S side UP) - magnets 3–6`.
- **Pause command:** your printer profile's own `machine_pause_gcode`. If it's empty, MagForge warns you and offers presets: Klipper `PAUSE`/`M600`, Marlin `M0`/`M601`/`M600`, Bambu `M400 U1`, RRF `M226`.
- **Optional:** park the head with a z-hop, then purge and return after resume.
- **Pauses on Orca's slider:** the pauses go into the exported G-code, so Orca's Preview slider doesn't show them. If you'd rather add them on the slider yourself, choose *Just tell me the layers* in BOM. MagForge still adds the message, and never pauses twice on one layer.
- **Blocked:** sealed pockets are blocked when the print sequence is *by object* (MagForge warns at slicing too) or when a raft is on.

## Language

English or Portuguese (Brazil) (since 1.2.0). Auto follows OrcaSlicer's language, else the computer's; the language box at the top right of the MagForge tab lets you pick it yourself, and your choice is saved with the plugin's settings.

## Install (local testing)

1. Build: `python tools/build.py` (makes `MagForge_any_any.py` and `dist/magforge-1.1.0-py3-none-any.whl`).
2. In OrcaSlicer: **Plugins** → arrow → **Install local plugin** → pick `MagForge_any_any.py` → Activate.
   - The wheel installs the same way. It's untested in Orca, so use the `.py` for now.
3. The first load installs `numpy` (bundled uv) and asks for the **threading** permission. That's the only permission requested.
   - Opening the coupon on the plate or the exports folder may ask once to start a program.
4. **Switch on the pause step once per process preset:** Prepare → Process (Global) → Others → Slicing Pipeline Plugin → **+ Add plugin** → **MagForge pauses**, then save the preset. Orca only runs slicing plugins that are listed there. MagForge warns you when it's off.
5. Open the **MagForge** tab next to Prepare / Preview / Device.

**Orca Cloud** (later, when you say so): upload `MagForge_any_any.py`, paste `DESCRIPTION.md` and the top CHANGELOG entry, and use `branding/logo.png` as the image. Follow the release checklist in the folder above.

> `_shared/apply_standard.py` writes `dependencies = []`, which would remove numpy. So MagForge isn't in its list. `tools/build.py` writes MagForge's header in the same house style.

## Data and permissions

Everything is kept in MagForge's own data folder, `orca_plugins/plugin_data/…`:

| File / folder | Holds |
|---|---|
| `settings.json` | settings |
| `my_magnets.json` | your magnets and pinned favourites |
| `calibration.json` | clearances per printer + filament |
| `plan.json` | pockets per project |
| `pockets/` | pocket STLs |
| `coupons/` | calibration coupons |
| `exports/` | BOM and My Magnets exports |

- **No network access.**
- **Open folder** opens MagForge's own folders in Explorer (Finder, or `xdg-open` on Linux). That program is asked for in the one approval when the plugin loads (1.1.1+).
- **Files you import** are read by the page itself, so MagForge needs no file permission for them.
- **Errors** come back as messages in the tab and as Orca notifications. Full tracebacks go to Orca's Python log. A failure never takes Orca down.

## Build and test

```
python tools/build_catalogue.py         # regenerate src/magforge/data/magnets.json
python -m unittest discover -s tests    # 47 tests: geometry, detection, clearance, layers, G-code, library, session, built plugin
set MAGFORGE_CLI=1 & python -m unittest tests.test_core.OrcaCli   # slices a real sealed void with orca-slicer.exe
python tools/preview_server.py          # the tab in a normal browser, with a fake plate (http://localhost:8765)
python tools/build.py                   # MagForge_any_any.py + wheel
```

## Files

```
MagForge_any_any.py   built plugin (generated; edit src/, not this)
src/magforge/         plugin.py (only file that imports orca), session.py, detect.py, match.py, plan.py,
                      pocket.py, solids.py, layers.py, clearance.py, gcode_post.py, live.py, library.py,
                      patterns.py, bom.py, coupon.py, meshio.py, assets.py, i18n.py (Portuguese table), data/, ui/
tools/                build.py, amalgamate.py, build_catalogue.py, preview_server.py
tests/                test_core.py, test_bundle.py, test_language.py, fake_host.py, fake_orca.py
branding/             logo.svg, logo.png, mini_logo.svg (from _shared/make_logos.py)
PLAN.md SOURCES.md DESCRIPTION.md CHANGELOG.md LICENSE
```

MIT licence. No code from Embedder (GPL-3.0) is used. It was only read for facts about OrcaSlicer's own formats.
