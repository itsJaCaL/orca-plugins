# Changelog: MagForge

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.2.0 (published 2026-12-22 via GitHub)

- **Em português.** The tab, the side panel and Orca pop-ups are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box at the top right of the MagForge tab (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- The version number now shows next to the MagForge heading.
- Nothing else changes: detection, pockets and pauses work the same, the pause messages written into the G-code stay in English, as do Orca's own menu names in the instructions, and the log stays in English.

## 1.1.1 (published 2026-12-18 via GitHub)

- 🔐 **Open folder is part of the one approval.** The file manager (Explorer, Finder or your desktop's) that **Open folder** uses is now asked for when the plugin loads, so clicking Open folder the first time no longer brings up a second prompt. It still only opens MagForge's own folders.

## 1.1.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.
- 📖 Status text (fits, warnings, problems) is readable in light mode.
- 🧊 The 3D view's background follows the theme too.
- 🎨 Legend colour dots keep their real colours in contrast mode.

## 1.0.0 (published 2026-11-26, first public release)

- 🔍 Finds magnet holes and sealed voids in any model (round, hex, rectangular, spherical, any angle, low-poly).
- 🎯 Ranks 800+ magnets and your own as fits snug / loose / too tight against your printer's clearance.
- 🧱 Plans press-fit, glue, sealed and side-slot pockets, with chamfer, crush ribs, glue channel, vents, patterns and mating pairs.
- 🪄 Sealed voids are planned automatically with their pause; ✕ removes one for good; switch to manual in Settings.
- ⏸️ Adds the pauses to the G-code before the right layer, grouped per layer, with message, park, z-hop and purge.
- 📏 Calibration coupon saves the best clearance per printer and filament.
- 📋 Bill of materials, CSV / text export, G-code comments, and a side panel in Prepare / Preview.
- Tested in OrcaSlicer 2.5 on Windows with .gcode.3mf export.
- The plugin file is plain, readable Python.

## 0.9.1 (internal testing, not published)
- Settings have their own tab (⚙): pauses, printer pause G-code, pocket defaults and the side panel. BOM is just the bill of materials, the pauses and the last export.
- Buttons keep their own look inside OrcaSlicer, so the selected fit and tab are clear.
- Shrinking a hole no longer gives a false "breaks out of the part" warning (the filler part counts as material).
- Library lists discs first, then blocks, rings and the rest.
- **Tested inside OrcaSlicer** (Larry, ABS, .gcode.3mf export): a negative Cylinder entered from a pocket card is found and marked ✓, and the pause lands before the right layer with your printer's own pause command.
- **The pause step must be switched on in the process preset** (Orca only runs slicing plugins listed there). MagForge now checks this and shows how to turn it on, both in the tab and when slicing.
- Pocket cards follow Orca's real steps: Add Negative Part → Cylinder asks for Diameter and Height; then M (Move), Object coordinates, Position. "Box" is now "Cube", as in Orca.
- The side panel works (it stopped at a blocked browser-storage call and never talked to MagForge) and shows the right status as soon as it opens.
- Reload plate clears old hole markers. Pockets for objects that are not on the plate are folded away, with a button to delete them.
- Pockets planned by an older MagForge version are re-planned automatically.
- G-code comments are plain ASCII.
- **Use on a hole that already fits** (Detect says snug) uses the hole as it is: nothing to add in Orca, and a sealed void gets its pause straight away. Before, it waited for a negative part that was never needed, so the void got no pause. Use now judges the fit exactly as Detect does.
- The BOM and side panel count only pockets on objects that are on the plate.
- **Sealed voids are planned automatically.** When a model with a hidden void a magnet fits in is on the plate (added, pasted, opened, moved or turned), MagForge plans it with the best magnet and its pause. These pockets are marked *auto*. Delete one with ✕ on its card or in the side panel and it stays deleted. ⚙ Settings → Sealed voids switches between automatic and manual, and can bring back deleted ones.
- Pockets that use a hole already in the model follow their object when it is moved or turned upside down, so the pause stays right.
- MagForge keeps a log in its data folder (magforge.log) to help with bug reports.

## 0.9.0 (internal testing, not published)

First build.

- After the first Orca test: hole markers trace the hole's real shape (round, low-poly, hex, rectangle). Clearance defaults loosened (a 6.2 mm hole is now a snug press-fit for 6 mm). Long pockets prefer the magnet that fills them. Through holes prefer magnets as thick as the part. Round voids only take spheres.

- **Detect:** round, hex and rectangular holes at any angle; blind, through and enclosed; spherical voids; countersinks. Low-poly holes are measured across the flats.
- **Match:** magnets ranked snug / loose / too tight against your calibrated clearance and Orca's X-Y hole compensation.
- **Pockets:**
  - fits: press-fit, glue, sealed (top/bottom/upright), side slot;
  - options: chamfer, crush ribs, glue channel, vents, hex;
  - patterns: linear / grid / circular / mirror;
  - mating pairs with N/S polarity;
  - wall-thickness and break-out check.
- **Getting pockets into Orca:** values for Orca's own negative Cylinder/Box, or an STL. MagForge checks the part you added.
- **Pauses:** added to the G-code at the first covering layer and grouped per layer, with message, park, z-hop and purge. Never twice on one file.
- **Pause G-code:** warns when the printer preset has none, and can put one in.
- **Library:** 833 catalogue magnets, plus My Magnets with JSON / CSV import and export and favourites.
- **Calibration:** coupon with numbered stepped holes; the best fit is saved per printer and filament.
- **BOM:** table, pauses list, CSV / text export, G-code comments. A side panel lists what to have ready and the pauses.
