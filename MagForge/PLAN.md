# MagForge: build plan

Status: **built, version 1.0.0, released** (2026-11-26). Decisions: D1 Pages tab + dock panel; D2 numpy;
D3 both the single `.py` and a wheel. Not published.

MagForge is the magnet tool for OrcaSlicer 2.5+. It finds the magnet holes already in a model, says which
magnets fit, resizes holes or adds new pockets sized for your printer, and puts the pause on the right layer
so magnets get sealed in.

---

## 1. What the research found

### Sources read

- OrcaSlicer plugin docs: `plugin_development`, `api_reference/registry`, `host`, `host_ui`, `slicing`,
  `lifecycle_events`, `plugin_system`, `plugin_audit_hook` (orcaslicer.com/wiki/developer_reference/...).
- Your own API dumps: `Orca Mega Debugger/dev/orca-2.5.1-api.json` and `orca-2.5.2-api-docs.md`.
- Your `Local Model Library` plugin: how it hands a file to the running OrcaSlicer on Windows, macOS and Linux.
- Embedder (github.com/bloodf/embedder): `docs/architecture.md`, `docs/pockets.md`, `docs/3mf.md`.

### Embedder licence: GPL-3.0-only

MagForge is MIT, so **no Embedder code is copied**. I only take facts about OrcaSlicer itself from its docs:
the 3MF format, the pause XML and its own CLI test results. Those are facts about OrcaSlicer, not
Embedder's code. Everything gets written fresh and checked again with our own slice tests.

### What the plugin API can and can't do (2.5.x)

| Need | API? | What MagForge does |
|---|---|---|
| Read meshes, transforms, part types | Yes, `orca.host.model()`, read-only, numpy arrays. Each part says if it is a negative part (`is_negative_volume()`), a modifier or a model part, with its name, matrix and mesh. | **Everything works on the live project.** Nothing is exported. MagForge reads it again whenever Orca reports a change (`ObjectChanged`, `ObjectAdded`, ...). |
| Add negative parts or modifiers to the live project | **No.** The host API is read-only. | **For now, you add the part and MagForge sizes it** (section 1b). Orca's built-in negative Cylinder/Box takes the exact size and position MagForge gives you, or you load the pocket STL that MagForge makes. MagForge then checks the part you added and shows ✓ or what's off. When Orca adds an API for adding parts, MagForge will switch to adding it in one click. |
| Put a pause on a layer | **No API** | MagForge works out the pause layer from the live negative parts. It then **adds the pause into the G-code** as the G-code is exported (`psGCodePostProcess`), using your printer's `machine_pause_gcode`. It skips any layer where you already put a pause on Orca's slider by hand. You can also choose "tell me the layer" if you want to see the pause on the slider. |
| Pause message, park, z-hop, purge, BOM comments | Only by editing the G-code text | The same G-code step adds the message (`M117`), the park/z-hop/purge and the BOM comments. It is safe to run twice: Orca runs this step separately for export and for upload. |
| Highlight holes in Orca's 3D view | **No API** (no overlay, selection or camera) | MagForge has its own 3D view (three.js, inline, offline) in its tab. Detected holes are coloured there, and you click faces there. |
| Read printer, filament and process settings | Yes, `preset_bundle().full_config_value(key)` and `ctx.config_value(key)` | Reads `machine_pause_gcode`, `print_sequence`, `xy_hole_compensation`, `xy_contour_compensation`, `layer_height`, `initial_layer_print_height`, `raft_layers`, the printer preset name and the filament preset names. |
| Edit the printer's pause G-code (the presets) | Yes, `orca.host.preset.PresetEditor.begin_update/set/commit` (2.5.2) | The "Fix pause G-code" button stages the change in your printer preset and shows it first. Orca marks the preset as changed, and nothing is saved until you save it. |
| Docked panel | Yes, `create_dock_panel(html, dock=...)`, about 320 px wide, Prepare and Preview tabs only | See decision D1 below. |
| File picker | **None in the API** | Import uses an HTML `<input type=file>` in the page: the page reads the file and sends its text. Export writes to the plugin's storage folder and shows the file. A browser download may also work, which I'll test. |
| Lifecycle events | Yes (ProjectOpened, ObjectChanged, PresetSelected, SliceStarted, ...) | Reads the model again, checks the parts you added against the plan, and checks `print_sequence` when slicing starts. |
| Open a file in the running OrcaSlicer | Not in the API | Only for the calibration coupon, which is a new model and not your project. It uses the same approach as your `Local Model Library` (`WM_COPYDATA` on Windows, `open -a` on macOS, D-Bus on Linux), or you can load the STL yourself. |
| Orca Cloud publishing | Not documented | Done by hand, using the checklist in your `README.md`. |

