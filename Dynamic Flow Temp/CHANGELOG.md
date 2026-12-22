# Changelog: Dynamic Flow Temp

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.5.0 (published 2026-12-22 via GitHub)

- **Em português.** The Flow Temp tab, the Configure page in the process settings and the pop-ups are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box at the top right of the tab (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- Nothing else changes: the temperatures it writes are exactly the same, the G-code comments stay in English, and the log stays in English.

## 1.4.4 (published 2026-12-15, Orca Cloud review: Low risk)

- **Fixed: printed below your minimum temperature.** In Fixed values mode, a Minimum temperature set *above* the Base temperature (e.g. 230 with the default 220 base) was treated as "off", so parts of the print went back to 220. A minimum above the base now raises the base to it, so the nozzle never goes below it. Thanks @sihawken.
- **No more built-in temperatures.** The plugin used to assume 220 °C base and 260 °C maximum if you hadn't typed your own. Now a blank Base temperature uses the filament preset's nozzle temperature, and a blank Maximum temperature means base + Maximum boost (Maximum boost now shows in Fixed mode too). If there's no temperature anywhere, the file is left unchanged. **Settings you already saved are kept:** if you use Fixed values and want to follow your filament, clear the Base temperature box and save.
- **New: settings to check are shown in red.** When you open the Flow Temp tab, anything this update changes gets a red box and a list at the top: a saved 220 °C base or 260 °C maximum (the old defaults), or a minimum above the base (main settings or a material row). It stays until you change it, or press **Keep** and save.
- **New safety floor:** the plugin never sets a temperature below the filament preset's lowest recommended nozzle temperature.

## 1.4.3 (published 2026-12-13, Orca Cloud review: Low risk)

- **Fixed: OrcaSlicer crashed on Check current slice when "Single instance" is ticked in Preferences.** With that setting on, the check window hands the file to your open OrcaSlicer and closes, and the plugin then deleted the file while Orca was still loading it. The file is now kept, and a pop-up tells you to untick Single instance so Check can open its own window.

## 1.4.2 (published 2026-12-12, Orca Cloud review: Low risk)

- **Fixed: Flashforge Adventurer 5M with Forge-X rejected the file (MD5 mismatch).** Forge-X's addMD5 post-processing script puts the file's checksum on the first line (`; MD5:…`), and the printer deletes the file if it doesn't match. The plugin now recalculates that line after adding temperature changes. Thanks @eu_tal for the log.

## 1.4.1 (published 2026-12-09, Orca Cloud review: Low risk)

- **Fixed: Maximum temperature ignored with Follow filament preset.** The nozzle always went to filament temperature + boost (+40 °C by default), whatever you set. Maximum temperature now shows in both modes and is the hottest the nozzle will go, in the main settings and in each material row. Thanks @knockedout.
- **New: lower the temperature for slow printing.** Overhangs, bridges, small layers and other slow sections can now print cooler than your base temperature. With Follow filament preset set a **Maximum drop** (e.g. 10 °C); with Fixed values set a **Minimum temperature**. **Minimum flow rate** is the flow where it reaches the coolest. Base temperature stays at Base flow, it heats above it and cools below it. Travel moves don't count as slow. Off by default (0), and each material row can have its own. Thanks @knockedout for the idea.

## 1.4.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.
- 🌓 Follows Orca's theme instead of the Windows one, so it matches the rest of Orca.

## 1.3.0 (published 2026-12-02, Orca Cloud review: Low risk)
- **New: Flow Temp tab.** All settings now live in their own tab at the top of OrcaSlicer, shared by every process preset, so switching process or filament never loses them. The first time you open it, it starts from your current settings. (Process → Configure… now points to the tab.)
- **The tab shows whether the plugin is on** for the current process, with a **Turn on for this process** button, and which row each filament on the plate uses.
- **New: your own materials.** Add any name (PLA Silk, PETG-CF, PPS, a brand…) with its own boost (or base/max temperature in Fixed mode), base flow, max flow and peak hold. A row matches when its name is part of the filament preset name ("Silk" → "Bambu PLA Silk"), otherwise by filament type (PLA-CF and PLA+ use the PLA row). **Add my current filament types** fills in rows for what's on your plate. Blank cells use the main settings.
- **New: adjustable peak hold.** The look-ahead that stops pointless cool-downs was fixed at 10 s; it's now a setting. 0 turns it off; 15–30 s suits slow, heavy hotends.
- **New: Last export card** with the number of changes, the temperature range, which material row was used and how long it took.
- **New: Check current slice button.** No export needed: it runs Dynamic Flow Temp on a copy of the plate you just sliced, with your current settings, and opens it in a separate OrcaSlicer viewer window so you can check every change. Your project isn't touched, and the copy is deleted when you close the viewer. Nothing opens unless you click it. This is the only reason the plugin asks permission to start a program (only OrcaSlicer itself), to read OrcaSlicer's temp folder (where the slice is kept), and to run one background thread (to delete the copy when the viewer closes).

## 1.2.1 (published 2026-12-01, Orca Cloud review: Low risk)
- **Timings in the log:** each line in `<gcode>.flow_log.txt` now shows the elapsed seconds and which step is running (reading moves, checksum, writing, replacing), and is written immediately, so a slow or stuck run shows exactly where it is.
- Tested on a real 200 MB, 12-filament, 470-layer G-code: 18 s (1.1.0 had not finished after 4 minutes).

## 1.2.0 (published 2026-12-01, Orca Cloud review: Low risk)
- **Fixed: crash with non-Latin text** (Cyrillic, Chinese, etc.) in start/end G-code or anywhere in the file. The G-code is now read and written byte-for-byte as UTF-8.
- **Fixed: printer rejecting the file (MD5 mismatch).** Line endings are kept exactly as Orca wrote them, and any `.md5` file next to the G-code (e.g. `Metadata/plate_1.gcode.md5`) is updated after the plugin edits it, as is any nearby `.md5` file that held the old file's checksum. If no temperature changes are needed, the file isn't touched at all.
- **Safety: binary G-code (`.bgcode`) is left alone** instead of being corrupted. Turn off binary G-code in printer settings to use the plugin.
- **Fixed: very slow or never-finishing slices on big models.** Processing now runs in linear time: about 10× faster on a 1.6M-line test file, and much more than that on bigger ones.
- **New: follow filament preset.** The base temperature now comes from the filament you sliced with (max = filament temp + boost), so changing filament needs no plugin changes. Setting Maximum flow to 0 uses the filament's Max volumetric speed. Existing saved settings stay on Fixed values.
- Fixed: `G92 E` resets (absolute extrusion) and arc moves (`G2`/`G3`) are now counted correctly.
- Fixed: temperature commands can no longer land out of order.
- **Streams the G-code** instead of loading it all at once: memory stays close to the file size, even for huge models.
- **Respects the slicer's own temperature commands:** follows Orca's `M104`/`M109` (layer 2 change, tool changes) and never adds anything after the end-of-print `M104 S0` or the last extrusion, so the hotend can't be turned back on after the print.
- **Multi-material:** in filament mode, uses the temperature of the filament slot actually printing (skipping placeholder tool numbers like `T255`/`T1000`). While a different filament is printing after a swap, the plugin leaves the temperature to the slicer.
- **Print by object:** each object's first layer is kept locked, not just the first object's.
- Binary G-code now shows "skipped: turn off binary G-code" instead of a silent "success".
- **First-layer lock follows the real first layer** (Orca's layer markers) instead of a fixed 0.4 mm, so Z-hop, big nozzles and rafts are handled. Lookahead can't reach back into layer 1.
- Settings are checked: a blank box uses the default, and impossible values (deadband 0, max below base temperature) fall back safely.
- If Windows locks the file for a moment (antivirus, sync), the plugin retries instead of failing.

## 1.1.1 (published 2026-11-20, Orca Cloud review: Low risk)
- New logo, matching the rest of the 3D Royal Lab plugins.
- Clearer one-line description in OrcaSlicer's Plugins window.
- Rewritten Orca Cloud description.
- No changes to how the plugin works.

## 1.1.0 (published)
**The Advanced Thermal Logic Update**
- **First layer adhesion bypass:** ignores volumetric flow for the first 0.4 mm of Z, keeping the first-layer temperature locked for bed adhesion.
- **Smart peak hold:** scans up to 10 s ahead during slow-downs. If another fast move is coming, it cancels the cool-down to avoid temperature yo-yoing and reduce heater wear.
- **Proportional lookahead:** lookahead time scales with the size of the temperature jump. Micro-adjustments get a fraction of a second; big jumps get the full pre-heat time.
- **Dynamic filament extraction:** reads the filament diameter (1.75 mm, 2.85 mm, …) from the active OrcaSlicer profile for accurate volumetric maths.
