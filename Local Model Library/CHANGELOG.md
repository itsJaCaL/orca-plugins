# Changelog: Local Model Library

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.6.1 (published 2026-12-28 via GitHub)

- **Button words are back in light mode.** On some computers, buttons such as Add, Browse, Full rescan, Cancel and Add to plate were blank in OrcaSlicer's light theme (white words on a white button). Thanks @Tolzi_Woodwork for the pictures.

## 1.6.0 (published 2026-12-22 via GitHub)

- **Em português.** The tab, its settings window and its messages are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box next to Settings (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- Nothing else changes: scanning and adding to the plate work the same, file and folder names stay as they are, and the log stays in English.

## 1.5.0 (published 2026-12-14 via GitHub)
- **STEP previews.** STEP and STP files now get a solid rendered preview instead of a blank card. Flat faces are filled exactly, holes and round parts follow their real curves, and freeform surfaces are filled across their outline. Read in plain Python: no extra libraries, nothing else to install. Assemblies (like a whole toolhead) are put together with each part in its place. Sizes are read in the file's own units (metres, inches), so parts from Onshape show the right size. By default files over 40 MB (usually whole printers) get no preview: Settings → "STEP previews for files up to" raises it to 100 MB, 250 MB or any size. Files already in your library are tried once.
- **Curved STEP faces.** Spheres, rounded rims and fillets (tori), extruded faces and freeform (B-spline) surfaces are built along their curve instead of filled flat, so domes stay round and open wheels stay open. Very big STEP files keep their largest faces instead of a random sample, so they no longer look speckled. Long freeform faces, like screw threads drawn as one ribbon, follow their curve instead of breaking into spikes. SolidWorks assemblies (which list parent and part the other way round) now put every part in place, and parts used many times no longer use huge amounts of memory.
- **Sharper previews.** Previews are drawn with a depth check on every pixel, so long thin triangles no longer paint over parts in front of them (no more stray slivers or patchy faces).
- **Smooth shading, colour per file type.** Curved surfaces are shaded smoothly, so the mesh triangles no longer show, while sharp edges stay sharp. Each file type has its own colour: STL teal, STEP blue, OBJ amber, 3MF purple, PLY pink, AMF green. Previews drawn by earlier versions are redrawn once (3MF files that carry their own picture keep it).
- **Progress bar for previews.** The status bar shows "Making previews: 12 of 340" while previews are being made.
- **Previews go in page order.** The cards you're looking at are done first, top to bottom (before, a screenful started from the last card).
- **Found a STEP file that looks wrong?** STEP previews are new, so please leave a comment with two pictures: the preview card in the library, and the model on the plate in OrcaSlicer. Add a link to the file if you can share it.

## 1.4.0 (published 2026-12-13, Orca Cloud review: Low risk)
- **Version shown next to the title** (e.g. "Model Library v1.4.0"), so you can tell which version you have.
- **PLY and AMF previews.** PLY (text or binary) and AMF (plain or zipped) files now get a rendered preview like STL and OBJ, instead of a blank card. Files that were already in your library are tried again once.

## 1.3.0 (published 2026-12-08, Orca Cloud review: Low risk)
- **Selected view.** A new "Selected" entry under Library shows every model you've ticked, with a live count, so you can move between folders and still find your picks in one place.

## 1.2.0 (published 2026-12-04, Orca Cloud review: Low risk)
- **Light theme and contrast themes.** The tab now follows OrcaSlicer's light or dark theme (and switches live when you change it). Before, light mode put dark text on dark cards. Windows contrast themes are supported too: selected items, buttons and focus stay clearly marked.

## 1.1.0 (published 2026-12-02, Orca Cloud review: Low risk)
- **One quick approval instead of a prompt per folder.** When OrcaSlicer starts, the plugin asks for each library folder plus `folder\*`, which Orca treats as that folder and everything inside it. The approval shows a couple of lines (e.g. `D:\` and `D:\*`), and Full access is no longer needed.
- **Adding a folder:** OrcaSlicer only accepts this while starting, so a newly added folder is scanned after one OrcaSlicer restart. The tab says so, instead of setting off a prompt for every folder.
- **No more slow-downs and freezes on whole drives.** Folders OrcaSlicer refuses (Windows system folders such as `DeliveryOptimization`) are remembered and skipped on later scans. Each refusal could stall a scan for about 18 seconds and, with many of them, freeze OrcaSlicer. Common Windows system folders are now always skipped. A full rescan tries remembered folders again.

## 1.0.1 (published 2026-11-29, Orca Cloud review: Low risk)
- **New look.** Gradient title, glowing header line, gradient buttons and filters, highlighted cards on hover.

## 1.0.0 (published 2026-11-20, Orca Cloud review: Low risk)
- **Scan your folders or the whole PC** into a fast SQLite index. After the first scan, only changed folders are re-read.
- **Folder tree** that mirrors where your models live, with zip archives shown as folders.
- **Thumbnails:** 3MF previews, plus full-mesh rendered previews for STL, OBJ and 3MF (up to 120,000 triangles).
- **Skips program folders:** folders containing `.dll` files (slicers, games, apps) are skipped, so their bundled models don't clutter your library. Can be turned off in Settings.
- **Search, filters, sorting and favourites.**
- **Add to plate** (one model or a selection) and **Show in folder**.
- Folders Orca blocks are skipped without losing their indexed models, with a warning in the status bar.

## 0.2.0 (internal testing, not published)
- Full-mesh thumbnails (sampled up to 120,000 triangles) and the program-folder skip.

## 0.1.3 (internal testing, not published)
- Renamed to `Local_Model_Library_any_any.py` for Orca Cloud.
- Tab icon regenerated with the shared logo style.

## 0.1.2 (internal testing, not published)
- Mini logo shown as the tab icon (it was invisible before because the SVG had no size).
- New 512 px logo for Orca Cloud.

## 0.1.1 (internal testing, not published)
- Asks for minimal permissions on install. Scanning needs **Full access** (Plugins → Permissions).
- Folders blocked by Orca are skipped without deleting their indexed models, and the status bar warns about them.
- Sharper thumbnails for large models (up to 16,000 triangles, wider edges).

## 0.1.0 (internal testing, not published)
- First build: folder or whole-PC scanning, SQLite index with fast refresh, folder tree, search and filters, thumbnails, zip support, Add to plate, Show in folder.