**Limits you will notice:**

1. **Your project is never exported or replaced.** But until Orca can add parts from a plugin, **you add
   each negative part yourself**: about 30 seconds per pocket, or one STL load for a whole pattern.
2. **Automatic pauses go into the G-code, not onto Orca's layer slider.** So the Preview slider doesn't show
   them. MagForge's panel lists every pause with its layer and Z, and the G-code viewer shows them after
   export. If you want them on the slider, use "tell me the layer" and add them yourself.
3. Holes are highlighted in MagForge's own 3D view, not in Orca's.
4. Sealed pockets are blocked when the print sequence is **by object**, because that prints one object at a
   time and a layer pause would stop the wrong object. They are also blocked when there is a **raft**, or in
   v1 when **variable layer height** is on. Open recesses and side slots still work.

### 1b. Adding a pocket by hand (until Orca can add parts from a plugin)

For each pocket, MagForge shows a card like this:

```
Pocket 3 – 6×3 disc, sealed, S side UP           [Copy values]  [Save STL]
In Orca: right-click "Base" → Add negative part → Cylinder, then in Object manipulation:
  Size      X 6.40   Y 6.40   Z 3.20 mm
  Position  X 12.00  Y -8.50  Z 4.60 mm        (object coordinates)
  Rotation  X 0      Y 0      Z 0  °
  Name      MagForge #3 6x3 S-up               (optional, helps matching)
Status: ✓ found – matches within 0.02 mm
```

- **Simple pockets** (round or rectangular, plain): use Orca's own **negative Cylinder or Box** and type
  the numbers in.
- **Shaped pockets** (chamfer, crush ribs, glue channel, hex, side slot, N/S mark) and **patterns**:
  - MagForge saves one STL for the pocket, or for the whole pattern, into its folder.
  - You add it with **Add negative part → Load…**. The STL is already in the object's coordinates, so
    it lands in place with position 0,0,0.
  - **Open folder** shows the file.
- **Checking:**
  - Each time Orca reports a change, MagForge reads the object's negative parts and matches each one to a
    planned pocket. It matches by name first, then by size and position.
  - The status shows **✓ matches**, **too small by 0.10 mm**, **moved 1.2 mm**, or **missing**.
  - Pauses and the BOM come only from parts that actually exist, so a pocket you never added never gets a
    pause.
- **Negative parts you added yourself**, without MagForge, are treated as pockets too. MagForge shows the
  magnet that fits, and they get a pause if they are sealed inside.
- **Shrinking a hole** uses a normal part (Add part → Cylinder) as a filler, plus a smaller negative part.
  MagForge gives the values for both.
- Stage 1 checks which coordinates Orca's Object manipulation panel shows for a part, and how it handles
  rotation, so the numbers MagForge gives can be typed straight in.

---

## 2. Architecture

```
MagForge/
  PLAN.md  README.md  DESCRIPTION.md  CHANGELOG.md  LICENSE (MIT)  SOURCES.md
  MagForge_any_any.py            the built plugin, house style (what you install and upload)
  dist/magforge-X.Y.Z-py3-none-any.whl     the same code as a wheel
  src/magforge/
    plugin.py        the ONLY module that imports orca: capabilities, permissions, commands, handoff
    library.py       catalogue + My Magnets: load, search, filter, validate, import/export JSON/CSV
    clearance.py     fit types, defaults, per-printer/filament calibration, Orca compensation maths
    detect.py        hole and void detection: shells, patches, circle/rect fitting, classification
    match.py         rank library magnets against a detected cavity
    pocket.py        pocket solids: shapes, chamfer, crush ribs, glue channel, side slot, filler
    layers.py        layer grid, pause-Z rule, grouping, blocks and warnings
    walls.py         ray casts for minimum wall/skin thickness
    patterns.py      linear, circular and mirror arrays; pairing and polarity
    live.py          read the live model: objects, parts, negative parts, matrices; match parts to plan
    handpart.py      the values for each pocket card (size, position, rotation) and the pocket STLs
    gcode_post.py    psGCodePostProcess: messages, park/z-hop/purge, BOM comments, checks
    coupon.py        calibration test-coupon mesh (STL/3MF), with engraved step labels
    bom.py           bill of materials: CSV, text and G-code comments
    meshio.py        STL read/write, small mesh helpers
    data/magnets.json        the catalogue, generated (never hand-edited)
    ui/app.html              the page, built into one offline file (three.js inlined, MIT)
  tools/
    build_catalogue.py   generates data/magnets.json from the size series in SOURCES.md
    build.py             makes MagForge_any_any.py (one file) and the wheel
    make_samples.py      generates test STLs and 3MFs
    threemf_test.py      test-only: builds 3MFs with negative parts for CLI slice tests (never used on your projects)
  tests/                 unittest (standard library), a fake orca module, generated fixtures
```

- **One source, two builds.** The plugin is written as normal modules so it can be tested. `tools/build.py`
  packs them into the single-file `MagForge_any_any.py` (your house style, with the `_any_any.py` name and
  the standard header from `_shared/apply_standard.py`). The modules sit in it as strings, loaded by a small
  importer. The same build also makes a pure-Python wheel.
- **Only `plugin.py` imports `orca`.** Everything else is tested without OrcaSlicer.
- **Dependency:** `numpy`. It is the documented way to read meshes, and circle fitting and ray casting need
  it on big meshes. Orca installs it with uv on first load.
- **Capabilities:**
  1. `MagForge`: a Pages capability, the main tab (see D1).
  2. `MagForge pauses`: a Slicing Pipeline capability at `psGCodePostProcess`.
- **Threads:** the page bridge runs on the UI thread. Reading the model runs there too. Detection, detection,
  planning and writing run on worker threads, and the reply is posted when done, the way your other plugins
  do it.
- **The pause plan is kept up to date as you edit.** The G-code step can't safely reach the model (that
  step runs off the UI thread, and `ctx.print` is empty there), so it uses the latest pause plan the tab
  worked out. It is checked against the plan read when slicing starts, and against the layer heights in the
  G-code. If they don't match, MagForge adds no pauses and shows an error notification.
- **Errors:** a command never raises into Orca. Every handler is wrapped: the page gets `{code, detail}`,
  expected failures return `ExecutionResult.failure(...)`, and anything unexpected goes to the Python log with
  a traceback and to an Orca `push_notification` (warning or error level). The slicer is never crashed.

### Storage (all in `orca.host.plugin.storage()`)

```
settings.json         UI, fit defaults, pause options
my_magnets.json       your magnets and favourites (catalogue updates never touch this)
calibration.json      clearances per printer preset + filament preset (+ filament type fallback)
plan.json             the current pockets, pauses and polarity per project, keyed by project path + object
pockets/              pocket STLs to load as negative parts (old ones cleaned after 30 days)
exports/              BOM CSV/TXT, My Magnets exports, calibration coupons
```

### Permissions

Only `threading=True`. Storage is allowed without a prompt, and the G-code folder is allowed during
`psGCodePostProcess`. No network. Imports come through the page, so there is no file-system permission for
picked files. Opening a file in Orca needs `process` only on macOS (`/usr/bin/open`) and Linux
(`dbus-send`). Windows uses ctypes, as your Local Model Library does.

---

## 3. Feature design

### 3.1 Magnet library

**Schema** (one entry):

```json
{
  "id": "disc-6x3-n52",
  "shape": "disc",
  "dims": {"d": 6.0, "t": 3.0},
  "tol": 0.05,
  "material": "NdFeB", "grade": "N52", "coating": "NiCuNi",
  "magnetisation": "axial",
  "pull_kg_est": 0.85, "pull_is_estimate": true,
  "tags": ["popular", "tabletop"],
  "source": "catalogue"
}
```

**Shapes and their dimensions:**

| Shape | Dimensions |
|---|---|
| `disc` | `d`, `t` (t ≤ d) |
| `rod` | `d`, `t` (t > d) |
| `block` | `l`, `w`, `h` |
| `cube` | `a` |
| `ring` | `od`, `id`, `t` |
| `cs_ring` | `od`, `t`, `cs_angle`, `screw` |
| `cs_block` | `l`, `w`, `h`, `cs_angle`, `screw` |
| `sphere` | `d` |
| `arc` | `ro`, `ri`, `angle`, `h` (low priority) |
| `pot` | `d`, `h`, `mount` (`cs` / `thread_m*` / `through`) |

`magnetisation` is `axial`, `diametric` or `through_thickness`.

**Catalogue:** about 700–900 entries, generated by `tools/build_catalogue.py`. Each magnet size is one
entry, with N35–N52 as available grades. Grade changes the pull estimate but not the pocket, so the
catalogue doesn't hold a copy of every size for every grade.

| Group | What it covers |
|---|---|
| Discs | Ø1–50 mm in the standard thickness steps (0.5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10 mm), cut down to the combinations retailers actually sell |
| Rods | Rods |
| Blocks and cubes | Common blocks and cubes |
| Rings | Rings |
| Countersunk | Countersunk rings and blocks for M2–M6 |
| Spheres | Ø3–Ø25 |
| Pots | Common pot magnets |
| Ferrite | Ferrite discs and blocks (Y30/C8) |

Grades and pull: each entry lists all its available grades. The UI picks the grade, and the default is N52
for NdFeB.

**Popular sizes:** about 50 are tagged `popular` and sort first: 3×1, 3×2, 4×2, 5×1, 5×2, 5×3, 6×2, 6×3,
8×2, 8×3, 10×1, 10×2, 10×3, 10×5, 12×2, 12×3, 15×3, 20×3, 20×5 and the common blocks, rings and
countersunks. Sizes common in wargaming get the `tabletop` tag (2×1, 3×1, 3×2, 4×2, 5×1, 5×2, 6×2, 6×3, 8×3).

**Pull force:** a simple estimate from the magnet's grade (Br) and size, for an axial magnet on a thick
steel plate. It is always shown as "≈ x kg (estimate)".

**SOURCES.md:** where each size series comes from (common sizes sold across mainstream magnet retailers,
DIN/ISO screw sizes for the countersinks, and typical Br values per grade). No store is scraped.

**My Magnets:**
- Add, edit, duplicate, delete and pin favourites.
- Import and export as JSON and CSV. Import checks each entry and reports bad rows instead of failing.
- Kept in `my_magnets.json` with `source: "user"`. Catalogue ids and user ids never collide (user ids start
  with `u-`).

**Search:**
- Shape, size range (main dimension min/max), grade, material and tag, plus free text ("6x3").
- Sort order: favourites, then popular, then size.

### 3.2 Clearance and calibration

**Fit types:**

| Fit | Purpose | XY round, per side | XY rect, per side | Z |
|---|---|---|---|---|
| Press | holds by friction | +0.10 | +0.08 | +0.10 |
| Glue | room for glue | +0.20 | +0.18 | +0.15 |
| Sealed | dropped into a pause pocket | +0.15 | +0.12 | +0.20 |

- The numbers are the defaults per side, in mm, for PLA. They are added to the magnet's tolerance (+tol).
  The diameter grows by twice the per-side value: press-fit ≈ +0.2 mm on Ø, which matches your
  0.15–0.25 range.
- **Filament adjustment:** PLA +0, PETG +0.05, ABS/ASA +0.03, TPU +0.10 per side, read from the
  filament's `filament_type`. You can override it per filament preset.
- **Lookup order:** calibrated (printer + filament preset) → calibrated (printer + filament type) → printer
  override → defaults + filament adjustment.
- **Orca compensation:** Orca's `xy_hole_compensation` changes holes *in the sliced layer*, and the pockets'
  negative parts become holes there. So MagForge models the pocket at `wanted − xy_hole_compensation`.
  `xy_contour_compensation` doesn't change holes. Sealed voids are holes inside the layer, so they are
  compensated too. Two things are checked with real slices in Stage 3, not assumed: whether this holds for
  every pocket kind, and whether `hole_to_polyhole` changes round pockets. If polyhole is on, the UI warns
  and offers to plan for it.
- **Calibration wizard:**
  1. Pick a magnet and a fit.
  2. MagForge makes a coupon: a strip with 7–9 holes stepping the clearance (e.g. −0.10 to +0.30 per side in
     0.05 steps), numbered with engraved digits. Its height is the magnet height + 1.5 mm, and holes are at
     least 3 mm apart.
  3. It opens in Orca as a new project.
  4. You print it and click the number that fit best.
  5. That clearance is saved for this printer preset + filament preset and fit type.
  6. A "sealed" coupon version carries a real pause, so you can test the whole flow.

### 3.3 Hole detection (the hard part)

The input is each part's mesh in the object frame, read from the live `host.model()` (vertices, triangles, part
matrix and instance matrix). Existing negative parts are also listed as pockets.

1. **Clean up:** weld vertices (1e-5 mm), build edge adjacency, and work out face normals and areas.
2. **Shells:** split the mesh into connected shells. Signed volume and point-in-solid tests sort them:
   - a negative-volume shell inside another → an **enclosed void** (a sealed cavity already in the model);
   - a separate solid → a separate body (skipped).
3. **Planar patches:** grow regions of faces whose normals are within 2° of each other.
4. **Cylindrical walls:** gather faces whose normals are perpendicular to a shared axis. The axis is the
   smallest eigenvector of the covariance of the normals: the normals of a cylinder lie in one plane.
   Cylinders **at any angle** are handled.
   - Project the wall vertices onto the plane perpendicular to the axis.
   - Fit a circle: an algebraic fit (Kåsa/Taubin), then refined with Gauss–Newton. Report the RMS error.
   - **Low-poly correction:** with N facets, the vertices lie on the circumscribed circle, so the usable
     (inscribed) diameter is `2R·cos(π/N)`. Both are reported, and matching uses the inscribed one. N is
     found from the angles between vertices around the axis.
   - **Concave check:** the wall normals must point *towards* the axis, which makes it a hole. A boss or
     peg is skipped.
5. **Rectangular pockets:** 4 planar wall patches whose normals are two inward-facing pairs of opposites
   at 90°. Size comes from the distance between each opposite pair, along an oriented frame, so tilted
   pockets work too. Square counts as rectangle with equal sides. A hexagon is flagged as hex (6 walls)
   and matched against discs by its width across the flats.
6. **Classify each cavity by its ends:**

   | Ends | Kind |
   |---|---|
   | floor + open top | **blind** |
   | open both ends | **through** |
   | both ends closed (or a void shell) | **enclosed** |
   | the wall has a gap in its arc, or one side is open to an outside face | **side slot** |

   Depth is the extent along the axis. Through-holes are listed separately, since a magnet needs a stop.
   Countersunk and ring-shaped holes are spotted by a cone patch or a central boss on the floor, and matched
   to countersunk magnets.
7. **Filter:** drop cavities smaller than Ø1 mm or larger than 60 mm, and screw holes (deep, narrow,
   through) unless you ask to see them. Keep a confidence score (fit RMS, coverage of the arc, facet count).

**Matching** (`match.py`):
- For each cavity, try every library magnet of a shape that fits in it: a disc or rod in a round hole; a
  block or cube in a rectangle; a disc in a rectangle or hex only as a loose fit; a sphere in a round hole or
  void.
- Per-side clearance `c = (usable size − magnet size)/2` and depth clearance `dz`.
- Ranking:
  - **too tight** if `c < 0` or `dz < 0`;
  - **fits snug** if `c` is within the calibrated press/sealed range;
  - **fits loose** if `c` is above it but under 0.6 mm, or within the glue range.
- Each result shows the mm: "6×3: snug, +0.12 mm/side, 0.25 mm spare depth".
- Within a ranking, popular sizes and favourites come first.

**In the UI:**
- Holes are coloured in MagForge's 3D view: green snug, amber loose, red too tight / none.
- A list shows the shape, size, depth, axis and position. Similar holes are grouped ("8 × Ø6.2 × 3.1 blind").

### 3.4 Modify and create pockets

Every pocket is **one closed solid written as a negative part** named `MagForge <label> #<n>`. MagForge
recognises it by that name when it loads a project again.

- **Resize a detected hole:**
  - *Bigger:* add a negative part of the new size, centred on the old axis. It covers the old hole.
  - *Smaller or moved:* add a **filler** normal part (the old cavity, grown 0.05 mm into the walls), plus a
    negative part of the new size. Negative parts are cut after model parts are joined, so this works
    without a boolean. It works for enclosed voids too.
  - Apply to one hole, or to "all matching" (the same group).
- **Add pocket:** click a face in MagForge's view → pick a magnet → pick a fit:
  - **Open recess** (press or glue): any face, including tilted. Depth is thickness + Z clearance + depth
    offset. No pause.
  - **Sealed:** flat top/bottom faces, or a vertical slot behind a side wall. Cover thickness defaults to
    1.0 mm and is snapped so it's never thinner than that. The pause is automatic.
  - **Side slot:** a slot from the nearest side wall (or one you pick) into the pocket, so the magnet slides
    in after printing with no pause. Its width is the magnet + clearance, and an optional detent bump at the
    mouth keeps the magnet from falling out.
- **Options:**
  - Entry chamfer (0.3–1 mm, open pockets only).
  - Crush ribs (3–6 ribs reaching 0.15 mm into the pocket, press fit).
  - Glue channel (a groove to the surface).
  - Air/glue vents on rectangular pockets.
  - Depth offset.
  - Pocket shape (circle, hex or rect).
  - Rotation about the axis.
- **Wall/skin check:** ray casts outwards from 24 rim points, the floor and the cover. Any gap thinner than
  the warning level (default 2 × line width, or 0.8 mm) is flagged, and a gap that breaks the surface is
  blocked.
- **Patterns:**
  - Linear (count, spacing, direction on the face).
  - Circular (count, radius, start angle, about the face's centre or a picked point).
  - Mirror (across the object's X/Y mid-plane or a picked plane).
  - Every copy is planned and checked one by one.
- **Pairs and polarity:**
  1. Mark two objects as mates.
  2. Mirror the pockets from part A onto the mating face of part B (by matching face planes, or by a
     transform you confirm).
  3. Each pocket stores the pole that faces up as printed. Its mate gets the pole that makes them attract,
     or repel if you want.
  - The pause message says e.g. `Magnet 3: S side UP`.
  - An optional engraved **N/S mark** (0.4 mm deep, at least 3 mm tall) goes beside open pockets.
- **Boolean fallback:** not needed for anything above. Everything is negative or filler parts. MagForge
  never writes to your project. You add the parts (section 1b).

### 3.5 Automatic pauses

- **Pause rule:** the pause goes at `cavity top + layer height`, which is the first layer that covers the
  magnet. Floor and top are snapped to the layer grid (`first + k·h`) on the side that keeps the cover thick
  enough.
- **Grouping:** pockets with the same pause Z share one pause. The message for that pause lists them all:
  `MagForge pause 2/3: insert 4 × 6×3 disc (2 N up, 2 S up) – magnets 3–6`
- **Writing the pause** (automatic mode): during G-code export, MagForge finds the layer-change line for
  each pause Z. It inserts the message, the profile's `machine_pause_gcode` and the optional
  park/purge there, before that layer prints. If the layer already has a pause (`; PAUSE_PRINTING` from
  one you added on the slider), MagForge only adds the message.
- **"Tell me the layer" mode:** the panel shows "Add a pause at layer 27 (Z 5.40)" for each group, and checks
  the exported G-code for it.
- **Pause G-code check:** on load and when slicing starts, if `machine_pause_gcode` is empty there's a warning
  plus a **Fix** button with these presets:

  | Firmware | Options |
  |---|---|
  | Klipper | `PAUSE`, or `M600` if your config has the macro |
  | Marlin | `M0`, `M601`, `M600` |
  | Bambu | `M400 U1` |
  | RepRapFirmware | `M226` |

  The Fix button stages the change through `PresetEditor`, and you save the preset yourself. The firmware is
  guessed from `gcode_flavor`.
- **Post-process** (`psGCodePostProcess`, optional, per pause):
  - `M117 <message>` before the pause;
  - park at a set X/Y with a set z-hop;
  - after resume: go back, prime/purge (a short extrusion over the park spot or an optional wipe), then
    retract-restore;
  - a marker comment means it never runs twice on the same file.
- **Blocks and warnings:**
  - Sequential (by-object) printing, per plate too: sealed pockets blocked. This is also checked again at
    `SliceStarted` with a notification.
  - Raft.
  - Variable layer height (v1).
  - Pause before layer 2.
  - Cover under 2 layers.
  - Instances on other plates.
  - Instances that differ by more than a Z rotation.

### 3.6 Bill of materials

- **BOM table:** magnet, shape, size, grade, quantity (instances counted), fit, polarity split, which pause
  (layer / Z / pause number), and where it goes (object and pocket numbers).
- **Export:** CSV and TXT to `exports/`, shown with a link that opens the folder.
- **G-code comments (optional):** `; MAGFORGE BOM ...` added to the G-code header in post-process.
- **Checklist:** the BOM tab also lists what to have ready at each pause.

### 3.7 UI

- One page, with these inner tabs: **Detect · Add/Edit · Library · My Magnets · Calibrate · BOM**.
- A three.js 3D view on the left that all the tabs share, plus a plate/object picker.
- **Styling:** only Orca's CSS variables (`--orca-bg`, `--orca-fg`, `--orca-muted`, `--orca-accent`,
  `--orca-accent-fg`, `--orca-border`, `--orca-font`), so it follows Orca's light/dark theme. No fixed
  colours, except the green/amber/red fit colours in the 3D view, tuned for both themes.
- **Logo:** your house style, through `_shared/make_logos.py` (dark tile; the symbol is a horseshoe magnet
  over a layer stack).
- The page is plain HTML/JS with no build framework, so it stays small and easy to bundle. three.js is the
  only library, inlined. That needs one download of three.js (MIT) from npm, and I'll ask before downloading.

---

## 4. Tests

- **Framework:** `python -m unittest` (standard library; pytest isn't installed). The tests use a fake
  `orca` module, so nothing needs OrcaSlicer running.
- **Sample models:** `tools/make_samples.py` generates the test STLs and 3MFs:
  - cubes with blind round holes (64-, 16- and 8-sided);
  - through holes and rectangular pockets;
  - tilted holes at 30°;
  - an enclosed spherical and cylindrical void;
  - a countersunk hole and a side slot;
  - a boss, which must not be detected.
- **Unit tests:**
  - circle fit (with noise, with facets);
  - inscribed-diameter correction;
  - axis estimation;
  - classification;
  - matching and ranking;
  - clearance lookup order and compensation maths;
  - layer snapping and pause Z, and grouping;
  - 3MF round trip (ids, matrices, pause XML kept);
  - post-process idempotence;
  - catalogue schema validation;
  - CSV/JSON import/export;
  - coupon mesh is watertight.
- **Real slices:** your installed `orca-slicer.exe` command line slices test 3MFs that carry the negative parts
  MagForge planned. MagForge's G-code step then runs on that output. The tests then check
  for:
  - no extrusion inside each pocket;
  - a solid cover;
  - exactly one `; PAUSE_PRINTING` at the expected Z per group;
  - the message and park lines present.

  These are slower and opt-in (`MAGFORGE_CLI=1`).
- **Hand tests in Orca:**
  - install;
  - permission dialog;
  - add a negative part from a pocket card and from a pocket STL, and see the ✓;
  - export G-code and check the pause;
  - the theme in light and dark;
  - preset edit;
  - a real coupon print, which is your job.

---

## 5. Build stages (each ends with tests passing and a short report to you)

| # | Stage | Done when |
|---|---|---|
| 1 | **Skeleton + spikes**: plugin loads in Orca, tab opens, the live model and its negative parts can be read, the Object manipulation coordinates are worked out, a loaded STL lands in place, a CLI slice + G-code pause works, the compensation question is answered | Plugin installs, CLI spike passes |
| 2 | **Library + My Magnets**: catalogue generator, `magnets.json`, `SOURCES.md`, search/filter, user CRUD, import/export | Library and My Magnets tabs work, tests pass |
| 3 | **Add pocket + auto pause**: 3D view, face pick, open/sealed pockets, layer rule, pocket cards + STL, part checking, G-code pause, pause G-code check | A sealed 6×3 in a cube slices with the right pause |
| 4 | **Calibration**: fit types, defaults, per printer/filament store, coupon generator, wizard | Coupon opens in Orca, result saved and used |
| 5 | **Hole detection + matching**: the full detector, ranking, highlight, list | All sample models detected correctly |
| 6 | **Resize, patterns, polarity, side slots**: filler parts, arrays, pairs, N/S marks, chamfer/ribs/glue channel, wall check | Tests and CLI slices pass |
| 7 | **BOM**: table, CSV/TXT, G-code comments | Matches the pockets exactly |
| 8 | **Polish + packaging**: errors, edge cases, README/DESCRIPTION/CHANGELOG/LICENSE, logo, single-file + wheel build, Orca Cloud notes | Release checklist complete |

Versions: stages 1–7 are `0.x` (internal), and stage 8 ships as `1.0.0`, following your README rules.

---

## 6. Risks

| Risk | Plan |
|---|---|
| The pause `extra` text may not show on the printer | Post-process adds `M117`, checked in the Stage 1 spike |
| Typed numbers don't land where planned (e.g. Orca shows world coordinates, or rotates about a different point) | Worked out in Stage 1 with a test part. The card shows what Orca expects, and the ✓ check catches mistakes |
| A loaded STL is re-centred by Orca | Tested in Stage 1. If it is, the card gives the position to type after loading |
| G-code layer markers differ between printer profiles | Read the `; Z_HEIGHT:` / `;LAYER_CHANGE` lines. If no marker is found, no pause is added and an error is shown |
| The slicing-thread step reads a stale plan | Plan is versioned and checked when slicing starts, and pauses are skipped on a mismatch, with a notification |
| Large meshes (1M+ triangles) are slow to detect | numpy vector maths, sending the mesh to the page in chunks, a progress bar, and a choice to detect on one object only |
| WebGL in Orca's page view | Tested in Stage 1. Fallback: a 2D top/side view with clickable faces from Python's ray casts |
| Hole compensation behaves differently on enclosed voids | Checked by a CLI slice in Stage 1, before the clearance maths is fixed |

---

## 7. Decisions for you

- **D1. Main UI: Pages tab or docked panel?** You asked for a docked panel. Orca's dock panel is about
  320 px wide and shows only in Prepare/Preview. That's too small for the 3D view you need, since MagForge
  can't highlight or click in Orca's own view. **My recommendation:**
  - the full UI as a **Pages tab** (next to Prepare/Preview/Device, like your other plugins);
  - plus a small **dock panel** in Prepare/Preview showing the BOM and the pause checklist for the current
    plate, with a button that jumps to the tab.
- **D2. numpy as a dependency.** It's needed for fast detection. Orca downloads it once when the plugin first
  loads. The other choice is pure Python, which is much slower on big models.
- **D3. Release file:** single `MagForge_any_any.py` (house style) for Orca Cloud, plus a wheel for local
  installs. Both come from the same build.


## Roadmap

- **1.1.0:** custom-shape magnets (hexagon, triangle, D-shape, wedge, outline traced from an STL of the magnet).
